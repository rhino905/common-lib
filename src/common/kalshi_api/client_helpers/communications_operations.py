"""RFQ and quote (communications) API operations."""

from __future__ import annotations

from typing import Any, Dict, Optional


class CommunicationsOperations:
    """Handle RFQ and quote API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_communications_id(self) -> Dict[str, Any]:
        """Get your communications ID."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/communications/id",
            operation_name="get_communications_id",
        )

    async def create_rfq(
        self,
        *,
        market_ticker: str,
        side: str,
        count: int,
    ) -> Dict[str, Any]:
        """Create an RFQ (request for quote). Max 100 open RFQs."""
        if not market_ticker:
            raise ValueError("Market ticker must be provided")
        if not side:
            raise ValueError("Side must be provided")
        if count <= 0:
            raise ValueError("Count must be positive")
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/communications/rfqs",
            json={"market_ticker": market_ticker, "side": side, "count": count},
            operation_name="create_rfq",
        )

    async def list_rfqs(
        self,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """List RFQs."""
        params = _build_comms_pagination_params(cursor, limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/communications/rfqs",
            params=params,
            operation_name="list_rfqs",
        )

    async def get_rfq(self, rfq_id: str) -> Dict[str, Any]:
        """Get a single RFQ."""
        if not rfq_id:
            raise ValueError("RFQ ID must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/communications/rfqs/{rfq_id}",
            operation_name="get_rfq",
        )

    async def delete_rfq(self, rfq_id: str) -> Dict[str, Any]:
        """Delete an RFQ."""
        if not rfq_id:
            raise ValueError("RFQ ID must be provided")
        return await self.client.api_request(
            method="DELETE",
            path=f"/trade-api/v2/communications/rfqs/{rfq_id}",
            operation_name="delete_rfq",
        )

    async def create_quote(
        self,
        *,
        rfq_id: str,
        price_cents: int,
        count: int,
        side: str,
    ) -> Dict[str, Any]:
        """Create a quote in response to an RFQ."""
        if not rfq_id:
            raise ValueError("RFQ ID must be provided")
        if count <= 0:
            raise ValueError("Count must be positive")
        return await self.client.api_request(
            method="POST",
            path="/trade-api/v2/communications/quotes",
            json={"rfq_id": rfq_id, "price": price_cents, "count": count, "side": side},
            operation_name="create_quote",
        )

    async def accept_quote(self, quote_id: str, *, side: str) -> Dict[str, Any]:
        """Accept a quote (choose yes/no side)."""
        if not quote_id:
            raise ValueError("Quote ID must be provided")
        if not side:
            raise ValueError("Side must be provided")
        return await self.client.api_request(
            method="PUT",
            path=f"/trade-api/v2/communications/quotes/{quote_id}/accept",
            json={"side": side},
            operation_name="accept_quote",
        )

    async def confirm_quote(self, quote_id: str) -> Dict[str, Any]:
        """Confirm a quote (starts execution timer)."""
        if not quote_id:
            raise ValueError("Quote ID must be provided")
        return await self.client.api_request(
            method="PUT",
            path=f"/trade-api/v2/communications/quotes/{quote_id}/confirm",
            operation_name="confirm_quote",
        )

    async def delete_quote(self, quote_id: str) -> Dict[str, Any]:
        """Delete a quote."""
        if not quote_id:
            raise ValueError("Quote ID must be provided")
        return await self.client.api_request(
            method="DELETE",
            path=f"/trade-api/v2/communications/quotes/{quote_id}",
            operation_name="delete_quote",
        )

    async def list_quotes(
        self,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """List all quotes."""
        params = _build_comms_pagination_params(cursor, limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/communications/quotes",
            params=params,
            operation_name="list_quotes",
        )

    async def get_quote(self, quote_id: str) -> Dict[str, Any]:
        """Get a single quote."""
        if not quote_id:
            raise ValueError("Quote ID must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/communications/quotes/{quote_id}",
            operation_name="get_quote",
        )


def _build_comms_pagination_params(cursor: Optional[str], limit: Optional[int]) -> Dict[str, Any]:
    """Build pagination parameters for communications endpoints."""
    params: Dict[str, Any] = {}
    if cursor:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = int(limit)
    return params
