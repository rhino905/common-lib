"""Redis pub/sub channel constants, stats helpers, and publisher.

Consolidates channel definitions, self-instrumentation stats, and the
PUBLISH wrapper into a single module.
"""

from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING, Any

from common.constants import VALID_ALGO_NAMES

if TYPE_CHECKING:
    from redis.asyncio import Redis

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Channel constants
# ---------------------------------------------------------------------------

EXCHANGE_EVENT_CHANNEL = "exchange_events"
ALGO_EVENT_CHANNEL_PREFIX = "algo_event"
POLY_MARKET_CHANNEL = "poly_market_updates"
DERIBIT_MARKET_CHANNEL = "deribit_market_updates"


def algo_event_channel(algo: str) -> str:
    """Return the per-algo event channel name, e.g. ``algo_event:peak``."""
    return f"{ALGO_EVENT_CHANNEL_PREFIX}:{algo}"


ALL_ALGO_EVENT_CHANNELS: tuple[str, ...] = tuple(algo_event_channel(a) for a in sorted(VALID_ALGO_NAMES))

MONITORED_CHANNELS: tuple[str, ...] = (
    EXCHANGE_EVENT_CHANNEL,
    *ALL_ALGO_EVENT_CHANNELS,
    POLY_MARKET_CHANNEL,
    DERIBIT_MARKET_CHANNEL,
)

# ---------------------------------------------------------------------------
# Stats helpers
# ---------------------------------------------------------------------------

PUBSUB_STATS_KEY_PREFIX = "monitor:pubsub:stats"
PUBSUB_STATS_TTL = 3600


def stats_key(channel: str) -> str:
    """Return the Redis hash key for pub/sub stats on a channel."""
    return f"{PUBSUB_STATS_KEY_PREFIX}:{channel}"


async def report_subscriber_stats(
    redis_client: "Redis",
    channel: str,
    subscriber_name: str,
    received: int,
    dispatched: int,
    coalesced: int,
) -> None:
    """Flush subscriber metrics to Redis hash."""
    key = stats_key(channel)
    pipe = redis_client.pipeline(transaction=False)
    pipe.hincrby(key, f"received:{subscriber_name}", received)
    pipe.hincrby(key, f"dispatched:{subscriber_name}", dispatched)
    pipe.hincrby(key, f"coalesced:{subscriber_name}", coalesced)
    pipe.expire(key, PUBSUB_STATS_TTL)
    await pipe.execute()


# ---------------------------------------------------------------------------
# Publisher
# ---------------------------------------------------------------------------


async def pubsub_publish(
    redis_client: "Redis",
    channel: str,
    fields: dict[str, Any],
) -> int:
    """Publish JSON message to a Redis pub/sub channel.

    Returns number of subscribers that received the message.
    """
    message = json.dumps(fields)
    receivers: int = await redis_client.publish(channel, message)

    key = stats_key(channel)
    pipe = redis_client.pipeline(transaction=False)
    pipe.hincrby(key, "published", 1)
    pipe.hset(key, "last_publish_ms", str(int(time.time() * 1000)))
    pipe.expire(key, PUBSUB_STATS_TTL)
    await pipe.execute()

    logger.debug("Published to channel %s: %d receivers", channel, receivers)
    return receivers


__all__ = [
    "ALGO_EVENT_CHANNEL_PREFIX",
    "ALL_ALGO_EVENT_CHANNELS",
    "DERIBIT_MARKET_CHANNEL",
    "EXCHANGE_EVENT_CHANNEL",
    "MONITORED_CHANNELS",
    "POLY_MARKET_CHANNEL",
    "PUBSUB_STATS_KEY_PREFIX",
    "PUBSUB_STATS_TTL",
    "algo_event_channel",
    "pubsub_publish",
    "report_subscriber_stats",
    "stats_key",
]
