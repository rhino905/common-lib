"""Tests for kalshi_api order_operations."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from common.data_models.trading import OrderStatus
from common.kalshi_api.client_helpers.errors import KalshiClientError
from common.kalshi_api.order_operations import OrderMetadataManager, OrderOperations


class TestOrderMetadataManager:
    @pytest.fixture
    def manager(self):
        return OrderMetadataManager(trade_store_errors=(ValueError, RuntimeError))

    def test_attach_trade_store_success(self, manager):
        store = MagicMock()
        manager.attach_trade_store(store)
        assert manager._trade_store is store

    def test_attach_trade_store_none(self, manager):
        with pytest.raises(KalshiClientError) as exc_info:
            manager.attach_trade_store(None)
        assert "must not be None" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_fetch_metadata_success(self, manager):
        store = MagicMock()
        store.get_order_metadata = AsyncMock(return_value={"trade_rule": "rule1", "trade_reason": "reason1"})
        manager._trade_store = store

        metadata = await manager.fetch_metadata("order-123")

        assert metadata == {"trade_rule": "rule1", "trade_reason": "reason1"}

    @pytest.mark.asyncio
    async def test_fetch_metadata_store_error(self, manager):
        store = MagicMock()
        store.get_order_metadata = AsyncMock(side_effect=ValueError("store error"))
        manager._trade_store = store

        with pytest.raises(KalshiClientError) as exc_info:
            await manager.fetch_metadata("order-123")

        assert "Failed to fetch" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_fetch_metadata_empty(self, manager):
        store = MagicMock()
        store.get_order_metadata = AsyncMock(return_value={})
        manager._trade_store = store

        with pytest.raises(KalshiClientError) as exc_info:
            await manager.fetch_metadata("order-123")

        assert "missing" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_require_trade_store_not_configured(self, manager):
        with pytest.raises(KalshiClientError) as exc_info:
            await manager._require_trade_store()

        assert "not configured" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_require_trade_store_with_init(self, manager):
        store = MagicMock()
        store.initialize = MagicMock(return_value=None)
        manager._trade_store = store

        result = await manager._require_trade_store()

        assert result is store
        store.initialize.assert_called_once()

    @pytest.mark.asyncio
    async def test_require_trade_store_async_init(self, manager):
        store = MagicMock()
        store.initialize = AsyncMock()
        manager._trade_store = store

        result = await manager._require_trade_store()

        assert result is store
        store.initialize.assert_called_once()

    @pytest.mark.asyncio
    async def test_require_trade_store_init_error(self, manager):
        store = MagicMock()
        store.initialize = MagicMock(side_effect=ValueError("init error"))
        manager._trade_store = store

        with pytest.raises(KalshiClientError) as exc_info:
            await manager._require_trade_store()

        assert "Failed to initialize" in str(exc_info.value)


class TestOrderOperations:
    @pytest.fixture
    def mock_request_builder(self):
        builder = MagicMock()
        builder.build_request_context = MagicMock(return_value=("GET", "http://url", {}, "op"))
        builder.execute_request = AsyncMock(return_value={})
        return builder

    @pytest.fixture
    def order_ops(self, mock_request_builder):
        return OrderOperations(mock_request_builder)

    def test_init(self, order_ops):
        assert order_ops._request_builder is not None

    def test_attach_trade_store(self, order_ops):
        store = MagicMock()
        order_ops.attach_trade_store(store)
        assert order_ops._metadata_manager._trade_store is store

    @pytest.mark.asyncio
    async def test_cancel_order_success(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"status": "cancelled"})

        result = await order_ops.cancel_order("order-123")

        assert result == {"status": "cancelled"}
        mock_request_builder.build_request_context.assert_called_once()

    @pytest.mark.asyncio
    async def test_cancel_order_empty_id(self, order_ops):
        with pytest.raises(KalshiClientError) as exc_info:
            await order_ops.cancel_order("")

        assert "must be provided" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_order_empty_id(self, order_ops):
        with pytest.raises(KalshiClientError) as exc_info:
            await order_ops.get_order("")

        assert "must be provided" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_fills_success(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"fills": [{"fill_id": "1"}]})

        with patch("common.kalshi_api.order_operations.normalise_rp_fill", return_value={"normalized": True}) as mock_norm:
            result = await order_ops.get_fills("order-123")

            assert result == [{"normalized": True}]
            mock_norm.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_fills_empty_id(self, order_ops):
        with pytest.raises(KalshiClientError) as exc_info:
            await order_ops.get_fills("")

        assert "must be provided" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_fills_not_dict_response(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value=[])

        with pytest.raises(KalshiClientError) as exc_info:
            await order_ops.get_fills("order-123")

        assert "not a JSON object" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_fills_not_list(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"fills": "not a list"})

        with pytest.raises(KalshiClientError) as exc_info:
            await order_ops.get_fills("order-123")

        assert "not a list" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_get_fills_item_not_dict(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"fills": ["not a dict"]})

        with pytest.raises(KalshiClientError) as exc_info:
            await order_ops.get_fills("order-123")

        assert "must be a JSON object" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_create_order_success(self, order_ops, mock_request_builder):
        order_request = MagicMock()
        order_request.trade_rule = "peak"
        order_request.trade_reason = "Algorithm signal: peak"

        mock_request_builder.execute_request = AsyncMock(
            return_value={
                "order": {
                    "order_id": "new-order-123",
                    "client_order_id": "client-123",
                    "status": "executed",
                    "ticker": "ABC",
                    "side": "yes",
                    "action": "buy",
                    "type": "limit",
                    "fill_count_fp": "1.00",
                    "initial_count_fp": "1.00",
                    "taker_fill_cost_dollars": "0.9200",
                    "taker_fees_dollars": "0.0100",
                    "maker_fees_dollars": "0.0000",
                    "created_time": "2026-03-13T05:15:36.092548Z",
                },
            },
        )

        with patch("common.kalshi_api.order_operations.build_order_payload") as mock_build:
            mock_build.return_value = {"ticker": "ABC"}

            result = await order_ops.create_order(order_request)

            mock_build.assert_called_once_with(order_request)
            assert result.order_id == "new-order-123"
            assert result.filled_count == 1
            assert result.fees_cents == 1

    @pytest.mark.asyncio
    async def test_create_order_canceled(self, order_ops, mock_request_builder):
        order_request = MagicMock()
        order_request.trade_rule = "peak"
        order_request.trade_reason = "Algorithm signal: peak"

        mock_request_builder.execute_request = AsyncMock(
            return_value={
                "order": {
                    "order_id": "canceled-order-456",
                    "client_order_id": "client-456",
                    "status": "canceled",
                    "ticker": "ABC",
                    "side": "yes",
                    "action": "sell",
                    "type": "limit",
                    "fill_count_fp": "0.00",
                    "initial_count_fp": "1.00",
                    "taker_fill_cost_dollars": "0.0000",
                    "taker_fees_dollars": "0.0000",
                    "maker_fees_dollars": "0.0000",
                    "created_time": "2026-03-13T05:15:41.913259Z",
                },
            },
        )

        with patch("common.kalshi_api.order_operations.build_order_payload") as mock_build:
            mock_build.return_value = {"ticker": "ABC"}

            result = await order_ops.create_order(order_request)

            assert result.order_id == "canceled-order-456"
            assert result.status == OrderStatus.CANCELLED
            assert result.filled_count == 0
            assert result.average_fill_price_cents is None

    @pytest.mark.asyncio
    async def test_create_order_invalid_request(self, order_ops):
        order_request = MagicMock()

        with patch("common.kalshi_api.order_operations.build_order_payload") as mock_build:
            mock_build.side_effect = ValueError("invalid order")

            with pytest.raises(KalshiClientError):
                await order_ops.create_order(order_request)

    @pytest.mark.asyncio
    async def test_create_order_missing_order_id(self, order_ops, mock_request_builder):
        order_request = MagicMock()

        mock_request_builder.execute_request = AsyncMock(return_value={})

        with patch("common.kalshi_api.order_operations.build_order_payload") as mock_build:
            mock_build.return_value = {"ticker": "ABC"}

            with pytest.raises(KalshiClientError) as exc_info:
                await order_ops.create_order(order_request)

            assert "missing order_id" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_amend_order_price(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"ok": True})
        result = await order_ops.amend_order("order-1", price_cents=50)
        assert result == {"ok": True}

    @pytest.mark.asyncio
    async def test_amend_order_count(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"ok": True})
        result = await order_ops.amend_order("order-1", count=10)
        assert result == {"ok": True}

    @pytest.mark.asyncio
    async def test_amend_order_empty_id(self, order_ops):
        with pytest.raises(KalshiClientError, match="must be provided"):
            await order_ops.amend_order("")

    @pytest.mark.asyncio
    async def test_amend_order_no_changes(self, order_ops):
        with pytest.raises(KalshiClientError, match="At least one"):
            await order_ops.amend_order("order-1")

    @pytest.mark.asyncio
    async def test_decrease_order_reduce_by(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"ok": True})
        result = await order_ops.decrease_order("order-1", reduce_by=5)
        assert result == {"ok": True}

    @pytest.mark.asyncio
    async def test_decrease_order_reduce_to(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"ok": True})
        result = await order_ops.decrease_order("order-1", reduce_to=3)
        assert result == {"ok": True}

    @pytest.mark.asyncio
    async def test_decrease_order_empty_id(self, order_ops):
        with pytest.raises(KalshiClientError, match="must be provided"):
            await order_ops.decrease_order("")

    @pytest.mark.asyncio
    async def test_decrease_order_both_params(self, order_ops):
        with pytest.raises(KalshiClientError, match="exactly one"):
            await order_ops.decrease_order("order-1", reduce_by=5, reduce_to=3)

    @pytest.mark.asyncio
    async def test_decrease_order_no_params(self, order_ops):
        with pytest.raises(KalshiClientError, match="exactly one"):
            await order_ops.decrease_order("order-1")

    @pytest.mark.asyncio
    async def test_batch_cancel_orders(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"ok": True})
        result = await order_ops.batch_cancel_orders(["id1", "id2"])
        assert result == {"ok": True}

    @pytest.mark.asyncio
    async def test_batch_cancel_orders_empty(self, order_ops):
        with pytest.raises(KalshiClientError, match="at least one"):
            await order_ops.batch_cancel_orders([])

    @pytest.mark.asyncio
    async def test_batch_cancel_orders_exceeds_max(self, order_ops):
        with pytest.raises(KalshiClientError, match="exceeds maximum"):
            await order_ops.batch_cancel_orders([f"id{i}" for i in range(21)])

    @pytest.mark.asyncio
    async def test_batch_cancel_orders_empty_string(self, order_ops):
        with pytest.raises(KalshiClientError, match="non-empty"):
            await order_ops.batch_cancel_orders(["id1", ""])

    @pytest.mark.asyncio
    async def test_get_queue_position(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"position": 5})
        result = await order_ops.get_queue_position("order-1")
        assert result == {"position": 5}

    @pytest.mark.asyncio
    async def test_get_queue_position_empty_id(self, order_ops):
        with pytest.raises(KalshiClientError, match="must be provided"):
            await order_ops.get_queue_position("")

    @pytest.mark.asyncio
    async def test_get_queue_positions(self, order_ops, mock_request_builder):
        mock_request_builder.execute_request = AsyncMock(return_value={"positions": []})
        result = await order_ops.get_queue_positions(["id1", "id2"])
        assert result == {"positions": []}

    @pytest.mark.asyncio
    async def test_get_queue_positions_empty_list(self, order_ops):
        with pytest.raises(KalshiClientError, match="At least one"):
            await order_ops.get_queue_positions([])

    @pytest.mark.asyncio
    async def test_get_queue_positions_empty_string(self, order_ops):
        with pytest.raises(KalshiClientError, match="non-empty"):
            await order_ops.get_queue_positions(["id1", ""])


class TestBatchHelpers:
    def test_validate_order_id_list_empty(self):
        from common.kalshi_api.order_operations import _validate_order_id_list

        with pytest.raises(KalshiClientError, match="At least one"):
            _validate_order_id_list([])

    def test_validate_order_id_list_blank_entry(self):
        from common.kalshi_api.order_operations import _validate_order_id_list

        with pytest.raises(KalshiClientError, match="non-empty"):
            _validate_order_id_list(["a", ""])

    def test_validate_order_id_list_valid(self):
        from common.kalshi_api.order_operations import _validate_order_id_list

        _validate_order_id_list(["a", "b"])

    def test_build_batch_payloads(self):
        from common.kalshi_api.order_operations import _build_batch_payloads

        req = MagicMock()
        with patch("common.kalshi_api.order_operations.build_order_payload", return_value={"ticker": "T"}):
            result = _build_batch_payloads([req])
            assert result == [{"ticker": "T"}]

    def test_build_batch_payloads_error(self):
        from common.kalshi_api.order_operations import _build_batch_payloads

        req = MagicMock()
        with patch("common.kalshi_api.order_operations.build_order_payload", side_effect=ValueError("bad")):
            with pytest.raises(KalshiClientError):
                _build_batch_payloads([req])

    def test_parse_batch_response_not_dict(self):
        from common.kalshi_api.order_operations import _parse_batch_response

        with pytest.raises(KalshiClientError, match="not a JSON object"):
            _parse_batch_response([], [])

    def test_parse_batch_response_missing_orders(self):
        from common.kalshi_api.order_operations import _parse_batch_response

        with pytest.raises(KalshiClientError, match="missing"):
            _parse_batch_response({}, [])

    def test_parse_batch_response_count_mismatch(self):
        from common.kalshi_api.order_operations import _parse_batch_response

        with pytest.raises(KalshiClientError, match="does not match"):
            _parse_batch_response({"orders": [{}]}, [])

    def test_parse_batch_response_entry_not_dict(self):
        from common.kalshi_api.order_operations import _parse_batch_response

        req = MagicMock()
        with pytest.raises(KalshiClientError, match="not a JSON object"):
            _parse_batch_response({"orders": ["bad"]}, [req])

    def test_parse_batch_response_success(self):
        from common.data_models.trading import OrderAction, OrderSide, OrderType
        from common.kalshi_api.order_operations import _parse_batch_response

        req = MagicMock()
        req.ticker = "T1"
        req.side = OrderSide.YES
        req.action = OrderAction.BUY
        req.order_type = OrderType.LIMIT
        req.trade_rule = "peak"
        req.trade_reason = "Algorithm signal: peak weather"
        req.client_order_id = "cid"
        entry = {"order_id": "oid-1", "status": "resting"}
        result = _parse_batch_response({"orders": [entry]}, [req])
        assert len(result) == 1
        assert result[0].order_response.order_id == "oid-1"

    def test_parse_batch_response_error_entry(self):
        from common.kalshi_api.order_operations import _parse_batch_response

        req = MagicMock()
        entry = {"error_code": "INSUFFICIENT_FUNDS", "error_message": "Not enough"}
        result = _parse_batch_response({"orders": [entry]}, [req])
        assert result[0].error_code == "INSUFFICIENT_FUNDS"
        assert result[0].order_response is None

    def test_parse_batch_response_missing_status(self):
        from common.kalshi_api.order_operations import _parse_batch_response

        req = MagicMock()
        entry = {"order_id": "oid-1"}
        with pytest.raises(KalshiClientError, match="missing 'status'"):
            _parse_batch_response({"orders": [entry]}, [req])

    def test_parse_batch_order_status_valid(self):
        from common.kalshi_api.order_operations import _parse_batch_order_status

        assert _parse_batch_order_status("resting") == OrderStatus.RESTING

    def test_parse_batch_order_status_invalid(self):
        from common.kalshi_api.order_operations import _parse_batch_order_status

        with pytest.raises(KalshiClientError, match="Unknown"):
            _parse_batch_order_status("invalid_status")
