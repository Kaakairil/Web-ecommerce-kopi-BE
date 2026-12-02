"""Payments routes: Midtrans webhook (server-to-server, signature = auth),
status polling, and admin order lifecycle.
"""
from flask import Blueprint, g, jsonify, request

from app import supabase_client
from app.middleware.auth import require_admin, require_auth
from app.middleware.rate_limit import limit
from app.models.payment import Payment
from app.models.transaction import Transaction
from app.services import midtrans, restock

bp = Blueprint("payments", __name__)


def _insert_event(event_type: str, payload: dict) -> None:
    supabase_client.db.table("events").insert(
        {"event_type": event_type, "payload": payload}
    ).execute()


@bp.route("/payments/webhook", methods=["POST"])
@limit("webhook")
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

    # Record-only for unknown mapped states (refund etc. — spec non-goal).
    if mapped is None:
        return jsonify({"status": "success"})

    # Monotonic guard: webhook transitions only apply from `pending`. A late
    # replay after an admin moved the order on (paid/shipped/completed) must
    # not regress it or re-emit events.
    if txn["status"] != "pending":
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


@bp.route("/payments/status", methods=["GET"])
@require_auth
def status():
    order_id = request.args.get("order_id", "")
    if not order_id:
        return jsonify({"status": "error", "message": "order_id required"}), 400
    txn = Transaction.get_by_code(order_id)
    # Non-owner (or unknown order) gets a uniform 404 — no existence leak.
    if txn is None or (txn["user_id"] != g.user["id"] and not g.user.get("is_admin")):
        return jsonify({"status": "error", "message": "Order not found"}), 404
    return jsonify(
        {
            "status": "success",
            "data": {"transaction_code": txn["transaction_code"], "status": txn["status"]},
        }
    )


_ALLOWED_TRANSITIONS = {"shipped": "paid", "completed": "shipped"}


@bp.route("/payments/advance", methods=["POST"])
@require_admin
def advance():
    body = request.get_json(silent=True) or {}
    code = body.get("transaction_code", "")
    target = body.get("to", "")
    required = _ALLOWED_TRANSITIONS.get(target)
    if required is None:
        return jsonify({"status": "error", "message": "Invalid target status"}), 400
    txn = Transaction.get_by_code(code)
    if txn is None:
        return jsonify({"status": "error", "message": "Order not found"}), 404
    if txn["status"] != required:
        return (
            jsonify(
                {"status": "error", "message": f"Order must be {required} first"}
            ),
            409,
        )
    Transaction.update(txn["id"], {"status": target})
    return jsonify({"status": "success", "data": {"transaction_code": code, "status": target}})


@bp.route("/payments/retry-token", methods=["POST"])
@require_auth
def retry_token():
    """Re-create the Snap token for an order whose token request failed.

    Only orders still `pending` (paid step not completed) are retryable;
    ownership enforced like /payments/status.
    """
    body = request.get_json(silent=True) or {}
    code = body.get("transaction_code", "")
    if not midtrans.is_configured():
        return (
            jsonify({"status": "error", "message": "Payment gateway not configured"}),
            503,
        )
    txn = Transaction.get_by_code(code)
    if txn is None or (txn["user_id"] != g.user["id"] and not g.user.get("is_admin")):
        return jsonify({"status": "error", "message": "Order not found"}), 404
    if txn["status"] != "pending":
        return (
            jsonify({"status": "error", "message": "Order is not awaiting payment"}),
            409,
        )
    try:
        token = midtrans.create_snap_token(
            txn, []  # ponytail: item_details needs the RPC to return items
        )
    except midtrans.MidtransError:
        return (
            jsonify(
                {"status": "error", "message": "Payment gateway unavailable"}
            ),
            502,
        )
    return jsonify(
        {
            "status": "success",
            "data": {"transaction_code": code, "snap_token": token},
        }
    )
