# Production Baseline Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish verified production baseline for public product browsing and correct any confirmed source-level defect found in this first audit section.

**Architecture:** Test production as browser → frontend → API → Supabase Storage. Keep lazy loading because it reduces initial page weight; verify it instead of treating deferred images as broken. Run backend checks from backend root and frontend syntax/build checks from frontend root.

**Tech Stack:** Flask, Supabase Storage, static HTML/Tailwind, vanilla JavaScript, pytest, Ruff, Chrome DevTools MCP.

**Spec:** `../../../../PRD.md`

## Global Constraints

- Preserve static frontend architecture; edit `tools/build_pages.py` before generated HTML when templates change.
- Do not add dependencies or infrastructure for this audit.
- Do not use production customer data in tests.
- Do not commit or push without explicit approval.

## Review Focus

- Product API responds with a public image URL for every product.
- Image URLs return decodable images after lazy-load viewport activation.
- Browser console stays free of runtime errors during catalog load.
- Backend health and readiness endpoints remain available.
- Audit commands run from correct repository root, not workspace root.

---

### Task 1: Verify live catalog data flow

**Files:**
- Modify: none unless a verified fault is found.
- Test: Chrome DevTools browser checks against deployed catalog.

**Interfaces:**
- Consumes: `GET /api/v1/products` public response fields `image_url`, `name`, `stock`.
- Produces: evidence identifying failed boundary, or a verified healthy image path.

- [ ] **Step 1: Load deployed catalog in an isolated browser context**

Open `https://komaproduction.up.railway.app/pages/products.html`.

- [ ] **Step 2: Verify catalog items render and inspect image dimensions**

Confirm product image elements have Supabase Storage URLs; scroll a below-fold product into viewport and verify its `naturalWidth > 0`.

- [ ] **Step 3: Inspect console and image network results**

Confirm catalog load has no page JavaScript errors and required image response succeeds.

- [ ] **Step 4: Record finding**

Treat zero dimensions before viewport entry as expected native lazy-loading behavior, not broken image data.

### Task 2: Establish repository check baseline

**Files:**
- Modify: none unless an audit-confirmed defect is found.
- Test: existing backend pytest suite; Ruff against backend application.

**Interfaces:**
- Consumes: backend test suite and lint configuration.
- Produces: reproducible baseline command results.

- [ ] **Step 1: Run backend tests from `Web-ecommerce-kopi-BE/`**

Run: `python -m pytest tests -q`

- [ ] **Step 2: Run backend lint from `Web-ecommerce-kopi-BE/`**

Run: `python -m ruff check app`

- [ ] **Step 3: Run frontend static syntax checks from `Web-ecommerce-kopi-FE/`**

Run Node syntax checks for frontend JavaScript files only. Do not treat unrelated Python tooling warnings as application failures.

- [ ] **Step 4: Record current failures as pre-existing or create one scoped corrective task**

No speculative cleanup.

### Task 3: Seed data image resilience

**Files:**
- Modify: `scripts/seed_products.py`
- Test: `tests/test_seed_products.py` if current audit confirms future seeded records omit `image_url`.

**Interfaces:**
- Consumes: `PRODUCTS` seed records.
- Produces: each seeded product includes a nonempty public `image_url`.

- [ ] **Step 1: Verify each `PRODUCTS` record contains `image_url`**

If every record already has it, mark task not needed.

- [ ] **Step 2: Write failing test only if an image URL is missing**

Assert all seed product records contain an `image_url` beginning with the public Storage URL prefix.

- [ ] **Step 3: Add only missing URLs and run focused test**

Map product names to existing `product-images/products/` storage files.

- [ ] **Step 4: Run backend regression checks**

Run: `python -m pytest tests -q && python -m ruff check app scripts/seed_products.py`

- [ ] **Step 5: Request commit approval**

Never commit or push audit work without explicit user approval.
