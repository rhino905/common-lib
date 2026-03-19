"""Stream reading: XREADGROUP wrapper and read loop."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any, Callable, List, Optional, Tuple

from common.redis_protocol.streams.message_decoder import decode_stream_response

if TYPE_CHECKING:
    from ..subscriber import StreamConfig

logger = logging.getLogger(__name__)

_DEFAULT_BATCH_SIZE = 100
_DEFAULT_BLOCK_MS = 5000
_MISSING_IDENTIFIER = ""
_LAG_CHECK_INTERVAL_S = 10.0
_REDIS_SKIP_KEY = "monitor:stream_skips"
_SKIP_FIELD_TTL_S = 3600
_EMPTY_GROUP_NAME = b""
_NO_LAG = 0


async def read_stream_entries(
    redis_client: Any,
    stream: str,
    group: str,
    consumer: str,
    *,
    count: int = _DEFAULT_BATCH_SIZE,
    block_ms: int = _DEFAULT_BLOCK_MS,
) -> List[Tuple[str, dict]]:
    """Read new entries from a stream using XREADGROUP.

    Reads entries assigned to this consumer that haven't been ACK'd yet
    (using ">" as the start ID to get only new entries).
    """
    result: Any = await redis_client.xreadgroup(group, consumer, {stream: ">"}, count=count, block=block_ms)
    return decode_stream_response(result)


async def _check_and_skip_backlog(
    redis_client: Any,
    config: "StreamConfig",
    subscriber_name: str,
    on_skip: Optional[Callable[[str, str, int], Any]],
) -> bool:
    """Check consumer group lag and skip to latest if over threshold.

    Returns True if a skip was performed.
    """
    groups_info = await redis_client.xinfo_groups(config.stream_name)
    for group_info in groups_info:
        name = group_info.get("name", _EMPTY_GROUP_NAME)
        if isinstance(name, bytes):
            name = name.decode("utf-8")
        if name != config.group_name:
            continue
        lag = int(group_info.get("lag", _NO_LAG))
        if lag <= config.max_lag_before_skip:
            return False
        # Skip to latest
        await redis_client.xgroup_setid(config.stream_name, config.group_name, "$")
        logger.warning(
            "%s backlog skip: %s/%s had %d messages behind (threshold=%d), reset to latest",
            subscriber_name,
            config.stream_name,
            config.group_name,
            lag,
            config.max_lag_before_skip,
        )
        # Record skip in Redis for TUI visibility
        await _record_skip(redis_client, config.stream_name, config.group_name, lag)
        if on_skip is not None:
            await on_skip(config.stream_name, config.group_name, lag)
        return True
    return False


async def _record_skip(
    redis_client: Any,
    stream: str,
    group: str,
    lag: int,
) -> None:
    """Record a backlog skip event in Redis for TUI display."""
    import json

    key = f"{stream}/{group}"
    value = json.dumps({"lag": lag, "time": time.time()})
    await redis_client.hset(_REDIS_SKIP_KEY, key, value)


async def _maybe_skip_backlog(
    redis_client: Any,
    config: "StreamConfig",
    subscriber_name: str,
    on_skip: Optional[Callable[[str, str, int], Any]],
    last_lag_check: float,
) -> Tuple[float, bool]:
    """Run a periodic lag check and skip stale backlog if needed.

    Returns (updated_last_lag_check, skipped).
    """
    if config.max_lag_before_skip <= 0:
        return last_lag_check, False
    now = time.monotonic()
    if now - last_lag_check < _LAG_CHECK_INTERVAL_S:
        return last_lag_check, False
    skipped = await _check_and_skip_backlog(redis_client, config, subscriber_name, on_skip)
    return now, skipped


async def stream_read_loop(
    is_running: Callable[[], bool],
    redis_client: Any,
    config: "StreamConfig",
    queue: asyncio.Queue,
    subscriber_name: str,
    *,
    on_skip: Optional[Callable[[str, str, int], Any]] = None,
) -> None:
    """Read entries from the stream and enqueue for processing."""
    last_lag_check = 0.0
    while is_running():
        try:
            last_lag_check, skipped = await _maybe_skip_backlog(
                redis_client,
                config,
                subscriber_name,
                on_skip,
                last_lag_check,
            )
            if skipped:
                continue

            entries = await read_stream_entries(
                redis_client,
                config.stream_name,
                config.group_name,
                config.consumer_name,
                count=config.batch_size,
                block_ms=config.block_ms,
            )
            if not entries:
                await asyncio.sleep(0)
            for entry_id, fields in entries:
                identifier = fields.get(config.identifier_field, _MISSING_IDENTIFIER)
                await queue.put((entry_id, identifier, fields))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # policy_guard: allow-broad-except policy_guard: allow-silent-handler
            logger.warning("%s read error, retrying: %s", subscriber_name, exc)
            await asyncio.sleep(1)


__all__ = ["read_stream_entries", "stream_read_loop"]
