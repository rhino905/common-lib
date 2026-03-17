"""Historical data API operations."""

from __future__ import annotations

from typing import Any, Dict, Optional


class HistoricalOperations:
    """Handle historical data API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_cutoff(self) -> Dict[str, Any]:
        """Get cutoff timestamps for historical data partitioning."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/historical/cutoff",
            operation_name="get_historical_cutoff",
        )

    async def get_historical_markets(
        self,
        *,
        ticker: Optional[str] = None,
        event_ticker: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get historical markets."""
        params = _build_historical_params(ticker=ticker, event_ticker=event_ticker, cursor=cursor, limit=limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/historical/markets",
            params=params,
            operation_name="get_historical_markets",
        )

    async def get_historical_market(self, ticker: str) -> Dict[str, Any]:
        """Get a single historical market by ticker."""
        if not ticker:
            raise ValueError("Market ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/historical/markets/{ticker}",
            operation_name="get_historical_market",
        )

    async def get_historical_trades(
        self,
        *,
        ticker: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
        min_ts: Optional[int] = None,
        max_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get historical public trades."""
        params = _build_historical_params(ticker=ticker, cursor=cursor, limit=limit, min_ts=min_ts, max_ts=max_ts)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/historical/trades",
            params=params,
            operation_name="get_historical_trades",
        )

    async def get_historical_fills(
        self,
        *,
        ticker: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
        min_ts: Optional[int] = None,
        max_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get historical user fills."""
        params = _build_historical_params(ticker=ticker, cursor=cursor, limit=limit, min_ts=min_ts, max_ts=max_ts)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/historical/fills",
            params=params,
            operation_name="get_historical_fills",
        )

    async def get_historical_orders(
        self,
        *,
        ticker: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get historical user orders."""
        params = _build_historical_params(ticker=ticker, cursor=cursor, limit=limit)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/historical/orders",
            params=params,
            operation_name="get_historical_orders",
        )

    async def get_historical_market_candlesticks(
        self,
        ticker: str,
        *,
        series_ticker: str,
        period_interval: int,
    ) -> Dict[str, Any]:
        """Get historical candlesticks for a specific market."""
        if not ticker:
            raise ValueError("Market ticker must be provided")
        if not series_ticker:
            raise ValueError("Series ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/historical/markets/{ticker}/candlesticks",
            params={"series_ticker": series_ticker, "period_interval": period_interval},
            operation_name="get_historical_market_candlesticks",
        )


def _build_historical_params(**kwargs: Any) -> Dict[str, Any]:
    """Build query parameters from keyword arguments, omitting None values."""
    params: Dict[str, Any] = {}
    for key, value in kwargs.items():
        if value is not None:
            if key in ("limit", "min_ts", "max_ts"):
                params[key] = int(value)
            else:
                params[key] = value
    return params
