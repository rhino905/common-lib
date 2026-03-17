from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from common.redis_protocol.kalshi_store.writer_helpers.market_update_writer import (
    MarketDataMixin,
    MarketUpdateWriter,
    RedisConnectionMixin,
)


@pytest.mark.asyncio
async def test_ensure_redis_uses_connection_manager_and_caches_client():
    sentinel = object()

    class DummyConnectionManager:
        async def get_redis(self):
            return sentinel

    class DummyWriter(RedisConnectionMixin):
        def __init__(self):
            self.redis = None
            self._connection_manager = DummyConnectionManager()

    writer = DummyWriter()
    redis = await writer._ensure_redis()

    assert redis is sentinel
    assert writer.redis is sentinel


@pytest.mark.asyncio
async def test_ensure_redis_raises_when_no_redis_and_no_manager():
    class DummyWriter(RedisConnectionMixin):
        def __init__(self):
            self.redis = None
            self._connection_manager = None

    writer = DummyWriter()
    with pytest.raises(RuntimeError, match="Redis connection is not initialized"):
        await writer._ensure_redis()


@pytest.mark.asyncio
async def test_write_enhanced_market_data_raises_on_empty_ticker():
    writer = MarketUpdateWriter(MagicMock(), logging.getLogger(), lambda x: x)
    with pytest.raises(TypeError, match="market_ticker must be provided"):
        await writer.write_enhanced_market_data("", "key", {"field": 1})


@pytest.mark.asyncio
async def test_write_enhanced_market_data_raises_on_empty_field_updates():
    writer = MarketUpdateWriter(MagicMock(), logging.getLogger(), lambda x: x)
    with pytest.raises(ValueError, match="field_updates must contain at least one field"):
        await writer.write_enhanced_market_data("ticker", "key", {})


@pytest.mark.asyncio
async def test_write_enhanced_market_data_reraises_redis_error():
    mock_redis = MagicMock()
    pipe = MagicMock()
    pipe.hset = MagicMock()
    pipe.execute = AsyncMock(side_effect=ConnectionError("redis down"))
    mock_redis.pipeline = MagicMock(return_value=pipe)

    writer = MarketUpdateWriter(mock_redis, logging.getLogger(), lambda x: x)
    with pytest.raises(ConnectionError):
        await writer.write_enhanced_market_data("ticker", "key", {"f": 1.0})
