"""Tests for pubsub subscriber."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.redis_protocol.pubsub.subscriber import (
    PubsubConfig,
    PubsubHealthInfo,
    RedisPubsubSubscriber,
    _dispatch_with_semaphore,
    _drain_coalesced,
    _drain_queue,
    _flush_stats,
    _listen_loop,
    _parse_message,
)


def _make_subscriber(
    handler: AsyncMock | None = None,
    *,
    channels: list[str] | None = None,
    patterns: list[str] | None = None,
    coalesce: bool = False,
) -> tuple[RedisPubsubSubscriber, AsyncMock, AsyncMock]:
    """Create a subscriber with mocked Redis for testing."""
    mock_redis = AsyncMock()
    mock_pubsub = AsyncMock()
    mock_redis.pubsub = MagicMock(return_value=mock_pubsub)
    mock_pubsub.subscribe = AsyncMock()
    mock_pubsub.psubscribe = AsyncMock()
    mock_pubsub.unsubscribe = AsyncMock()
    mock_pubsub.punsubscribe = AsyncMock()
    mock_pubsub.aclose = AsyncMock()

    # pipeline() is sync in redis-py
    mock_pipe = MagicMock()
    mock_redis.pipeline = MagicMock(return_value=mock_pipe)
    mock_pipe.execute = AsyncMock(return_value=[])

    if handler is None:
        handler = AsyncMock()

    config = PubsubConfig(
        channels=channels if channels is not None else ["test_channel"],
        patterns=patterns if patterns is not None else [],
        coalesce=coalesce,
        subscriber_name="test-subscriber",
    )
    sub = RedisPubsubSubscriber(mock_redis, handler, config=config)
    return sub, mock_redis, mock_pubsub


def test_health_info_initial():
    """Health info should report initial state before start."""
    sub, _, _ = _make_subscriber()
    info = sub.health_info()

    assert isinstance(info, PubsubHealthInfo)
    assert info.running is False
    assert info.messages_received == 0
    assert info.messages_dispatched == 0
    assert info.messages_coalesced == 0
    assert info.last_processed_time == 0.0


@pytest.mark.asyncio
async def test_start_subscribes_to_channels():
    """Start should subscribe to configured channels."""
    sub, mock_redis, mock_pubsub = _make_subscriber(channels=["ch1", "ch2"])

    await sub.start()
    try:
        assert sub.running is True
        mock_pubsub.subscribe.assert_called_once_with("ch1", "ch2")
    finally:
        await sub.stop()


@pytest.mark.asyncio
async def test_start_psubscribes_to_patterns():
    """Start should psubscribe to configured patterns."""
    sub, mock_redis, mock_pubsub = _make_subscriber(channels=[], patterns=["algo_event:*"])

    await sub.start()
    try:
        assert sub.running is True
        mock_pubsub.psubscribe.assert_called_once_with("algo_event:*")
    finally:
        await sub.stop()


@pytest.mark.asyncio
async def test_stop_cleans_up():
    """Stop should unsubscribe and close pubsub."""
    sub, _, mock_pubsub = _make_subscriber()

    await sub.start()
    await sub.stop()

    assert sub.running is False
    mock_pubsub.unsubscribe.assert_called_once()
    mock_pubsub.punsubscribe.assert_called_once()
    mock_pubsub.aclose.assert_called_once()


@pytest.mark.asyncio
async def test_stop_idempotent():
    """Calling stop twice should not raise."""
    sub, _, _ = _make_subscriber()
    await sub.start()
    await sub.stop()
    await sub.stop()  # Second stop should be safe
    assert sub.running is False


def test_running_property_before_start():
    """Running should be False before start."""
    sub, _, _ = _make_subscriber()
    assert sub.running is False


class TestParseMessage:
    """Tests for _parse_message helper."""

    def test_returns_none_for_subscribe_type(self):
        msg = {"type": "subscribe", "data": 1}
        assert _parse_message(msg, "ticker") is None

    def test_returns_none_for_missing_data(self):
        msg = {"type": "message", "data": None}
        assert _parse_message(msg, "ticker") is None

    def test_parses_message_type(self):
        payload = {"ticker": "ABC", "price": 42}
        msg = {"type": "message", "data": json.dumps(payload)}
        result = _parse_message(msg, "ticker")
        assert result == ("ABC", payload)

    def test_parses_pmessage_type(self):
        payload = {"ticker": "XYZ"}
        msg = {"type": "pmessage", "data": json.dumps(payload)}
        result = _parse_message(msg, "ticker")
        assert result == ("XYZ", payload)

    def test_decodes_bytes_data(self):
        payload = {"ticker": "BIN"}
        msg = {"type": "message", "data": json.dumps(payload).encode("utf-8")}
        result = _parse_message(msg, "ticker")
        assert result == ("BIN", payload)

    def test_missing_identifier_field_returns_empty_string(self):
        payload = {"price": 10}
        msg = {"type": "message", "data": json.dumps(payload)}
        result = _parse_message(msg, "ticker")
        assert result == ("", payload)

    def test_raises_on_invalid_json(self):
        msg = {"type": "message", "data": "not-json{"}
        with pytest.raises(json.JSONDecodeError):
            _parse_message(msg, "ticker")


class TestListenLoop:
    """Tests for _listen_loop."""

    @pytest.mark.asyncio
    async def test_processes_valid_message_non_coalescing(self):
        handler = AsyncMock()
        sub, _, mock_pubsub = _make_subscriber(handler)
        payload = {"ticker": "T1", "val": 1}

        call_count = 0

        async def get_message_side_effect(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {"type": "message", "data": json.dumps(payload)}
            sub._running = False
            return None

        mock_pubsub.get_message = AsyncMock(side_effect=get_message_side_effect)
        sub._running = True
        sub._pubsub = mock_pubsub
        await _listen_loop(sub)

        assert sub._messages_received == 1
        item = sub._queue.get_nowait()
        assert item == ("T1", payload)

    @pytest.mark.asyncio
    async def test_processes_valid_message_coalescing(self):
        handler = AsyncMock()
        sub, _, mock_pubsub = _make_subscriber(handler, coalesce=True)
        payload = {"ticker": "T1", "val": 1}

        call_count = 0

        async def get_message_side_effect(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return {"type": "message", "data": json.dumps(payload)}
            sub._running = False
            return None

        mock_pubsub.get_message = AsyncMock(side_effect=get_message_side_effect)
        sub._running = True
        sub._pubsub = mock_pubsub
        await _listen_loop(sub)

        assert sub._messages_received == 1
        assert sub._latest == {"T1": payload}
        assert sub._message_event.is_set()

    @pytest.mark.asyncio
    async def test_skips_none_messages(self):
        sub, _, mock_pubsub = _make_subscriber()
        call_count = 0

        async def get_message_side_effect(**kwargs):
            nonlocal call_count
            call_count += 1
            STOP_AFTER = 2
            if call_count >= STOP_AFTER:
                sub._running = False

        mock_pubsub.get_message = AsyncMock(side_effect=get_message_side_effect)
        sub._running = True
        sub._pubsub = mock_pubsub
        await _listen_loop(sub)

        assert sub._messages_received == 0

    @pytest.mark.asyncio
    async def test_handles_connection_error(self):
        sub, _, mock_pubsub = _make_subscriber()
        call_count = 0

        async def get_message_side_effect(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ConnectionError("lost connection")
            sub._running = False

        mock_pubsub.get_message = AsyncMock(side_effect=get_message_side_effect)
        sub._running = True
        sub._pubsub = mock_pubsub
        await _listen_loop(sub)

        assert sub._messages_received == 0


class TestDrainQueue:
    """Tests for _drain_queue."""

    @pytest.mark.asyncio
    async def test_dispatches_item_from_queue(self):
        handler = AsyncMock()
        sub, _, _ = _make_subscriber(handler)
        semaphore = asyncio.Semaphore(1)

        sub._queue.put_nowait(("id1", {"ticker": "id1"}))
        await _drain_queue(sub, semaphore)

        handler.assert_called_once_with("id1", {"ticker": "id1"})

    @pytest.mark.asyncio
    async def test_returns_on_sentinel_none(self):
        handler = AsyncMock()
        sub, _, _ = _make_subscriber(handler)
        semaphore = asyncio.Semaphore(1)

        sub._queue.put_nowait(None)
        await _drain_queue(sub, semaphore)

        handler.assert_not_called()


class TestDrainCoalesced:
    """Tests for _drain_coalesced."""

    @pytest.mark.asyncio
    async def test_dispatches_coalesced_messages(self):
        handler = AsyncMock()
        sub, _, _ = _make_subscriber(handler, coalesce=True)
        semaphore = asyncio.Semaphore(1)

        async with sub._latest_lock:
            sub._latest["A"] = {"ticker": "A", "v": 1}
            sub._latest["B"] = {"ticker": "B", "v": 2}
        sub._messages_received = 2
        sub._stats_received_delta = 2
        sub._message_event.set()

        await _drain_coalesced(sub, semaphore)

        assert handler.call_count == 2
        assert sub._messages_dispatched == 2

    @pytest.mark.asyncio
    async def test_empty_latest_returns_early(self):
        handler = AsyncMock()
        sub, _, _ = _make_subscriber(handler, coalesce=True)
        semaphore = asyncio.Semaphore(1)

        await _drain_coalesced(sub, semaphore)

        handler.assert_not_called()


class TestDispatchWithSemaphore:
    """Tests for _dispatch_with_semaphore."""

    @pytest.mark.asyncio
    async def test_calls_handler(self):
        handler = AsyncMock()
        sub, _, _ = _make_subscriber(handler)
        semaphore = asyncio.Semaphore(1)

        await _dispatch_with_semaphore(sub, semaphore, "id1", {"v": 1})

        handler.assert_called_once_with("id1", {"v": 1})
        assert sub._messages_dispatched == 1
        assert sub._last_processed_time > 0

    @pytest.mark.asyncio
    async def test_timeout_raises(self):
        handler = AsyncMock(side_effect=asyncio.TimeoutError)
        sub, _, _ = _make_subscriber(handler)
        sub._config = PubsubConfig(
            channels=["ch"],
            handler_timeout_s=0.001,
            subscriber_name="test",
        )
        semaphore = asyncio.Semaphore(1)

        with pytest.raises(asyncio.TimeoutError):
            await _dispatch_with_semaphore(sub, semaphore, "id1", {})


class TestFlushStats:
    """Tests for _flush_stats."""

    @pytest.mark.asyncio
    async def test_flushes_stats_to_redis(self):
        sub, mock_redis, _ = _make_subscriber(channels=["ch1"])
        sub._stats_received_delta = 10
        sub._stats_dispatched_delta = 8
        sub._stats_coalesced_delta = 2

        await _flush_stats(sub)

        assert sub._stats_received_delta == 0
        assert sub._stats_dispatched_delta == 0
        assert sub._stats_coalesced_delta == 0
        mock_pipe = mock_redis.pipeline.return_value
        mock_pipe.execute.assert_called()

    @pytest.mark.asyncio
    async def test_skips_when_no_deltas(self):
        sub, mock_redis, _ = _make_subscriber()

        await _flush_stats(sub)

        mock_redis.pipeline.assert_not_called()

    @pytest.mark.asyncio
    async def test_handles_flush_error(self):
        sub, mock_redis, _ = _make_subscriber(channels=["ch1"])
        sub._stats_received_delta = 5
        sub._stats_dispatched_delta = 3
        mock_pipe = mock_redis.pipeline.return_value
        mock_pipe.execute = AsyncMock(side_effect=ConnectionError("lost"))

        await _flush_stats(sub)

        assert sub._stats_received_delta == 0
