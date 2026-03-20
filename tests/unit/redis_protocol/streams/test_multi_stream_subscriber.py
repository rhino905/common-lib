"""Tests for multi_stream_subscriber module."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from common.redis_protocol.streams.multi_stream_subscriber import (
    MultiStreamConfig,
    MultiStreamSubscriber,
    _batch_xack,
    _check_stream_group_lag,
    _coalesce,
    _decode_bytes,
    _decode_id,
    _dispatch_one,
    _dispatch_winners,
    _encode_id,
    _enqueue_xread_result,
    _handle_multi_retry,
    _maybe_skip_multi_backlog,
    _multi_consume_loop,
    _multi_read_loop,
    _MultiContext,
)


def _make_config(**kwargs) -> MultiStreamConfig:
    defaults = {
        "stream_names": ("stream:a", "stream:b"),
        "group_name": "test-group",
        "consumer_name": "test-consumer",
    }
    defaults.update(kwargs)
    return MultiStreamConfig(**defaults)


def _make_context(**kwargs) -> _MultiContext:
    defaults = {
        "redis": MagicMock(),
        "config": _make_config(),
        "queue": asyncio.Queue(maxsize=100),
        "name": "test-sub",
        "retry_counts": {},
        "on_message": AsyncMock(),
        "record_processed": MagicMock(),
    }
    defaults.update(kwargs)
    return _MultiContext(**defaults)


class TestEncodeDecodeId:
    def test_encode_id(self):
        assert _encode_id("stream:a", "1-0") == "stream:a|1-0"

    def test_decode_id(self):
        stream, eid = _decode_id("stream:a|1-0")
        assert stream == "stream:a"
        assert eid == "1-0"

    def test_roundtrip(self):
        original_stream, original_eid = "stream:test", "123-456"
        composite = _encode_id(original_stream, original_eid)
        stream, eid = _decode_id(composite)
        assert stream == original_stream
        assert eid == original_eid


class TestDecodeBytes:
    def test_decodes_bytes(self):
        assert _decode_bytes(b"hello") == "hello"

    def test_passes_str(self):
        assert _decode_bytes("hello") == "hello"

    def test_coerces_other(self):
        assert _decode_bytes(123) == "123"


class TestCoalesce:
    def test_deduplicates_by_identifier(self):
        entries = [
            ("s|1", "AAPL", {"price": "100"}),
            ("s|2", "AAPL", {"price": "101"}),
            ("s|3", "MSFT", {"price": "200"}),
        ]
        winners, superseded, sentinel = _coalesce(entries)
        assert len(winners) == 2
        assert superseded == ["s|1"]
        assert sentinel is False
        idents = {w[1] for w in winners}
        assert idents == {"AAPL", "MSFT"}

    def test_sentinel_detection(self):
        entries = [("s|1", "AAPL", {}), None]
        winners, superseded, sentinel = _coalesce(entries)
        assert sentinel is True
        assert len(winners) == 1

    def test_empty_input(self):
        winners, superseded, sentinel = _coalesce([])
        assert winners == []
        assert superseded == []
        assert sentinel is False


class TestEnqueueXreadResult:
    @pytest.mark.asyncio
    async def test_enqueues_decoded_entries(self):
        result = [
            (b"stream:a", [(b"1-0", {b"ticker": b"AAPL", b"price": b"100"})]),
            (b"stream:b", [(b"2-0", {b"ticker": b"MSFT", b"price": b"200"})]),
        ]
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        await _enqueue_xread_result(result, "ticker", queue)
        assert queue.qsize() == 2
        cid1, ident1, fields1 = queue.get_nowait()
        assert cid1 == "stream:a|1-0"
        assert ident1 == "AAPL"
        assert fields1["price"] == "100"

    @pytest.mark.asyncio
    async def test_missing_identifier_uses_empty_string(self):
        result = [(b"stream:a", [(b"1-0", {b"data": b"val"})])]
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        await _enqueue_xread_result(result, "ticker", queue)
        _, ident, _ = queue.get_nowait()
        assert ident == ""


class TestCheckStreamGroupLag:
    @pytest.mark.asyncio
    async def test_skips_when_lag_exceeds_threshold(self):
        redis = MagicMock()
        redis.xinfo_groups = AsyncMock(
            return_value=[{"name": "grp", "lag": 5000}],
        )
        redis.xgroup_setid = AsyncMock()
        skipped = await _check_stream_group_lag(redis, "stream:a", "grp", 100, "test")
        assert skipped is True
        redis.xgroup_setid.assert_called_once_with("stream:a", "grp", "$")

    @pytest.mark.asyncio
    async def test_no_skip_when_lag_below_threshold(self):
        redis = MagicMock()
        redis.xinfo_groups = AsyncMock(
            return_value=[{"name": "grp", "lag": 50}],
        )
        redis.xgroup_setid = AsyncMock()
        skipped = await _check_stream_group_lag(redis, "stream:a", "grp", 100, "test")
        assert skipped is False
        redis.xgroup_setid.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_skip_for_different_group(self):
        redis = MagicMock()
        redis.xinfo_groups = AsyncMock(
            return_value=[{"name": "other-group", "lag": 9999}],
        )
        redis.xgroup_setid = AsyncMock()
        skipped = await _check_stream_group_lag(redis, "stream:a", "grp", 100, "test")
        assert skipped is False

    @pytest.mark.asyncio
    async def test_handles_xinfo_error(self):
        redis = MagicMock()
        redis.xinfo_groups = AsyncMock(side_effect=ConnectionError("fail"))
        skipped = await _check_stream_group_lag(redis, "stream:a", "grp", 100, "test")
        assert skipped is False

    @pytest.mark.asyncio
    async def test_handles_bytes_group_name(self):
        redis = MagicMock()
        redis.xinfo_groups = AsyncMock(
            return_value=[{"name": b"grp", "lag": 5000}],
        )
        redis.xgroup_setid = AsyncMock()
        skipped = await _check_stream_group_lag(redis, "stream:a", "grp", 100, "test")
        assert skipped is True


class TestMaybeSkipMultiBacklog:
    @pytest.mark.asyncio
    async def test_no_check_when_disabled(self):
        ctx = _make_context(config=_make_config(max_lag_before_skip=0))
        ctx.redis.xinfo_groups = AsyncMock()
        result = await _maybe_skip_multi_backlog(ctx, 0.0)
        assert result == 0.0
        ctx.redis.xinfo_groups.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_check_within_interval(self):
        import time

        ctx = _make_context(config=_make_config(max_lag_before_skip=100))
        ctx.redis.xinfo_groups = AsyncMock()
        now = time.monotonic()
        result = await _maybe_skip_multi_backlog(ctx, now)
        assert result == now
        ctx.redis.xinfo_groups.assert_not_called()

    @pytest.mark.asyncio
    async def test_checks_all_streams(self):
        ctx = _make_context(config=_make_config(max_lag_before_skip=100))
        ctx.redis.xinfo_groups = AsyncMock(
            return_value=[{"name": "test-group", "lag": 50}],
        )
        ctx.redis.xgroup_setid = AsyncMock()
        with patch("common.redis_protocol.streams.multi_stream_subscriber._LAG_CHECK_INTERVAL_S", 0):
            result = await _maybe_skip_multi_backlog(ctx, 0.0)
        assert result > 0
        assert ctx.redis.xinfo_groups.call_count == 2


class TestMultiReadLoop:
    @pytest.mark.asyncio
    async def test_enqueues_entries(self):
        ctx = _make_context(config=_make_config(max_lag_before_skip=0))
        call_count = {"n": 0}

        async def mock_xreadgroup(_group, _consumer, _streams, count, block):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return [(b"stream:a", [(b"1-0", {b"market_ticker": b"AAPL"})])]
            return None

        ctx.redis.xreadgroup = AsyncMock(side_effect=mock_xreadgroup)

        def is_running():
            return call_count["n"] < 3

        await _multi_read_loop(is_running, ctx)
        assert ctx.queue.qsize() == 1

    @pytest.mark.asyncio
    async def test_recovers_from_error(self):
        ctx = _make_context(config=_make_config(max_lag_before_skip=0))
        call_count = {"n": 0}

        async def mock_xreadgroup(_group, _consumer, _streams, count, block):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise ConnectionError("transient")
            if call_count["n"] == 2:
                return [(b"stream:a", [(b"1-0", {b"market_ticker": b"MSFT"})])]
            return None

        ctx.redis.xreadgroup = AsyncMock(side_effect=mock_xreadgroup)

        def is_running():
            return call_count["n"] < 4

        await _multi_read_loop(is_running, ctx)
        assert ctx.queue.qsize() == 1


class TestDispatchOne:
    @pytest.mark.asyncio
    async def test_successful_dispatch(self):
        ctx = _make_context()
        acked: list[str] = []
        await _dispatch_one("s|1", "AAPL", {"payload": '{"p": 1}'}, acked, None, ctx)
        assert "s|1" in acked
        ctx.record_processed.assert_called_once()

    @pytest.mark.asyncio
    async def test_handler_error_triggers_retry(self):
        ctx = _make_context()
        ctx.on_message = AsyncMock(side_effect=RuntimeError("boom"))
        acked: list[str] = []
        await _dispatch_one("s|1", "AAPL", {}, acked, None, ctx)
        assert acked == []
        assert ctx.queue.qsize() == 1

    @pytest.mark.asyncio
    async def test_with_timeout(self):
        ctx = _make_context()
        acked: list[str] = []
        await _dispatch_one("s|1", "AAPL", {}, acked, 5.0, ctx)
        assert "s|1" in acked


class TestDispatchWinners:
    @pytest.mark.asyncio
    async def test_sequential_dispatch(self):
        ctx = _make_context()
        winners = [("s|1", "AAPL", {}), ("s|2", "MSFT", {})]
        acked: list[str] = []
        await _dispatch_winners(winners, acked, None, ctx)
        assert len(acked) == 2

    @pytest.mark.asyncio
    async def test_concurrent_dispatch(self):
        ctx = _make_context(config=_make_config(max_concurrent_dispatches=3))
        winners = [("s|1", "AAPL", {}), ("s|2", "MSFT", {})]
        acked: list[str] = []
        await _dispatch_winners(winners, acked, None, ctx)
        assert len(acked) == 2


class TestHandleMultiRetry:
    @pytest.mark.asyncio
    async def test_retry_enqueues(self):
        ctx = _make_context()
        await _handle_multi_retry("s|1", "AAPL", {"data": "1"}, ctx)
        assert ctx.queue.qsize() == 1
        assert ctx.retry_counts["s|1"] == 1

    @pytest.mark.asyncio
    async def test_drops_after_max_retries(self):
        ctx = _make_context()
        ctx.retry_counts["s|1"] = 3
        ctx.redis.xack = AsyncMock()
        await _handle_multi_retry("s|1", "AAPL", {"data": "1"}, ctx)
        assert ctx.queue.qsize() == 0
        assert "s|1" not in ctx.retry_counts

    @pytest.mark.asyncio
    async def test_evicts_oldest_on_overflow(self):
        ctx = _make_context()
        for i in range(1000):
            ctx.retry_counts[f"old|{i}"] = 1
        await _handle_multi_retry("new|1", "AAPL", {}, ctx)
        assert "new|1" in ctx.retry_counts
        assert len(ctx.retry_counts) <= 1001


class TestBatchXack:
    @pytest.mark.asyncio
    async def test_groups_by_stream(self):
        redis = MagicMock()
        redis.xack = AsyncMock()
        composite_ids = ["stream:a|1-0", "stream:a|2-0", "stream:b|3-0"]
        await _batch_xack(redis, "grp", composite_ids)
        assert redis.xack.call_count == 2


class TestMultiConsumeLoop:
    @pytest.mark.asyncio
    async def test_processes_and_stops_on_sentinel(self):
        ctx = _make_context()
        ctx.redis.xack = AsyncMock()
        await ctx.queue.put(("stream:a|1-0", "AAPL", {}))
        await ctx.queue.put(None)
        await _multi_consume_loop(ctx)
        ctx.on_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_coalesces_duplicate_identifiers(self):
        ctx = _make_context()
        ctx.redis.xack = AsyncMock()
        await ctx.queue.put(("stream:a|1-0", "AAPL", {"price": "100"}))
        await ctx.queue.put(("stream:a|2-0", "AAPL", {"price": "101"}))
        await ctx.queue.put(None)
        await _multi_consume_loop(ctx)
        assert ctx.on_message.call_count == 1
        call_args = ctx.on_message.call_args
        assert call_args[0][0] == "AAPL"


class TestMultiStreamSubscriber:
    @pytest.mark.asyncio
    async def test_start_and_stop(self):
        redis = MagicMock()
        redis.xgroup_create = AsyncMock()
        redis.xinfo_groups = AsyncMock(return_value=[])
        redis.xpending_range = AsyncMock(return_value=[])
        redis.xreadgroup = AsyncMock(return_value=None)
        redis.xgroup_setid = AsyncMock()
        handler = AsyncMock()
        config = _make_config()
        sub = MultiStreamSubscriber(redis, handler, config=config)
        assert sub.running is False
        await sub.start()
        assert sub.running is True
        assert sub.reader_task is not None
        assert len(sub.consumer_tasks) == 1
        health = sub.health_info()
        assert health.running is True
        await sub.stop()
        assert sub.running is False
        assert sub.reader_task is None

    @pytest.mark.asyncio
    async def test_double_start_is_noop(self):
        redis = MagicMock()
        redis.xgroup_create = AsyncMock()
        redis.xinfo_groups = AsyncMock(return_value=[])
        redis.xpending_range = AsyncMock(return_value=[])
        redis.xreadgroup = AsyncMock(return_value=None)
        redis.xgroup_setid = AsyncMock()
        handler = AsyncMock()
        config = _make_config()
        sub = MultiStreamSubscriber(redis, handler, config=config)
        await sub.start()
        reader_task = sub.reader_task
        await sub.start()
        assert sub.reader_task is reader_task
        await sub.stop()

    def test_record_processed(self):
        redis = MagicMock()
        handler = AsyncMock()
        config = _make_config()
        sub = MultiStreamSubscriber(redis, handler, config=config)
        sub.record_processed()
        assert sub._messages_processed == 1
        assert sub._last_processed_time > 0
