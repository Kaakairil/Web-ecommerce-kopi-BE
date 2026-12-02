-- 0012: token_prefix for refresh_tokens — lets validation fetch the ONE row
-- whose prefix matches instead of scanning every unrevoked token and running
-- a scrypt check per row (I1). Prefix is 12 chars of the 64-char random token
-- (~72 bits) — not usable to reconstruct or brute-force the token; the stored
-- scrypt hash remains the secret check.
ALTER TABLE refresh_tokens ADD COLUMN IF NOT EXISTS token_prefix TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_prefix ON refresh_tokens (token_prefix);
