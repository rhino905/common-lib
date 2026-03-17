"""Tests for thread-based websocket keepalive."""

import asyncio

import pytest

from common.websocket_keepalive import (
    ActivityKeepaliveConfig,
    KeepaliveError,
    run_activity_keepalive,
    run_threaded_keepalive,
)


class TestRunThreadedKeepalive:
    """Tests for run_threaded_keepalive."""

    @pytest.mark.asyncio
    async def test_exits_cleanly_on_shutdown(self) -> None:
        """Returns normally when is_shutdown becomes True."""

        async def ping_fn() -> None:
            pass

        await run_threaded_keepalive(
            ping_fn=ping_fn,
            interval=0,
            ping_timeout=1,
            is_shutdown=lambda: True,
            thread_name="test",
        )

    @pytest.mark.asyncio
    async def test_raises_on_connection_error(self) -> None:
        """Raises KeepaliveError when ping raises ConnectionError."""

        async def ping_fn() -> None:
            raise ConnectionError("ws is None")

        with pytest.raises(KeepaliveError):
            await run_threaded_keepalive(
                ping_fn=ping_fn,
                interval=0,
                ping_timeout=1,
                is_shutdown=lambda: False,
                thread_name="test",
            )

    @pytest.mark.asyncio
    async def test_raises_after_max_missed_pongs(self) -> None:
        """Raises KeepaliveError after max missed pongs from timeouts."""

        async def ping_fn() -> None:
            await asyncio.sleep(10)

        with pytest.raises(KeepaliveError):
            await run_threaded_keepalive(
                ping_fn=ping_fn,
                interval=0,
                ping_timeout=0,
                max_missed=1,
                is_shutdown=lambda: False,
                thread_name="test",
            )

    @pytest.mark.asyncio
    async def test_successful_ping_resets_missed_count(self) -> None:
        """Successful pings reset the missed counter; loop exits on shutdown."""
        call_count = {"n": 0}

        async def ping_fn() -> None:
            call_count["n"] += 1

        def is_shutdown() -> bool:
            return call_count["n"] >= 3

        await run_threaded_keepalive(
            ping_fn=ping_fn,
            interval=0,
            ping_timeout=1,
            is_shutdown=is_shutdown,
            thread_name="test",
        )

        assert call_count["n"] >= 3


class TestRunActivityKeepalive:
    """Tests for run_activity_keepalive."""

    @pytest.mark.asyncio
    async def test_exits_on_shutdown_with_activity(self) -> None:
        """Returns normally when messages flow and shutdown is requested."""
        counter = {"n": 0}

        def get_count() -> int:
            counter["n"] += 1
            return counter["n"]

        def is_shutdown() -> bool:
            return counter["n"] >= 3

        config = ActivityKeepaliveConfig(check_interval=0, thread_name="test")
        await run_activity_keepalive(
            get_message_count=get_count,
            config=config,
            is_shutdown=is_shutdown,
        )

    @pytest.mark.asyncio
    async def test_raises_on_dead_threshold(self) -> None:
        """Raises KeepaliveError when no messages arrive within dead threshold."""
        config = ActivityKeepaliveConfig(
            check_interval=0,
            idle_threshold=0,
            dead_threshold=0,
            thread_name="test",
        )

        with pytest.raises(KeepaliveError):
            await run_activity_keepalive(
                get_message_count=lambda: 0,
                config=config,
                is_shutdown=lambda: False,
            )

    @pytest.mark.asyncio
    async def test_idle_ping_success_resets_activity(self) -> None:
        """Successful idle ping resets the activity timer."""
        ping_count = {"n": 0}

        async def idle_ping() -> None:
            ping_count["n"] += 1

        def is_shutdown() -> bool:
            return ping_count["n"] >= 2

        config = ActivityKeepaliveConfig(
            check_interval=0,
            idle_threshold=0,
            dead_threshold=9999,
            idle_ping_timeout=1,
            thread_name="test",
        )

        await run_activity_keepalive(
            get_message_count=lambda: 0,
            idle_ping_fn=idle_ping,
            config=config,
            is_shutdown=is_shutdown,
        )
        assert ping_count["n"] >= 2

    @pytest.mark.asyncio
    async def test_idle_ping_timeout_triggers_error(self) -> None:
        """Raises KeepaliveError when idle pings time out past max."""

        async def idle_ping() -> None:
            await asyncio.sleep(10)

        config = ActivityKeepaliveConfig(
            check_interval=0,
            idle_threshold=0,
            dead_threshold=9999,
            idle_ping_timeout=0,
            max_missed_pings=1,
            thread_name="test",
        )

        with pytest.raises(KeepaliveError):
            await run_activity_keepalive(
                get_message_count=lambda: 0,
                idle_ping_fn=idle_ping,
                config=config,
                is_shutdown=lambda: False,
            )

    @pytest.mark.asyncio
    async def test_idle_ping_connection_error(self) -> None:
        """Raises KeepaliveError when idle ping raises ConnectionError."""

        async def idle_ping() -> None:
            raise ConnectionError("gone")

        config = ActivityKeepaliveConfig(
            check_interval=0,
            idle_threshold=0,
            dead_threshold=9999,
            idle_ping_timeout=1,
            thread_name="test",
        )

        with pytest.raises(KeepaliveError):
            await run_activity_keepalive(
                get_message_count=lambda: 0,
                idle_ping_fn=idle_ping,
                config=config,
                is_shutdown=lambda: False,
            )

    @pytest.mark.asyncio
    async def test_uses_default_config_when_none(self) -> None:
        """Uses default ActivityKeepaliveConfig when config is None."""
        counter = {"n": 0}

        def get_count() -> int:
            counter["n"] += 1
            return counter["n"]

        await run_activity_keepalive(
            get_message_count=get_count,
            is_shutdown=lambda: True,
        )
