"""Order group API operations."""

from __future__ import annotations

from typing import Any, Dict, List


class OrderGroupOperations:
    """Handle order group API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def create_order_group(
        self,
        *,
        market_tickers: List[str],
        contracts_limit: int,
        group_type: str = "market_group",
    ) -> Dict[str, Any]:
        """Create a new order group with a rolling contract limit."""
        if not market_tickers:
            raise ValueError("At least one market ticker must be provided")
        if contracts_limit <= 0:
            raise ValueError("Contracts limit must be positive")
        payload = {
            "market_tickers": market_tickers,
            "contracts_limit": contracts_limit,
            "type": group_type,
        }
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/portfolio/order_groups/create",
            json=payload,
            operation_name="create_order_group",
        )

    async def list_order_groups(self) -> Dict[str, Any]:
        """List all order groups."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/portfolio/order_groups",
            operation_name="list_order_groups",
        )

    async def get_order_group(self, group_id: str) -> Dict[str, Any]:
        """Get details for a specific order group."""
        if not group_id:
            raise ValueError("Order group ID must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/portfolio/order_groups/{group_id}",
            operation_name="get_order_group",
        )

    async def delete_order_group(self, group_id: str) -> Dict[str, Any]:
        """Delete an order group."""
        if not group_id:
            raise ValueError("Order group ID must be provided")
        return await self.client.api_request(
            method="DELETE",
            path=f"/trade-api/v2/portfolio/order_groups/{group_id}",
            operation_name="delete_order_group",
        )

    async def update_order_group_limit(
        self, group_id: str, *, contracts_limit: int
    ) -> Dict[str, Any]:
        """Update the contracts limit for an order group."""
        if not group_id:
            raise ValueError("Order group ID must be provided")
        if contracts_limit <= 0:
            raise ValueError("Contracts limit must be positive")
        return await self.client.api_request(
            method="PUT",
            path=f"/trade-api/v2/portfolio/order_groups/{group_id}/limit",
            json={"contracts_limit": contracts_limit},
            operation_name="update_order_group_limit",
        )

    async def trigger_order_group(self, group_id: str) -> Dict[str, Any]:
        """Trigger an order group (cancel all orders in the group)."""
        if not group_id:
            raise ValueError("Order group ID must be provided")
        return await self.client.api_request(
            method="PUT",
            path=f"/trade-api/v2/portfolio/order_groups/{group_id}/trigger",
            operation_name="trigger_order_group",
        )

    async def reset_order_group(self, group_id: str) -> Dict[str, Any]:
        """Reset the matched contracts counter for an order group."""
        if not group_id:
            raise ValueError("Order group ID must be provided")
        return await self.client.api_request(
            method="PUT",
            path=f"/trade-api/v2/portfolio/order_groups/{group_id}/reset",
            operation_name="reset_order_group",
        )
