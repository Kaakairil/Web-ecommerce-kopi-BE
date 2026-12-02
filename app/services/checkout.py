"""Idempotent checkout: calls the checkout_transaction RPC, stores the
first result per idempotency key, replays it on retries.

The RPC (db/migrations/0005) owns stock locking, shipping (15k < 250k,
free above), transaction + items + order.created outbox insert, and cart
clearing — atomically.
"""
import logging

from app import supabase_client

# In-process idempotency store: key -> (body, status). Single-process
# scope; the DB-side unique index on transactions.idempotency_key is the
# durable guarantee (ponytail: swap for a redis/table-backed store when
# this runs multi-process). Bounded: oldest entries evicted past 500 keys
# so one entry per checkout cannot grow without limit (I2).
_STORE_MAX = 500
_stored = {}


def get_stored_result(user_id: int, key: str):
    return _stored.get((user_id, key))


def run_checkout(user: dict, key: str, form: dict):
    """Returns (response_body, status_code)."""
    cache_key = (user["id"], key)
    stored = _stored.get(cache_key)
    if stored is not None:
        body, status = stored
        replay = dict(body)
        replay["data"] = {**body["data"], "idempotent_replay": True}
        return replay, 200

    while len(_stored) >= _STORE_MAX:
        _stored.pop(next(iter(_stored)))

    payload = {
        "user_id": user["id"],
        "idempotency_key": key,
        "payment_method": form.get("payment_method"),
        "shipping_address": form.get("shipping_address"),
        "notes": form.get("notes"),
    }
    try:
        result = supabase_client.db.rpc("checkout_transaction", {"payload": payload})
    except Exception:
        return (
            {"status": "error", "message": "Checkout failed", "data": None},
            500,
        )

    if not result.get("ok"):
        err = result.get("error", "CHECKOUT_FAILED")
        data = {k: v for k, v in result.items() if k != "ok"}
        return (
            {
                "status": "error",
                "message": f"Checkout failed: {err}",
                "data": data,
            },
            409,
        )

    txn = result.get("transaction", {})
    if txn.get("user_id") is not None and txn["user_id"] != user["id"]:
        return (
            {"status": "error", "message": "Idempotency key conflict", "data": None},
            409,
        )
    shipping = result.get("shipping_fee", 0)
    data = {
        "transaction_id": txn.get("id"),
        "transaction_code": txn.get("transaction_code"),
        "total_amount": txn.get("total_amount"),
        "shipping_fee": shipping,
        "status": txn.get("status"),
        "item_count": result.get("item_count", txn.get("item_count")),
    }
    if result.get("idempotent_replay"):
        data["idempotent_replay"] = True

    # Snap is optional at runtime: no server key = no pay step (FE shows
    # plain order confirmation). A Snap failure keeps the order (still
    # 201) but flags the pay step as failed for the FE to offer a retry.
    from app.services import midtrans as midtrans_service

    if midtrans_service.is_configured():
        items = [
            {
                "id": str(item.get("product_id")),
                "price": float(item.get("price", 0)),
                "quantity": int(item.get("quantity", 1)),
                "name": item.get("name", "Item"),
            }
            for item in result.get("items", [])
        ]
        try:
            data["payment_required"] = True
            data["snap_token"] = midtrans_service.create_snap_token(txn, items)
        except midtrans_service.MidtransError as exc:
            # Generic message to the FE (raw text can carry internal URLs);
            # detail goes to the server log only.
            logging.getLogger(__name__).warning("Snap token creation failed: %s", exc)
            data["snap_error"] = "PAYMENT_GATEWAY_UNAVAILABLE"
    else:
        data["payment_required"] = False
    body = {"status": "success", "message": "Checkout successful", "data": data}
    status = 200 if result.get("idempotent_replay") else 201
    _stored[cache_key] = (body, status)
    return body, status
