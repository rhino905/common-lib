"""Tests for subscriber_helpers.reader module."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from common.redis_protocol.streams.subscriber import StreamConfig
from common.redis_protocol.streams.subscriber_helpers.reader import (
    _REDIS_SKIP_KEY,
    _check_and_skip_backlog,
    _record_skip,
    read_stream_entries,
    stream_read_loop,
)


class TestReadStreamEntries:
    """Tests for read_stream_entries."""

    @pytest.mark.asyncio
    async def test_decodes_response(self):
        entry_id = b"1700000000000-0"
        fields = {b"ticker": b"AAPL", b"price": b"150"}
        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=[[b"stream:test", [(entry_id, fields)]]])

        result = await read_stream_entries(redis_client, "stream:test", "group", "consumer")

        assert len(result) == 1
        assert result[0][0] == "1700000000000-0"

    @pytest.mark.asyncio
    async def test_returns_empty_on_none(self):
        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=None)

        result = await read_stream_entries(redis_client, "stream:test", "group", "consumer")

        assert result == []

    @pytest.mark.asyncio
    async def test_passes_correct_args(self):
        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=None)

        await read_stream_entries(redis_client, "stream:test", "grp", "con", count=50, block_ms=1000)

        redis_client.xreadgroup.assert_called_once_with("grp", "con", {"stream:test": ">"}, count=50, block=1000)


class TestStreamReadLoop:
    """Tests for stream_read_loop."""

    @pytest.fixture
    def config(self):
        return StreamConfig(
            stream_name="stream:test",
            group_name="test-group",
            consumer_name="test-consumer",
        )

    @pytest.mark.asyncio
    async def test_enqueues_entries(self, config):
        """Entries read from stream are put into the queue."""
        call_count = {"n": 0}

        async def mock_xreadgroup(_group, _consumer, _streams, count, block):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return [[b"stream:test", [(b"1-0", {b"ticker": b"AAPL"})]]]
            return None

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(side_effect=mock_xreadgroup)
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            return call_count["n"] < 3

        await stream_read_loop(is_running, redis_client, config, queue, "test")

        assert queue.qsize() == 1
        entry_id, identifier, fields = queue.get_nowait()
        assert entry_id == "1-0"
        assert identifier == "AAPL"

    @pytest.mark.asyncio
    async def test_continues_on_empty_response(self, config):
        """Loop continues when xreadgroup returns empty."""
        call_count = {"n": 0}

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=None)
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            call_count["n"] += 1
            return call_count["n"] <= 3

        await stream_read_loop(is_running, redis_client, config, queue, "test")

        assert queue.qsize() == 0

    @pytest.mark.asyncio
    async def test_recovers_from_read_error(self, config):
        """Loop retries after a transient read error."""
        call_count = {"n": 0}

        async def mock_xreadgroup(_group, _consumer, _streams, count, block):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise ConnectionError("transient")
            if call_count["n"] == 2:
                return [[b"stream:test", [(b"2-0", {b"ticker": b"MSFT"})]]]
            return None

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(side_effect=mock_xreadgroup)
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            return call_count["n"] < 4

        await stream_read_loop(is_running, redis_client, config, queue, "test")

        assert queue.qsize() == 1

    @pytest.mark.asyncio
    async def test_uses_identifier_field(self, config):
        """Uses the configured identifier_field to extract the identifier."""
        config.identifier_field = "symbol"
        call_count = {"n": 0}

        async def mock_xreadgroup(_group, _consumer, _streams, count, block):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return [[b"stream:test", [(b"1-0", {b"symbol": b"GOOG"})]]]
            return None

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(side_effect=mock_xreadgroup)
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            return call_count["n"] < 3

        await stream_read_loop(is_running, redis_client, config, queue, "test")

        assert queue.qsize() == 1
        _, identifier, _ = queue.get_nowait()
        assert identifier == "GOOG"

    @pytest.mark.asyncio
    async def test_skip_backlog_when_lag_exceeds_threshold(self):
        """Reader skips to latest when lag exceeds max_lag_before_skip."""
        config = StreamConfig(
            stream_name="stream:test",
            group_name="test-group",
            consumer_name="test-consumer",
            max_lag_before_skip=100,
        )
        loop_count = {"n": 0}
        lag_values = iter([5000, 10])

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=None)
        redis_client.xinfo_groups = AsyncMock(
            side_effect=lambda _s: [{"name": "test-group", "lag": next(lag_values)}],
        )
        redis_client.xgroup_setid = AsyncMock()
        redis_client.hset = AsyncMock()
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            loop_count["n"] += 1
            return loop_count["n"] <= 4

        with patch("common.redis_protocol.streams.subscriber_helpers.reader._LAG_CHECK_INTERVAL_S", 0):
            await stream_read_loop(is_running, redis_client, config, queue, "test")

        redis_client.xgroup_setid.assert_called_with("stream:test", "test-group", "$")

    @pytest.mark.asyncio
    async def test_no_skip_when_lag_below_threshold(self):
        """Reader does not skip when lag is within threshold."""
        config = StreamConfig(
            stream_name="stream:test",
            group_name="test-group",
            consumer_name="test-consumer",
            max_lag_before_skip=100,
        )
        loop_count = {"n": 0}

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=None)
        redis_client.xinfo_groups = AsyncMock(
            return_value=[{"name": "test-group", "lag": 50}],
        )
        redis_client.xgroup_setid = AsyncMock()
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            loop_count["n"] += 1
            return loop_count["n"] <= 3

        with patch("common.redis_protocol.streams.subscriber_helpers.reader._LAG_CHECK_INTERVAL_S", 0):
            await stream_read_loop(is_running, redis_client, config, queue, "test")

        redis_client.xgroup_setid.assert_not_called()

    @pytest.mark.asyncio
    async def test_skip_calls_on_skip_callback(self):
        """on_skip callback is invoked when a backlog skip occurs."""
        config = StreamConfig(
            stream_name="stream:test",
            group_name="test-group",
            consumer_name="test-consumer",
            max_lag_before_skip=100,
        )
        on_skip = AsyncMock()

        redis_client = MagicMock()
        redis_client.xinfo_groups = AsyncMock(
            return_value=[{"name": "test-group", "lag": 5000}],
        )
        redis_client.xgroup_setid = AsyncMock()
        redis_client.hset = AsyncMock()

        skipped = await _check_and_skip_backlog(redis_client, config, "test-sub", on_skip)

        assert skipped is True
        on_skip.assert_called_once_with("stream:test", "test-group", 5000)

    @pytest.mark.asyncio
    async def test_no_skip_when_disabled(self):
        """No lag check when max_lag_before_skip is 0 (disabled)."""
        config = StreamConfig(
            stream_name="stream:test",
            group_name="test-group",
            consumer_name="test-consumer",
            max_lag_before_skip=0,
        )
        loop_count = {"n": 0}

        redis_client = MagicMock()
        redis_client.xreadgroup = AsyncMock(return_value=None)
        redis_client.xinfo_groups = AsyncMock(
            return_value=[{"name": "test-group", "lag": 99999}],
        )
        redis_client.xgroup_setid = AsyncMock()
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)

        def is_running():
            loop_count["n"] += 1
            return loop_count["n"] <= 2

        await stream_read_loop(is_running, redis_client, config, queue, "test")

        # xinfo_groups should never be called when disabled
        redis_client.xinfo_groups.assert_not_called()
        redis_client.xgroup_setid.assert_not_called()


class TestRecordSkip:
    """Tests for _record_skip."""

    @pytest.mark.asyncio
    async def test_records_skip_to_redis(self):
        redis_client = MagicMock()
        redis_client.hset = AsyncMock()

        await _record_skip(redis_client, "stream:test", "grp", 5000)

        redis_client.hset.assert_called_once()
        args = redis_client.hset.call_args
        assert args[0][0] == _REDIS_SKIP_KEY
        assert args[0][1] == "stream:test/grp"
        parsed = json.loads(args[0][2])
        assert parsed["lag"] == 5000
        assert "time" in parsed
