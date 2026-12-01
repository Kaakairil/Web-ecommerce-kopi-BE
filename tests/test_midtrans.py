"""Tests for the Midtrans Snap service module."""

import base64
import hashlib
import json
import unittest.mock as mock

import pytest

from app.services import midtrans


def test_not_configured_when_no_key(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "")
    assert midtrans.is_configured() is False


def test_configured_when_key_set(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "SB-test-key")
    assert midtrans.is_configured() is True


def _snap_response(token):
    resp = mock.MagicMock()
    resp.read.return_value = json.dumps({"token": token}).encode()
    resp.status = 201
    resp.__enter__.return_value = resp
    return resp


def test_create_snap_token_posts_to_sandbox_api(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "SB-test-key")
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_IS_SANDBOX", True)
    resp = _snap_response("snap-tok-1")
    with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
        token = midtrans.create_snap_token(
            {"transaction_code": "TRX-1", "total_amount": 150000},
            [{"id": "P1", "price": 50000, "quantity": 3, "name": "Kopi"}],
        )
    assert token == "snap-tok-1"
    req = urlopen.call_args[0][0]
    assert req.full_url == "https://api.sandbox.midtrans.com/v2/snap/transactions"
    assert req.get_header("Authorization") == "Basic " + base64.b64encode(
        b"SB-test-key:"
    ).decode()
    body = json.loads(req.data.decode())
    assert body["transaction_details"]["order_id"] == "TRX-1"
    assert body["transaction_details"]["gross_amount"] == "150000.00"
    assert body["item_details"][0]["id"] == "P1"


def test_create_snap_token_includes_notification_url(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "SB-test-key")
    monkeypatch.setattr(
        midtrans.Config, "MIDTRANS_NOTIFICATION_URL", "https://tunnel.example/api/v1/payments/webhook"
    )
    resp = _snap_response("t")
    with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
        midtrans.create_snap_token({"transaction_code": "TRX-2", "total_amount": 10000}, [])
    body = json.loads(urlopen.call_args[0][0].data.decode())
    assert body["credit_card"]["secure"] is True
    assert "notification_urls" in body or "notification_url" in body


def test_create_snap_token_raises_on_http_error(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "SB-test-key")
    with mock.patch("urllib.request.urlopen", side_effect=Exception("boom")):
        with pytest.raises(midtrans.MidtransError):
            midtrans.create_snap_token({"transaction_code": "TRX-3", "total_amount": 1}, [])


def test_verify_signature_accepts_valid(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "fake-server-key")
    expected = hashlib.sha512(
        b"TRX-1" + b"200" + b"150000.00" + b"fake-server-key"
    ).hexdigest()
    assert (
        midtrans.verify_signature("TRX-1", "200", "150000.00", expected) is True
    )


def test_verify_signature_rejects_forged(monkeypatch):
    monkeypatch.setattr(midtrans.Config, "MIDTRANS_SERVER_KEY", "fake-server-key")
    wrong = hashlib.sha512(b"forged").hexdigest()
    assert midtrans.verify_signature("TRX-1", "200", "150000.00", wrong) is False


def test_map_status_all_branches():
    # Midtrans only sends fraud_status for card payments: settlement (QRIS/VA)
    # is paid unconditionally; capture is fraud-gated.
    assert midtrans.map_status("", "settlement") == "paid"
    assert midtrans.map_status("success", "settlement") == "paid"
    assert midtrans.map_status("success", "capture") == "paid"
    assert midtrans.map_status("challenge", "capture") == "pending"
    assert midtrans.map_status("", "deny") == "cancelled"
    assert midtrans.map_status("", "cancel") == "cancelled"
    assert midtrans.map_status("", "expire") == "expired"
    assert midtrans.map_status("", "pending") == "pending"


def test_map_status_unknown_is_none():
    # Unknown statuses (refund etc.) are record-only, never written.
    assert midtrans.map_status("", "refund") is None
    assert midtrans.map_status("", "whatever") is None
