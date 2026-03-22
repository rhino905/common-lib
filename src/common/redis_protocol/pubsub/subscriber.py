"""Redis pub/sub subscriber with optional coalescing.

Fire-and-forget subscriber using dedicated Redis connection in subscribe
mode.  Supports both exact SUBSCRIBE and pattern PSUBSCRIBE.  When
coalescing is enabled, only the latest message per identifier is dispatched.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from .publisher import report_subscriber_stats

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)

MessageHandler = Callable[[str, dict], Awaitable[None]]

_DRAIN_INTERVAL_S = 0.001
_STATS_FLUSH_INTERVAL_S = 30
_DEFAULT_MAX_CONCURRENT = 1


@dataclass
class PubsubConfig:
    """Configuration for a pub/sub subscriber."""

    channels: list[str] = field(default_factory=list)
    patterns: list[str] = field(default_factory=list)
    identifier_field: str = "ticker"
    coalesce: bool = False
    max_concurrent_dispatches: int = _DEFAULT_MAX_CONCURRENT
    handler_timeout_s: float = 0
    subscriber_name: str = "pubsub-subscriber"


@dataclass
class PubsubHealthInfo:
    """Snapshot of subscriber health for external monitoring."""

    last_processed_time: float
    messages_received: int
    messages_dispatched: int
    messages_coalesced: int
    running: bool


def _parse_message(raw_message: dict, identifier_field: str) -> tuple[str, dict] | None:
    """Extract (identifier, payload) from a raw pub/sub message.

    Returns None for control messages or messages with no parseable data.
    Raises json.JSONDecodeError for malformed JSON payloads.
    """
    msg_type = raw_message.get("type")
    if msg_type not in ("message", "pmessage"):
        return None

    raw_data = raw_message.get("data")
    if raw_data is None:
        return None
    if isinstance(raw_data, bytes):
        raw_data = raw_data.decode("utf-8")

    payload = json.loads(raw_data)
    raw_identifier = payload.get(identifier_field)
    identifier = str(raw_identifier) if raw_identifier is not None else str()

    return identifier, payload


class RedisPubsubSubscriber:
    """Redis pub/sub subscriber with optional coalescing.

    Uses a dedicated Redis connection in subscribe mode.  On message
    arrival the JSON payload is parsed, and the identifier field is
    extracted for coalescing.  A drain loop periodically snapshots the
    latest dict, dispatches winners to the handler, and flushes stats.
    """

    def __init__(
        self,
        redis_client: "Redis",
        on_message: MessageHandler,
        *,
        config: PubsubConfig,
    ) -> None:
        self._redis_client = redis_client
        self._on_message = on_message
        self._config = config
        self._running = False
        self._listener_task: asyncio.Task[None] | None = None
        self._drain_task: asyncio.Task[None] | None = None
        self._pubsub: Any = None

        # Coalescing state
        self._latest: dict[str, dict] = {}
        self._latest_lock = asyncio.Lock()

        # Non-coalescing queue
        self._queue: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue()

        # Stats
        self._messages_received = 0
        self._messages_dispatched = 0
        self._messages_coalesced = 0
        self._last_processed_time: float = 0.0
        self._stats_received_delta = 0
        self._stats_dispatched_delta = 0
        self._stats_coalesced_delta = 0
        self._message_event = asyncio.Event()

    @property
    def running(self) -> bool:
        """Whether the subscriber is running."""
        return self._running

    def health_info(self) -> PubsubHealthInfo:
        """Return a snapshot of subscriber health metrics."""
        return PubsubHealthInfo(
            last_processed_time=self._last_processed_time,
            messages_received=self._messages_received,
            messages_dispatched=self._messages_dispatched,
            messages_coalesced=self._messages_coalesced,
            running=self._running,
        )

    async def start(self) -> None:
        """Start the pub/sub subscriber."""
        if self._running:
            return

        self._pubsub = self._redis_client.pubsub()

        if self._config.channels:
            await self._pubsub.subscribe(*self._config.channels)
        if self._config.patterns:
            await self._pubsub.psubscribe(*self._config.patterns)

        self._running = True
        self._listener_task = asyncio.create_task(
            _listen_loop(self),
            name=f"{self._config.subscriber_name}-listener",
        )
        self._drain_task = asyncio.create_task(
            _drain_loop(self),
            name=f"{self._config.subscriber_name}-drain",
        )
        logger.info(
            "%s started (channels=%s, patterns=%s, coalesce=%s)",
            self._config.subscriber_name,
            self._config.channels,
            self._config.patterns,
            self._config.coalesce,
        )

    async def stop(self) -> None:
        """Stop the subscriber and clean up."""
        self._running = False
        self._message_event.set()

        if not self._config.coalesce:
            self._queue.put_nowait(None)

        if self._listener_task is not None:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:  # policy_guard: allow-silent-handler
                pass
            self._listener_task = None

        if self._drain_task is not None:
            self._drain_task.cancel()
            try:
                await self._drain_task
            except asyncio.CancelledError:  # policy_guard: allow-silent-handler
                pass
            self._drain_task = None

        if self._pubsub is not None:
            await self._pubsub.unsubscribe()
            await self._pubsub.punsubscribe()
            await self._pubsub.aclose()
            self._pubsub = None

        logger.info("%s stopped", self._config.subscriber_name)


# ---------------------------------------------------------------------------
# Module-level async helpers (extracted to reduce class body size)
# ---------------------------------------------------------------------------


async def _listen_loop(sub: RedisPubsubSubscriber) -> None:
    """Read messages from the pub/sub connection and buffer them."""
    while sub._running:
        try:
            message = await sub._pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message is None:
                continue
            parsed = _parse_message(message, sub._config.identifier_field)
            if parsed is None:
                continue
        except asyncio.CancelledError:
            raise
        except Exception:  # policy_guard: allow-broad-except policy_guard: allow-silent-handler
            logger.debug("%s listener error", sub._config.subscriber_name, exc_info=True)
            await asyncio.sleep(1)
            continue

        identifier, payload = parsed
        sub._messages_received += 1
        sub._stats_received_delta += 1

        if sub._config.coalesce:
            async with sub._latest_lock:
                sub._latest[identifier] = payload
            sub._message_event.set()
        else:
            sub._queue.put_nowait((identifier, payload))


async def _drain_loop(sub: RedisPubsubSubscriber) -> None:
    """Drain coalesced messages or queue and dispatch to handler."""
    semaphore = asyncio.Semaphore(sub._config.max_concurrent_dispatches)
    last_stats_flush = time.monotonic()

    while sub._running:
        if sub._config.coalesce:
            await _drain_coalesced(sub, semaphore)
        else:
            await _drain_queue(sub, semaphore)

        now = time.monotonic()
        if now - last_stats_flush >= _STATS_FLUSH_INTERVAL_S:
            await _flush_stats(sub)
            last_stats_flush = now

    await _flush_stats(sub)


async def _drain_coalesced(sub: RedisPubsubSubscriber, semaphore: asyncio.Semaphore) -> None:
    """Snapshot latest dict, dispatch winners."""
    try:
        await asyncio.wait_for(sub._message_event.wait(), timeout=_DRAIN_INTERVAL_S)
    except asyncio.TimeoutError:  # policy_guard: allow-silent-handler
        pass
    sub._message_event.clear()

    async with sub._latest_lock:
        if not sub._latest:
            return
        snapshot = dict(sub._latest)
        sub._latest.clear()

    tasks = [_dispatch_with_semaphore(sub, semaphore, identifier, payload) for identifier, payload in snapshot.items()]
    if tasks:
        await asyncio.gather(*tasks)

    actual_coalesced = sub._stats_received_delta - len(snapshot)
    if actual_coalesced > 0:
        sub._messages_coalesced += actual_coalesced
        sub._stats_coalesced_delta += actual_coalesced


async def _drain_queue(sub: RedisPubsubSubscriber, semaphore: asyncio.Semaphore) -> None:
    """Drain from non-coalescing queue."""
    item = await sub._queue.get()
    if item is None:
        return
    identifier, payload = item
    await _dispatch_with_semaphore(sub, semaphore, identifier, payload)


async def _dispatch_with_semaphore(
    sub: RedisPubsubSubscriber,
    semaphore: asyncio.Semaphore,
    identifier: str,
    payload: dict,
) -> None:
    """Dispatch a message to the handler with concurrency limiting."""
    async with semaphore:
        try:
            if sub._config.handler_timeout_s > 0:
                await asyncio.wait_for(
                    sub._on_message(identifier, payload),
                    timeout=sub._config.handler_timeout_s,
                )
            else:
                await sub._on_message(identifier, payload)
            sub._last_processed_time = time.monotonic()
            sub._messages_dispatched += 1
            sub._stats_dispatched_delta += 1
        except asyncio.TimeoutError:
            logger.warning(
                "%s: handler timed out for %s",
                sub._config.subscriber_name,
                identifier,
            )
            raise
        except asyncio.CancelledError:
            raise


async def _flush_stats(sub: RedisPubsubSubscriber) -> None:
    """Flush accumulated stats deltas to Redis."""
    if sub._stats_received_delta == 0 and sub._stats_dispatched_delta == 0:
        return

    received = sub._stats_received_delta
    dispatched = sub._stats_dispatched_delta
    coalesced = sub._stats_coalesced_delta
    sub._stats_received_delta = 0
    sub._stats_dispatched_delta = 0
    sub._stats_coalesced_delta = 0

    channels = sub._config.channels + sub._config.patterns
    for channel in channels:
        try:
            await report_subscriber_stats(
                sub._redis_client,
                channel,
                sub._config.subscriber_name,
                received,
                dispatched,
                coalesced,
            )
        except Exception:  # policy_guard: allow-broad-except policy_guard: allow-silent-handler
            logger.debug("Failed to flush pubsub stats for %s", channel, exc_info=True)


__all__ = [
    "MessageHandler",
    "PubsubConfig",
    "PubsubHealthInfo",
    "RedisPubsubSubscriber",
]
