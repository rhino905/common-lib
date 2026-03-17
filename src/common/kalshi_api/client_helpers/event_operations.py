"""Event and exchange info API operations."""

from __future__ import annotations

from typing import Any, Dict, Optional


class EventOperations:
    """Handle event-related API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def list_events(
        self,
        *,
        series_ticker: Optional[str] = None,
        status: Optional[str] = None,
        with_nested_markets: bool = False,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """List events with optional filters."""
        params = _build_events_params(series_ticker, status, with_nested_markets, cursor, limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/events",
            params=params,
            operation_name="list_events",
        )

    async def get_event_metadata(self, event_ticker: str) -> Dict[str, Any]:
        """Get metadata for an event (images, settlement sources)."""
        if not event_ticker:
            raise ValueError("Event ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/events/{event_ticker}/metadata",
            operation_name="get_event_metadata",
        )

    async def get_multivariate_events(
        self,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get multivariate events."""
        params: Dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/events/multivariate",
            params=params,
            operation_name="get_multivariate_events",
        )


class ExchangeInfoOperations:
    """Handle exchange info API operations beyond basic status."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_exchange_schedule(self) -> Dict[str, Any]:
        """Get exchange operating hours and maintenance windows."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/exchange/schedule",
            operation_name="get_exchange_schedule",
        )

    async def get_exchange_announcements(
        self,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get exchange-wide announcements."""
        params: Dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit is not None:
            params["limit"] = int(limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/exchange/announcements",
            params=params,
            operation_name="get_exchange_announcements",
        )

    async def get_user_data_timestamp(self) -> Dict[str, Any]:
        """Get when user data was last validated."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/exchange/user_data_timestamp",
            operation_name="get_user_data_timestamp",
        )


def _build_events_params(
    series_ticker: Optional[str],
    status: Optional[str],
    with_nested_markets: bool,
    cursor: Optional[str],
    limit: Optional[int],
) -> Dict[str, Any]:
    """Build query parameters for the events list endpoint."""
    params: Dict[str, Any] = {}
    if series_ticker:
        params["series_ticker"] = series_ticker
    if status:
        params["status"] = status
    if with_nested_markets:
        params["with_nested_markets"] = True
    if cursor:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = int(limit)
    return params
