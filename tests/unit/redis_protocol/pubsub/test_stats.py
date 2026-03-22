"""Tests for pubsub stats helpers."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.redis_protocol.pubsub.publisher import (
    PUBSUB_STATS_KEY_PREFIX,
    PUBSUB_STATS_TTL,
    report_subscriber_stats,
    stats_key,
)


def test_stats_key_format():
    """Verify stats key includes prefix and channel name."""
    assert stats_key("exchange_events") == f"{PUBSUB_STATS_KEY_PREFIX}:exchange_events"
    assert stats_key("algo_event:peak") == f"{PUBSUB_STATS_KEY_PREFIX}:algo_event:peak"


@pytest.mark.asyncio
async def test_report_subscriber_stats_flushes_to_redis():
    """Verify stats are flushed as hincrby calls via pipeline."""
    mock_redis = AsyncMock()
    mock_pipe = MagicMock()
    mock_pipe.execute = AsyncMock(return_value=[1, 1, 1, True])
    mock_redis.pipeline = MagicMock(return_value=mock_pipe)

    await report_subscriber_stats(
        mock_redis,
        channel="exchange_events",
        subscriber_name="test-sub",
        received=100,
        dispatched=90,
        coalesced=10,
    )

    mock_redis.pipeline.assert_called_once_with(transaction=False)
    key = stats_key("exchange_events")
    mock_pipe.hincrby.assert_any_call(key, "received:test-sub", 100)
    mock_pipe.hincrby.assert_any_call(key, "dispatched:test-sub", 90)
    mock_pipe.hincrby.assert_any_call(key, "coalesced:test-sub", 10)
    mock_pipe.expire.assert_called_once_with(key, PUBSUB_STATS_TTL)
    mock_pipe.execute.assert_called_once()
