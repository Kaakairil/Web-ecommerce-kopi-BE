# Current Role Authorization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Revoke admin authorization immediately when a user's current database role changes, even if their signed JWT has not expired.

**Architecture:** Keep JWT verification as authentication. After signature and expiry verification, load the current user record from the backend's Supabase service-role client; use that record only to set `g.user`. Missing users receive the same 401 outcome as invalid tokens. No schema change, new dependency, or client change.

**Tech Stack:** Flask, PyJWT, Supabase Python client, pytest, unittest.mock.

**Spec:** `../../../../design.md`

## Global Constraints

- Protected routes must never trust authorization claims from a JWT after issuance.
- Invalid, expired, deleted-user, and unknown-user credentials return 401.
- Do not change current 15-minute access-token or rotating refresh-token behavior.
- No schema migration, dependency, or frontend change.
- Do not commit or push without explicit approval.

## Review Focus

- Valid token for a deleted account returns 401, never a server error.
- Valid token for a demoted admin receives 403 from `@require_admin`.
- Valid token reflects a renamed username on protected routes.
- Invalid JWT never triggers a database user lookup.
- Current non-admin user's protected route stays authorized.

---

### Task 1: Resolve authorization from current account state

**Files:**
- Modify: `app/middleware/auth.py:65-82`
- Test: `tests/test_auth.py`

**Interfaces:**
- Consumes: `decode_token(token: str) -> dict`; `User.get_by_id(user_id) -> dict | None`.
- Produces: `g.user` with `id`, `username`, and `is_admin` sourced from current database record.

- [ ] **Step 1: Write failing route tests**

Add `test_demoted_admin_token_is_forbidden` and `test_deleted_user_token_is_unauthorized`. Use a token minted as admin; mock `User.get_by_id` to return a non-admin row or `None`; assert 403/401 respectively.

- [ ] **Step 2: Run focused tests to verify red state**

Run: `python -m pytest tests/test_auth.py -k 'demoted_admin_token or deleted_user_token' -q`
Expected: demoted admin is incorrectly allowed; deleted user is incorrectly allowed.

- [ ] **Step 3: Resolve `g.user` from `User.get_by_id(int(claims["sub"]))` in `require_auth`**

After `decode_token` succeeds, look up the user. Return `responses.unauthorized("User account no longer exists")` when absent. Set only `id`, `username`, and `is_admin` from current database values.

- [ ] **Step 4: Run focused tests to verify green state**

Run: `python -m pytest tests/test_auth.py -k 'demoted_admin_token or deleted_user_token' -q`
Expected: 2 passed.

- [ ] **Step 5: Run full backend verification**

Run: `python -m pytest tests -q && python -m ruff check app tests/test_auth.py`
Expected: all tests pass; Ruff clean.

- [ ] **Step 6: Request commit approval**

Commit each changed file separately only after explicit approval.
