"""In-memory index mapping event_ticker to market data.

Built once on startup from a full KalshiStore scan, then updated
incrementally as stream messages arrive — avoids reloading all 500+
markets on every orderbook change.

Supports multi-exchange discovery: Kalshi, Poly Global, and Poly US
markets are all indexed in a single unified cache.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from common.config.redis_schema import RedisSchemaConfig, build_market_key
from common.redis_schema import build_kalshi_market_key

logger = logging.getLogger(__name__)

_SUBKEY_EXCLUDES = (":trading_signal", ":position_state")
_RECONCILE_TOLERANCE = 5
_SETTLED_STATUSES = frozenset({"settled", "closed"})


def _is_market_key(key_str: str) -> bool:
    """Return True if the key is a primary market key (not a subkey)."""
    return not any(ex in key_str for ex in _SUBKEY_EXCLUDES)


def _decode_scan_key(key: Any) -> str:
    """Decode a Redis SCAN key to a string."""
    return key.decode("utf-8") if isinstance(key, bytes) else key


def _decode_hash(raw: Dict[Any, Any]) -> Dict[str, Any]:
    """Decode Redis hash bytes to strings."""
    decoded: Dict[str, Any] = {}
    for k, v in raw.items():
        key = k.decode("utf-8") if isinstance(k, bytes) else str(k)
        val = v.decode("utf-8") if isinstance(v, bytes) else v
        decoded[key] = val
    return decoded


def _filter_market_keys(keys: list) -> list[str]:
    """Filter SCAN keys to only valid primary market keys."""
    result: list[str] = []
    for key in keys:
        key_str = _decode_scan_key(key)
        if _is_market_key(key_str):
            result.append(key_str)
    return result


def _scan_patterns() -> list[tuple[str, str]]:
    """Return (exchange, pattern) pairs for all supported exchanges."""
    schema = RedisSchemaConfig.load()
    return [
        ("kalshi", f"{schema.kalshi_market_prefix}:*"),
        ("poly", f"{schema.poly_market_prefix}:*"),
        ("polyus", f"{schema.polyus_market_prefix}:*"),
    ]


async def _count_market_keys(redis: Any) -> int:
    """SCAN-count Redis keys across all exchange patterns."""
    count = 0
    for _exchange, pattern in _scan_patterns():
        cursor = 0
        while True:
            cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=500)
            count += len(_filter_market_keys(keys))
            if cursor == 0:
                break
    return count


def _index_scanned_markets(
    valid_keys: list[str],
    results: list,
    register_fn: Any,
    market_cache: Dict[str, Dict[str, Any]],
) -> int:
    """Index a batch of scanned market hashes into the cache."""
    count = 0
    for key_str, raw in zip(valid_keys, results):
        if not raw:
            continue
        market = _decode_hash(raw)
        market["market_key"] = key_str
        market_ticker = market.get("market_ticker") or market.get("ticker")
        if not market_ticker:
            continue
        event_ticker = market.get("event_ticker")
        if event_ticker:
            register_fn(event_ticker, market_ticker)
        market_cache[market_ticker] = market
        count += 1
    return count


async def _load_exchange_markets(
    redis: Any,
    pattern: str,
    register_fn: Any,
    market_cache: Dict[str, Dict[str, Any]],
) -> int:
    """Scan and load markets from a non-Kalshi exchange pattern."""
    count = 0
    cursor = 0
    while True:
        cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=500)
        valid_keys = _filter_market_keys(keys)
        if valid_keys:
            pipe = redis.pipeline()
            for key_str in valid_keys:
                pipe.hgetall(key_str)
            results = await pipe.execute()
            count += _index_scanned_markets(valid_keys, results, register_fn, market_cache)
        if cursor == 0:
            break
    return count


class EventMarketIndex:
    """In-memory index: event_ticker -> market data.

    Built once on startup, updated incrementally from stream messages.
    Supports Kalshi, Poly Global, and Poly US markets.
    """

    def __init__(self) -> None:
        self._event_to_tickers: Dict[str, set[str]] = {}
        self._ticker_to_event: Dict[str, str] = {}
        self._market_cache: Dict[str, Dict[str, Any]] = {}

    async def initialize(self, kalshi_store: Any, redis: Any = None) -> None:
        """Full scan to build index, replacing any prior state."""
        markets = await kalshi_store.get_all_markets()
        self._event_to_tickers = {}
        self._ticker_to_event = {}
        self._market_cache = {}
        for market in markets:
            market_ticker = market.get("market_ticker") or market.get("ticker")
            event_ticker = market.get("event_ticker")
            if not market_ticker or not event_ticker:
                continue
            self._register(event_ticker, market_ticker)
            self._market_cache[market_ticker] = market

        poly_count = 0
        if redis is not None:
            schema = RedisSchemaConfig.load()
            poly_count += await _load_exchange_markets(
                redis,
                f"{schema.poly_market_prefix}:*",
                self._register,
                self._market_cache,
            )
            poly_count += await _load_exchange_markets(
                redis,
                f"{schema.polyus_market_prefix}:*",
                self._register,
                self._market_cache,
            )

        logger.info(
            "EventMarketIndex initialized: %d events, %d markets (kalshi=%d, poly=%d)",
            len(self._event_to_tickers),
            len(self._market_cache),
            len(self._market_cache) - poly_count,
            poly_count,
        )

    async def refresh_market(self, redis: Any, market_ticker: str) -> Optional[Dict[str, Any]]:
        """Re-read single market hash after orderbook update (1 HGETALL)."""
        existing = self._market_cache.get(market_ticker)
        if existing and "market_key" in existing:
            market_key = existing["market_key"]
        else:
            market_key = build_kalshi_market_key(market_ticker)
        raw = await redis.hgetall(market_key)
        if not raw:
            return None
        decoded = _decode_hash(raw)
        decoded["market_ticker"] = market_ticker
        decoded["market_key"] = market_key
        self._market_cache[market_ticker] = decoded
        return decoded

    def apply_stream_update(self, market_ticker: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Merge stream payload into in-memory cache. No Redis IO."""
        status_raw = fields.get("status")
        if status_raw is not None:
            status_str = status_raw.decode("utf-8") if isinstance(status_raw, bytes) else str(status_raw)
            if status_str.lower() in _SETTLED_STATUSES:
                self._evict(market_ticker)
                return None

        existing = self._market_cache.get(market_ticker)
        if existing is not None:
            existing.update(fields)
            return existing

        event_ticker = fields.get("event_ticker")
        if not event_ticker:
            return None

        entry: Dict[str, Any] = {"market_ticker": market_ticker, **fields}
        self._market_cache[market_ticker] = entry
        self._register(str(event_ticker), market_ticker)
        return entry

    def _evict(self, market_ticker: str) -> None:
        """Remove a market from the cache and event index."""
        self._market_cache.pop(market_ticker, None)
        event_ticker = self._ticker_to_event.pop(market_ticker, None)
        if event_ticker:
            self._event_to_tickers.get(event_ticker, set()).discard(market_ticker)

    def get_market(self, market_ticker: str) -> Optional[Dict[str, Any]]:
        return self._market_cache.get(market_ticker)

    def get_market_key(self, market_ticker: str) -> str:
        """Return the Redis key for a market ticker."""
        existing = self._market_cache.get(market_ticker)
        if existing:
            cached_key = existing.get("market_key")
            if cached_key:
                return cached_key
            source = existing.get("source_exchange")
            if source:
                return build_market_key(market_ticker, source)
        return build_kalshi_market_key(market_ticker)

    def get_all_tickers(self) -> List[str]:
        return list(self._market_cache.keys())

    def get_all_markets(self) -> List[Dict[str, Any]]:
        return list(self._market_cache.values())

    def get_event_markets(self, event_ticker: str) -> List[Dict[str, Any]]:
        tickers = self._event_to_tickers.get(event_ticker)
        if not tickers:
            return []
        return [self._market_cache[t] for t in tickers if t in self._market_cache]

    def get_event_market_tickers(self, event_ticker: str) -> set[str]:
        return set(self._event_to_tickers.get(event_ticker, set()))

    def update_index(self, event_ticker: str, market_ticker: str) -> None:
        self._register(event_ticker, market_ticker)

    @property
    def event_count(self) -> int:
        return len(self._event_to_tickers)

    @property
    def market_count(self) -> int:
        return len(self._market_cache)

    async def reconcile(self, redis: Any) -> bool:
        """Compare cache count to Redis; return True if diverged."""
        redis_count = await _count_market_keys(redis)
        if abs(redis_count - self.market_count) <= _RECONCILE_TOLERANCE:
            return False
        logger.warning(
            "EventMarketIndex count divergence: cache=%d redis=%d — caller should re-initialize",
            self.market_count,
            redis_count,
        )
        return True

    def _register(self, event_ticker: str, market_ticker: str) -> None:
        if event_ticker not in self._event_to_tickers:
            self._event_to_tickers[event_ticker] = set()
        self._event_to_tickers[event_ticker].add(market_ticker)
        self._ticker_to_event[market_ticker] = event_ticker


__all__ = ["EventMarketIndex"]
