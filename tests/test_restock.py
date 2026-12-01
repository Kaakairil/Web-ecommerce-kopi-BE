"""Restock service tests (DB mocked via mock_db fixture)."""
from app.services.restock import restore_stock


def test_restock_uses_atomic_rpc(mock_db):
    """I4: spec mandates locked-update pattern — restock goes through a SQL
    RPC (row-locked increment), not app-level read-then-write."""
    mock_db.rpc.return_value = {"restored": 2}
    result = restore_stock(55)
    mock_db.rpc.assert_called_once_with("restore_stock", {"p_transaction_id": 55})
    assert result == 2


def test_restock_zero_items_noop(mock_db):
    mock_db.rpc.return_value = {"restored": 0}
    result = restore_stock(57)
    mock_db.rpc.assert_called_once_with("restore_stock", {"p_transaction_id": 57})
    assert result == 0


def test_restock_handles_non_dict_result(mock_db):
    mock_db.rpc.return_value = None
    assert restore_stock(58) == 0
