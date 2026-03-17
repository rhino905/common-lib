"""Tests for TradeStore connection acquisition helper."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.redis_protocol.trade_store.errors import TradeStoreError
from common.redis_protocol.trade_store.store_helpers.connection_manager_helpers import (
    acquisition,
)


class DummyConnectionManager:
    def __init__(self, initialized: bool = True):
        self.initialized = initialized


@pytest.mark.asyncio
async def test_get_redis_returns_existing_client():
    manager = DummyConnectionManager()
    helper = acquisition.ConnectionAcquisitionHelper(logger=MagicMock(), connection_manager=manager)
    redis_client = object()

    getter = lambda: redis_client
    ensure = AsyncMock(return_value=True)

    result = await helper.get_redis(getter, ensure)

    assert result is redis_client
    ensure.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_redis_establishes_connection_when_missing():
    manager = DummyConnectionManager(initialized=False)
    helper = acquisition.ConnectionAcquisitionHelper(logger=MagicMock(), connection_manager=manager)
    redis_state = {"client": None}

    def getter():
        return redis_state["client"]

    async def ensure_func():
        redis_state["client"] = object()
        return True

    ensure = AsyncMock(side_effect=ensure_func)

    result = await helper.get_redis(getter, ensure)
    assert result is redis_state["client"]
    ensure.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_redis_raises_when_ensure_fails():
    manager = DummyConnectionManager()
    helper = acquisition.ConnectionAcquisitionHelper(logger=MagicMock(), connection_manager=manager)

    getter = lambda: None
    ensure = AsyncMock(return_value=False)

    with pytest.raises(TradeStoreError):
        await helper.get_redis(getter, ensure)
