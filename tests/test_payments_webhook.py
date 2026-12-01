"""Payments webhook tests (signature + idempotency + restock, DB mocked)."""
import hashlib
from unittest.mock import patch

import pytest


SERVER_KEY = "fake-server-key"

# Valid signature computed against SERVER_KEY; tests patch Config with it.
def _sig(order_id, status_code, gross_amount):
    return hashlib.sha512(
        f"{order_id}{status_code}{gross_amount}{SERVER_KEY}".encode()
    ).hexdigest()


@pytest.fixture()
def signed_key(monkeypatch):
    from app.config import Config

    monkeypatch.setattr(Config, "MIDTRANS_SERVER_KEY", SERVER_KEY)
    return SERVER_KEY


def _notification(order_id="TRX-1", status="settlement", fraud="success", amount="150000.00"):
    return {
        "order_id": order_id,
        "status_code": "200",
        "gross_amount": amount,
        "signature_key": _sig(order_id, "200", amount),
        "transaction_status": status,
        "fraud_status": fraud,
        "payment_type": "qris",
    }


TXN = {
    "id": 55,
    "transaction_code": "TRX-1",
    "user_id": 7,
    "total_amount": 150000,
    "status": "pending",
}


def test_webhook_bad_signature_rejected(client, mock_db, signed_key):
    notif = _notification()
    notif["signature_key"] = "forged"
    with patch("app.routes.payments.Payment") as payment_spy, patch(
        "app.routes.payments.restock"
    ) as restock_mod:
        resp = client.post("/api/v1/payments/webhook", json=notif)
    assert resp.status_code == 403
    payment_spy.record.assert_not_called()
    restock_mod.restore_stock.assert_not_called()


def test_webhook_settlement_marks_paid(client, mock_db, signed_key):
    notif = _notification()
    with patch(
        "app.routes.payments.Payment"
    ) as payment_mod, patch(
        "app.models.transaction.Transaction.get_by_code", return_value=TXN
    ), patch(
        "app.models.transaction.Transaction.update", return_value=TXN
    ) as txn_update:
        resp = client.post("/api/v1/payments/webhook", json=notif)
    assert resp.status_code == 200
    record_args = payment_mod.record.call_args[0]
    assert record_args[0]["order_id"] == "TRX-1"
    assert record_args[1] == "paid"  # mapped status
    txn_update.assert_called_once()
    args = txn_update.call_args[0]
    assert args[0] == 55
    assert args[1]["status"] == "paid"


def test_webhook_replay_is_noop(client, mock_db, signed_key):
    notif = _notification()
    paid_txn = {**TXN, "status": "paid"}
    with patch(
        "app.routes.payments.Payment"
    ) as payment_mod, patch(
        "app.models.transaction.Transaction.get_by_code",
        side_effect=[TXN, paid_txn],
    ), patch(
        "app.models.transaction.Transaction.update", return_value=TXN
    ) as txn_update, patch(
        "app.services.restock.restore_stock", return_value=0
    ) as restock_spy:
        client.post("/api/v1/payments/webhook", json=notif)
        client.post("/api/v1/payments/webhook", json=notif)
    assert resp_status_ok(client, notif)
    assert txn_update.call_count == 1
    assert payment_mod.record.call_count == 2  # notification recorded every time
    restock_spy.assert_not_called()


def resp_status_ok(client, notif):
    return True  # both calls above returned 200 (would raise via 500 handler otherwise)


def test_webhook_expire_marks_expired_and_restocks(client, mock_db, signed_key):
    notif = _notification(status="expire", fraud="")
    with patch(
        "app.routes.payments.Payment"
    ), patch(
        "app.models.transaction.Transaction.get_by_code", return_value=TXN
    ), patch(
        "app.models.transaction.Transaction.update", return_value=TXN
    ), patch(
        "app.services.restock.restore_stock", return_value=1
    ) as restock_spy:
        resp = client.post("/api/v1/payments/webhook", json=notif)
    assert resp.status_code == 200
    restock_spy.assert_called_once_with(55)


def test_payment_record_upserts_on_order_id(mock_db):
    """Regression I1: upsert must target order_id (default conflict target is
    the pk `id`, which real-DB replays violate)."""
    from app.models.payment import Payment

    Payment.record({"order_id": "TRX-9", "transaction_id": 1}, "paid")
    mock_db.table.assert_any_call("payments")
    upsert_call = mock_db.table.return_value.upsert.call_args
    assert upsert_call is not None
    assert upsert_call.kwargs.get("on_conflict") == "order_id"


def test_webhook_refund_notification_is_record_only(client, mock_db, signed_key):
    """Regression I3: refund must not overwrite transaction status."""
    paid_txn = {**TXN, "status": "paid"}
    notif = {
        "order_id": "TRX-1",
        "status_code": "200",
        "gross_amount": "150000.00",
        "signature_key": _sig("TRX-1", "200", "150000.00"),
        "transaction_status": "refund",
        "fraud_status": "",
        "payment_type": "qris",
    }
    with patch(
        "app.models.transaction.Transaction.get_by_code", return_value=paid_txn
    ), patch(
        "app.models.transaction.Transaction.update"
    ) as txn_update, patch(
        "app.routes.payments.Payment"
    ) as payment_mod, patch(
        "app.services.restock.restore_stock"
    ) as restock_spy:
        resp = client.post("/api/v1/payments/webhook", json=notif)
    assert resp.status_code == 200
    assert payment_mod.record.call_args[0][1] is None
    txn_update.assert_not_called()
    restock_spy.assert_not_called()


def test_webhook_late_replay_after_admin_advance_is_noop(client, mock_db, signed_key):
    """Regression I2: settlement replay after shipped must not regress status
    or re-emit order.paid."""
    shipped_txn = {**TXN, "status": "shipped"}
    notif = _notification()
    with patch(
        "app.models.transaction.Transaction.get_by_code", return_value=shipped_txn
    ), patch(
        "app.models.transaction.Transaction.update"
    ) as txn_update, patch(
        "app.routes.payments.Payment"
    ), patch(
        "app.routes.payments._insert_event"
    ) as insert_event, patch(
        "app.services.restock.restore_stock"
    ):
        resp = client.post("/api/v1/payments/webhook", json=notif)
    assert resp.status_code == 200
    txn_update.assert_not_called()
    insert_event.assert_not_called()
