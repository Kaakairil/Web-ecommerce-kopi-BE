"""Payment model: audit records for Midtrans notifications."""
from datetime import datetime, timezone

from app.supabase_client import db


class Payment:
    table_name = 'payments'

    @staticmethod
    def record(notification: dict, mapped_status: str) -> dict:
        payload = {
            'transaction_id': notification.get('transaction_id'),
            'order_id': notification['order_id'],
            'status': mapped_status,
            'payment_type': notification.get('payment_type'),
            'gross_amount': notification.get('gross_amount'),
            'raw_notification': notification,
            'updated_at': datetime.now(timezone.utc).isoformat(),
        }
        response = db.table(Payment.table_name).upsert(payload, on_conflict="order_id").execute()
        return response.data[0] if response.data else None

    @staticmethod
    def get_by_order_id(order_id: str):
        response = db.table(Payment.table_name).select("*").eq('order_id', order_id).execute()
        return response.data[0] if response.data else None
