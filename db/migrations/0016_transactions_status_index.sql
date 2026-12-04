-- 0016: index audit finding — transactions.status unindexed.
-- Admin dashboard and payments flows filter by status (pending/completed).
CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions (status);
