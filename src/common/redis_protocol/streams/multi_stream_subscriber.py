"""Multi-stream Redis subscriber with cross-stream coalescing.

Reads from N streams in a single XREADGROUP call and coalesces by
identifier across all streams.  Used by the tracker algo worker to
process all algo_event streams in one subscriber.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Optional

from ..retry import with_redis_retry
from .consumer_group import reset_group_position
from .subscriber import _SubscriberHealthMixin
from .subscriber_helpers.consumer import MAX_STREAM_RETRIES, extract_payload
from .subscriber_helpers.lifecycle import cancel_task, cancel_tasks, send_stop_sentinels
from .subscriber_helpers.recovery import discard_all_pending, initialize_consumer_group

logger = logging.getLogger(__name__)

MessageHandler = Callable[[str, dict], Awaitable[None]]

_DEFAULT_BLOCK_MS = 5000
_DEFAULT_BATCH_SIZE = 100
_DEFAULT_QUEUE_SIZE = 10000
_MISSING_IDENTIFIER = ""
_SEPARATOR = "|"
_LAG_CHECK_INTERVAL_S = 10.0
_NO_LAG = 0
_MAX_RETRY_TRACKING_ENTRIES = 1000
_EMPTY_GROUP_NAME = b""

# Queue entry: (composite_id, identifier, fields) or None sentinel
_QueueEntry = tuple[str, str, dict] | None


def _encode_id(stream: str, entry_id: str) -> str:
    return f"{stream}{_SEPARATOR}{entry_id}"


def _decode_id(composite: str) -> tuple[str, str]:
    stream, entry_id = composite.split(_SEPARATOR, 1)
    return stream, entry_id


def _decode_bytes(val: Any) -> str:
    """Decode a bytes value to str, or coerce to str."""
    return val.decode() if isinstance(val, bytes) else str(val)


@dataclass
class MultiStreamConfig:
    """Configuration for a multi-stream subscriber."""

    stream_names: tuple[str, ...]
    group_name: str
    consumer_name: str
    identifier_field: str = "market_ticker"
    block_ms: int = _DEFAULT_BLOCK_MS
    batch_size: int = _DEFAULT_BATCH_SIZE
    queue_size: int = _DEFAULT_QUEUE_SIZE
    max_concurrent_dispatches: int = 1
    handler_timeout_s: float = 0
    max_lag_before_skip: int = 0


@dataclass
class _MultiContext:
    """Shared context for multi-stream module-level functions."""

    redis: Any
    config: MultiStreamConfig
    queue: asyncio.Queue[_QueueEntry]
    name: str
    retry_counts: dict[str, int]
    on_message: MessageHandler
    record_processed: Callable[[], None]


class MultiStreamSubscriber(_SubscriberHealthMixin):
    """Redis Streams subscriber reading from multiple streams with cross-stream coalescing."""

    def __init__(
        self,
        redis_client: Any,
        on_message: MessageHandler,
        *,
        config: MultiStreamConfig,
        subscriber_name: str = "multi-stream-subscriber",
    ) -> None:
        self._redis = redis_client
        self._on_message = on_message
        self._config = config
        self._name = subscriber_name
        self._running = False
        self._reader_task: Optional[asyncio.Task[None]] = None
        self._consumer_tasks: list[asyncio.Task[None]] = []
        self._queue: asyncio.Queue[_QueueEntry] = asyncio.Queue(maxsize=config.queue_size)
        self._retry_counts: dict[str, int] = {}
        self._last_processed_time: float = 0.0
        self._messages_processed: int = 0

    @property
    def running(self) -> bool:
        return self._running

    @property
    def reader_task(self) -> Optional[asyncio.Task[None]]:
        return self._reader_task

    @property
    def consumer_tasks(self) -> list[asyncio.Task[None]]:
        return self._consumer_tasks

    async def start(self) -> None:
        if self._running:
            return
        for stream in self._config.stream_names:
            await initialize_consumer_group(self._redis, stream, self._config.group_name)
            discarded = await discard_all_pending(
                self._redis,
                stream,
                self._config.group_name,
                self._config.consumer_name,
            )
            if discarded:
                logger.info("%s discarded %d pending on %s", self._name, discarded, stream)
            await reset_group_position(self._redis, stream, self._config.group_name)
        self._running = True
        ctx = _MultiContext(
            redis=self._redis,
            config=self._config,
            queue=self._queue,
            name=self._name,
            retry_counts=self._retry_counts,
            on_message=self._on_message,
            record_processed=self.record_processed,
        )
        self._reader_task = asyncio.create_task(
            _multi_read_loop(lambda: self._running, ctx),
            name=f"{self._name}-reader",
        )
        self._consumer_tasks = [
            asyncio.create_task(
                _multi_consume_loop(ctx),
                name=f"{self._name}-consumer-0",
            ),
        ]
        logger.info(
            "%s started on %d streams (group=%s)",
            self._name,
            len(self._config.stream_names),
            self._config.group_name,
        )

    async def stop(self) -> None:
        self._running = False
        send_stop_sentinels(self._queue, len(self._consumer_tasks), self._name)
        await cancel_task(self._reader_task)
        self._reader_task = None
        await cancel_tasks(self._consumer_tasks)
        self._consumer_tasks = []
        self._retry_counts.clear()
        logger.info("%s stopped", self._name)


# --- read loop ---


async def _enqueue_xread_result(
    result: list,
    identifier_field: str,
    queue: asyncio.Queue[_QueueEntry],
) -> None:
    """Decode and enqueue all entries from an XREADGROUP result."""
    for stream_raw, entries in result:
        stream = _decode_bytes(stream_raw)
        for eid_raw, fields_raw in entries:
            eid = _decode_bytes(eid_raw)
            fields = {_decode_bytes(k): _decode_bytes(v) for k, v in fields_raw.items()}
            identifier = fields.get(identifier_field, _MISSING_IDENTIFIER)
            await queue.put((_encode_id(stream, eid), identifier, fields))


async def _multi_read_loop(is_running: Callable[[], bool], ctx: _MultiContext) -> None:
    """Core read loop for multi-stream subscriber."""
    cfg = ctx.config
    streams_dict = {s: ">" for s in cfg.stream_names}
    last_lag_check = 0.0
    while is_running():
        try:
            last_lag_check = await _maybe_skip_multi_backlog(ctx, last_lag_check)
            result = await ctx.redis.xreadgroup(
                cfg.group_name,
                cfg.consumer_name,
                streams_dict,
                count=cfg.batch_size,
                block=cfg.block_ms,
            )
            if not result:
                await asyncio.sleep(0)
                continue
            await _enqueue_xread_result(result, cfg.identifier_field, ctx.queue)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # policy_guard: allow-broad-except policy_guard: allow-silent-handler
            logger.warning("%s read error, retrying: %s", ctx.name, exc)
            await asyncio.sleep(1)


async def _check_stream_group_lag(
    redis: Any,
    stream: str,
    group_name: str,
    max_lag: int,
    name: str,
) -> bool:
    """Check a single stream's consumer group lag and skip if over threshold."""
    try:
        groups = await redis.xinfo_groups(stream)
    except Exception as exc:  # policy_guard: allow-broad-except policy_guard: allow-silent-handler
        logger.debug("%s lag check failed on %s: %s", name, stream, exc)
        return False
    for g in groups:
        gname = g.get("name", _EMPTY_GROUP_NAME)
        if isinstance(gname, bytes):
            gname = gname.decode()
        if gname != group_name:
            continue
        lag = int(g.get("lag", _NO_LAG))
        if lag > max_lag:
            await redis.xgroup_setid(stream, group_name, "$")
            logger.warning(
                "%s backlog skip: %s had %d behind (threshold=%d)",
                name,
                stream,
                lag,
                max_lag,
            )
            return True
    return False


async def _maybe_skip_multi_backlog(ctx: _MultiContext, last_check: float) -> float:
    """Periodic lag check across all streams; skip stale backlogs."""
    cfg = ctx.config
    if cfg.max_lag_before_skip <= 0:
        return last_check
    now = time.monotonic()
    if now - last_check < _LAG_CHECK_INTERVAL_S:
        return last_check
    for stream in cfg.stream_names:
        await _check_stream_group_lag(
            ctx.redis,
            stream,
            cfg.group_name,
            cfg.max_lag_before_skip,
            ctx.name,
        )
    return now


# --- coalescing consumer ---


async def _multi_consume_loop(ctx: _MultiContext) -> None:
    """Core consume loop with coalescing for multi-stream subscriber."""
    timeout = ctx.config.handler_timeout_s if ctx.config.handler_timeout_s > 0 else None
    while True:
        first = await ctx.queue.get()
        if first is None:
            ctx.queue.task_done()
            break
        rest: list[_QueueEntry] = []
        while not ctx.queue.empty():
            item = ctx.queue.get_nowait()
            rest.append(item)
            ctx.queue.task_done()
        all_entries = [first] + rest
        latest, superseded_ids, saw_sentinel = _coalesce(all_entries)
        acked_ids: list[str] = []
        await _dispatch_winners(latest, acked_ids, timeout, ctx)
        all_ack = superseded_ids + acked_ids
        if all_ack:
            await _batch_xack(ctx.redis, ctx.config.group_name, all_ack)
        ctx.queue.task_done()
        if saw_sentinel:
            break


async def _dispatch_winners(
    winners: list[tuple[str, str, dict]],
    acked_ids: list[str],
    timeout: float | None,
    ctx: _MultiContext,
) -> None:
    """Dispatch coalesced winners to the message handler."""
    max_conc = ctx.config.max_concurrent_dispatches
    if max_conc > 1:
        sem = asyncio.Semaphore(max_conc)

        async def _bounded(cid: str, ident: str, flds: dict) -> None:
            async with sem:
                await _dispatch_one(cid, ident, flds, acked_ids, timeout, ctx)

        await asyncio.gather(*[_bounded(c, i, f) for c, i, f in winners])
    else:
        for cid, identifier, fields in winners:
            await _dispatch_one(cid, identifier, fields, acked_ids, timeout, ctx)


async def _dispatch_one(
    composite_id: str,
    identifier: str,
    fields: dict,
    acked_ids: list[str],
    timeout: float | None,
    ctx: _MultiContext,
) -> None:
    """Dispatch a single entry to the handler."""
    try:
        payload = extract_payload(fields)
        if timeout is not None:
            await asyncio.wait_for(ctx.on_message(identifier, payload), timeout=timeout)
        else:
            await ctx.on_message(identifier, payload)
        acked_ids.append(composite_id)
        ctx.retry_counts.pop(composite_id, None)
        ctx.record_processed()
    except asyncio.CancelledError:
        raise
    except Exception:  # policy_guard: allow-broad-except policy_guard: allow-silent-handler
        logger.exception("%s error for %s", ctx.name, composite_id)
        await _handle_multi_retry(composite_id, identifier, fields, ctx)


async def _handle_multi_retry(
    composite_id: str,
    identifier: str,
    fields: dict,
    ctx: _MultiContext,
) -> None:
    """Handle retry logic for a failed multi-stream entry."""
    prior = ctx.retry_counts.get(composite_id)
    if prior is None:
        prior = 0
    retries = prior + 1
    if retries < MAX_STREAM_RETRIES:
        if len(ctx.retry_counts) >= _MAX_RETRY_TRACKING_ENTRIES:
            oldest = next(iter(ctx.retry_counts))
            ctx.retry_counts.pop(oldest, None)
        ctx.retry_counts[composite_id] = retries
        await ctx.queue.put((composite_id, identifier, fields))
        logger.warning("Retrying %s (attempt %d)", composite_id, retries)
    else:
        stream, entry_id = _decode_id(composite_id)
        await with_redis_retry(
            lambda s=stream, eid=entry_id: ctx.redis.xack(s, ctx.config.group_name, eid),
            context="xack-drop",
        )
        ctx.retry_counts.pop(composite_id, None)
        logger.critical("Dropping message %s after %d retries", composite_id, MAX_STREAM_RETRIES)


def _coalesce(
    entries: list[_QueueEntry],
) -> tuple[list[tuple[str, str, dict]], list[str], bool]:
    latest: dict[str, tuple[str, str, dict]] = {}
    superseded: list[str] = []
    saw_sentinel = False
    for entry in entries:
        if entry is None:
            saw_sentinel = True
            continue
        composite_id, identifier, fields = entry
        prev = latest.get(identifier)
        if prev is not None:
            superseded.append(prev[0])
        latest[identifier] = (composite_id, identifier, fields)
    return list(latest.values()), superseded, saw_sentinel


async def _batch_xack(redis_client: Any, group: str, composite_ids: list[str]) -> None:
    by_stream: dict[str, list[str]] = {}
    for cid in composite_ids:
        stream, entry_id = _decode_id(cid)
        if stream not in by_stream:
            by_stream[stream] = []
        by_stream[stream].append(entry_id)
    for stream, ids in by_stream.items():
        await with_redis_retry(
            lambda s=stream, i=ids: redis_client.xack(s, group, *i),
            context="xack-multi-batch",
        )


__all__ = ["MultiStreamConfig", "MultiStreamSubscriber"]
