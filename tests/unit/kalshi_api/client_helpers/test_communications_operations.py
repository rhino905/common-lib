"""Tests for kalshi_api communications_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.communications_operations import (
    CommunicationsOperations,
    _build_comms_pagination_params,
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"ok": True})
    return client


@pytest.fixture
def comms_ops(mock_client):
    return CommunicationsOperations(mock_client)


@pytest.mark.asyncio
async def test_get_communications_id(comms_ops, mock_client):
    result = await comms_ops.get_communications_id()
    assert result == {"ok": True}
    mock_client.api_request.assert_called_once_with(
        method="GET",
        path="/trade-api/v2/communications/id",
        operation_name="get_communications_id",
    )


@pytest.mark.asyncio
async def test_create_rfq(comms_ops, mock_client):
    result = await comms_ops.create_rfq(market_ticker="ABC", side="yes", count=10)
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"] == {"market_ticker": "ABC", "side": "yes", "count": 10}


@pytest.mark.asyncio
async def test_create_rfq_empty_ticker(comms_ops):
    with pytest.raises(ValueError, match="Market ticker"):
        await comms_ops.create_rfq(market_ticker="", side="yes", count=10)


@pytest.mark.asyncio
async def test_create_rfq_empty_side(comms_ops):
    with pytest.raises(ValueError, match="Side"):
        await comms_ops.create_rfq(market_ticker="ABC", side="", count=10)


@pytest.mark.asyncio
async def test_create_rfq_negative_count(comms_ops):
    with pytest.raises(ValueError, match="positive"):
        await comms_ops.create_rfq(market_ticker="ABC", side="yes", count=-1)


@pytest.mark.asyncio
async def test_list_rfqs(comms_ops, mock_client):
    await comms_ops.list_rfqs()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_list_rfqs_with_pagination(comms_ops, mock_client):
    await comms_ops.list_rfqs(cursor="cur1", limit=5)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"cursor": "cur1", "limit": 5}


@pytest.mark.asyncio
async def test_get_rfq(comms_ops, mock_client):
    await comms_ops.get_rfq("rfq-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "rfq-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_rfq_empty_id(comms_ops):
    with pytest.raises(ValueError, match="RFQ ID"):
        await comms_ops.get_rfq("")


@pytest.mark.asyncio
async def test_delete_rfq(comms_ops, mock_client):
    await comms_ops.delete_rfq("rfq-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["method"] == "DELETE"
    assert "rfq-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_delete_rfq_empty_id(comms_ops):
    with pytest.raises(ValueError, match="RFQ ID"):
        await comms_ops.delete_rfq("")


@pytest.mark.asyncio
async def test_create_quote(comms_ops, mock_client):
    await comms_ops.create_quote(rfq_id="rfq-1", price_cents=50, count=5, side="yes")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"] == {"rfq_id": "rfq-1", "price": 50, "count": 5, "side": "yes"}


@pytest.mark.asyncio
async def test_create_quote_empty_rfq_id(comms_ops):
    with pytest.raises(ValueError, match="RFQ ID"):
        await comms_ops.create_quote(rfq_id="", price_cents=50, count=5, side="yes")


@pytest.mark.asyncio
async def test_create_quote_negative_count(comms_ops):
    with pytest.raises(ValueError, match="positive"):
        await comms_ops.create_quote(rfq_id="rfq-1", price_cents=50, count=0, side="yes")


@pytest.mark.asyncio
async def test_accept_quote(comms_ops, mock_client):
    await comms_ops.accept_quote("quote-1", side="yes")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["method"] == "PUT"
    assert "quote-1/accept" in call_kwargs["path"]
    assert call_kwargs["json"] == {"side": "yes"}


@pytest.mark.asyncio
async def test_accept_quote_empty_id(comms_ops):
    with pytest.raises(ValueError, match="Quote ID"):
        await comms_ops.accept_quote("", side="yes")


@pytest.mark.asyncio
async def test_accept_quote_empty_side(comms_ops):
    with pytest.raises(ValueError, match="Side"):
        await comms_ops.accept_quote("quote-1", side="")


@pytest.mark.asyncio
async def test_confirm_quote(comms_ops, mock_client):
    await comms_ops.confirm_quote("quote-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "quote-1/confirm" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_confirm_quote_empty_id(comms_ops):
    with pytest.raises(ValueError, match="Quote ID"):
        await comms_ops.confirm_quote("")


@pytest.mark.asyncio
async def test_delete_quote(comms_ops, mock_client):
    await comms_ops.delete_quote("quote-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["method"] == "DELETE"


@pytest.mark.asyncio
async def test_delete_quote_empty_id(comms_ops):
    with pytest.raises(ValueError, match="Quote ID"):
        await comms_ops.delete_quote("")


@pytest.mark.asyncio
async def test_list_quotes(comms_ops, mock_client):
    await comms_ops.list_quotes()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_list_quotes_with_pagination(comms_ops, mock_client):
    await comms_ops.list_quotes(cursor="c", limit=10)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"cursor": "c", "limit": 10}


@pytest.mark.asyncio
async def test_get_quote(comms_ops, mock_client):
    await comms_ops.get_quote("quote-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "quote-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_quote_empty_id(comms_ops):
    with pytest.raises(ValueError, match="Quote ID"):
        await comms_ops.get_quote("")


def test_build_comms_pagination_params_empty():
    assert _build_comms_pagination_params(None, None) == {}


def test_build_comms_pagination_params_full():
    result = _build_comms_pagination_params("cur", 25)
    assert result == {"cursor": "cur", "limit": 25}


def test_build_comms_pagination_params_cursor_only():
    result = _build_comms_pagination_params("cur", None)
    assert result == {"cursor": "cur"}


def test_build_comms_pagination_params_limit_only():
    result = _build_comms_pagination_params(None, 10)
    assert result == {"limit": 10}
