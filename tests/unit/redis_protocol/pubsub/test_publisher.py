"""Tests for pubsub publisher."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.redis_protocol.pubsub.publisher import pubsub_publish, stats_key


@pytest.mark.asyncio
async def test_pubsub_publish_sends_json_and_returns_receiver_count():
    """Verify PUBLISH is called with JSON payload and stats are incremented."""
    mock_redis = AsyncMock()
    mock_redis.publish = AsyncMock(return_value=3)
    mock_pipe = MagicMock()
    mock_pipe.execute = AsyncMock(return_value=[1, True, True])
    mock_redis.pipeline = MagicMock(return_value=mock_pipe)

    result = await pubsub_publish(mock_redis, "exchange_events", {"ticker": "ABC", "price": 42})

    assert result == 3
    mock_redis.publish.assert_called_once()
    published_channel = mock_redis.publish.call_args[0][0]
    assert published_channel == "exchange_events"

    # Verify stats pipeline was executed
    mock_redis.pipeline.assert_called_once_with(transaction=False)
    mock_pipe.hincrby.assert_called_once()
    mock_pipe.hset.assert_called_once()
    mock_pipe.expire.assert_called_once()
    mock_pipe.execute.assert_called_once()


@pytest.mark.asyncio
async def test_pubsub_publish_stats_key_format():
    """Verify stats are written to the correct key."""
    mock_redis = AsyncMock()
    mock_redis.publish = AsyncMock(return_value=1)
    mock_pipe = MagicMock()
    mock_pipe.execute = AsyncMock(return_value=[1, True, True])
    mock_redis.pipeline = MagicMock(return_value=mock_pipe)

    await pubsub_publish(mock_redis, "my_channel", {"data": "test"})

    expected_key = stats_key("my_channel")
    assert expected_key == "monitor:pubsub:stats:my_channel"
    mock_pipe.hincrby.assert_called_once_with(expected_key, "published", 1)


@pytest.mark.asyncio
async def test_pubsub_publish_zero_receivers():
    """Publish when no subscribers are listening returns 0."""
    mock_redis = AsyncMock()
    mock_redis.publish = AsyncMock(return_value=0)
    mock_pipe = MagicMock()
    mock_pipe.execute = AsyncMock(return_value=[1, True, True])
    mock_redis.pipeline = MagicMock(return_value=mock_pipe)

    result = await pubsub_publish(mock_redis, "empty_channel", {"key": "val"})

    assert result == 0
