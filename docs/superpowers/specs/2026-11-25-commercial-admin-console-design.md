# Commercial SaaS Admin Console & VIP Plan Design

**Date:** 2026-11-25
**Status:** Approved (Option A: Admin-granted internal VIP privilege, public `/pricing` remains 2 clean tiers)

## Goal

Upgrade RetailPilot AI's `/admin` console and backend subscription/user management from a basic MVP into a complete commercial SaaS operations suite:
1. Full subscription lifecycle & **VIP mode** (admin-granted lifetime or fixed-duration VIP with unlimited AI, stacking renewal days, custom duration extension, revoke/downgrade to trial or expired, per-store custom AI quota, admin notes).
2. Full **Users CRUD** (`owner`, `admin`, and legacy `staff`) with search, role/status filtering, create/edit/role-change/reset-password/lock/unlock/delete, self- & last-admin protection, and fixing the owner-lock gap so locked stores also block staff logins/tokens.
3. **Revenue & VietQR Transactions** tracking + filtering.
4. **Operations & Admin Audit Log** (`admin_audit_logs` table recording every admin mutation + UI controls for Cloudflare Edge health probe and scheduled POS sync trigger).
5. **Customer-facing VIP experience** across `AppShell`, `AccountPage`, and `AiUsageAndAuditPanel`.

## Global Constraints

- Preserve backward compatibility with all existing API endpoints & tests:
  - Keep `AdminStoreRowOut` free of `staff_count` (`test_commercial_saas_features.py:163`).
  - Keep `/pricing` public plans strictly 2 tiers (`starter_monthly`, `starter_yearly`).
  - Support both `role="admin"` JWT/cookie auth and `X-Admin-Key` header auth.
- Safe additive schema migrations in `api/db.py` (`init_db` / `_ensure_columns`) compatible with both SQLite and PostgreSQL.
- Plain Vietnamese UI copy consistent with the existing emerald/slate design system (`#0F7B4F`, `#F6F7F6`, `#111C16`, `#E3E7E4`).

## Data Model Changes

### 1. `subscriptions` table (additive columns)
- `is_lifetime: bool` (default `False`, NOT NULL) — when `True` and `status == "active"`, subscription never expires regardless of `current_period_end`.
- `custom_ai_quota_monthly: int | None` (default `None`, nullable) — `None` uses plan default (`100` trial, `1000` starter_monthly/starter_yearly, `0` unlimited for `vip`); `0` = explicit unlimited; `> 0` = explicit custom monthly cap.
- `admin_note: str | None` (default `None`, nullable) — internal operator note (e.g., VIP reason, manual transfer ref).

### 2. `admin_audit_logs` table (new)
- `id` (PK)
- `actor_user_id` (`int | None`, FK `users.id` ON DELETE SET NULL)
- `actor_identifier` (`str`, e.g., admin email or `"X-Admin-Key"`)
- `action` (`str`, indexed: `subscription.activate`, `subscription.vip_grant`, `subscription.revoke`, `subscription.quota_update`, `user.create`, `user.update`, `user.status_change`, `user.reset_password`, `user.delete`, `store.delete`, `vietqr.simulate`, `pos_sync.run_scheduled`)
- `target_type` (`str`: `store`, `user`, `subscription`, `system`)
- `target_id` (`int | None`)
- `target_label` (`str`, human-readable label e.g. `#10 · Tạp hóa Cô Lan` or `owner@example.com`)
- `details_json` (`JSON`, default `{}`)
- `created_at` (`TZDateTime`, indexed)

## Business Logic & Rules

### Subscription Status & VIP
- `plan_code` values: `"trial" | "starter_monthly" | "starter_yearly" | "vip"`.
- `effective_subscription_status(sub)`:
  - `active` + (`is_lifetime` OR (`plan_code == "vip"` and `current_period_end is None`)) -> `"active"` (never expires).
  - `active` + `current_period_end < now` -> `"expired"`.
  - `trialing` + `trial_ends_at < now` -> `"expired"`.
- `POST /api/v1/admin/subscriptions/{store_id}/activate`:
  - Accepts `plan_code: Literal["starter_monthly", "starter_yearly", "vip"]`, `period_days: int | None`, `extend_existing: bool = True`, `is_lifetime: bool | None = None`, `custom_ai_quota_monthly: int | None = None` (applied only when present in `model_fields_set`), `admin_note: str | None = None`.
  - For `plan_code == "vip"`: if `is_lifetime` is `True` or (`is_lifetime is None` and `period_days is None`), sets `is_lifetime = True`, `current_period_end = None`, `status = "active"`. Otherwise sets time-bounded VIP for `period_days` (stacking if `extend_existing` and already active with future `current_period_end`).
  - For `starter_monthly` / `starter_yearly`: default `period_days` is 30 / 365. When `extend_existing=True` and store currently has `status == "active"` with `current_period_end > now` and not `is_lifetime`, base date is `current_period_end`; otherwise `now`. Sets `is_lifetime = False`.
- `POST /api/v1/admin/subscriptions/{store_id}/revoke`:
  - Accepts `target: Literal["expired", "trial"] = "expired"`, `trial_days: int = 14`, `reason: str | None = None`.
  - Clears `is_lifetime = False`, `upgrade_request_note = None`. Sets either `expired` (`current_period_end = now`, downgrades `vip` -> `trial`) or `trialing` (`plan_code = "trial"`, `trial_ends_at = now + trial_days`, `current_period_end = None`).
- `PATCH /api/v1/admin/subscriptions/{store_id}/quota`:
  - Accepts `custom_ai_quota_monthly: int | None` (`None` = plan default, `0` = unlimited, `>0` = cap) and optional `admin_note`.

### AI Quota Resolution (`api/routers/copilot.py`)
- Effective monthly limit:
  1. If `sub.custom_ai_quota_monthly is not None`: `limit = sub.custom_ai_quota_monthly` (`0` = unlimited).
  2. Else if `sub.plan_code == "vip"`: `limit = 0` (unlimited).
  3. Else if `sub.plan_code in {"starter_monthly", "starter_yearly"}`: `limit = settings.copilot_monthly_quota_paid` (`1000`).
  4. Else: `limit = settings.copilot_monthly_quota_trial` (`100`).
- `CopilotUsageOut` includes `is_unlimited: bool = False`. When `is_unlimited` is `True`, quota check never raises 429 and calendar-month usage is still tracked for telemetry.

### Owner-Lock Blocks Store Staff
- In `api/routers/auth.py` (`/login`) and `api/auth.py` (`get_current_user`), if `user.role == "staff"` and `user.store_id` points to a store whose owner has `is_active == False`, deny login (403) and reject existing tokens (401).

### Full Users CRUD & Store Deletion
- `GET /api/v1/admin/users`: Lists all users (`owner`, `admin`, `staff`) with search `q`, `role`, `status` filters, plus associated `store_id`, `store_name`, `plan_code`, `subscription_status`.
- `POST /api/v1/admin/users`:
  - `role == "owner"`: creates User + Store (`store_name` optional -> `DEFAULT_STORE_NAME`) + Subscription (supports initial `plan_code`: `trial`, `starter_monthly`, `starter_yearly`, `vip` + `is_lifetime`/`period_days`).
  - `role == "staff"`: validates `store_id` exists, creates staff user attached to store.
  - `role == "admin"`: creates admin user (`store_id = None`).
- `PATCH /api/v1/admin/users/{user_id}`: updates `full_name`, `identifier` (uniqueness enforced), `role` (blocks demoting self or last active admin; if promoting to `owner` without a store, rejects or requires store; if changing to `staff`, requires `store_id`), and `is_active` (blocks locking self/admin).
- `DELETE /api/v1/admin/users/{user_id}?cascade_store=false`:
  - Blocks deleting self or last active admin.
  - If target is an `owner` with a store: requires `cascade_store=true` (deletes store + staff + owner cleanly), otherwise returns 400 guiding caller to pass `cascade_store=true` or delete the store.
- `DELETE /api/v1/admin/stores/{store_id}?delete_users=true`:
  - Deletes store (cascading all store data) and, when `delete_users=true`, deletes non-admin owner and staff users linked to that store.

### Transactions & Audit Log APIs
- `GET /api/v1/admin/transactions`: searchable/filterable list of `PaymentTransaction` joined with `store_name`, plus `total_revenue_vnd` and `revenue_this_month_vnd`.
- `GET /api/v1/admin/audit-logs`: newest-first list of `AdminAuditLogOut` with optional `action` filter and `limit`.

## Frontend Architecture

### Customer UI
- `AppShell.tsx`: VIP badge (`Gói VIP` desktop / `VIP` mobile) with distinct styling.
- `AccountPage.tsx`: `formatPlanName("vip") -> "Gói VIP"`, lifetime validity display (`Vĩnh viễn` / không hết hạn), unlimited AI benefit text, hide upgrade paywall CTA for lifetime VIP.
- `AiUsageAndAuditPanel.tsx`: recognize `vip` and `is_unlimited` (`Không giới hạn`, clean progress bar without divide-by-zero).

### Admin Console (`/admin`)
Modularized under `retailpilot_ai/web/src/components/admin/`:
- `types.ts` & `adminApi.ts`
- `AdminStoresTab.tsx` (search, filter chips, pagination, quick buttons for Gói Tháng / Gói Năm / VIP / Quản lý gói & AI modal / Mô phỏng VietQR / Khóa TK / Cấp lại MK / Xóa cửa hàng)
- `AdminUsersTab.tsx` (search, role/status filter, Create User modal, Edit User modal, Reset Password, Lock/Unlock, Delete User)
- `AdminTransactionsTab.tsx` (revenue stats, search/status filter, VietQR transaction table)
- `AdminOpsAndAuditTab.tsx` (Infrastructure health + live **Kiểm tra Cloudflare Edge** & **Chạy đồng bộ POS ngay** buttons + filterable **Nhật ký thao tác quản trị**)
- `AdminPage.tsx` (Auth gate, KPI summary strip, 4-tab switcher; Tab 1 also retains compact service status summary so existing overview tests & quick glance remain intact).
