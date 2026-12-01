"""Payment status polling + admin lifecycle endpoint tests (DB mocked)."""
from unittest.mock import patch

import pytest

from app.middleware import auth as auth_mod


@pytest.fixture()
def user_token():
    token = auth_mod.make_token({"id": 7, "username": "budi", "is_admin": False})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_token():
    token = auth_mod.make_token({"id": 1, "username": "admin", "is_admin": True})
    return {"Authorization": f"Bearer {token}"}


TXN = {
    "id": 55,
    "transaction_code": "TRX-1",
    "user_id": 7,
    "status": "paid",
}


def test_status_returns_own_transaction(client, mock_db, user_token):
    with patch(
        "app.models.transaction.Transaction.get_by_code", return_value=TXN
    ):
        resp = client.get(
            "/api/v1/payments/status?order_id=TRX-1", headers=user_token
        )
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["transaction_code"] == "TRX-1"
    assert data["status"] == "paid"


def test_status_other_user_404(client, mock_db, user_token):
    with patch(
        "app.models.transaction.Transaction.get_by_code",
        return_value={**TXN, "user_id": 99},
    ):
        resp = client.get(
            "/api/v1/payments/status?order_id=TRX-1", headers=user_token
        )
    assert resp.status_code == 404


def test_status_requires_auth(client, mock_db):
    resp = client.get("/api/v1/payments/status?order_id=TRX-1")
    assert resp.status_code == 401


def test_advance_requires_admin(client, mock_db, user_token):
    resp = client.post(
        "/api/v1/payments/advance",
        json={"transaction_code": "TRX-1", "to": "shipped"},
        headers=user_token,
    )
    assert resp.status_code == 403


def test_advance_requires_paid(client, mock_db, admin_token):
    with patch(
        "app.models.transaction.Transaction.get_by_code",
        return_value={**TXN, "status": "pending"},
    ):
        resp = client.post(
            "/api/v1/payments/advance",
            json={"transaction_code": "TRX-1", "to": "shipped"},
            headers=admin_token,
        )
    assert resp.status_code == 409


def test_advance_ship_then_complete_ok(client, mock_db, admin_token):
    shipped = {**TXN, "status": "shipped"}
    with patch(
        "app.models.transaction.Transaction.get_by_code",
        side_effect=[TXN, shipped],
    ), patch(
        "app.models.transaction.Transaction.update", return_value=shipped
    ) as update_spy:
        resp = client.post(
            "/api/v1/payments/advance",
            json={"transaction_code": "TRX-1", "to": "shipped"},
            headers=admin_token,
        )
        assert resp.status_code == 200
        resp = client.post(
            "/api/v1/payments/advance",
            json={"transaction_code": "TRX-1", "to": "completed"},
            headers=admin_token,
        )
    assert resp.status_code == 200
    assert update_spy.call_args[0][1]["status"] == "completed"


def test_advance_unknown_target_400(client, mock_db, admin_token):
    resp = client.post(
        "/api/v1/payments/advance",
        json={"transaction_code": "TRX-1", "to": "failed"},
        headers=admin_token,
    )
    assert resp.status_code == 400


def test_retry_token_returns_new_snap_token(client, mock_db, user_token):
    """I5: orders created while Snap token creation failed need a retry path."""
    with patch(
        "app.models.transaction.Transaction.get_by_code",
        return_value={**TXN, "status": "pending"},
    ), patch(
        "app.services.midtrans.is_configured", return_value=True
    ), patch(
        "app.services.midtrans.create_snap_token", return_value="tok-retry-1"
    ) as token_spy:
        resp = client.post(
            "/api/v1/payments/retry-token",
            json={"transaction_code": "TRX-1"},
            headers=user_token,
        )
    assert resp.status_code == 200
    assert resp.get_json()["data"]["snap_token"] == "tok-retry-1"
    token_spy.assert_called_once()


def test_retry_token_other_user_404(client, mock_db, user_token):
    with patch(
        "app.models.transaction.Transaction.get_by_code",
        return_value={**TXN, "user_id": 99},
    ), patch("app.services.midtrans.is_configured", return_value=True):
        resp = client.post(
            "/api/v1/payments/retry-token",
            json={"transaction_code": "TRX-1"},
            headers=user_token,
        )
    assert resp.status_code == 404


def test_retry_token_requires_auth(client, mock_db):
    resp = client.post("/api/v1/payments/retry-token", json={"transaction_code": "TRX-1"})
    assert resp.status_code == 401


def test_retry_token_unconfigured_503(client, mock_db, user_token):
    with patch(
        "app.models.transaction.Transaction.get_by_code", return_value=TXN
    ), patch("app.services.midtrans.is_configured", return_value=False):
        resp = client.post(
            "/api/v1/payments/retry-token",
            json={"transaction_code": "TRX-1"},
            headers=user_token,
        )
    assert resp.status_code == 503


def test_retry_token_non_pending_409(client, mock_db, user_token):
    with patch(
        "app.models.transaction.Transaction.get_by_code",
        return_value={**TXN, "status": "paid"},
    ), patch("app.services.midtrans.is_configured", return_value=True):
        resp = client.post(
            "/api/v1/payments/retry-token",
            json={"transaction_code": "TRX-1"},
            headers=user_token,
        )
    assert resp.status_code == 409
