"""I4 regressions: webhook unratest-limited; /admin/transactions unpaginated.

Webhook signature check is cheap sha512 — but unknown-order 404s and DB
writes make it worth a limiter class anyway (it's the only public POST
without one). Admin transactions list loads every transaction + every user
into memory to render one page.
"""
import hashlib
from unittest.mock import patch

SERVER_KEY = "fake-server-key"


def _sig(order_id, status_code, gross_amount):
    return hashlib.sha512(
        f"{order_id}{status_code}{gross_amount}{SERVER_KEY}".encode()
    ).hexdigest()


def _notif(order_id="TRX-1"):
    return {
        "order_id": order_id,
        "status_code": "200",
        "gross_amount": "150000.00",
        "signature_key": _sig(order_id, "200", "150000.00"),
        "transaction_status": "settlement",
        "fraud_status": "success",
        "payment_type": "qris",
    }


def test_webhook_is_rate_limited(client, mock_db, monkeypatch):
    from app.config import Config
    from app.middleware.rate_limit import reset_buckets

    monkeypatch.setattr(Config, "MIDTRANS_SERVER_KEY", SERVER_KEY)
    reset_buckets()
    for _ in range(120):
        client.post("/api/v1/payments/webhook", json=_notif())
    resp = client.post("/api/v1/payments/webhook", json=_notif())
    assert resp.status_code == 429, "webhook accepts unlimited requests"


def test_admin_transactions_paginates(client, mock_db):
    from app.middleware import auth as auth_mod

    token = {"Authorization": f"Bearer {auth_mod.make_token({'id': 1, 'username': 'admin', 'is_admin': True})}"}

    many = [{"id": i, "transaction_code": f"T{i}", "user_id": 2, "total_amount": 1,
             "status": "pending", "payment_method": None, "shipping_address": None,
             "created_at": "2026-01-01T00:00:00"} for i in range(30)]

    from app.models.transaction import Transaction

    with patch.object(Transaction, "get_all", return_value=many) as get_all:
        resp = client.get("/api/v1/admin/transactions", headers=token)
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert len(data) <= 20, f"returned all {len(data)} rows, no pagination"
    get_all.assert_called_once()
