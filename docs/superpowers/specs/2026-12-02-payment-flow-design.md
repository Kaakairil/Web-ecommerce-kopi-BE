# Payment flow design — Midtrans Snap (sandbox)

## Intent and why

KoMa Coffee is a portfolio e-commerce project meant to become a fully running website. Checkout currently creates a `pending` transaction that nothing ever confirms — no payment, and no way to advance order status. This design adds a real payment gateway integration (Midtrans Snap, sandbox mode) with webhook-driven order confirmation, so the project demonstrates production-style payment handling: gateway integration, signature verification, idempotent webhooks, and an order lifecycle.

Success: a reviewer can buy a product on the FE, pay through the Midtrans Snap sandbox popup (QRIS/VA/card fake payment), and watch the order flip from `pending` to `paid` via the webhook — then an admin can mark it shipped/completed.

## Goals

- Checkout returns a Snap token; FE opens the Snap payment popup (snap.js, sandbox).
- Midtrans webhook (`POST /api/v1/payments/webhook`) confirms payment: verify signature, update payment + transaction status, emit `order.paid` outbox event. Idempotent and replay-safe.
- Order lifecycle: `pending → paid → shipped → completed`, with `failed`/`cancelled`/`expired` from Midtrans statuses (`deny`, `cancel`, `expire`).
- Admin endpoints to advance status (`shipped`, `completed`) with proper authorization.
- Payment records persisted for audit: new `payments` table (migration 0010).
- Works in both environments: local demo via ngrok tunnel (per-transaction `notification_url`), later Railway (same code path).
- Status polling fallback on FE (`GET /api/v1/payments/status?order_id=...`) so the demo still works if the webhook is slow or the tunnel drops.

## Non-goals / anti-goals

- No real money (sandbox only; keys swapped to production later by env change only).
- No refunds, no recurring billing, no payment-method selection UI beyond what Snap provides.
- No email/receipt sending — the event worker only delivers events to an external `WEBHOOK_URL`; there is no per-event-type handler. `order.paid`/`order.created` rows accumulate as `pending` in local demo (worker is skipped under `FLASK_DEBUG=1`) — accepted as an audit trail.
- No new frontend framework; the static-pages + vanilla JS architecture stays.

## Constraints

- Flask + Supabase (service key, RPC where atomicity matters) — same as existing checkout.
- Static FE with vanilla JS; Snap popup via snap.js loaded from Midtrans sandbox CDN.
- Webhook must be reachable from the internet → ngrok tunnel during development; `notification_url` set per-transaction from config.
- Per-file commit + push workflow on a feature branch; no Claude attribution.
- Migration 0010 must follow the existing numbered SQL file convention (no content edits to earlier migrations).

## Decided

- Gateway: Midtrans Snap sandbox (server-side REST API to create tokens, Basic auth with server key).
- Midtrans `order_id` = existing `transactions.transaction_code` (already unique, human-readable).
- Signature verification: SHA-512 of `order_id + status_code + gross_amount + serverKey`, exactly per Midtrans docs; reject otherwise with 403.
- New table `payments`: id, transaction_id (FK), order_id (unique), status, payment_type, gross_amount, raw_notification (jsonb), created_at, updated_at. RLS enabled, no policies (backend-service-only). Migration 0010 also adds `ALTER TABLE events ENABLE ROW LEVEL SECURITY` — `events` is currently not RLS-enabled (the design originally assumed it was).
- Transaction status mapping: `settlement`/`capture` → `paid`; `pending` → `pending`; `deny`/`cancel` → `cancelled`; `expire` → `expired`; `refund` (non-goal, logged only).
- `checkout_transaction` RPC is extended (migration 0010 or function update) to also return `snap_token`/`redirect_url`? No — token creation needs the Midtrans HTTP call, which does not belong in the DB. The Flask service creates the Snap token after the RPC returns success.
- Env additions: `MIDTRANS_SERVER_KEY`, `MIDTRANS_CLIENT_KEY`, `MIDTRANS_IS_SANDBOX` (default true), `MIDTRANS_NOTIFICATION_URL` (empty = derive from request host when tunneled).
- Snap.js is loaded only on the checkout/cart page; client key comes from the BE config endpoint (never hardcoded).
- FE flow: checkout succeeds → modal "Bayar Sekarang" → Snap popup → on popup close, FE polls status endpoint (1s interval, ~30s cap) → success page shows order code.
- Stock restoration (user decision): on terminal payment failure (`deny`/`cancel`/`expire`), the webhook handler restores the decremented stock with the same locked-update pattern as checkout, and marks the transaction failed. Restock is idempotent alongside webhook idempotency.
- Snap fallback (user decision): if `MIDTRANS_SERVER_KEY` is unset, checkout degrades gracefully — the transaction is created `pending` as today, response marks `payment_required: false`, and the FE shows order confirmation without the pay step. Snap is optional at runtime, mandatory for the pay flow.
- Status endpoint authorization: `GET /payments/status` requires auth; non-owner gets 404 (transaction `user_id` must match).
- Webhook endpoint is unauthenticated (server-to-server); the Midtrans signature IS the auth.
- Midtrans client key is exposed via the existing `GET /api/v1/` index response (public by design); no new endpoint.

## Left to the builder

- Exact Snap REST payload fields and error handling; unit tests mocking the Midtrans HTTP call (no network in tests).
- Webhook idempotency strategy (unique `order_id` + status-transition guard) and its tests.
- Admin route placement and authorization reuse from existing `require_admin`.
- Migration 0010 SQL and the status-enum handling for `transactions.status` (values are free text today; keep text, validate in code).
- FE modal/polling implementation detail in `assets/js/cart-app.js` and the checkout success UI.
- ngrok usage documented in MANUAL_TEST.md (run command, setting `MIDTRANS_NOTIFICATION_URL`).
