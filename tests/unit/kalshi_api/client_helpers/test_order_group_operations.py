"""Tests for kalshi_api order_group_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.order_group_operations import OrderGroupOperations


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"ok": True})
    return client


@pytest.fixture
def group_ops(mock_client):
    return OrderGroupOperations(mock_client)


@pytest.mark.asyncio
async def test_create_order_group(group_ops, mock_client):
    result = await group_ops.create_order_group(market_tickers=["T1", "T2"], contracts_limit=10)
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"] == {"market_tickers": ["T1", "T2"], "contracts_limit": 10, "type": "market_group"}


@pytest.mark.asyncio
async def test_create_order_group_custom_type(group_ops, mock_client):
    await group_ops.create_order_group(market_tickers=["T1"], contracts_limit=5, group_type="custom")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"]["type"] == "custom"


@pytest.mark.asyncio
async def test_create_order_group_empty_tickers(group_ops):
    with pytest.raises(ValueError, match="At least one"):
        await group_ops.create_order_group(market_tickers=[], contracts_limit=10)


@pytest.mark.asyncio
async def test_create_order_group_negative_limit(group_ops):
    with pytest.raises(ValueError, match="positive"):
        await group_ops.create_order_group(market_tickers=["T1"], contracts_limit=-1)


@pytest.mark.asyncio
async def test_create_order_group_zero_limit(group_ops):
    with pytest.raises(ValueError, match="positive"):
        await group_ops.create_order_group(market_tickers=["T1"], contracts_limit=0)


@pytest.mark.asyncio
async def test_list_order_groups(group_ops, mock_client):
    result = await group_ops.list_order_groups()
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/portfolio/order_groups"


@pytest.mark.asyncio
async def test_get_order_group(group_ops, mock_client):
    await group_ops.get_order_group("grp-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "grp-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_order_group_empty_id(group_ops):
    with pytest.raises(ValueError, match="Order group ID"):
        await group_ops.get_order_group("")


@pytest.mark.asyncio
async def test_delete_order_group(group_ops, mock_client):
    await group_ops.delete_order_group("grp-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["method"] == "DELETE"
    assert "grp-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_delete_order_group_empty_id(group_ops):
    with pytest.raises(ValueError, match="Order group ID"):
        await group_ops.delete_order_group("")


@pytest.mark.asyncio
async def test_update_order_group_limit(group_ops, mock_client):
    await group_ops.update_order_group_limit("grp-1", contracts_limit=20)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["method"] == "PUT"
    assert call_kwargs["json"] == {"contracts_limit": 20}


@pytest.mark.asyncio
async def test_update_order_group_limit_empty_id(group_ops):
    with pytest.raises(ValueError, match="Order group ID"):
        await group_ops.update_order_group_limit("", contracts_limit=20)


@pytest.mark.asyncio
async def test_update_order_group_limit_negative(group_ops):
    with pytest.raises(ValueError, match="positive"):
        await group_ops.update_order_group_limit("grp-1", contracts_limit=-5)


@pytest.mark.asyncio
async def test_trigger_order_group(group_ops, mock_client):
    await group_ops.trigger_order_group("grp-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "grp-1/trigger" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_trigger_order_group_empty_id(group_ops):
    with pytest.raises(ValueError, match="Order group ID"):
        await group_ops.trigger_order_group("")


@pytest.mark.asyncio
async def test_reset_order_group(group_ops, mock_client):
    await group_ops.reset_order_group("grp-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "grp-1/reset" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_reset_order_group_empty_id(group_ops):
    with pytest.raises(ValueError, match="Order group ID"):
        await group_ops.reset_order_group("")
