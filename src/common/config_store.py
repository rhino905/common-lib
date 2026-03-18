"""DynamoDB-backed persistence for trading config.

Replaces the former SQLite-based persistence module.  Provides durable
storage for algo trading configuration (toggles, sample rates, max
contracts) that must survive Redis restarts and box migrations.

Table name is ``monitor_config_{env}`` where *env* comes from the
``MONITOR_ENV`` environment variable (``prod`` or ``dev``).
"""

from __future__ import annotations

import importlib
import logging
import os
from typing import Any, Sequence

logger = logging.getLogger(__name__)

_TABLE_PREFIX = "monitor_config"
_REGION = "us-east-2"
_ENV_VAR = "MONITOR_ENV"
_VALID_ENVS = {"prod", "dev"}
_BATCH_WRITE_LIMIT = 25


class _TableHolder:
    """Lazy-init holder for the DynamoDB Table resource."""

    instance: Any = None


def _get_table_name() -> str:
    """Derive the table name from MONITOR_ENV."""
    env = os.environ[_ENV_VAR]
    if env not in _VALID_ENVS:
        msg = f"{_ENV_VAR} must be one of {_VALID_ENVS}, got {env!r}"
        raise ValueError(msg)
    return f"{_TABLE_PREFIX}_{env}"


def _get_table() -> Any:
    """Return a lazy-initialised boto3 Table resource."""
    if _TableHolder.instance is None:
        resource = importlib.import_module("boto3").resource("dynamodb", region_name=_REGION)
        _TableHolder.instance = resource.Table(_get_table_name())  # pyright: ignore[reportAttributeAccessIssue]
    return _TableHolder.instance


def save_config(key: str, value: str) -> None:
    """Persist a single config key-value pair."""
    _get_table().put_item(Item={"pk": key, "value": value})


def save_config_batch(items: Sequence[tuple[str, str]]) -> None:
    """Persist multiple config key-value pairs in one transaction."""
    table = _get_table()
    for start in range(0, len(items), _BATCH_WRITE_LIMIT):
        chunk = items[start : start + _BATCH_WRITE_LIMIT]
        with table.batch_writer() as batch:
            for key, value in chunk:
                batch.put_item(Item={"pk": key, "value": value})


def load_all_config() -> dict[str, str]:
    """Load all config key-value pairs."""
    table = _get_table()
    response = table.scan(ProjectionExpression="pk, #v", ExpressionAttributeNames={"#v": "value"})
    items = response["Items"]
    # Handle pagination for large tables
    while "LastEvaluatedKey" in response:
        response = table.scan(
            ProjectionExpression="pk, #v",
            ExpressionAttributeNames={"#v": "value"},
            ExclusiveStartKey=response["LastEvaluatedKey"],
        )
        items.extend(response["Items"])
    return {item["pk"]: item["value"] for item in items}


async def restore_to_redis(redis: Any) -> None:
    """Restore persisted config from DynamoDB into Redis.

    Call this on service startup, before initialize_algo_trading_defaults.
    Config keys are restored via SET (so SETNX defaults won't overwrite them).
    """
    from .redis_protocol.typing import ensure_awaitable

    config = load_all_config()
    if config:
        pipe = redis.pipeline()
        for key, value in config.items():
            pipe.set(key, value)
        await ensure_awaitable(pipe.execute())
        logger.info("Restored %d config keys from DynamoDB", len(config))


__all__ = [
    "load_all_config",
    "restore_to_redis",
    "save_config",
    "save_config_batch",
]
