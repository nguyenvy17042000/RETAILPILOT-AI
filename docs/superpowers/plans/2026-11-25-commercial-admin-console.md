# Commercial SaaS Admin Console & VIP Plan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a complete commercial SaaS admin console with VIP mode, full subscription lifecycle (stacking renewal, custom period, revoke, custom AI quota), full Users CRUD, revenue/transactions view, admin audit logs, operational triggers, and customer-side VIP display.

**Architecture:** Additive SQLAlchemy models & migrations (`subscriptions` extensions + `admin_audit_logs`), centralized actor-aware admin guard, backward-compatible FastAPI endpoints under `/api/v1/admin`, customer VIP handling in `auth.py`/`copilot.py`/customer React views, and a modular 4-tab Admin Console under `web/src/components/admin/`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Pydantic v2, Pytest, React 19, TanStack Query, TypeScript, Vitest, Testing Library.

**Spec:** `retailpilot_ai/docs/superpowers/specs/2026-11-25-commercial-admin-console-design.md`

## Global Constraints

- `AdminStoreRowOut` MUST NOT include `staff_count` (pinned by `test_commercial_saas_features.py:163`).
- Public `/pricing` MUST keep only 2 tiers (`starter_monthly`, `starter_yearly`).
- Both `role="admin"` JWT/cookie auth and `X-Admin-Key` header auth MUST continue working.
- Strict TDD on every task.

## Review Focus

1. Lifetime VIP (`plan_code="vip", is_lifetime=True, current_period_end=None`) never expires in `effective_subscription_status`, never hits HTTP 402, and never hits HTTP 429 on Copilot even after exceeding 1,000 queries (or custom quota `0`).
2. Stacking renewal (`extend_existing=True`) adds 30/365/custom days onto an existing future `current_period_end` instead of discarding remaining paid days; revoking clears `is_lifetime` and blocks gated endpoints (402) when set to `expired`.
3. Locking a store `owner` immediately blocks both login (403) and active tokens (401) for any `staff` belonging to that store; unlocking restores staff access.
4. Deleting self or the last active `admin` is rejected (400); deleting an `owner` without `cascade_store=true` is rejected (400) so no orphaned store exists.
5. Every admin mutation writes a structured `AdminAuditLog` row visible in `GET /api/v1/admin/audit-logs`, and customer UI renders `Gói VIP` + `Vĩnh viễn` + `Không giới hạn` cleanly.

---

### Task 1: DB Migrations, Models, VIP/Quota Engine & Owner-Lock Staff Enforcement

**Files:**
- Modify: `retailpilot_ai/api/models.py` (`Subscription` columns + `AdminAuditLog` model)
- Modify: `retailpilot_ai/api/db.py` (`_ensure_columns` for `subscriptions`)
- Modify: `retailpilot_ai/api/auth.py` (`effective_subscription_status`, `get_current_user` owner-lock check, `get_admin_actor`)
- Modify: `retailpilot_ai/api/routers/auth.py` (login owner-lock check for staff)
- Modify: `retailpilot_ai/api/routers/copilot.py` (VIP & custom AI quota resolution)
- Modify: `retailpilot_ai/api/schemas.py` (`SubscriptionOut`, `CopilotUsageOut`, new Admin DTOs)
- Test: `retailpilot_ai/tests_api/test_admin_commercial_console.py` (new comprehensive test suite)

- [ ] **Step 1:** Write failing backend tests for additive migrations, VIP lifetime & unlimited AI quota, custom AI quota override, and owner-lock blocking staff login/tokens.
- [ ] **Step 2:** Run pytest to verify RED.
- [ ] **Step 3:** Implement models, migrations, `effective_subscription_status`, `copilot` quota logic, `get_admin_actor`, and staff owner-lock checks.
- [ ] **Step 4:** Run pytest to verify GREEN.

---

### Task 2: Full Commercial Admin APIs (VIP, Extend, Revoke, Quota, Users CRUD, Store Delete, Transactions, Audit Logs)

**Files:**
- Modify: `retailpilot_ai/api/routers/admin.py`
- Modify: `retailpilot_ai/api/schemas.py`
- Test: `retailpilot_ai/tests_api/test_admin_commercial_console.py`

- [ ] **Step 1:** Write failing tests covering:
  - VIP grant (lifetime + time-bounded), stacking renewal (`extend_existing=True`), revoke (`expired` and `trial`), custom AI quota update.
  - `GET/POST/PATCH/DELETE /api/v1/admin/users` (create owner with VIP, create staff, create admin, edit name/email/role, self-delete/last-admin guard, cascade delete store & users, `DELETE /api/v1/admin/stores/{id}`).
  - `GET /api/v1/admin/transactions` revenue totals & search, `GET /api/v1/admin/audit-logs` recording all mutations with actor identifier.
  - Overview metrics (`vip_stores`, `total_users`, `total_revenue_vnd`, `revenue_this_month_vnd`) while preserving `"staff_count" not in store_row`.
- [ ] **Step 2:** Run pytest to verify RED.
- [ ] **Step 3:** Implement endpoints and audit helper `_record_admin_audit` in `api/routers/admin.py`.
- [ ] **Step 4:** Run `pytest tests_api/test_admin_commercial_console.py tests_api/test_auth_and_tenancy.py tests_api/test_commercial_saas_features.py -v` to verify GREEN.

---

### Task 3: Customer-Facing VIP Support (`AppShell`, `AccountPage`, `AiUsageAndAuditPanel`)

**Files:**
- Modify: `retailpilot_ai/web/src/lib/api.ts` (`SubscriptionOut` fields)
- Modify: `retailpilot_ai/web/src/components/AppShell.tsx`
- Modify: `retailpilot_ai/web/src/pages/AccountPage.tsx`
- Modify: `retailpilot_ai/web/src/components/AiUsageAndAuditPanel.tsx`
- Test: `retailpilot_ai/web/src/__tests__/admin-commercial-console.test.tsx`

- [ ] **Step 1:** Write failing Vitest tests asserting customer with `plan_code: "vip", is_lifetime: true` sees `Gói VIP` pill in `AppShell`, `Gói VIP` + `Vĩnh viễn` in `AccountPage` billing section, and `Không giới hạn` in `AiUsageAndAuditPanel`.
- [ ] **Step 2:** Run Vitest to verify RED.
- [ ] **Step 3:** Implement minimal updates to `api.ts`, `AppShell.tsx`, `AccountPage.tsx`, `AiUsageAndAuditPanel.tsx`.
- [ ] **Step 4:** Run Vitest to verify GREEN.

---

### Task 4: Modular Commercial Admin Console UI (`/admin`)

**Files:**
- Create: `retailpilot_ai/web/src/components/admin/types.ts`
- Create: `retailpilot_ai/web/src/components/admin/adminApi.ts`
- Create: `retailpilot_ai/web/src/components/admin/AdminStoresTab.tsx`
- Create: `retailpilot_ai/web/src/components/admin/AdminUsersTab.tsx`
- Create: `retailpilot_ai/web/src/components/admin/AdminTransactionsTab.tsx`
- Create: `retailpilot_ai/web/src/components/admin/AdminOpsAndAuditTab.tsx`
- Modify: `retailpilot_ai/web/src/pages/AdminPage.tsx`
- Test: `retailpilot_ai/web/src/__tests__/admin-commercial-console.test.tsx`
- Test: `retailpilot_ai/web/src/__tests__/commercial-features.test.tsx` (verify existing AdminPage test stays green!)

- [ ] **Step 1:** Write failing Vitest tests in `admin-commercial-console.test.tsx` covering:
  - Search & status filter on Stores tab, VIP toggle modal, Revoke plan, Custom AI quota update, Delete store.
  - Users tab listing owner/admin/staff, Create User modal, Edit User modal, Delete User confirm.
  - Transactions tab revenue totals & filtering.
  - Operations & Audit Log tab: Cloudflare Edge check button, Run POS sync button, Audit log table rendering.
- [ ] **Step 2:** Run Vitest to verify RED.
- [ ] **Step 3:** Implement modular admin components and updated `AdminPage.tsx`.
- [ ] **Step 4:** Run Vitest on `admin-commercial-console.test.tsx` and `commercial-features.test.tsx` (AdminPage test) to verify GREEN.

---

### Task 5: Full Verification Suite

- [ ] Run `pytest tests_api/` (and full `pytest` / targeted regression checks)
- [ ] Run `npm run typecheck`, `npm run build`, and `npm test` in `retailpilot_ai/web/`.
