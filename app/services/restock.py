"""Restock: add back transaction item quantities when a payment fails.

Called from the payments webhook on deny/cancel/expire. Idempotency rides
on webhook idempotency: the webhook only calls this once per order (the
second notification is a no-op).
"""
from app.models.stock import Stock
from app.models.transaction import TransactionItem


def restore_stock(transaction_id: int) -> int:
    """Add each transaction item's quantity back to its product stock.

    Returns the number of items restored. Missing stock rows are skipped
    (nothing to restore onto).
    """
    items = TransactionItem.get_by_transaction_id(transaction_id)
    restored = 0
    for item in items:
        stock = Stock.get_by_product_id(item["product_id"])
        if stock is None:
            continue
        Stock.update_by_product_id(
            item["product_id"],
            {"quantity": stock["quantity"] + item["quantity"]},
        )
        restored += 1
    return restored
