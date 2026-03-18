"""Tests for common.config_store DynamoDB-backed config storage."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from common import config_store


@pytest.fixture(autouse=True)
def _reset_table_holder(monkeypatch: pytest.MonkeyPatch):
    """Reset lazy table holder and set MONITOR_ENV for each test."""
    config_store._TableHolder.instance = None
    monkeypatch.setenv("MONITOR_ENV", "dev")
    yield
    config_store._TableHolder.instance = None


@pytest.fixture()
def mock_table():
    """Return a mock DynamoDB table."""
    table = MagicMock()
    config_store._TableHolder.instance = table
    return table


def test_get_table_name_prod(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MONITOR_ENV", "prod")
    assert config_store._get_table_name() == "monitor_config_prod"


def test_get_table_name_dev(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MONITOR_ENV", "dev")
    assert config_store._get_table_name() == "monitor_config_dev"


def test_get_table_name_invalid(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MONITOR_ENV", "staging")
    with pytest.raises(ValueError, match="must be one of"):
        config_store._get_table_name()


def test_get_table_name_missing(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("MONITOR_ENV", raising=False)
    with pytest.raises(KeyError):
        config_store._get_table_name()


def test_save_config(mock_table: MagicMock):
    config_store.save_config("key1", "val1")
    mock_table.put_item.assert_called_once_with(Item={"pk": "key1", "value": "val1"})


def test_save_config_batch(mock_table: MagicMock):
    batch_ctx = MagicMock()
    mock_table.batch_writer.return_value.__enter__ = MagicMock(return_value=batch_ctx)
    mock_table.batch_writer.return_value.__exit__ = MagicMock(return_value=False)

    config_store.save_config_batch([("a", "1"), ("b", "2")])

    assert batch_ctx.put_item.call_count == 2
    batch_ctx.put_item.assert_any_call(Item={"pk": "a", "value": "1"})
    batch_ctx.put_item.assert_any_call(Item={"pk": "b", "value": "2"})


def test_load_all_config(mock_table: MagicMock):
    mock_table.scan.return_value = {
        "Items": [
            {"pk": "key1", "value": "val1"},
            {"pk": "key2", "value": "val2"},
        ]
    }
    result = config_store.load_all_config()
    assert result == {"key1": "val1", "key2": "val2"}


def test_load_all_config_empty(mock_table: MagicMock):
    mock_table.scan.return_value = {"Items": []}
    assert config_store.load_all_config() == {}


def test_load_all_config_pagination(mock_table: MagicMock):
    mock_table.scan.side_effect = [
        {"Items": [{"pk": "a", "value": "1"}], "LastEvaluatedKey": {"pk": "a"}},
        {"Items": [{"pk": "b", "value": "2"}]},
    ]
    result = config_store.load_all_config()
    assert result == {"a": "1", "b": "2"}
    assert mock_table.scan.call_count == 2


async def test_restore_to_redis(mock_table: MagicMock):
    mock_table.scan.return_value = {"Items": [{"pk": "cfg_key", "value": "cfg_val"}]}

    pipe = MagicMock()
    pipe.execute = AsyncMock(return_value=[])
    redis = MagicMock()
    redis.pipeline = MagicMock(return_value=pipe)

    with patch(
        "common.redis_protocol.typing.ensure_awaitable",
        side_effect=lambda x: x,
    ):
        await config_store.restore_to_redis(redis)

    pipe.set.assert_called_once_with("cfg_key", "cfg_val")


async def test_restore_to_redis_empty_no_pipelines(mock_table: MagicMock):
    mock_table.scan.return_value = {"Items": []}

    redis = MagicMock()
    redis.pipeline = MagicMock()

    with patch(
        "common.redis_protocol.typing.ensure_awaitable",
        side_effect=lambda x: x,
    ):
        await config_store.restore_to_redis(redis)

    redis.pipeline.assert_not_called()
