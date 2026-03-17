"""Connection acquisition logic for TradeStore."""

from redis.asyncio import Redis

from ...errors import TradeStoreError
from .base import ConnectionHelperBase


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
