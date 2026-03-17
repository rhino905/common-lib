"""Tests for kalshi_api fills_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.fills_operations import FillsOperations


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"fills": []})
    return client


@pytest.fixture
def fills_ops(mock_client):
    return FillsOperations(mock_client)


@pytest.mark.asyncio
async def test_get_all_fills_no_params(fills_ops, mock_client):
    result = await fills_ops.get_all_fills()

    mock_client.api_request.assert_called_once_with(
        method="GET",
        path="/trade-api/v2/portfolio/fills",
        params={},
        operation_name="get_all_fills",
    )
    assert result == {"fills": []}


@pytest.mark.asyncio
async def test_get_all_fills_with_params(fills_ops, mock_client):
    await fills_ops.get_all_fills(
        min_ts=1000,
        max_ts=2000,
        ticker="ABC",
        cursor="cursor123",
    )

    mock_client.api_request.assert_called_once()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {
        "min_ts": 1000,
        "max_ts": 2000,
        "ticker": "ABC",
        "cursor": "cursor123",
    }


def test_build_params_empty():
    params = FillsOperations._build_params(None, None, None, None)
    assert params == {}


def test_build_params_all_values():
    params = FillsOperations._build_params(
        min_ts=100,
        max_ts=200,
        ticker="XYZ",
        cursor="abc",
    )

    assert params == {
        "min_ts": 100,
        "max_ts": 200,
        "ticker": "XYZ",
        "cursor": "abc",
    }


def test_build_params_partial():
    params = FillsOperations._build_params(
        min_ts=100,
        max_ts=None,
        ticker="",
        cursor=None,
    )

    assert params == {"min_ts": 100}


# MarketStatusOperations tests

from common.kalshi_api.client_helpers.fills_operations import (
    MarketStatusOperations,
    OrderListOperations,
    _build_order_list_params,
)


@pytest.mark.asyncio
async def test_get_exchange_status():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"exchange_active": True, "trading_active": True})
    ops = MarketStatusOperations(client)
    result = await ops.get_exchange_status()
    assert result["exchange_active"] is True
    assert result["trading_active"] is True


@pytest.mark.asyncio
async def test_is_market_open_true():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"exchange_active": True, "trading_active": True})
    ops = MarketStatusOperations(client)
    assert await ops.is_market_open() is True


@pytest.mark.asyncio
async def test_is_market_open_false_exchange_inactive():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"exchange_active": False, "trading_active": True})
    ops = MarketStatusOperations(client)
    assert await ops.is_market_open() is False


@pytest.mark.asyncio
async def test_is_market_open_false_trading_inactive():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"exchange_active": True, "trading_active": False})
    ops = MarketStatusOperations(client)
    assert await ops.is_market_open() is False


# OrderListOperations tests


@pytest.mark.asyncio
async def test_list_orders_no_params():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"orders": []})
    ops = OrderListOperations(client)
    result = await ops.list_orders()
    assert result == {"orders": []}
    call_kwargs = client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_list_orders_with_params():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"orders": []})
    ops = OrderListOperations(client)
    await ops.list_orders(ticker="T1", event_ticker="E1", status="open", cursor="c", limit=5, min_ts=100, max_ts=200)
    call_kwargs = client.api_request.call_args[1]
    assert call_kwargs["params"] == {
        "ticker": "T1",
        "event_ticker": "E1",
        "status": "open",
        "cursor": "c",
        "limit": 5,
        "min_ts": 100,
        "max_ts": 200,
    }


# _build_order_list_params tests


def test_build_order_list_params_empty():
    assert _build_order_list_params() == {}


def test_build_order_list_params_full():
    result = _build_order_list_params(ticker="T1", limit=10, min_ts=100, max_ts=200, status="open")
    assert result == {"ticker": "T1", "limit": 10, "min_ts": 100, "max_ts": 200, "status": "open"}


def test_build_order_list_params_none_values():
    result = _build_order_list_params(ticker=None, limit=None, min_ts=None)
    assert result == {}
