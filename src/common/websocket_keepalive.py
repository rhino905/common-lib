"""Thread-based WebSocket keepalive that isolates ping timing from asyncio event loop saturation.

The keepalive thread uses OS-level timing (threading.Event.wait) and
concurrent.futures for pong timeouts, so a saturated event loop cannot
cause false disconnect detection.

Two strategies are available:

1. ``run_threaded_keepalive`` — original ping-based approach.  The thread
   sends a ping every *interval* seconds and waits for a pong.  Works well
   when the event loop is not saturated, but a flooded loop can prevent the
   ping coroutine from executing within the timeout window, causing false
   disconnect detection.

2. ``run_activity_keepalive`` — activity-based approach.  The thread
   monitors an externally maintained *message count*.  As long as the count
   increases, the connection is alive.  Pings are only sent when the
   connection has been idle for longer than *idle_threshold* seconds,
   avoiding false positives during high-throughput bursts.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Optional

logger = logging.getLogger(__name__)

_THREAD_TIMEOUT_BUFFER_SECONDS = 2.0
_MAX_MISSED_PONGS = 3
_POLL_INTERVAL_SECONDS = 1.0

_DEFAULT_CHECK_INTERVAL = 10.0
_DEFAULT_IDLE_THRESHOLD = 30.0
_DEFAULT_DEAD_THRESHOLD = 60.0
_DEFAULT_IDLE_PING_TIMEOUT = 5.0
_DEFAULT_MAX_MISSED_PINGS = 3


class KeepaliveError(Exception):
    """Raised when keepalive detects connection loss."""


@dataclass
class ActivityKeepaliveConfig:
    """Bundled parameters for activity-based keepalive."""

    check_interval: float = _DEFAULT_CHECK_INTERVAL
    idle_threshold: float = _DEFAULT_IDLE_THRESHOLD
    dead_threshold: float = _DEFAULT_DEAD_THRESHOLD
    idle_ping_timeout: float = _DEFAULT_IDLE_PING_TIMEOUT
    max_missed_pings: int = _DEFAULT_MAX_MISSED_PINGS
    thread_name: str = "ws"


def _handle_ping_result(
    future: concurrent.futures.Future,
    missed_pongs: int,
    max_missed: int,
    stop_event: threading.Event,
    thread_name: str,
) -> int:
    """Inspect a completed ping future and return the updated missed_pongs count.

    Sets stop_event on fatal errors (max missed or connection loss).
    """
    if future.cancelled():
        stop_event.set()
        return missed_pongs

    exc = future.exception()
    if exc is None:
        _none_guard_value = 0
        return _none_guard_value

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        missed_pongs += 1
        logger.warning("%s keepalive pong missed (%d/%d)", thread_name, missed_pongs, max_missed)
        if missed_pongs >= max_missed:
            logger.warning("%s max missed pongs reached (%d) - connection lost", thread_name, max_missed)
            stop_event.set()
        return missed_pongs

    logger.warning("%s keepalive error: %s", thread_name, exc)
    stop_event.set()
    return missed_pongs


def _keepalive_thread(
    ping_fn: Callable[[], Coroutine[Any, Any, None]],
    loop: asyncio.AbstractEventLoop,
    interval: float,
    ping_timeout: float,
    max_missed: int,
    stop_event: threading.Event,
    thread_name: str,
) -> None:
    """Dedicated thread for keepalive. Exits on max missed pongs or connection error."""
    missed_pongs = 0
    full_timeout = ping_timeout + _THREAD_TIMEOUT_BUFFER_SECONDS
    logger.info("%s keepalive thread started (interval=%.0fs, timeout=%.0fs)", thread_name, interval, ping_timeout)

    while not stop_event.wait(timeout=interval):
        future = asyncio.run_coroutine_threadsafe(ping_fn(), loop)
        completed, _ = concurrent.futures.wait({future}, timeout=full_timeout)

        if not completed:
            future.cancel()
            missed_pongs += 1
            logger.warning("%s keepalive pong missed (%d/%d)", thread_name, missed_pongs, max_missed)
            if missed_pongs >= max_missed:
                logger.warning("%s max missed pongs reached (%d) - connection lost", thread_name, max_missed)
                stop_event.set()
            continue

        missed_pongs = _handle_ping_result(future, missed_pongs, max_missed, stop_event, thread_name)


async def run_threaded_keepalive(
    ping_fn: Callable[[], Coroutine[Any, Any, None]],
    interval: float,
    ping_timeout: float,
    max_missed: int = _MAX_MISSED_PONGS,
    is_shutdown: Callable[[], bool] = lambda: False,
    thread_name: str = "ws",
) -> None:
    """Run keepalive on a dedicated thread.

    Raises KeepaliveError on connection loss. Returns normally on shutdown.

    Args:
        ping_fn: Coroutine factory that sends a ping and awaits the pong.
                 Should raise on timeout or connection error.
        interval: Seconds between pings.
        ping_timeout: Seconds to wait for pong response.
        max_missed: Consecutive missed pongs before declaring failure.
        is_shutdown: Callable returning True when shutdown is requested.
        thread_name: Service name for log messages and thread naming.
    """
    loop = asyncio.get_running_loop()
    stop_event = threading.Event()

    thread = threading.Thread(
        target=_keepalive_thread,
        args=(ping_fn, loop, interval, ping_timeout, max_missed, stop_event, thread_name),
        name=f"{thread_name}_keepalive",
        daemon=True,
    )
    thread.start()

    try:
        while not is_shutdown() and thread.is_alive():
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)
    finally:
        stop_event.set()
        thread.join(timeout=ping_timeout + _THREAD_TIMEOUT_BUFFER_SECONDS + 1)

    if not is_shutdown():
        raise KeepaliveError(f"{thread_name} keepalive detected connection loss")


def _send_idle_ping(
    idle_ping_fn: Callable[[], Coroutine[Any, Any, None]],
    loop: asyncio.AbstractEventLoop,
    config: ActivityKeepaliveConfig,
    missed_pings: int,
    stop_event: threading.Event,
) -> tuple[int, bool]:
    """Send an idle ping and return (updated missed_pings, activity_detected)."""
    full_timeout = config.idle_ping_timeout + _THREAD_TIMEOUT_BUFFER_SECONDS
    future = asyncio.run_coroutine_threadsafe(idle_ping_fn(), loop)
    completed, _ = concurrent.futures.wait({future}, timeout=full_timeout)

    if not completed:
        future.cancel()
        missed_pings += 1
        logger.warning("%s idle ping timed out (%d/%d)", config.thread_name, missed_pings, config.max_missed_pings)
        return missed_pings, False

    missed_pings = _handle_ping_result(future, missed_pings, config.max_missed_pings, stop_event, config.thread_name)
    return missed_pings, missed_pings == 0


def _check_idle_and_ping(
    idle_ping_fn: Callable[[], Coroutine[Any, Any, None]],
    loop: asyncio.AbstractEventLoop,
    config: ActivityKeepaliveConfig,
    missed_pings: int,
    last_activity: float,
    stop_event: threading.Event,
) -> tuple[int, float]:
    """Run idle ping check and return (updated missed_pings, updated last_activity)."""
    missed_pings, activity = _send_idle_ping(idle_ping_fn, loop, config, missed_pings, stop_event)
    if activity:
        last_activity = time.monotonic()
    if missed_pings >= config.max_missed_pings:
        logger.warning("%s max missed idle pings (%d) - connection lost", config.thread_name, config.max_missed_pings)
        stop_event.set()
    return missed_pings, last_activity


def _activity_keepalive_thread(
    get_message_count: Callable[[], int],
    idle_ping_fn: Optional[Callable[[], Coroutine[Any, Any, None]]],
    loop: asyncio.AbstractEventLoop,
    config: ActivityKeepaliveConfig,
    stop_event: threading.Event,
) -> None:
    """Dedicated thread for activity-based keepalive."""
    last_count = get_message_count()
    last_activity = time.monotonic()
    missed_pings = 0

    logger.info(
        "%s activity keepalive started (check=%.0fs, idle=%.0fs, dead=%.0fs)",
        config.thread_name,
        config.check_interval,
        config.idle_threshold,
        config.dead_threshold,
    )

    while not stop_event.wait(timeout=config.check_interval):
        current_count = get_message_count()
        now = time.monotonic()

        if current_count != last_count:
            last_count = current_count
            last_activity = now
            missed_pings = 0
        elif now - last_activity > config.dead_threshold:
            logger.warning(
                "%s no messages for %.0fs (dead threshold %.0fs) - connection lost",
                config.thread_name,
                now - last_activity,
                config.dead_threshold,
            )
            stop_event.set()
        elif now - last_activity > config.idle_threshold and idle_ping_fn is not None:
            missed_pings, last_activity = _check_idle_and_ping(
                idle_ping_fn,
                loop,
                config,
                missed_pings,
                last_activity,
                stop_event,
            )


async def run_activity_keepalive(
    get_message_count: Callable[[], int],
    idle_ping_fn: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
    config: Optional[ActivityKeepaliveConfig] = None,
    is_shutdown: Callable[[], bool] = lambda: False,
) -> None:
    """Run activity-based keepalive on a dedicated thread.

    Instead of actively pinging, monitors an externally maintained message
    counter.  As long as messages are flowing, the connection is alive.
    Pings are only sent when the connection has been idle for longer than
    *idle_threshold* seconds.

    Raises KeepaliveError on connection loss. Returns normally on shutdown.

    Args:
        get_message_count: Returns the cumulative number of inbound messages.
        idle_ping_fn: Optional coroutine factory that sends a ping when idle.
        config: Activity keepalive parameters (uses defaults when not provided).
        is_shutdown: Callable returning True when shutdown is requested.
    """
    cfg = config if config is not None else ActivityKeepaliveConfig()
    loop = asyncio.get_running_loop()
    stop_event = threading.Event()

    thread = threading.Thread(
        target=_activity_keepalive_thread,
        args=(get_message_count, idle_ping_fn, loop, cfg, stop_event),
        name=f"{cfg.thread_name}_activity_keepalive",
        daemon=True,
    )
    thread.start()

    try:
        while not is_shutdown() and thread.is_alive():
            await asyncio.sleep(_POLL_INTERVAL_SECONDS)
    finally:
        stop_event.set()
        thread.join(timeout=cfg.idle_ping_timeout + _THREAD_TIMEOUT_BUFFER_SECONDS + 1)

    if not is_shutdown():
        raise KeepaliveError(f"{cfg.thread_name} keepalive detected connection loss")
