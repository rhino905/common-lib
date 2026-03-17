"""Tests for kalshi_api event_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.event_operations import (
    EventOperations,
    ExchangeInfoOperations,
    _build_events_params,
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"ok": True})
    return client


@pytest.mark.asyncio
async def test_list_events_no_params(mock_client):
    ops = EventOperations(mock_client)
    result = await ops.list_events()
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_list_events_with_filters(mock_client):
    ops = EventOperations(mock_client)
    await ops.list_events(series_ticker="S1", status="open", with_nested_markets=True, cursor="c", limit=5)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {
        "series_ticker": "S1",
        "status": "open",
        "with_nested_markets": True,
        "cursor": "c",
        "limit": 5,
    }


@pytest.mark.asyncio
async def test_get_event_metadata(mock_client):
    ops = EventOperations(mock_client)
    await ops.get_event_metadata("EVT-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "EVT-1/metadata" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_event_metadata_empty_ticker(mock_client):
    ops = EventOperations(mock_client)
    with pytest.raises(ValueError, match="Event ticker"):
        await ops.get_event_metadata("")


@pytest.mark.asyncio
async def test_get_multivariate_events_no_params(mock_client):
    ops = EventOperations(mock_client)
    await ops.get_multivariate_events()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_multivariate_events_with_pagination(mock_client):
    ops = EventOperations(mock_client)
    await ops.get_multivariate_events(cursor="c2", limit=20)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"cursor": "c2", "limit": 20}


@pytest.mark.asyncio
async def test_get_exchange_schedule(mock_client):
    ops = ExchangeInfoOperations(mock_client)
    result = await ops.get_exchange_schedule()
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/exchange/schedule"


@pytest.mark.asyncio
async def test_get_exchange_announcements_no_params(mock_client):
    ops = ExchangeInfoOperations(mock_client)
    await ops.get_exchange_announcements()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_exchange_announcements_with_params(mock_client):
    ops = ExchangeInfoOperations(mock_client)
    await ops.get_exchange_announcements(cursor="c", limit=10)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"cursor": "c", "limit": 10}


@pytest.mark.asyncio
async def test_get_user_data_timestamp(mock_client):
    ops = ExchangeInfoOperations(mock_client)
    await ops.get_user_data_timestamp()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/exchange/user_data_timestamp"


def test_build_events_params_empty():
    assert _build_events_params(None, None, False, None, None) == {}


def test_build_events_params_full():
    result = _build_events_params("S1", "open", True, "c", 5)
    assert result == {
        "series_ticker": "S1",
        "status": "open",
        "with_nested_markets": True,
        "cursor": "c",
        "limit": 5,
    }


def test_build_events_params_nested_markets_false():
    result = _build_events_params(None, None, False, None, None)
    assert "with_nested_markets" not in result
