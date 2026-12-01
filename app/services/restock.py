"""Restock: add back transaction item quantities when a payment fails.

Spec mandates the locked-update pattern (same as checkout): the increment
happens inside SQL (migration 0011, FOR UPDATE on stocks rows), never as an
app-level read-then-write that races concurrent checkouts. Idempotency rides
on webhook idempotency: the webhook only calls this once per order.
"""
from app import supabase_client


def restore_stock(transaction_id: int) -> int:
    """Restore stock for a transaction atomically; returns items restored."""
    result = supabase_client.db.rpc(
        "restore_stock", {"p_transaction_id": transaction_id}
    )
    if isinstance(result, dict):
        return int(result.get("restored", 0))
    return int(result or 0)
