"""Root pytest configuration and shared fixtures."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Stub monitor's top-level __init__ so monitor.common_local.* can be imported
# without triggering src._ensure_deps, which requires monitor's own PYTHONPATH setup.
_monitor_root = Path("~/projects/monitor/src/monitor").expanduser()
if _monitor_root.exists() and "monitor" not in sys.modules:
    _monitor_stub = ModuleType("monitor")
    _monitor_stub.__path__ = [str(_monitor_root)]
    _monitor_stub.__package__ = "monitor"
    sys.modules["monitor"] = _monitor_stub

# Set required environment variables for tests
os.environ["CONNECTION_TIMEOUT_SECONDS"] = "30"
os.environ["REQUEST_TIMEOUT_SECONDS"] = "30"
os.environ["RECONNECTION_INITIAL_DELAY_SECONDS"] = "1"
os.environ["RECONNECTION_MAX_DELAY_SECONDS"] = "60"
os.environ["RECONNECTION_BACKOFF_MULTIPLIER"] = "2.0"
os.environ["MAX_CONSECUTIVE_FAILURES"] = "5"
os.environ["HEALTH_CHECK_INTERVAL_SECONDS"] = "10"
os.environ["SUBSCRIPTION_TIMEOUT_SECONDS"] = "5"


class FakeRedis:
    """In-memory Redis mock for testing."""

    def __init__(self):
        self._data: dict[str, Any] = {}
        self._sets: dict[str, set[str]] = {}
        self._hashes: dict[str, dict[str, str]] = {}
        self._sorted_sets: dict[str, dict[str, float]] = {}
        self.published: list[tuple[str, str]] = []

    async def set(self, key: str, value: str | bytes) -> bool:
        """Set a string value."""
        self._data[key] = value if isinstance(value, str) else value.decode()
        return True

    async def get(self, key: str) -> str | None:
        """Get a string value."""
        return self._data.get(key)

    async def sadd(self, key: str, *members: str) -> int:
        """Add members to a set."""
        if key not in self._sets:
            self._sets[key] = set()
        added = len(set(members) - self._sets[key])
        self._sets[key].update(members)
        return added

    async def smembers(self, key: str) -> set[str]:
        """Get all members of a set."""
        if key not in self._sets:
            return set()
        return self._sets[key].copy()

    async def scard(self, key: str) -> int:
        """Get cardinality of a set."""
        if key not in self._sets:
            return 0
        return len(self._sets[key])

    async def srem(self, key: str, *members: str) -> int:
        """Remove members from a set."""
        if key not in self._sets:
            return 0
        removed = sum(1 for m in members if m in self._sets[key])
        for m in members:
            self._sets[key].discard(m)
        return removed

    async def expire(self, key: str, seconds: int) -> bool:
        """Set expiration on a key."""
        return True

    async def hset(
        self, key: str, mapping: dict[str, str] | str | None = None, field: str | None = None, value: str | None = None, **kwargs: Any
    ) -> int:
        """Set hash fields. Supports both old and new redis-py signatures.

        Old API: hset(key, field, value)
        New API: hset(key, mapping={...}) or hset(key, **kwargs)
        """
        if key not in self._hashes:
            self._hashes[key] = {}

        # Support old signature: hset(key, field, value)
        if isinstance(mapping, str) and isinstance(field, str) and value is None:
            # Called as hset(key, field, value) where mapping is actually the field name
            # In this case: mapping="field", field="value", value is None
            update_map = {mapping: field}
        elif isinstance(mapping, dict):
            # Called with dict: hset(key, {"field": "value"})
            update_map = mapping
        elif mapping is None:
            # Called with kwargs: hset(key, field="value")
            update_map = kwargs
        else:
            # Remaining case: positional mapping that is not str/dict/None
            update_map = mapping if mapping else kwargs

        added = sum(1 for k in update_map if k not in self._hashes[key])
        self._hashes[key].update(update_map)
        return added

    async def hget(self, key: str, field: str) -> str | None:
        """Get a hash field."""
        if key not in self._hashes:
            return None
        return self._hashes[key].get(field)

    async def hgetall(self, key: str) -> dict[str, str]:
        """Get all fields in a hash."""
        if key not in self._hashes:
            return {}
        return self._hashes[key].copy()

    async def hmget(self, key: str, fields: list[str]) -> list[str | None]:
        """Get multiple field values from a hash."""
        if key not in self._hashes:
            return [None] * len(fields)
        return [self._hashes[key].get(field) for field in fields]

    async def hincrby(self, key: str, field: str, increment: int) -> int:
        """Increment a hash field."""
        if key not in self._hashes:
            self._hashes[key] = {}
        raw = self._hashes[key].get(field)
        current = int(raw) if raw is not None else 0
        new_val = current + increment
        self._hashes[key][field] = str(new_val)
        return new_val

    async def hdel(self, key: str, *fields: str) -> int:
        """Delete hash fields."""
        if key not in self._hashes:
            return 0
        deleted = sum(1 for f in fields if f in self._hashes[key])
        for f in fields:
            self._hashes[key].pop(f, None)
        return deleted

    async def hlen(self, key: str) -> int:
        """Get number of fields in a hash."""
        if key not in self._hashes:
            return 0
        return len(self._hashes[key])

    async def incrby(self, key: str, increment: int = 1) -> int:
        """Increment a counter."""
        raw = self._data.get(key)
        current = int(raw) if raw is not None else 0
        new_val = current + increment
        self._data[key] = str(new_val)
        return new_val

    async def incrbyfloat(self, key: str, increment: float) -> float:
        """Increment a float counter."""
        raw = self._data.get(key)
        current = float(raw) if raw is not None else 0.0
        new_val = current + increment
        self._data[key] = str(new_val)
        return new_val

    async def delete(self, *keys: str) -> int:
        """Delete keys."""
        deleted = 0
        for k in keys:
            found = False
            if k in self._data:
                del self._data[k]
                found = True
            if k in self._sets:
                del self._sets[k]
                found = True
            if k in self._hashes:
                del self._hashes[k]
                found = True
            if k in self._sorted_sets:
                del self._sorted_sets[k]
                found = True
            if found:
                deleted += 1
        return deleted

    async def exists(self, *keys: str) -> int:
        """Check if keys exist."""
        return sum(1 for k in keys if k in self._data or k in self._sets or k in self._hashes or k in self._sorted_sets)

    async def keys(self, pattern: str) -> list[str]:
        """Get all keys matching pattern."""
        import re

        regex = pattern.replace("*", ".*").replace("?", ".")
        regex = f"^{regex}$"
        all_keys = list(self._data.keys()) + list(self._sets.keys()) + list(self._hashes.keys())
        return [k for k in all_keys if re.match(regex, k)]

    async def scan(self, cursor: int = 0, match: str | None = None, count: int | None = None) -> tuple[int, list[bytes]]:
        """Scan keys, returning (next_cursor, keys_batch). Returns all matching keys in one batch."""
        import re

        if match:
            regex = match.replace("*", ".*").replace("?", ".")
            regex = f"^{regex}$"
            all_keys = list(self._data.keys()) + list(self._sets.keys()) + list(self._hashes.keys())
            keys = [k for k in all_keys if re.match(regex, k)]
        else:
            keys = list(self._data.keys()) + list(self._sets.keys()) + list(self._hashes.keys())

        return (0, [k.encode() if isinstance(k, str) else k for k in keys])

    async def scan_iter(self, match: str | None = None, count: int | None = None):
        """Scan keys."""
        import re

        if match:
            regex = match.replace("*", ".*").replace("?", ".")
            regex = f"^{regex}$"
            all_keys = list(self._data.keys()) + list(self._sets.keys()) + list(self._hashes.keys())
            keys = [k for k in all_keys if re.match(regex, k)]
        else:
            keys = list(self._data.keys()) + list(self._sets.keys()) + list(self._hashes.keys())

        for key in keys:
            yield key

    async def zadd(self, key: str, mapping: dict[str, float] | None = None, **kwargs) -> int:
        """Add members to a sorted set."""
        if key not in self._sorted_sets:
            self._sorted_sets[key] = {}

        update_map = mapping or kwargs
        added = sum(1 for k in update_map if k not in self._sorted_sets[key])
        self._sorted_sets[key].update(update_map)
        return added

    async def zrangebyscore(self, key: str, min_score: float | str, max_score: float | str, withscores: bool = False) -> list:
        """Get members of a sorted set by score range."""
        if key not in self._sorted_sets:
            return []

        min_val = float(min_score) if isinstance(min_score, str) else min_score
        max_val = float(max_score) if isinstance(max_score, str) else max_score

        members = self._sorted_sets[key]
        filtered = [(m, s) for m, s in members.items() if min_val <= s <= max_val]
        filtered.sort(key=lambda x: x[1])

        if withscores:
            return filtered
        return [m for m, _ in filtered]

    async def ping(self) -> str:
        """Ping the Redis server."""
        return "PONG"

    async def publish(self, channel: str, message: str) -> int:
        """Publish message to channel."""
        self.published.append((channel, message))
        return 1

    async def watch(self, *keys: str) -> None:
        """Watch keys for optimistic locking (no-op in fake)."""

    async def unwatch(self) -> None:
        """Unwatch all keys (no-op in fake)."""

    def pipeline(self, transaction: bool = True):
        """Create a pipeline context."""
        return FakeRedisPipeline(self, transaction=transaction)

    def dump_set(self, key: str) -> set[str]:
        """Dump contents of a set (test helper)."""
        if key not in self._sets:
            return set()
        return self._sets[key].copy()

    def dump_hash(self, key: str) -> dict[str, str]:
        """Dump contents of a hash (test helper)."""
        if key not in self._hashes:
            return {}
        return self._hashes[key].copy()

    def dump_string(self, key: str) -> str | None:
        """Dump contents of a string (test helper)."""
        return self._data.get(key)


@pytest.fixture(autouse=True)
async def _cleanup_redis_pools_between_tests():
    """
    Prevent leaking real Redis connections across tests.

    CI runs with `-W error`, so `ResourceWarning` on unclosed transports/connections
    must be avoided even when a test accidentally creates a real pool/client.
    """
    yield

    try:
        from common.redis_protocol import connection
    except Exception:
        return

    pool = getattr(connection._thread_local, "pool", None)
    if pool is not None:
        try:
            # Use a short timeout and handle cancellation to prevent hangs
            disconnect_coro = pool.disconnect()
            if asyncio.iscoroutine(disconnect_coro):
                await asyncio.wait_for(asyncio.shield(disconnect_coro), timeout=0.5)
        except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
            pass

    connection._thread_local.pool = None
    connection._thread_local.pool_loop = None

    sync_pool = getattr(connection, "_sync_pool", None)
    if sync_pool is not None:
        try:
            sync_pool.disconnect()
        except Exception:
            pass

    connection._sync_pool = None


@pytest.fixture(autouse=True)
async def _cleanup_process_monitor_between_tests():
    """
    Reset the global process monitor singleton between tests.

    This prevents background tasks from persisting across tests when using
    session-scoped event loops.
    """
    yield

    try:
        from monitor.common_local import process_monitor
    except Exception:
        return

    monitor = getattr(process_monitor, "_global_process_monitor", None)
    if monitor is not None:
        # Stop any running background task with a timeout
        if hasattr(monitor, "_background_task") and monitor._background_task is not None:
            if hasattr(monitor, "_shutdown_event"):
                monitor._shutdown_event.set()
            try:
                await asyncio.wait_for(monitor._background_task, timeout=0.5)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                if monitor._background_task is not None:
                    monitor._background_task.cancel()
                    try:
                        await monitor._background_task
                    except (asyncio.CancelledError, Exception):
                        pass
            monitor._background_task = None

    process_monitor._global_process_monitor = None


class FakeRedisPipeline:
    """Redis pipeline mock."""

    def __init__(self, fake_redis: FakeRedis, transaction: bool = True):
        self.fake_redis = fake_redis
        self.transaction = transaction
        self.commands: list[tuple[str, Any]] = []
        self._watching = False

    async def watch(self, *keys: str) -> None:
        """Watch keys for optimistic locking. Switches to immediate mode."""
        self._watching = True

    async def unwatch(self) -> None:
        """Cancel any active WATCH."""
        self._watching = False

    def multi(self) -> None:
        """Switch back to buffered/transactional mode after WATCH."""
        self._watching = False

    def get(self, key: str) -> Any:
        """Pipeline get. Returns coroutine when watching, buffers otherwise."""
        if self._watching:
            return self.fake_redis.get(key)
        self.commands.append(("get", (key,)))
        return self

    def set(self, key: str, value: str | bytes) -> "FakeRedisPipeline":
        """Pipeline set."""
        self.commands.append(("set", (key, value)))
        return self

    def sadd(self, key: str, *members: str) -> "FakeRedisPipeline":
        """Pipeline sadd."""
        self.commands.append(("sadd", (key, members)))
        return self

    def hset(
        self, key: str, mapping: dict[str, str] | str | None = None, field: str | None = None, value: str | None = None, **kwargs: str
    ) -> "FakeRedisPipeline":
        """Pipeline hset. Supports both old and new redis-py signatures.

        Old API: hset(key, field, value)
        New API: hset(key, mapping={...}) or hset(key, **kwargs)
        """
        if isinstance(mapping, str) and isinstance(field, str) and value is None:
            # Old API: hset(key, field, value) where mapping is actually the field name
            update_map = {mapping: field}
        elif isinstance(mapping, dict):
            # New API with dict: hset(key, {"field": "value"})
            update_map = mapping
        elif mapping is None:
            # New API with kwargs: hset(key, field="value")
            update_map = kwargs
        else:
            # Remaining case: positional mapping that is not str/dict/None
            update_map = mapping if mapping else kwargs

        self.commands.append(("hset", (key, update_map)))
        return self

    def hget(self, key: str, field: str) -> Any:
        """Pipeline hget. Returns coroutine when watching, buffers otherwise."""
        if self._watching:
            return self.fake_redis.hget(key, field)
        self.commands.append(("hget", (key, field)))
        return self

    def hgetall(self, key: str) -> "FakeRedisPipeline":
        """Pipeline hgetall."""
        self.commands.append(("hgetall", (key,)))
        return self

    def hmget(self, key: str, fields: list[str]) -> "FakeRedisPipeline":
        """Pipeline hmget."""
        self.commands.append(("hmget", (key, fields)))
        return self

    def hincrby(self, key: str, field: str, increment: int) -> "FakeRedisPipeline":
        """Pipeline hincrby."""
        self.commands.append(("hincrby", (key, field, increment)))
        return self

    def expire(self, key: str, seconds: int) -> "FakeRedisPipeline":
        """Pipeline expire."""
        self.commands.append(("expire", (key, seconds)))
        return self

    def hdel(self, key: str, *fields: str) -> "FakeRedisPipeline":
        """Pipeline hdel."""
        self.commands.append(("hdel", (key, fields)))
        return self

    def delete(self, *keys: str) -> "FakeRedisPipeline":
        """Pipeline delete."""
        self.commands.append(("delete", keys))
        return self

    def exists(self, *keys: str) -> "FakeRedisPipeline":
        """Pipeline exists."""
        self.commands.append(("exists", keys))
        return self

    def srem(self, key: str, *members: str) -> "FakeRedisPipeline":
        """Pipeline srem."""
        self.commands.append(("srem", (key, members)))
        return self

    def publish(self, channel: str, message: str) -> "FakeRedisPipeline":
        """Pipeline publish (no-op)."""
        self.commands.append(("publish", (channel, message)))
        return self

    async def _execute_command(self, cmd: str, args: tuple) -> Any:
        """Execute a single command. Dispatch based on command type."""
        dispatcher = {
            "get": lambda: self.fake_redis.get(args[0]),
            "set": lambda: self.fake_redis.set(args[0], args[1]),
            "sadd": lambda: self.fake_redis.sadd(args[0], *args[1]),
            "hset": lambda: self.fake_redis.hset(args[0], args[1]),
            "hget": lambda: self.fake_redis.hget(args[0], args[1]),
            "hgetall": lambda: self.fake_redis.hgetall(args[0]),
            "hmget": lambda: self.fake_redis.hmget(args[0], args[1]),
            "hincrby": lambda: self.fake_redis.hincrby(args[0], args[1], args[2]),
            "expire": lambda: self.fake_redis.expire(args[0], args[1]),
            "hdel": lambda: self.fake_redis.hdel(args[0], *args[1]),
            "delete": lambda: self.fake_redis.delete(*args),
            "exists": lambda: self.fake_redis.exists(*args),
            "srem": lambda: self.fake_redis.srem(args[0], *args[1]),
            "publish": lambda: self.fake_redis.publish(args[0], args[1]),
        }
        handler = dispatcher.get(cmd)
        return await handler() if handler else None

    async def execute(self) -> list[Any]:
        """Execute all commands."""
        results = []
        for cmd, args in self.commands:
            result = await self._execute_command(cmd, args)
            results.append(result)
        self.commands.clear()
        return results

    async def __aenter__(self) -> "FakeRedisPipeline":
        """Async context manager entry."""
        return self

    async def __aexit__(self, *args):
        """Async context manager exit."""
        await self.execute()


@pytest.fixture
def fake_redis() -> FakeRedis:
    """Provide a fake Redis instance."""
    return FakeRedis()


@pytest.fixture
def fake_redis_client_factory(monkeypatch):
    """Provide a factory for creating patched fake Redis clients."""

    def factory(module_path: str = "") -> FakeRedis:
        """Create a fake Redis and patch it into the specified module."""
        fake = FakeRedis()

        # Patch redis.asyncio.Redis
        monkeypatch.setattr("redis.asyncio.Redis", lambda *args, **kwargs: fake)

        # Patch the module's get_redis_pool or similar function
        if module_path and "get_redis_pool" in module_path:
            target_module = module_path.rsplit(".", 1)[0]
            monkeypatch.setattr(
                f"{target_module}.get_redis_pool",
                AsyncMock(return_value=fake),
            )

        return fake

    return factory


@pytest.fixture
def stub_schema_config(monkeypatch):
    """Provide a stub schema config."""
    from common.config.redis_schema import RedisSchemaConfig

    stub = RedisSchemaConfig(
        kalshi_market_prefix="markets:kalshi",
        kalshi_weather_prefix="weather:kalshi",
        kalshi_subscriptions_key="subscriptions:kalshi",
        kalshi_subscription_ids_key="subscription_ids:kalshi",
        kalshi_trading_active_key="trading_active:kalshi",
        kalshi_exchange_active_key="exchange_active:kalshi",
        deribit_market_prefix="markets:deribit",
        deribit_spot_prefix="spot:deribit",
        deribit_gp_surface_prefix="surface:deribit",
        deribit_gp_metadata_key="metadata:deribit",
        deribit_subscriptions_key="subscriptions:deribit",
        deribit_instrument_lookup_key="instruments:deribit",
        weather_station_prefix="stations:weather",
        weather_station_history_prefix="history:weather",
        weather_station_mapping_key="mapping:weather",
        weather_forecast_prefix="forecast:weather",
        weather_features_prefix="features:weather",
        weather_rule_4_trigger_suffix="rule4",
        pdf_phase4_filters_key="filters:pdf",
        monitoring_status_prefix="status:monitoring",
        monitoring_history_prefix="history:monitoring",
        monitoring_monitor_jobs_prefix="jobs:monitoring",
        cfb_price_prefix="prices:cfb",
        poly_market_prefix="markets:poly",
        polyus_market_prefix="markets:polyus",
        signal_exchanges=("kalshi", "poly", "polyus"),
    )

    # Mock the class variable and the load method
    monkeypatch.setattr(RedisSchemaConfig, "_instance", stub)

    return stub


@pytest.fixture
def schema_config_factory(monkeypatch):
    """Provide a factory for creating custom schema configs."""
    from common.config.redis_schema import RedisSchemaConfig

    def factory(**kwargs) -> RedisSchemaConfig:
        """Create and set a schema config."""
        defaults = {
            "kalshi_market_prefix": "markets:kalshi",
            "kalshi_weather_prefix": "weather:kalshi",
            "kalshi_subscriptions_key": "subscriptions:kalshi",
            "kalshi_subscription_ids_key": "subscription_ids:kalshi",
            "kalshi_trading_active_key": "trading_active:kalshi",
            "kalshi_exchange_active_key": "exchange_active:kalshi",
            "deribit_market_prefix": "markets:deribit",
            "deribit_spot_prefix": "spot:deribit",
            "deribit_gp_surface_prefix": "surface:deribit",
            "deribit_gp_metadata_key": "metadata:deribit",
            "deribit_subscriptions_key": "subscriptions:deribit",
            "deribit_instrument_lookup_key": "instruments:deribit",
            "weather_station_prefix": "stations:weather",
            "weather_station_history_prefix": "history:weather",
            "weather_station_mapping_key": "mapping:weather",
            "weather_forecast_prefix": "forecast:weather",
            "weather_features_prefix": "features:weather",
            "weather_rule_4_trigger_suffix": "rule4",
            "pdf_phase4_filters_key": "filters:pdf",
            "monitoring_status_prefix": "status:monitoring",
            "monitoring_history_prefix": "history:monitoring",
            "monitoring_monitor_jobs_prefix": "jobs:monitoring",
            "cfb_price_prefix": "prices:cfb",
            "poly_market_prefix": "markets:poly",
            "polyus_market_prefix": "markets:polyus",
            "signal_exchanges": ("kalshi", "poly", "polyus"),
        }
        merged = {**defaults, **kwargs}
        config = RedisSchemaConfig(**merged)
        # Set as the global default
        monkeypatch.setattr(RedisSchemaConfig, "_instance", config)
        return config

    return factory
