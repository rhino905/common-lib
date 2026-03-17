"""Settlements and market data API operations."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

_MAX_BATCH_SIZE = 100


class SettlementsOperations:
    """Handle settlement-related API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_settlements(
        self,
        *,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
        ticker: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get settlement history with optional filters."""
        params = _build_settlements_params(cursor, limit, ticker)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/portfolio/settlements",
            params=params,
            operation_name="get_settlements",
        )

    async def get_total_resting_order_value(self) -> Dict[str, Any]:
        """Get total resting order value (FCM)."""
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/portfolio/summary/total_resting_order_value",
            operation_name="get_total_resting_order_value",
        )


class MarketDataOperations:
    """Handle market data API operations."""

    def __init__(self, client: Any) -> None:
        self.client = client

    async def get_market(self, ticker: str) -> Dict[str, Any]:
        """Get details for a single market."""
        if not ticker:
            raise ValueError("Market ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/markets/{ticker}",
            operation_name="get_market",
        )

    async def get_public_trades(
        self,
        *,
        ticker: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: Optional[int] = None,
        min_ts: Optional[int] = None,
        max_ts: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get public trade history."""
        params = _build_public_trades_params(ticker, cursor, limit, min_ts, max_ts)
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/markets/trades",
            params=params,
            operation_name="get_public_trades",
        )

    async def get_candlesticks(
        self,
        *,
        series_ticker: str,
        market_ticker: str,
        period_interval: int,
    ) -> Dict[str, Any]:
        """Get candlestick data for a market."""
        if not series_ticker:
            raise ValueError("Series ticker must be provided")
        if not market_ticker:
            raise ValueError("Market ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/series/{series_ticker}/markets/{market_ticker}/candlesticks",
            params={"period_interval": period_interval},
            operation_name="get_candlesticks",
        )

    async def get_candlesticks_batch(
        self,
        *,
        tickers: List[str],
        period_interval: int,
    ) -> Dict[str, Any]:
        """Get candlestick data for multiple markets (up to 100 tickers)."""
        if not tickers:
            raise ValueError("At least one ticker must be provided")
        if len(tickers) > _MAX_BATCH_SIZE:
            raise ValueError(f"Batch size {len(tickers)} exceeds maximum of {_MAX_BATCH_SIZE}")
        return await self.client.api_request(
            method="GET",
            path="/trade-api/v2/markets/candlesticks",
            params={"tickers": ",".join(tickers), "period_interval": period_interval},
            operation_name="get_candlesticks_batch",
        )

    async def get_event_candlesticks(
        self,
        *,
        series_ticker: str,
        event_ticker: str,
        period_interval: int,
    ) -> Dict[str, Any]:
        """Get candlestick data for an event."""
        if not series_ticker:
            raise ValueError("Series ticker must be provided")
        if not event_ticker:
            raise ValueError("Event ticker must be provided")
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/series/{series_ticker}/events/{event_ticker}/candlesticks",
            params={"period_interval": period_interval},
            operation_name="get_event_candlesticks",
        )

    async def get_forecast_percentile_history(
        self,
        *,
        series_ticker: str,
        event_ticker: str,
        interval: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get forecast percentile history (0/1/60/1440 min intervals)."""
        if not series_ticker:
            raise ValueError("Series ticker must be provided")
        if not event_ticker:
            raise ValueError("Event ticker must be provided")
        params: Dict[str, Any] = {}
        if interval is not None:
            params["interval"] = int(interval)
        return await self.client.api_request(
            method="GET",
            path=f"/trade-api/v2/series/{series_ticker}/events/{event_ticker}/forecast_percentile_history",
            params=params,
            operation_name="get_forecast_percentile_history",
        )


def _build_settlements_params(
    cursor: Optional[str],
    limit: Optional[int],
    ticker: Optional[str],
) -> Dict[str, Any]:
    """Build query parameters for settlements request."""
    params: Dict[str, Any] = {}
    if cursor:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = int(limit)
    if ticker:
        params["ticker"] = ticker
    return params


def _build_public_trades_params(
    ticker: Optional[str],
    cursor: Optional[str],
    limit: Optional[int],
    min_ts: Optional[int],
    max_ts: Optional[int],
) -> Dict[str, Any]:
    """Build query parameters for public trades request."""
    params: Dict[str, Any] = {}
    if ticker:
        params["ticker"] = ticker
    if cursor:
        params["cursor"] = cursor
    if limit is not None:
        params["limit"] = int(limit)
    if min_ts is not None:
        params["min_ts"] = int(min_ts)
    if max_ts is not None:
        params["max_ts"] = int(max_ts)
    return params
