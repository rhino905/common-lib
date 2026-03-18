"""
Redis connection management with unified connection pooling
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import weakref
from typing import TYPE_CHECKING, Any, Awaitable, Dict, Optional, cast

if TYPE_CHECKING:
    from .retry_client import RetryRedisClient

import redis
import redis.asyncio
from redis.asyncio.retry import Retry as AsyncRetry
from redis.backoff import ExponentialBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError
from redis.exceptions import TimeoutError as RedisTimeoutError
from redis.retry import Retry as SyncRetry

from . import config

# Exceptions that should trigger automatic retry on connection drops
RETRY_ON_CONNECTION_ERROR: tuple[type[RedisError], ...] = (
    RedisConnectionError,
    RedisTimeoutError,
)


def create_async_retry() -> AsyncRetry:
    """Create async retry instance with exponential backoff for connection drops."""
    backoff = ExponentialBackoff(
        cap=config.REDIS_RETRY_DELAY * (2**config.REDIS_MAX_RETRIES),
        base=config.REDIS_RETRY_DELAY,
    )
    return AsyncRetry(
        backoff=backoff,
        retries=config.REDIS_MAX_RETRIES,
        supported_errors=RETRY_ON_CONNECTION_ERROR,
    )


def create_sync_retry() -> SyncRetry:
    """Create sync retry instance with exponential backoff for connection drops."""
    backoff = ExponentialBackoff(
        cap=config.REDIS_RETRY_DELAY * (2**config.REDIS_MAX_RETRIES),
        base=config.REDIS_RETRY_DELAY,
    )
    return SyncRetry(
        backoff=backoff,
        retries=config.REDIS_MAX_RETRIES,
        supported_errors=RETRY_ON_CONNECTION_ERROR,
    )


async def _initialize_pool_helper(
    current_loop: asyncio.AbstractEventLoop, unified_redis_config: dict, health_monitor: Any
) -> tuple[redis.asyncio.ConnectionPool, weakref.ReferenceType]:
    """Initialize a Redis connection pool for the current thread."""
    try:
        pool_kwargs = {
            "host": config.REDIS_HOST,
            "port": config.REDIS_PORT,
            "db": config.REDIS_DB,
            "max_connections": unified_redis_config["max_connections"],
            "socket_timeout": config.REDIS_SOCKET_TIMEOUT,
            "socket_connect_timeout": config.REDIS_SOCKET_CONNECT_TIMEOUT,
            "retry_on_timeout": config.REDIS_RETRY_ON_TIMEOUT,
            "socket_keepalive": config.REDIS_SOCKET_KEEPALIVE,
        }
        if config.REDIS_PASSWORD:
            pool_kwargs["password"] = config.REDIS_PASSWORD
        if getattr(config, "REDIS_HEALTH_CHECK_INTERVAL", None):
            pool_kwargs["health_check_interval"] = config.REDIS_HEALTH_CHECK_INTERVAL
        if config.REDIS_SSL:
            pool_kwargs["ssl"] = True

        pool_kwargs["decode_responses"] = True

        pool = redis.asyncio.ConnectionPool(**pool_kwargs)
        client = redis.asyncio.Redis(connection_pool=pool)
        await cast(Awaitable[bool], client.ping())
        await client.aclose()
    except RuntimeError:
        health_monitor.record_connection_error()
        raise
    else:
        pool_loop = weakref.ref(current_loop)
        health_monitor.record_connection_created()
        return pool, pool_loop


logger = logging.getLogger(__name__)
logger.setLevel(logging.WARNING)  # Only show WARNING and above

REDIS_SETUP_ERRORS = (
    RedisError,
    ConnectionError,
    TimeoutError,
    asyncio.TimeoutError,
    OSError,
    RuntimeError,
    ValueError,
)

# Thread-local storage for Redis connection pools
# Each thread gets its own pool tied to its own event loop
_thread_local = threading.local()

# Synchronous Redis connection pool (for rare sync operations)
# This remains global since sync operations don't have event loop issues
_sync_pool: Optional[redis.ConnectionPool] = None
_sync_pool_guard = threading.Lock()

# Unified connection pooling configuration
UNIFIED_REDIS_CONFIG = {
    "max_connections": 200,  # Increased from 100 to handle concurrent periodic tasks during price bursts
    "dns_cache_ttl": 300,  # 5 minutes
    "dns_cache_size": 1000,
}


# Connection pool health monitoring with reuse tracking
class RedisConnectionHealthMonitor:
    """Monitor Redis connection pool health and performance"""

    def __init__(self):
        self.metrics = {
            "connections_created": 0,
            "connections_reused": 0,
            "connection_errors": 0,
            "pool_cleanups": 0,
            "pool_gets": 0,  # Track pool connection requests
            "pool_returns": 0,  # Track pool connection returns
        }
        self.last_health_check = 0
        self.health_check_interval = 30  # seconds
        self._lock = threading.Lock()  # Thread-safe metrics updates

    def record_connection_created(self):
        """Record a new connection creation"""
        with self._lock:
            self.metrics["connections_created"] += 1

    def record_connection_reused(self):
        """Record connection reuse"""
        with self._lock:
            self.metrics["connections_reused"] += 1

    def record_pool_get(self):
        """Record a connection request from pool"""
        with self._lock:
            self.metrics["pool_gets"] += 1

    def record_pool_return(self):
        """Record a connection return to pool"""
        with self._lock:
            self.metrics["pool_returns"] += 1

    def record_connection_error(self):
        """Record connection error"""
        with self._lock:
            self.metrics["connection_errors"] += 1

    def record_pool_cleanup(self):
        """Record pool cleanup event"""
        with self._lock:
            self.metrics["pool_cleanups"] += 1

    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics"""
        with self._lock:
            total_operations = self.metrics["pool_gets"]
            reuse_operations = max(0, self.metrics["pool_gets"] - self.metrics["connections_created"])

            return {
                **self.metrics,
                "last_health_check": self.last_health_check,
                "connection_reuse_rate": reuse_operations / max(total_operations, 1),
            }

    def should_perform_health_check(self) -> bool:
        """Check if health check should be performed"""
        return time.time() - self.last_health_check > self.health_check_interval


_redis_health_monitor = RedisConnectionHealthMonitor()


async def get_redis_pool() -> redis.asyncio.ConnectionPool:
    """
    Get thread-local Redis connection pool for all operations.

    Each thread gets its own pool tied to its event loop, avoiding
    cross-thread cleanup issues that cause connection timeouts.

    Returns:
        Redis connection pool for the current thread
    """
    current_loop = asyncio.get_running_loop()

    # Get thread-local pool state
    pool: Optional[redis.asyncio.ConnectionPool] = getattr(_thread_local, "pool", None)
    pool_loop_ref: Optional[weakref.ReferenceType] = getattr(_thread_local, "pool_loop", None)

    # Check if this thread's pool needs recycling (rare: same thread, different loop)
    if pool is not None and pool_loop_ref is not None:
        pool_loop = pool_loop_ref()
        if pool_loop is None or pool_loop is not current_loop:
            await _cleanup_thread_local_pool()
            pool = None

    # Create pool for this thread if needed
    if pool is None:
        pool = await _create_thread_local_pool(current_loop)

    _redis_health_monitor.record_pool_get()
    return pool


async def _create_thread_local_pool(
    current_loop: asyncio.AbstractEventLoop,
) -> redis.asyncio.ConnectionPool:
    """Create a new pool for the current thread."""
    pool, pool_loop = await _initialize_pool_helper(current_loop, UNIFIED_REDIS_CONFIG, _redis_health_monitor)
    _thread_local.pool = pool
    _thread_local.pool_loop = pool_loop
    logger.info("Created thread-local Redis pool for thread %s", threading.current_thread().name)
    return pool


async def _cleanup_thread_local_pool() -> None:
    """Clean up the current thread's pool (same-thread, safe operation)."""
    pool: Optional[redis.asyncio.ConnectionPool] = getattr(_thread_local, "pool", None)
    if pool is not None:
        try:
            await asyncio.wait_for(pool.disconnect(), timeout=5.0)
            logger.info("Cleaned up thread-local Redis pool")
        except asyncio.TimeoutError:  # Transient network/connection failure  # policy_guard: allow-silent-handler
            logger.debug("Pool cleanup timed out, state reset")
        except REDIS_SETUP_ERRORS as exc:  # Expected exception in operation  # policy_guard: allow-silent-handler
            logger.debug("Pool cleanup error (%s), state reset", type(exc).__name__)
        _thread_local.pool = None
        _thread_local.pool_loop = None
        _redis_health_monitor.record_pool_cleanup()


async def get_redis_client() -> redis.asyncio.Redis:
    """Get a Redis client backed by the unified async connection pool.

    The client is configured with automatic retry on connection drops
    using exponential backoff.
    """
    pool = await get_redis_pool()
    return redis.asyncio.Redis(
        connection_pool=pool,
        retry=create_async_retry(),
        retry_on_error=list(RETRY_ON_CONNECTION_ERROR),
    )


async def get_retry_redis_client() -> "RetryRedisClient":
    """Get a Redis client with automatic operation-level retry.

    Returns a RetryRedisClient that wraps every Redis operation with
    retry logic, providing resilience against transient failures.
    """
    from .retry_client import RetryRedisClient

    raw_client = await get_redis_client()
    return RetryRedisClient(raw_client)


async def cleanup_redis_pool():
    """Clean up the current thread's Redis connection pool.

    With thread-local pools, this only affects the calling thread's pool.
    No cross-thread cleanup is needed, avoiding timeout issues.
    """
    await _cleanup_thread_local_pool()


async def perform_redis_health_check() -> bool:
    """
    Perform Redis connection health check

    Returns:
        True if health check passes, False otherwise
    """
    try:
        pool = await get_redis_pool()
        test_client = redis.asyncio.Redis(connection_pool=pool)

        # Perform basic connectivity test
        await cast(Awaitable[bool], test_client.ping())

        # Test basic operations
        test_key = "health_check_test"
        await test_client.set(test_key, "test_value", ex=10)  # 10 second expiry
        value = await test_client.get(test_key)
        await test_client.delete(test_key)

        await test_client.aclose()
        _redis_health_monitor.record_pool_return()  # Track connection return

        success = value == "test_value"

        if success:
            logger.debug("Redis health check passed")
        else:
            logger.warning("Redis health check failed - value mismatch")

    except REDIS_SETUP_ERRORS as exc:  # Expected exception, returning default value  # policy_guard: allow-silent-handler
        logger.debug("Health check failed (%s)", type(exc).__name__)
        _redis_health_monitor.record_connection_error()
        return False
    else:
        return success


def record_pool_acquired() -> None:
    """Record that a pool connection was acquired."""
    _redis_health_monitor.record_pool_get()


def record_pool_returned() -> None:
    """Record that a pool connection was returned."""
    _redis_health_monitor.record_pool_return()


async def cleanup_redis_pool_on_network_issues():
    """Clean up current thread's Redis pool during network issues."""
    try:
        logger.info("Cleaning up thread-local Redis pool due to network issues")
        await cleanup_redis_pool()
        logger.info("Thread-local Redis pool cleanup completed")
    except REDIS_SETUP_ERRORS as exc:  # Expected exception in operation  # policy_guard: allow-silent-handler
        logger.debug("Network cleanup error (%s), pool reset", type(exc).__name__)


def get_sync_redis_pool() -> redis.ConnectionPool:
    """
    Get synchronous Redis connection pool for rare sync operations.

    Note: Most code should use the async pool (get_redis_pool). This sync pool
    is only for special cases where async operations are not possible (e.g.,
    synchronous persistence in PDF pipeline).

    Returns:
        Synchronous Redis connection pool
    """
    global _sync_pool

    with _sync_pool_guard:
        if _sync_pool is None:
            pool_kwargs = {
                "host": config.REDIS_HOST,
                "port": config.REDIS_PORT,
                "db": config.REDIS_DB,
                "max_connections": 20,  # Lower limit for rare sync operations
                "socket_timeout": config.REDIS_SOCKET_TIMEOUT,
                "socket_connect_timeout": config.REDIS_SOCKET_CONNECT_TIMEOUT,
                "socket_keepalive": config.REDIS_SOCKET_KEEPALIVE,
                "decode_responses": True,  # Ensure responses are decoded to strings
            }
            if config.REDIS_PASSWORD:
                pool_kwargs["password"] = config.REDIS_PASSWORD
            if config.REDIS_SSL:
                pool_kwargs["ssl"] = True

            _sync_pool = redis.ConnectionPool(**pool_kwargs)
            logger.info("Created synchronous Redis connection pool (max_connections=20)")

        return _sync_pool


def get_sync_redis_client() -> redis.Redis:
    """
    Get synchronous Redis client backed by connection pool.

    Note: Most code should use async clients (get_redis_client). This is only for
    special cases where async operations are not possible.

    The client is configured with automatic retry on connection drops
    using exponential backoff.

    Returns:
        Synchronous Redis client from connection pool

    Example:
        >>> client = get_sync_redis_client()
        >>> client.set("key", "value")
        >>> value = client.get("key")
        >>> client.close()  # Return connection to pool
    """
    pool = get_sync_redis_pool()
    return redis.Redis(
        connection_pool=pool,
        retry=create_sync_retry(),
        retry_on_error=list(RETRY_ON_CONNECTION_ERROR),
    )


def reset_all_redis_pools(new_host: str) -> None:
    """Tear down all Redis pools and point future connections at *new_host*.

    Called from the TUI poller thread when the user switches servers.
    After this call, subsequent ``get_redis_pool()`` / ``get_sync_redis_pool()``
    invocations will create fresh pools using *new_host*.
    """
    global _sync_pool
    import os

    from common.config.shared import get_redis_settings

    os.environ["REDIS_HOST"] = new_host

    # Clear the cached RedisSettings so the new host is picked up
    get_redis_settings.cache_clear()

    # Clear the lazy-loaded config values that derive from RedisSettings
    config._lazy_cache.clear()  # pyright: ignore[reportPrivateUsage]

    # Tear down the global synchronous pool
    with _sync_pool_guard:
        if _sync_pool is not None:
            _sync_pool.disconnect()
            _sync_pool = None

    # Tear down thread-local async pool (safe: caller is on the poller thread)
    pool: redis.asyncio.ConnectionPool | None = getattr(_thread_local, "pool", None)
    if pool is not None:
        _thread_local.pool = None
        _thread_local.pool_loop = None

    _redis_health_monitor.record_pool_cleanup()
    logger.info("All Redis pools reset; new host=%s", new_host)


class RedisConnection:
    """
    Redis connection wrapper using unified pool.

    Why: Provides interface expected by test mocks
    How: Wraps Redis connection with expected methods using unified pool
    """

    def __init__(self):
        """Initialize Redis connection."""
        self._client: Optional[redis.asyncio.Redis] = None

    async def connect(self) -> redis.asyncio.Redis:
        """
        Connect to Redis using unified pool.

        Delegates to canonical get_redis_client() implementation.

        Returns:
            Redis client instance

        Raises:
            ConnectionError: If Redis connection fails
        """
        if not self._client:
            try:
                self._client = await get_redis_client()
                await cast(Awaitable[bool], self._client.ping())
                record_pool_acquired()
                logger.info("RedisConnection established connection using unified pool")
            except REDIS_SETUP_ERRORS as exc:
                logger.debug("Redis connect failed (%s)", type(exc).__name__)
                raise ConnectionError("Redis connection failed") from exc

        assert self._client is not None, "Redis client should be initialized after connect()"
        return self._client

    async def get_client(self) -> redis.asyncio.Redis:
        """
        Get Redis client.

        Returns:
            Redis client instance
        """
        if not self._client:
            await self.connect()
        # After connect(), self._client is guaranteed to be non-None or an exception was raised
        assert self._client is not None, "Redis client should be initialized after connect()"
        return self._client

    async def close(self):
        """Close Redis connection and track return to pool."""
        if self._client:
            try:
                await self._client.aclose()
                record_pool_returned()  # Track connection return
                logger.info("RedisConnection closed connection")
            except REDIS_SETUP_ERRORS as exc:  # Expected exception in operation  # policy_guard: allow-silent-handler
                logger.debug("Close error (%s)", type(exc).__name__)
            finally:
                self._client = None


class RedisConnectionManager:
    """
    Redis connection manager using unified pool.

    Why: Provides centralized connection management for testing
    How: Manages async Redis connections with proper cleanup using unified pool
    """

    def __init__(self):
        """Initialize Redis connection manager."""
        self._connection: Optional[redis.asyncio.Redis] = None

    async def get_connection(self) -> redis.asyncio.Redis:
        """
        Get Redis connection using unified pool.

        Delegates to canonical get_redis_client() implementation.

        Returns:
            Redis connection instance

        Raises:
            ConnectionError: If Redis connection fails
        """
        if not self._connection:
            try:
                self._connection = await get_redis_client()
                record_pool_acquired()
                logger.info("Redis connection manager established connection using unified pool")
            except REDIS_SETUP_ERRORS as exc:
                logger.debug("Redis connect failed (%s)", type(exc).__name__)
                raise ConnectionError("Redis connection failed") from exc

        assert self._connection is not None, "Redis connection should be initialized after get_connection()"
        return self._connection

    async def close(self):
        """
        Close Redis connection and track return to pool.

        Why: Prevents connection leaks in test suite
        How: Properly closes connection and resets state
        """
        if self._connection:
            try:
                await self._connection.aclose()
                record_pool_returned()
                logger.info("Redis connection manager closed connection")
            except REDIS_SETUP_ERRORS as exc:  # Expected exception in operation  # policy_guard: allow-silent-handler
                logger.debug("Close error (%s)", type(exc).__name__)
            finally:
                self._connection = None
