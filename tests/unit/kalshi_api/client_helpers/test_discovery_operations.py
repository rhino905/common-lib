"""Tests for kalshi_api discovery_operations."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from common.kalshi_api.client_helpers.discovery_operations import (
    ApiKeyOperations,
    CollectionOperations,
    DiscoveryOperations,
    FcmOperations,
    _build_discovery_params,
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.api_request = AsyncMock(return_value={"ok": True})
    return client


@pytest.fixture
def disc_ops(mock_client):
    return DiscoveryOperations(mock_client)


@pytest.mark.asyncio
async def test_get_account_limits(disc_ops, mock_client):
    result = await disc_ops.get_account_limits()
    assert result == {"ok": True}
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/account/limits"


@pytest.mark.asyncio
async def test_get_fee_changes(disc_ops, mock_client):
    await disc_ops.get_fee_changes()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/series/fee_changes"


@pytest.mark.asyncio
async def test_get_incentive_programs_no_params(disc_ops, mock_client):
    await disc_ops.get_incentive_programs()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_incentive_programs_with_params(disc_ops, mock_client):
    await disc_ops.get_incentive_programs(status="active", program_type="volume")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"status": "active", "type": "volume"}


@pytest.mark.asyncio
async def test_get_milestones_no_params(disc_ops, mock_client):
    await disc_ops.get_milestones()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_milestones_with_params(disc_ops, mock_client):
    await disc_ops.get_milestones(category="sports", cursor="c", limit=10)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"category": "sports", "cursor": "c", "limit": 10}


@pytest.mark.asyncio
async def test_get_milestone(disc_ops, mock_client):
    await disc_ops.get_milestone("ms-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "ms-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_milestone_empty_id(disc_ops):
    with pytest.raises(ValueError, match="Milestone ID"):
        await disc_ops.get_milestone("")


@pytest.mark.asyncio
async def test_get_live_data(disc_ops, mock_client):
    await disc_ops.get_live_data(data_type="weather", milestone_id="ms-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "weather/milestone/ms-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_live_data_empty_type(disc_ops):
    with pytest.raises(ValueError, match="Data type"):
        await disc_ops.get_live_data(data_type="", milestone_id="ms-1")


@pytest.mark.asyncio
async def test_get_live_data_empty_milestone(disc_ops):
    with pytest.raises(ValueError, match="Milestone ID"):
        await disc_ops.get_live_data(data_type="weather", milestone_id="")


@pytest.mark.asyncio
async def test_get_live_data_batch(disc_ops, mock_client):
    await disc_ops.get_live_data_batch(milestone_ids=["ms-1", "ms-2"])
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"milestone_ids": "ms-1,ms-2"}


@pytest.mark.asyncio
async def test_get_live_data_batch_empty(disc_ops):
    with pytest.raises(ValueError, match="At least one"):
        await disc_ops.get_live_data_batch(milestone_ids=[])


@pytest.mark.asyncio
async def test_get_live_data_batch_exceeds_limit(disc_ops):
    with pytest.raises(ValueError, match="exceeds maximum"):
        await disc_ops.get_live_data_batch(milestone_ids=[f"ms-{i}" for i in range(101)])


@pytest.mark.asyncio
async def test_get_structured_targets_no_params(disc_ops, mock_client):
    await disc_ops.get_structured_targets()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_structured_targets_with_params(disc_ops, mock_client):
    await disc_ops.get_structured_targets(target_type="over_under", competition="nba")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"type": "over_under", "competition": "nba"}


@pytest.mark.asyncio
async def test_search_filters_by_sport(disc_ops, mock_client):
    await disc_ops.search_filters_by_sport()
    call_kwargs = mock_client.api_request.call_args[1]
    assert "filters_by_sport" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_search_tags_by_categories(disc_ops, mock_client):
    await disc_ops.search_tags_by_categories()
    call_kwargs = mock_client.api_request.call_args[1]
    assert "tags_by_categories" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_multivariate_collections_no_params(disc_ops, mock_client):
    await disc_ops.get_multivariate_collections()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_multivariate_collections_with_params(disc_ops, mock_client):
    await disc_ops.get_multivariate_collections(status="active", series_ticker="S1", cursor="c", limit=5)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"status": "active", "series_ticker": "S1", "cursor": "c", "limit": 5}


@pytest.mark.asyncio
async def test_get_multivariate_collection(disc_ops, mock_client):
    await disc_ops.get_multivariate_collection("COL-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "COL-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_multivariate_collection_empty(disc_ops):
    with pytest.raises(ValueError, match="Collection ticker"):
        await disc_ops.get_multivariate_collection("")


# ApiKeyOperations tests


@pytest.mark.asyncio
async def test_list_api_keys(mock_client):
    ops = ApiKeyOperations(mock_client)
    result = await ops.list_api_keys()
    assert result == {"ok": True}


@pytest.mark.asyncio
async def test_create_api_key(mock_client):
    ops = ApiKeyOperations(mock_client)
    await ops.create_api_key(public_key="RSA_KEY")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["json"] == {"public_key": "RSA_KEY"}


@pytest.mark.asyncio
async def test_create_api_key_empty(mock_client):
    ops = ApiKeyOperations(mock_client)
    with pytest.raises(ValueError, match="Public key"):
        await ops.create_api_key(public_key="")


@pytest.mark.asyncio
async def test_generate_api_key(mock_client):
    ops = ApiKeyOperations(mock_client)
    await ops.generate_api_key()
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["path"] == "/trade-api/v2/api_keys/generate"


@pytest.mark.asyncio
async def test_delete_api_key(mock_client):
    ops = ApiKeyOperations(mock_client)
    await ops.delete_api_key("key-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "key-1" in call_kwargs["path"]
    assert call_kwargs["method"] == "DELETE"


@pytest.mark.asyncio
async def test_delete_api_key_empty(mock_client):
    ops = ApiKeyOperations(mock_client)
    with pytest.raises(ValueError, match="API key ID"):
        await ops.delete_api_key("")


# CollectionOperations tests


@pytest.mark.asyncio
async def test_get_structured_target(mock_client):
    ops = CollectionOperations(mock_client)
    await ops.get_structured_target("st-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert "st-1" in call_kwargs["path"]


@pytest.mark.asyncio
async def test_get_structured_target_empty(mock_client):
    ops = CollectionOperations(mock_client)
    with pytest.raises(ValueError, match="Structured target ID"):
        await ops.get_structured_target("")


@pytest.mark.asyncio
async def test_create_collection_market(mock_client):
    ops = CollectionOperations(mock_client)
    await ops.create_collection_market("COL-1", market_params={"param": "val"})
    call_kwargs = mock_client.api_request.call_args[1]
    assert "COL-1" in call_kwargs["path"]
    assert call_kwargs["json"] == {"param": "val"}


@pytest.mark.asyncio
async def test_create_collection_market_empty(mock_client):
    ops = CollectionOperations(mock_client)
    with pytest.raises(ValueError, match="Collection ticker"):
        await ops.create_collection_market("", market_params={})


@pytest.mark.asyncio
async def test_lookup_collection_tickers(mock_client):
    ops = CollectionOperations(mock_client)
    await ops.lookup_collection_tickers("COL-1", lookup_params={"key": "val"})
    call_kwargs = mock_client.api_request.call_args[1]
    assert "COL-1/lookup" in call_kwargs["path"]
    assert call_kwargs["method"] == "PUT"


@pytest.mark.asyncio
async def test_lookup_collection_tickers_empty(mock_client):
    ops = CollectionOperations(mock_client)
    with pytest.raises(ValueError, match="Collection ticker"):
        await ops.lookup_collection_tickers("", lookup_params={})


@pytest.mark.asyncio
async def test_get_collection_lookup_history(mock_client):
    ops = CollectionOperations(mock_client)
    await ops.get_collection_lookup_history("COL-1", lookback=60)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"lookback": 60}


@pytest.mark.asyncio
async def test_get_collection_lookup_history_no_lookback(mock_client):
    ops = CollectionOperations(mock_client)
    await ops.get_collection_lookup_history("COL-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {}


@pytest.mark.asyncio
async def test_get_collection_lookup_history_empty(mock_client):
    ops = CollectionOperations(mock_client)
    with pytest.raises(ValueError, match="Collection ticker"):
        await ops.get_collection_lookup_history("")


# FcmOperations tests


@pytest.mark.asyncio
async def test_get_fcm_orders(mock_client):
    ops = FcmOperations(mock_client)
    await ops.get_fcm_orders(subtrader_id="sub-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"subtrader_id": "sub-1"}


@pytest.mark.asyncio
async def test_get_fcm_orders_with_pagination(mock_client):
    ops = FcmOperations(mock_client)
    await ops.get_fcm_orders(subtrader_id="sub-1", cursor="c", limit=10)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"subtrader_id": "sub-1", "cursor": "c", "limit": 10}


@pytest.mark.asyncio
async def test_get_fcm_orders_empty_id(mock_client):
    ops = FcmOperations(mock_client)
    with pytest.raises(ValueError, match="Subtrader ID"):
        await ops.get_fcm_orders(subtrader_id="")


@pytest.mark.asyncio
async def test_get_fcm_positions(mock_client):
    ops = FcmOperations(mock_client)
    await ops.get_fcm_positions(subtrader_id="sub-1")
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"subtrader_id": "sub-1"}


@pytest.mark.asyncio
async def test_get_fcm_positions_with_pagination(mock_client):
    ops = FcmOperations(mock_client)
    await ops.get_fcm_positions(subtrader_id="sub-1", cursor="c", limit=5)
    call_kwargs = mock_client.api_request.call_args[1]
    assert call_kwargs["params"] == {"subtrader_id": "sub-1", "cursor": "c", "limit": 5}


@pytest.mark.asyncio
async def test_get_fcm_positions_empty_id(mock_client):
    ops = FcmOperations(mock_client)
    with pytest.raises(ValueError, match="Subtrader ID"):
        await ops.get_fcm_positions(subtrader_id="")


# _build_discovery_params tests


def test_build_discovery_params_empty():
    assert _build_discovery_params() == {}


def test_build_discovery_params_full():
    result = _build_discovery_params(category="sports", cursor="c", limit=10, status="active")
    assert result == {"category": "sports", "cursor": "c", "limit": 10, "status": "active"}


def test_build_discovery_params_none_values():
    result = _build_discovery_params(category=None, limit=None)
    assert result == {}
