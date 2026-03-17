"""Tests for kalshi_api historical_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.historical_operations import (
    HistoricalOperations,
    _build_historical_params,
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"data": []})
    return client


@pytest.fixture
def hist_ops(mock_client):
    return HistoricalOperations(mock_client)


@pytest.mark.asyncio
async def test_get_cutoff(hist_ops, mock_client):
    result = await hist_ops.get_cutoff()
    assert result == {"data": []}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/historical/cutoff"


@pytest.mark.asyncio
async def test_get_historical_markets_no_params(hist_ops, mock_client):
    await hist_ops.get_historical_markets()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_historical_markets_with_filters(hist_ops, mock_client):
    await hist_ops.get_historical_markets(ticker="T1", event_ticker="E1", cursor="c", limit=10)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"ticker": "T1", "event_ticker": "E1", "cursor": "c", "limit": 10}


@pytest.mark.asyncio
async def test_get_historical_market(hist_ops, mock_client):
    await hist_ops.get_historical_market("MKT-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "MKT-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_historical_market_empty_ticker(hist_ops):
    with pytest.raises(ValueError, match="Market ticker"):
        await hist_ops.get_historical_market("")


@pytest.mark.asyncio
async def test_get_historical_trades(hist_ops, mock_client):
    await hist_ops.get_historical_trades(ticker="T1", min_ts=100, max_ts=200, limit=5)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"ticker": "T1", "min_ts": 100, "max_ts": 200, "limit": 5}


@pytest.mark.asyncio
async def test_get_historical_fills(hist_ops, mock_client):
    await hist_ops.get_historical_fills(ticker="T1", cursor="c")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"ticker": "T1", "cursor": "c"}


@pytest.mark.asyncio
async def test_get_historical_orders(hist_ops, mock_client):
    await hist_ops.get_historical_orders(ticker="T1", limit=20)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"ticker": "T1", "limit": 20}


@pytest.mark.asyncio
async def test_get_historical_market_candlesticks(hist_ops, mock_client):
    await hist_ops.get_historical_market_candlesticks("MKT-1", series_ticker="S1", period_interval=60)
    call_kwargs = mock_client.api_request.call_args[1]
    assert "MKT-1/candlesticks" in call_kwargs["path"]
    assert call_kwargs["params"] == {"series_ticker": "S1", "period_interval": 60}


@pytest.mark.asyncio
async def test_get_historical_market_candlesticks_empty_ticker(hist_ops):
    with pytest.raises(ValueError, match="Market ticker"):
        await hist_ops.get_historical_market_candlesticks("", series_ticker="S1", period_interval=60)


@pytest.mark.asyncio
async def test_get_historical_market_candlesticks_empty_series(hist_ops):
    with pytest.raises(ValueError, match="Series ticker"):
        await hist_ops.get_historical_market_candlesticks("MKT-1", series_ticker="", period_interval=60)


def test_build_historical_params_empty():
    assert _build_historical_params() == {}


def test_build_historical_params_full():
    result = _build_historical_params(ticker="T", limit=10, min_ts=100, max_ts=200, cursor="c")
    assert result == {"ticker": "T", "limit": 10, "min_ts": 100, "max_ts": 200, "cursor": "c"}


def test_build_historical_params_none_values():
    result = _build_historical_params(ticker=None, limit=None)
    assert result == {}
