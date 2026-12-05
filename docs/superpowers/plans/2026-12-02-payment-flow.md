# Midtrans Snap Payment Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Midtrans Snap (sandbox) payment to checkout: token creation, signature-verified idempotent webhook, stock restoration on failure, order lifecycle, and FE Snap popup with polling.

**Architecture:** New `payments` table (migration 0010) records gateway notifications. A new `app/services/midtrans.py` wraps the Snap REST API (stdlib `urllib`, no new dependency). Checkout route calls it after the RPC succeeds (graceful fallback when unconfigured). New `app/routes/payments.py` hosts webhook + status + admin lifecycle endpoints. FE `cart-app.js` opens the Snap popup and polls status.

**Tech Stack:** Flask, Supabase service client, Midtrans Snap REST (sandbox), vanilla JS + snap.js CDN, stdlib `urllib`/`hashlib`/`hmac` (no new deps).

**Spec:** `docs/superpowers/specs/2026-12-02-payment-flow-design.md`

## Global Constraints

- Per-file commit + push on a feature branch (`feat/payment-flow`); never `git add .`/`-A`; user identity only, no Claude attribution.
- Never stage `.env`; never print secret values; re-run `.env` path guard before each push.
- No new pip dependencies — Midtrans REST calls use stdlib `urllib.request`; signature uses `hashlib.sha512`.
- Migration 0010 follows numbered pure-SQL convention; earlier migrations untouched.
- Tests never hit the network — Midtrans HTTP mocked via `unittest.mock.patch`.
- Midtrans `order_id` = `transactions.transaction_code` (unique per `uq_transactions_code`).
- Status values stay free TEXT; validated in code only.
- Statuses: `pending → paid → shipped → completed`; failure map `settlement|capture → paid`, `deny|cancel → cancelled`, `expire → expired`.
- gross_amount string format for Midtrans: `"150000.00"` (two decimals, no thousands separator).

## Review Focus

- Replayed webhook with same `order_id` must not double-restock or re-emit events — pinned by Task 5's `test_webhook_replay_is_noop`.
- Forged webhook (bad signature) must 403 and touch nothing — Task 5's `test_webhook_bad_signature_rejected`.
- Checkout with no Midtrans keys must still succeed (`payment_required: false`) — Task 3's `test_checkout_without_midtrans_keys`.
- Status endpoint must not leak other users' orders (404 for non-owner) — Task 6's `test_status_other_user_404`.
- Admin cannot skip lifecycle order (`pending → shipped` rejected) — Task 6's `test_advance_requires_paid`.

---

### Task 1: Migration 0010 — payments table + events RLS

**Files:**
- Create: `db/migrations/0010_payments.sql`
- Apply to: live DB (via Supabase MCP `apply_migration`)

**Interfaces:**
- Produces: table `public.payments` (id bigint pk, transaction_id bigint FK→transactions, order_id text unique, status text, payment_type text, gross_amount numeric(12,2), raw_notification jsonb, created_at/updated_at timestamptz default now()); `events` RLS enabled.

- [ ] **Step 1: Write migration SQL**

```sql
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
```

- [ ] **Step 2: Apply via Supabase MCP `apply_migration` (name `0010_payments`), then verify**

Run: query `information_schema.columns` for `payments` + `pg_indexes` for `idx_payments_transaction_id`.
Expected: columns present; index exists; `SELECT relrowsecurity FROM pg_class WHERE relname IN ('payments','events')` → both `true`.

- [ ] **Step 3: Commit**

```bash
git add db/migrations/0010_payments.sql
git commit -m "feat: payments table migration (0010) for Midtrans notifications"
```

### Task 2: Midtrans service module

**Files:**
- Create: `app/services/midtrans.py`
- Modify: `app/config.py` (add 4 config keys)
- Test: `tests/test_midtrans.py`

**Interfaces:**
- Produces:
  - `Config.MIDTRANS_SERVER_KEY: str` (env `MIDTRANS_SERVER_KEY`, default `""`)
  - `Config.MIDTRANS_CLIENT_KEY: str` (env `MIDTRANS_CLIENT_KEY`, default `""`)
  - `Config.MIDTRANS_IS_SANDBOX: bool` (env, default True)
  - `Config.MIDTRANS_API_BASE: str` — `https://api.sandbox.midtrans.com/v2` when sandbox else `https://api.midtrans.com/v2`
  - `Config.MIDTRANS_SNAP_JS: str` — sandbox CDN URL when sandbox else production
  - `is_configured() -> bool` — True iff `MIDTRANS_SERVER_KEY` non-empty
  - `create_snap_token(transaction: dict, items: list[dict]) -> str` — raises `MidtransError` on HTTP non-201 / missing token. `transaction` needs `transaction_code`, `total_amount`; items have `id`, `price`, `quantity`, `name`.
  - `verify_signature(order_id: str, status_code: str, gross_amount: str, sig_received: str) -> bool` — SHA512(order_id+status_code+gross_amount+server_key) hex compare via `hmac.compare_digest`.
  - `map_status(fraud_status: str, transaction_status: str) -> str` — `capture|settlement → paid`, `deny|cancel → cancelled`, `expire → expired`, else `pending`.
  - `class MidtransError(Exception)`.

- [ ] **Step 1: Write failing tests** — `tests/test_midtrans.py`: `test_not_configured_when_no_key`, `test_create_snap_token_posts_to_sandbox_api` (patch `urllib.request.urlopen`, assert URL `https://api.sandbox.midtrans.com/v2/snap/transactions`, Basic auth header, payload has `order_id`, `gross_amount="150000.00"`, `item_details`), `test_create_snap_token_raises_on_http_error`, `test_verify_signature_accepts_valid` (compute expected SHA512 with a fake key), `test_verify_signature_rejects_forged`, `test_map_status_all_branches`.

- [ ] **Step 2: Run — expect FAIL** (`ModuleNotFoundError: app.services.midtrans`)

- [ ] **Step 3: Implement** `app/services/midtrans.py` with the exact functions above + config keys in `app/config.py`. `create_snap_token` builds `{"transaction_details": {"order_id": txn["transaction_code"], "gross_amount": f"{float(txn['total_amount']):.2f}"}, "item_details": items, "credit_card": {"secure": True}}`, POSTs with `Authorization: Basic base64(server_key + ":")`, `notification_url` from env `MIDTRANS_NOTIFICATION_URL` when set.

- [ ] **Step 4: Run — expect PASS** (`python -m pytest tests/test_midtrans.py -q` → all pass; suite `python -m pytest -q -W error` → 72+6 pass)

- [ ] **Step 5: Commit** `git add app/services/midtrans.py app/config.py tests/test_midtrans.py` → `feat: Midtrans Snap service (token, signature, status map)`

### Task 3: Checkout returns Snap token (graceful fallback)

**Files:**
- Modify: `app/services/checkout.py` (end of `run_checkout`, after `body` is built)
- Modify: `app/routes/cart.py:110-118` (no change unless form needs passthrough — skip if not needed)
- Test: `tests/test_checkout.py` (add 2 tests)

**Interfaces:**
- Consumes: Task 2's `midtrans.is_configured()`, `midtrans.create_snap_token()`.
- Produces: on success responses, `data.payment_required` (bool) and, when Snap configured, `data.snap_token` (str). Replay responses get the same fields recomputed (token is re-created on replay — Midtrans tokens are idempotent per order_id).

- [ ] **Step 1: Write failing tests** — `test_checkout_without_midtrans_keys`: patch `is_configured → False`, assert 201 + `data["payment_required"] is False` + no `snap_token` key. `test_checkout_with_midtrans_keys_returns_token`: patch `is_configured → True` + `create_snap_token → "snap-token-1"`, assert `data["payment_required"] is True`, `data["snap_token"] == "snap-token-1"`.

- [ ] **Step 2: Run — expect FAIL** (KeyError `payment_required`)

- [ ] **Step 3: Implement** — in `run_checkout` after `body` built: if `midtrans.is_configured()` → try `create_snap_token(txn, items)` (items from RPC result if present, else `[]`); on `MidtransError` set `payment_required: True` + `snap_error` field, still 201 (order exists; FE shows retry). else `data["payment_required"] = False`. Store enriched body in `_stored` so replays carry it.

- [ ] **Step 4: Run — expect PASS** (suite green)

- [ ] **Step 5: Commit** `feat: checkout returns Snap token with graceful fallback`

### Task 4: Stock restoration on payment failure

**Files:**
- Create: `app/services/restock.py`
- Test: `tests/test_restock.py`

**Interfaces:**
- Consumes: `app/models/transaction_items`-style query (fetch items by transaction_id), `Stock.get_by_product_id`/`Stock.update_by_product_id` (`app/models/stock.py`).
- Produces: `restore_stock(transaction_id: int) -> int` — adds back quantities from `transaction_items`, returns items restored count. Called by webhook (Task 5) on terminal-failure statuses.

- [ ] **Step 1: Write failing tests** — `tests/test_restock.py`: `test_restock_adds_quantities` (mock items query + stock fetch/update; assert stock `quantity = old + item qty` per item); `test_restock_skips_missing_stock_row` (stock fetch returns None → item skipped, no crash); `test_restock_zero_items_noop`.

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement** `restore_stock` — select `transaction_items` by transaction_id; for each, `Stock.get_by_product_id`; if found, `Stock.update_by_product_id(product_id, {"quantity": stock["quantity"] + item["quantity"]})`.

- [ ] **Step 4: Run — expect PASS** (suite green)

- [ ] **Step 5: Commit** `feat: restore stock when payment fails or expires`

### Task 5: Payments webhook route

**Files:**
- Create: `app/routes/payments.py`
- Modify: `app/routes/__init__.py` (register `payments_bp`)
- Create: `app/models/payment.py`
- Test: `tests/test_payments_webhook.py`

**Interfaces:**
- Consumes: Task 2's `verify_signature`, `map_status`; Task 4's `restore_stock`; Task 1's `payments` table.
- Produces: `POST /api/v1/payments/webhook` (unauthenticated; signature = auth) → 200 `{"status": "success"}` / 403 on bad signature. Model `Payment.record(notification: dict, mapped_status: str) -> dict` (upsert on `order_id`); `Payment.get_by_order_id(order_id) -> dict|None`.

- [ ] **Step 1: Write failing tests** — `tests/test_payments_webhook.py`: `test_webhook_bad_signature_rejected` (valid-shaped body, wrong sig → 403, no db writes); `test_webhook_settlement_marks_paid` (valid sig → 200; assert `db.table('payments').upsert` called with order_id, status `paid`; transactions update called with status `paid`); `test_webhook_replay_is_noop` (same notification twice → second call still 200 but transactions-update called once total); `test_webhook_expire_marks_expired_and_restocks` (valid sig, `expire` → 200; transactions update `expired`; `restore_stock` called once with transaction id).

- [ ] **Step 2: Run — expect FAIL** (404 — route missing)

- [ ] **Step 3: Implement** route + model. Handler: extract `order_id, status_code, gross_amount, signature_key, transaction_status, fraud_status`; `verify_signature` → 403 on false. Look up transaction by `transaction_code = order_id` (404 if missing). Map status; if transaction already at target status → record notification only, skip further writes (idempotency). Else: `Payment.record(...)`, update transaction status, insert `order.paid` event on `paid` (outbox), and on `cancelled|expired` call `restock.restore_stock(transaction_id)`.

- [ ] **Step 4: Run — expect PASS** (suite green)

- [ ] **Step 5: Commit** `feat: Midtrans webhook with signature verification and idempotent replay`

### Task 6: Status polling + admin lifecycle endpoints

**Files:**
- Modify: `app/routes/payments.py`
- Test: `tests/test_payments_status.py`

**Interfaces:**
- Consumes: `require_auth`, `require_admin` (`app/middleware/auth.py`); `Transaction` model.
- Produces:
  - `GET /api/v1/payments/status?order_id=X` — authed; transaction owner only (404 otherwise) → `{"data": {"transaction_code", "status"}}`
  - `POST /api/v1/payments/advance` — admin; body `{"transaction_code": X, "to": "shipped"|"completed"}` → 200; 409 if current status not `paid` (for `shipped`) or not `shipped` (for `completed`); 400 on other targets.

- [ ] **Step 1: Write failing tests** — `test_status_returns_own_transaction`, `test_status_other_user_404`, `test_status_requires_auth` (401), `test_advance_requires_admin` (403 as user), `test_advance_requires_paid` (pending → shipped → 409), `test_advance_ship_then_complete_ok`.

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement** routes. Ownership: fetch transaction by `transaction_code`; `user_id != g.user["id"]` and not admin → 404. Lifecycle guard in `advance`: map current→allowed target.

- [ ] **Step 4: Run — expect PASS** (suite green)

- [ ] **Step 5: Commit** `feat: payment status polling and admin order lifecycle`

### Task 7: Config endpoint exposes client key

**Files:**
- Modify: `app/routes/__init__.py` (`index()` data dict)
- Test: `tests/test_system.py` (add one test; create if absent)

**Interfaces:**
- Consumes: Task 2 config keys.
- Produces: `GET /api/v1/` data now includes `payment: {"client_key", "is_sandbox", "snap_js", "configured"}`.

- [ ] **Step 1: Write failing test** — `test_index_exposes_payment_config`: assert `resp["data"]["payment"]["configured"] in (True, False)` and `client_key` present (value from test env, may be "").

- [ ] **Step 2: Run — expect FAIL**

- [ ] **Step 3: Implement** — extend `index()`.

- [ ] **Step 4: Run — expect PASS**

- [ ] **Step 5: Commit** `feat: expose Midtrans client config on API index`

### Task 8: FE — Snap popup + status polling

**Files:**
- Modify: `Web-ecommerce-kopi-FE/pages/cart.html` (snap.js script tag + modal markup)
- Modify: `Web-ecommerce-kopi-FE/assets/js/cart-app.js` (checkout handler)
- Modify: `Web-ecommerce-kopi-FE/MANUAL_TEST.md` (ngrok + Midtrans sandbox setup section)

**Interfaces:**
- Consumes: Task 3 (`payment_required`, `snap_token`), Task 6 (`/payments/status`), Task 7 (`GET /` → `payment.client_key`, `payment.snap_js`).

- [ ] **Step 1: Implement** — in checkout handler: if `result.data.payment_required` → fetch config from `apiFetch("/")`, inject snap.js `<script src=payment.snap_js data-client-key=...>`, open `window.snap.pay(result.data.snap_token, {onSuccess, onPending, onError, onClose})`; `onSuccess`/`onClose` → poll `/payments/status?order_id=<transaction_code>` every 1s up to 30s until status != `pending`, then refresh cart + show order code. If not `payment_required` → current behavior (order code message).

- [ ] **Step 2: Run FE checks** — `python -m pytest -q -W error` (8 pass), `python tools/check_links.py` (OK), build `python tools/build_pages.py` then link-check again; manual: `python tools/serve.py` → checkout with keys unset → order-code message (fallback path).

- [ ] **Step 3: Commit** per file (`git add pages/cart.html` → commit; `assets/js/cart-app.js` → commit; `MANUAL_TEST.md` → commit).

### Task 9: Full verification + branch push

**Files:** none new.

- [ ] **Step 1: BE suite** — `python -m pytest -q -W error` → all pass (72 + ~15 new). `python -m ruff check .` clean.
- [ ] **Step 2: FE suite** — `python -m pytest -q -W error`, `python tools/check_links.py`.
- [ ] **Step 3: .env guard** — `git ls-files | grep -E "(^|/)\.env"` in both repos → only `.env.example` allowed.
- [ ] **Step 4: Push** — `git push -u origin feat/payment-flow` (BE first, then FE).
- [ ] **Step 5: Report** — file tree delta, commit log, test counts, how to demo (ngrok + sandbox keys), what remains (Railway deploy later).
