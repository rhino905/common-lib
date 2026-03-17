"""Tests for kalshi_api settlements_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.settlements_operations import (
    MarketDataOperations,
    SettlementsOperations,
    _build_public_trades_params,
    _build_settlements_params,
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"data": []})
    return client


@pytest.mark.asyncio
async def test_get_settlements_no_params(mock_client):
    ops = SettlementsOperations(mock_client)
    result = await ops.get_settlements()
    assert result == {"data": []}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_settlements_with_params(mock_client):
    ops = SettlementsOperations(mock_client)
    await ops.get_settlements(cursor="c", limit=5, ticker="T1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"cursor": "c", "limit": 5, "ticker": "T1"}


@pytest.mark.asyncio
async def test_get_total_resting_order_value(mock_client):
    ops = SettlementsOperations(mock_client)
    await ops.get_total_resting_order_value()
    call_kwargs = mock_client.api_request.call_args[1]
    assert "total_resting_order_value" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_market(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_market("MKT-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "MKT-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_market_empty_ticker(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Market ticker"):
        await ops.get_market("")


@pytest.mark.asyncio
async def test_get_public_trades_no_params(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_public_trades()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_public_trades_with_params(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_public_trades(ticker="T1", cursor="c", limit=5, min_ts=100, max_ts=200)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"ticker": "T1", "cursor": "c", "limit": 5, "min_ts": 100, "max_ts": 200}


@pytest.mark.asyncio
async def test_get_candlesticks(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_candlesticks(series_ticker="S1", market_ticker="M1", period_interval=60)
    call_kwargs = mock_client.api_request.call_args[1]
    assert "S1/markets/M1/candlesticks" in call_kwargs["path"]
    assert call_kwargs["params"] == {"period_interval": 60}


@pytest.mark.asyncio
async def test_get_candlesticks_empty_series(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Series ticker"):
        await ops.get_candlesticks(series_ticker="", market_ticker="M1", period_interval=60)


@pytest.mark.asyncio
async def test_get_candlesticks_empty_market(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Market ticker"):
        await ops.get_candlesticks(series_ticker="S1", market_ticker="", period_interval=60)


@pytest.mark.asyncio
async def test_get_candlesticks_batch(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_candlesticks_batch(tickers=["T1", "T2"], period_interval=60)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"tickers": "T1,T2", "period_interval": 60}


@pytest.mark.asyncio
async def test_get_candlesticks_batch_empty(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="At least one"):
        await ops.get_candlesticks_batch(tickers=[], period_interval=60)


@pytest.mark.asyncio
async def test_get_candlesticks_batch_exceeds_limit(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="exceeds maximum"):
        await ops.get_candlesticks_batch(tickers=[f"T{i}" for i in range(101)], period_interval=60)


@pytest.mark.asyncio
async def test_get_event_candlesticks(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_event_candlesticks(series_ticker="S1", event_ticker="E1", period_interval=60)
    call_kwargs = mock_client.api_request.call_args[1]
    assert "S1/events/E1/candlesticks" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_event_candlesticks_empty_series(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Series ticker"):
        await ops.get_event_candlesticks(series_ticker="", event_ticker="E1", period_interval=60)


@pytest.mark.asyncio
async def test_get_event_candlesticks_empty_event(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Event ticker"):
        await ops.get_event_candlesticks(series_ticker="S1", event_ticker="", period_interval=60)


@pytest.mark.asyncio
async def test_get_forecast_percentile_history(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_forecast_percentile_history(series_ticker="S1", event_ticker="E1", interval=60)
    call_kwargs = mock_client.api_request.call_args[1]
    assert "forecast_percentile_history" in call_kwargs["path"]
    assert call_kwargs["params"] == {"interval": 60}


@pytest.mark.asyncio
async def test_get_forecast_percentile_history_no_interval(mock_client):
    ops = MarketDataOperations(mock_client)
    await ops.get_forecast_percentile_history(series_ticker="S1", event_ticker="E1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_forecast_percentile_history_empty_series(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Series ticker"):
        await ops.get_forecast_percentile_history(series_ticker="", event_ticker="E1")


@pytest.mark.asyncio
async def test_get_forecast_percentile_history_empty_event(mock_client):
    ops = MarketDataOperations(mock_client)
    with pytest.raises(ValueError, match="Event ticker"):
        await ops.get_forecast_percentile_history(series_ticker="S1", event_ticker="")


def test_build_settlements_params_empty():
    assert _build_settlements_params(None, None, None) == {}


def test_build_settlements_params_full():
    result = _build_settlements_params("cur", 10, "T1")
    assert result == {"cursor": "cur", "limit": 10, "ticker": "T1"}


def test_build_public_trades_params_empty():
    assert _build_public_trades_params(None, None, None, None, None) == {}


def test_build_public_trades_params_full():
    result = _build_public_trades_params("T1", "cur", 5, 100, 200)
    assert result == {"ticker": "T1", "cursor": "cur", "limit": 5, "min_ts": 100, "max_ts": 200}
