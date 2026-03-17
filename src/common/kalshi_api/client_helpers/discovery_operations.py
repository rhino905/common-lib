"""Discovery, search, and miscellaneous API operations."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

_MAX_BATCH_SIZE = 100


class DiscoveryOperations:
    """Handle discovery and miscellaneous API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_account_limits(self) -> Dict[str, Any]:
        """Get API tier limits (usage_tier, read_limit, write_limit)."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/account/limits",
            operation_name="get_account_limits",
        )

    async def get_fee_changes(self) -> Dict[str, Any]:
        """Get scheduled fee changes by series."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/series/fee_changes",
            operation_name="get_fee_changes",
        )

    async def get_incentive_programs(
        self,
        *,
        status: Optional[str] = None,
        program_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get incentive programs (liquidity/volume)."""
        params: Dict[str, Any] = {}
        if status:
            params["status"] = status
        if program_type:
            params["type"] = program_type
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/incentive_programs",
            params=params,
            operation_name="get_incentive_programs",
        )

    async def get_milestones(
        self,
        *,
        category: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """List milestones with optional filters."""
        params = _build_discovery_params(category=category, cursor=cursor, limit=limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/milestones",
            params=params,
            operation_name="get_milestones",
        )

    async def get_milestone(self, milestone_id: str) -> Dict[str, Any]:
        """Get a single milestone."""
        if not milestone_id:
            raise ValueError("Milestone ID must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/milestones/{milestone_id}",
            operation_name="get_milestone",
        )

    async def get_live_data(
        self,
        *,
        data_type: str,
        milestone_id: str,
    ) -> Dict[str, Any]:
        """Get live data for a milestone."""
        if not data_type:
            raise ValueError("Data type must be provided")
        if not milestone_id:
            raise ValueError("Milestone ID must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/live_data/{data_type}/milestone/{milestone_id}",
            operation_name="get_live_data",
        )

    async def get_live_data_batch(self, *, milestone_ids: List[str]) -> Dict[str, Any]:
        """Get live data for multiple milestones (up to 100)."""
        if not milestone_ids:
            raise ValueError("At least one milestone ID must be provided")
        if len(milestone_ids) > _MAX_BATCH_SIZE:
            raise ValueError(f"Batch size {len(milestone_ids)} exceeds maximum of {_MAX_BATCH_SIZE}")
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/live_data/batch",
            params={"milestone_ids": ",".join(milestone_ids)},
            operation_name="get_live_data_batch",
        )

    async def get_structured_targets(
        self,
        *,
        target_type: Optional[str] = None,
        competition: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List structured targets."""
        params: Dict[str, Any] = {}
        if target_type:
            params["type"] = target_type
        if competition:
            params["competition"] = competition
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/structured_targets",
            params=params,
            operation_name="get_structured_targets",
        )

    async def search_filters_by_sport(self) -> Dict[str, Any]:
        """Get sports filtering options (scopes, competitions)."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/search/filters_by_sport",
            operation_name="search_filters_by_sport",
        )

    async def search_tags_by_categories(self) -> Dict[str, Any]:
        """Get series category-to-tag mappings."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/search/tags_by_categories",
            operation_name="search_tags_by_categories",
        )

    async def get_multivariate_collections(
        self,
        *,
        status: Optional[str] = None,
        series_ticker: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """List multivariate event collections."""
        params = _build_discovery_params(
            status=status,
            series_ticker=series_ticker,
            cursor=cursor,
            limit=limit,
        )
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/multivariate_event_collections",
            params=params,
            operation_name="get_multivariate_collections",
        )

    async def get_multivariate_collection(self, collection_ticker: str) -> Dict[str, Any]:
        """Get a single multivariate event collection."""
        if not collection_ticker:
            raise ValueError("Collection ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/multivariate_event_collections/{collection_ticker}",
            operation_name="get_multivariate_collection",
        )


def _build_discovery_params(**kwargs: Any) -> Dict[str, Any]:
    """Build query parameters from keyword arguments, omitting None values."""
    params: Dict[str, Any] = {}
    for key, value in kwargs.items():
        if value is not None:
            if key == "limit":
                params[key] = int(value)
            else:
                params[key] = value
    return params


class ApiKeyOperations:
    """Handle API key management operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def list_api_keys(self) -> Dict[str, Any]:
        """List all API keys."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/api_keys",
            operation_name="list_api_keys",
        )

    async def create_api_key(self, *, public_key: str) -> Dict[str, Any]:
        """Create an API key (provide your own RSA public key)."""
        if not public_key:
            raise ValueError("Public key must be provided")
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/api_keys",
            json={"public_key": public_key},
            operation_name="create_api_key",
        )

    async def generate_api_key(self) -> Dict[str, Any]:
        """Generate an API key pair (server generates RSA keys)."""
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/api_keys/generate",
            operation_name="generate_api_key",
        )

    async def delete_api_key(self, api_key_id: str) -> Dict[str, Any]:
        """Delete an API key."""
        if not api_key_id:
            raise ValueError("API key ID must be provided")
        return await self.client.api_request(
            method="DELETE",
            path=f"/trade-api/v2/api_keys/{api_key_id}",
            operation_name="delete_api_key",
        )


class CollectionOperations:
    """Handle multivariate event collection write operations and lookups."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_structured_target(self, structured_target_id: str) -> Dict[str, Any]:
        """Get a single structured target."""
        if not structured_target_id:
            raise ValueError("Structured target ID must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/structured_targets/{structured_target_id}",
            operation_name="get_structured_target",
        )

    async def create_collection_market(
        self,
        collection_ticker: str,
        *,
        market_params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Create a market in a multivariate event collection (5000/week limit)."""
        if not collection_ticker:
            raise ValueError("Collection ticker must be provided")
        return await self.client.api_request(
            method="POST",
            path=f"/trade-api/v2/multivariate_event_collections/{collection_ticker}",
            json=market_params,
            operation_name="create_collection_market",
        )

    async def lookup_collection_tickers(
        self,
        collection_ticker: str,
        *,
        lookup_params: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Lookup tickers for a market in a collection."""
        if not collection_ticker:
            raise ValueError("Collection ticker must be provided")
        return await self.client.api_request(
            method="PUT",
            path=f"/trade-api/v2/multivariate_event_collections/{collection_ticker}/lookup",
            json=lookup_params,
            operation_name="lookup_collection_tickers",
        )

    async def get_collection_lookup_history(
        self,
        collection_ticker: str,
        *,
        lookback: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get lookup history for a collection (lookback: 10/60/300/3600 seconds)."""
        if not collection_ticker:
            raise ValueError("Collection ticker must be provided")
        params: Dict[str, Any] = {}
        if lookback is not None:
            params["lookback"] = int(lookback)
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/multivariate_event_collections/{collection_ticker}/lookup",
            params=params,
            operation_name="get_collection_lookup_history",
        )


class FcmOperations:
    """Handle FCM (Futures Commission Merchant) operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_fcm_orders(
        self,
        *,
        subtrader_id: str,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get FCM member orders."""
        if not subtrader_id:
            raise ValueError("Subtrader ID must be provided")
        params: Dict[str, Any] = {"subtrader_id": subtrader_id}
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/fcm/orders",
            params=params,
            operation_name="get_fcm_orders",
        )

    async def get_fcm_positions(
        self,
        *,
        subtrader_id: str,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get FCM member positions."""
        if not subtrader_id:
            raise ValueError("Subtrader ID must be provided")
        params: Dict[str, Any] = {"subtrader_id": subtrader_id}
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/fcm/positions",
            params=params,
            operation_name="get_fcm_positions",
        )
