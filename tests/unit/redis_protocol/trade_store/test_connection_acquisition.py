"""Tests for TradeStore connection acquisition helper."""

import pytest

from common.redis_protocol.trade_store.errors import TradeStoreError
from common.redis_protocol.trade_store.store_helpers.connection_manager_helpers.acquisition import (
    ConnectionAcquisitionHelper,
)


class DummyConnection:
    def __init__(self):
        self.initialized = False


class DummyLogger:
    def __init__(self):
        self.messages = []

    def warning(self, msg, *args):
        self.messages.append(msg % args if args else msg)


class DummyRedis:
    pass


@pytest.mark.asyncio
async def test_acquisition_returns_existing_client():
    logger = DummyLogger()
    connection = DummyConnection()
    connection.initialized = True
    helper = ConnectionAcquisitionHelper(logger, connection)

    redis_instance = DummyRedis()

    result = await helper.get_redis(lambda: redis_instance, None)
    assert result is redis_instance


@pytest.mark.asyncio
async def test_acquisition_establishes_when_missing():
    logger = DummyLogger()
    connection = DummyConnection()
    helper = ConnectionAcquisitionHelper(logger, connection)

    redis_instance = DummyRedis()

    def redis_getter():
        return redis_instance if connection.initialized else None

    async def ensure_conn():
        connection.initialized = True
        return True

    redis = await helper.get_redis(redis_getter, ensure_conn)
    assert redis is redis_instance
    assert connection.initialized


@pytest.mark.asyncio
async def test_acquisition_fails_when_ensure_returns_false():
    logger = DummyLogger()
    connection = DummyConnection()
    helper = ConnectionAcquisitionHelper(logger, connection)

    async def ensure_conn():
        return False

    with pytest.raises(TradeStoreError):
        await helper.get_redis(lambda: None, ensure_conn)
