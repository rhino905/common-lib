"""Shared base, acquisition, and settings helpers for connection manager."""

import importlib
import logging
from typing import Any, Dict

from redis.asyncio import Redis

from .... import config as redis_config
from ....kalshi_store.connection import RedisConnectionManager
from ...errors import TradeStoreError


class ConnectionHelperBase:
    """Provides common initialization for helpers that wrap RedisConnectionManager."""

    def __init__(self, logger: logging.Logger, connection_manager: RedisConnectionManager):
        self.logger = logger
        self._connection = connection_manager

    @property
    def connection(self) -> RedisConnectionManager:
        return self._connection


class ConnectionAcquisitionHelper(ConnectionHelperBase):
    """Handle Redis connection acquisition.

    Returns the existing client immediately when available. Only attempts
    connection establishment when no client exists. Operation-level error
    handling (via ``run_with_redis_guard``) catches stale-connection failures.
    """

    async def get_redis(self, redis_property_getter, ensure_connection_func) -> Redis:
        """Get Redis client, establishing a connection only when needed.

        Args:
            redis_property_getter: Callable that returns current redis property
            ensure_connection_func: Callable to establish connection

        Returns:
            Active Redis client

        Raises:
            TradeStoreError: If connection cannot be established
        """
        redis_client = redis_property_getter()
        if redis_client is not None:
            return redis_client

        if not self.connection.initialized:
            self.logger.warning("TradeStore Redis not initialized, attempting connection")

        if not await ensure_connection_func():
            raise TradeStoreError("Failed to establish Redis connection")

        redis_client = redis_property_getter()
        if redis_client is None:
            raise TradeStoreError("Failed to establish Redis connection")

        return redis_client


class ConnectionSettingsHelper(ConnectionHelperBase):
    """Handle Redis connection settings resolution."""

    def resolve_connection_settings(self) -> Dict[str, Any]:
        """Resolve Redis connection settings with module-level overrides."""
        package = importlib.import_module("common.redis_protocol.trade_store")
        needs_logging_reset = self.connection.connection_settings is None
        self.connection.connection_settings = {
            "host": getattr(package, "REDIS_HOST", redis_config.REDIS_HOST),
            "port": getattr(package, "REDIS_PORT", redis_config.REDIS_PORT),
            "db": getattr(package, "REDIS_DB", redis_config.REDIS_DB),
            "password": getattr(package, "REDIS_PASSWORD", redis_config.REDIS_PASSWORD),
            "ssl": getattr(package, "REDIS_SSL", redis_config.REDIS_SSL),
        }
        if needs_logging_reset:
            self.connection.connection_settings_logged = False
        return self.connection.connection_settings


__all__ = ["ConnectionHelperBase", "ConnectionAcquisitionHelper", "ConnectionSettingsHelper"]
