"""Restock service tests (DB mocked via mock_db fixture)."""
from unittest.mock import call, patch

from app.models.stock import Stock
from app.models.transaction import TransactionItem
from app.services.restock import restore_stock


def test_restock_adds_quantities(mock_db):
    items = [
        {"product_id": 1, "quantity": 3},
        {"product_id": 2, "quantity": 2},
    ]
    with patch.object(
        TransactionItem, "get_by_transaction_id", return_value=items
    ) as items_spy, patch.object(
        Stock, "get_by_product_id", side_effect=[{"product_id": 1, "quantity": 10}, {"product_id": 2, "quantity": 5}]
    ), patch.object(
        Stock, "update_by_product_id", return_value={}
    ) as update_spy:
        restored = restore_stock(55)
    assert restored == 2
    items_spy.assert_called_once_with(55)
    calls = update_spy.call_args_list
    assert calls[0] == call(1, {"quantity": 13})
    assert calls[1] == call(2, {"quantity": 7})


def test_restock_skips_missing_stock_row(mock_db):
    items = [{"product_id": 99, "quantity": 1}]
    with patch.object(
        TransactionItem, "get_by_transaction_id", return_value=items
    ), patch.object(Stock, "get_by_product_id", return_value=None), patch.object(
        Stock, "update_by_product_id"
    ) as update_spy:
        restored = restore_stock(56)
    assert restored == 0
    update_spy.assert_not_called()


def test_restock_zero_items_noop(mock_db):
    with patch.object(
        TransactionItem, "get_by_transaction_id", return_value=[]
    ), patch.object(Stock, "get_by_product_id") as get_spy, patch.object(
        Stock, "update_by_product_id"
    ) as update_spy:
        restored = restore_stock(57)
    assert restored == 0
    get_spy.assert_not_called()
    update_spy.assert_not_called()
