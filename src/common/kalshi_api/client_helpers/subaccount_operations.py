"""Subaccount API operations."""

from __future__ import annotations

from typing import Any, Dict, Optional


class SubaccountOperations:
    """Handle subaccount API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def create_subaccount(self, *, name: str) -> Dict[str, Any]:
        """Create a new subaccount (max 32 per user)."""
        if not name:
            raise ValueError("Subaccount name must be provided")
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/portfolio/subaccounts",
            json={"name": name},
            operation_name="create_subaccount",
        )

    async def get_subaccount_balances(self) -> Dict[str, Any]:
        """Get balances for all subaccounts."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/portfolio/subaccounts/balances",
            operation_name="get_subaccount_balances",
        )

    async def transfer_between_subaccounts(
        self,
        *,
        from_subaccount: str,
        to_subaccount: str,
        amount_cents: int,
    ) -> Dict[str, Any]:
        """Transfer funds between subaccounts."""
        if not from_subaccount:
            raise ValueError("Source subaccount must be provided")
        if not to_subaccount:
            raise ValueError("Destination subaccount must be provided")
        if amount_cents <= 0:
            raise ValueError("Transfer amount must be positive")
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/portfolio/subaccounts/transfer",
            json={
                "from": from_subaccount,
                "to": to_subaccount,
                "amount": amount_cents,
            },
            operation_name="transfer_between_subaccounts",
        )

    async def get_transfer_history(
        self,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get subaccount transfer history."""
        params = _build_pagination_params(cursor, limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/portfolio/subaccounts/transfers",
            params=params,
            operation_name="get_transfer_history",
        )

    async def get_netting_settings(self) -> Dict[str, Any]:
        """Get netting settings for subaccounts."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/portfolio/subaccounts/netting",
            operation_name="get_netting_settings",
        )

    async def update_netting_settings(self, *, enabled: bool) -> Dict[str, Any]:
        """Update netting settings for subaccounts."""
        return await self.client.api_request(
            method="PUT",
            path="/trade-api/v2/portfolio/subaccounts/netting",
            json={"enabled": enabled},
            operation_name="update_netting_settings",
        )


def _build_pagination_params(cursor: Optional[str], limit: Optional[int]) -> Dict[str, Any]:
    """Build pagination parameters."""
    params: Dict[str, Any] = {}
    if cursor:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = int(limit)
    return params
