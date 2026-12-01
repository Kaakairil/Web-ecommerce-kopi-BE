"""Payments routes: Midtrans webhook (server-to-server, signature = auth),
status polling, and admin order lifecycle.
"""
from flask import Blueprint, g, jsonify, request

from app import supabase_client
from app.middleware.auth import require_admin, require_auth
from app.models.payment import Payment
from app.models.transaction import Transaction
from app.services import midtrans, restock

bp = Blueprint("payments", __name__)


def _insert_event(event_type: str, payload: dict) -> None:
    supabase_client.db.table("events").insert(
        {"event_type": event_type, "payload": payload}
    ).execute()


@bp.route("/payments/webhook", methods=["POST"])
def webhook():
    notif = request.get_json(silent=True) or {}
    order_id = notif.get("order_id", "")
    status_code = str(notif.get("status_code", ""))
    gross_amount = str(notif.get("gross_amount", ""))
    if not midtrans.verify_signature(
        order_id, status_code, gross_amount, notif.get("signature_key")
    ):
        return jsonify({"status": "error", "message": "Invalid signature"}), 403

    mapped = midtrans.map_status(
        notif.get("fraud_status", ""), notif.get("transaction_status", "")
    )

    txn = Transaction.get_by_code(order_id)
    if txn is None:
        return jsonify({"status": "error", "message": "Unknown order"}), 404
    notif["transaction_id"] = txn["id"]
    Payment.record(notif, mapped)

    # Idempotency: already at the mapped state -> notification recorded, done.
    if txn["status"] == mapped:
        return jsonify({"status": "success"})

    Transaction.update(txn["id"], {"status": mapped})
    if mapped == "paid":
        _insert_event(
            "order.paid",
            {"transaction_code": order_id, "user_id": txn["user_id"]},
        )
    if mapped in ("cancelled", "expired"):
        restock.restore_stock(txn["id"])
    return jsonify({"status": "success"})
