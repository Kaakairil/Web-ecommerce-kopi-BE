"""Midtrans Snap REST wrapper: token creation, signature verification, status mapping.

No third-party SDK: stdlib urllib + hashlib/hmac only.
"""

import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request

from app.config import Config


class MidtransError(Exception):
    """Raised when the Snap token API call fails or returns no token."""


def is_configured() -> bool:
    return bool(Config.MIDTRANS_SERVER_KEY)


def create_snap_token(transaction: dict, items: list) -> str:
    """POST to the Snap API and return the redirect token.

    `transaction` needs `transaction_code` and `total_amount`; items need
    `id`, `price`, `quantity`, `name`.
    """
    payload = {
        "transaction_details": {
            "order_id": transaction["transaction_code"],
            "gross_amount": f"{float(transaction['total_amount']):.2f}",
        },
        "item_details": [
            {
                "id": str(item["id"]),
                "price": float(item["price"]),
                "quantity": int(item["quantity"]),
                "name": item["name"],
            }
            for item in items
        ],
        "credit_card": {"secure": True},
    }
    notification_url = Config.MIDTRANS_NOTIFICATION_URL
    if notification_url:
        payload["notification_urls"] = [notification_url]

    req = urllib.request.Request(
        f"{Config.MIDTRANS_API_BASE}/snap/transactions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Basic "
            + base64.b64encode(f"{Config.MIDTRANS_SERVER_KEY}:".encode()).decode(),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            if resp.status != 201 or "token" not in data:
                raise MidtransError(f"unexpected Snap response: {data}")
            return data["token"]
    except MidtransError:
        raise
    except Exception as exc:  # URLError, timeout, JSON errors
        raise MidtransError(str(exc)) from exc


def verify_signature(order_id: str, status_code: str, gross_amount: str, sig_received: str) -> bool:
    expected = hashlib.sha512(
        f"{order_id}{status_code}{gross_amount}{Config.MIDTRANS_SERVER_KEY}".encode()
    ).hexdigest()
    return hmac.compare_digest(expected, sig_received or "")


def map_status(fraud_status: str, transaction_status: str) -> str:
    if transaction_status in ("capture", "settlement"):
        # A captured payment still under fraud review is not payable yet.
        return "paid" if fraud_status == "success" else "pending"
    if transaction_status in ("deny", "cancel"):
        return "cancelled"
    if transaction_status == "expire":
        return "expired"
    return "pending"
