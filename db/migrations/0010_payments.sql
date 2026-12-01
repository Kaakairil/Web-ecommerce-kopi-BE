-- 0010: payments table for Midtrans Snap notifications; enable RLS on events.
CREATE TABLE IF NOT EXISTS payments (
  id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  transaction_id   BIGINT REFERENCES transactions(id),
  order_id         TEXT NOT NULL UNIQUE,
  status           TEXT NOT NULL,
  payment_type     TEXT,
  gross_amount     NUMERIC(12,2),
  raw_notification JSONB,
  created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_payments_transaction_id ON payments(transaction_id);
ALTER TABLE payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE events ENABLE ROW LEVEL SECURITY;
