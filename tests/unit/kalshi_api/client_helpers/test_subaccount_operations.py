"""Tests for kalshi_api subaccount_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.subaccount_operations import (
    SubaccountOperations,
    _build_pagination_params,
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"ok": True})
    return client


@pytest.fixture
def sub_ops(mock_client):
    return SubaccountOperations(mock_client)


@pytest.mark.asyncio
async def test_create_subaccount(sub_ops, mock_client):
    result = await sub_ops.create_subaccount(name="test-sub")
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"] == {"name": "test-sub"}


@pytest.mark.asyncio
async def test_create_subaccount_empty_name(sub_ops):
    with pytest.raises(ValueError, match="name"):
        await sub_ops.create_subaccount(name="")


@pytest.mark.asyncio
async def test_get_subaccount_balances(sub_ops, mock_client):
    await sub_ops.get_subaccount_balances()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/portfolio/subaccounts/balances"


@pytest.mark.asyncio
async def test_transfer_between_subaccounts(sub_ops, mock_client):
    await sub_ops.transfer_between_subaccounts(from_subaccount="A", to_subaccount="B", amount_cents=500)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"] == {"from": "A", "to": "B", "amount": 500}


@pytest.mark.asyncio
async def test_transfer_empty_from(sub_ops):
    with pytest.raises(ValueError, match="Source"):
        await sub_ops.transfer_between_subaccounts(from_subaccount="", to_subaccount="B", amount_cents=500)


@pytest.mark.asyncio
async def test_transfer_empty_to(sub_ops):
    with pytest.raises(ValueError, match="Destination"):
        await sub_ops.transfer_between_subaccounts(from_subaccount="A", to_subaccount="", amount_cents=500)


@pytest.mark.asyncio
async def test_transfer_negative_amount(sub_ops):
    with pytest.raises(ValueError, match="positive"):
        await sub_ops.transfer_between_subaccounts(from_subaccount="A", to_subaccount="B", amount_cents=-1)


@pytest.mark.asyncio
async def test_get_transfer_history_no_params(sub_ops, mock_client):
    await sub_ops.get_transfer_history()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_transfer_history_with_pagination(sub_ops, mock_client):
    await sub_ops.get_transfer_history(cursor="c", limit=10)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"cursor": "c", "limit": 10}


@pytest.mark.asyncio
async def test_get_netting_settings(sub_ops, mock_client):
    await sub_ops.get_netting_settings()
    call_kwargs = mock_client.api_request.call_args[1]
    assert "netting" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_update_netting_settings(sub_ops, mock_client):
    await sub_ops.update_netting_settings(enabled=True)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["method"] == "PUT"
    assert call_kwargs["json"] == {"enabled": True}


def test_build_pagination_params_empty():
    assert _build_pagination_params(None, None) == {}


def test_build_pagination_params_full():
    result = _build_pagination_params("cur", 25)
    assert result == {"cursor": "cur", "limit": 25}
