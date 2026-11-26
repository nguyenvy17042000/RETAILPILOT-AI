# RetailPilot AI — Phase 02: Billing, Subscription Lifecycle & VietQR Payment Orders Design Specification

**Date:** 2026-11-25  
**Phase:** Commercial SaaS Phase 02 (P0 + P1 Billing & Subscription Lifecycle)  
**Architecture Style:** Modular Monolith (FastAPI + SQLAlchemy 2.0 + SQLite/PostgreSQL + React 19 SPA)  
**Depends On:** Phase 01 (Centralized `email_service.py` + `email_templates.py`, `pending_activation` trial state, `get_current_verified_user`)  
**Related Audit:** [commercial_saas_gap_audit.md](file:///C:/Users/Nguyen%20Nguyen/.gemini/antigravity/brain/41b6fa85-8433-472a-a200-30dd15502339/commercial_saas_gap_audit.md)

---

## 1. Intent, Goals, Non-Goals & Anti-Goals

### 1.1 Intent & Why
RetailPilot AI currently generates stateless VietQR codes with a static transfer memo (`RETAILPILOT <email>`), infers plans loosely from transfer amounts, lacks checkout/result pages, has no idempotency on manual admin activation, has an `HTTP 500` race bug in `webhooks.py:253`, and lacks automated expiration emails, PDF payment receipts, and refund request tracking. Phase 02 completes the full commercial **Subscription & Payment Lifecycle** end-to-end inside RetailPilot AI so customers can purchase, renew, upgrade monthly → yearly, receive automated reminders and receipts, and request refunds — with zero double-activation bugs and backend-enforced expiration entitlements.

### 1.2 Goals (In Scope for Phase 02)
1. **Single-Source Plan Catalog (`subscription_plans` — P0):** Persist plans (`trial`, `starter_monthly`, `starter_yearly`, `vip`) seeded idempotently from `Settings` defaults, served by `GET /api/v1/pricing`, removing stale hardcoded price copies from frontend pages.
2. **Per-Order Payment Orders & Dynamic VietQR (`payment_orders` — P0):** Every checkout generates a trackable `PaymentOrder` with a unique bank-safe `order_code` (`RP261125K9X2A4`), exact VND amount, `transfer_content = "RP <order_code>"`, 30-minute QR checkout window, offline EMVCo VietQR SVG, and live status polling.
3. **Dedicated In-App Checkout & Result Pages (`/app/checkout`, `/app/payment/result` — P0):** Full-page checkout inside `AppShell` with live countdown, 5-second automatic status polling redirecting to `/app/payment/result` upon backend payment verification, plus manual *"Tôi đã chuyển khoản"* confirmation (moves order to `awaiting_review`, **never** activates subscription from frontend).
4. **Atomic, Idempotent Payment Activation & Bug Fixes (P0):**
   - Shared `apply_verified_payment()` engine used by webhook, admin order approval, admin transaction reconciliation, and admin manual activation.
   - Fix `webhooks.py:253-261` missing `transaction_id` on `IntegrityError` (and wrap `unmatched`/`ignored_underpaid` commits).
   - Add `Idempotency-Key` / `order_code` guard on `POST /admin/subscriptions/{store_id}/activate` to eliminate double-activation and double-counted revenue.
   - Add Admin endpoints to approve/reject `PaymentOrder` rows and reconcile `unmatched`/`ignored_underpaid` `PaymentTransaction` rows; fix `AdminTransactionsTab.tsx` `"ignored"` vs `"ignored_underpaid"` filter bug.
5. **Monthly → Yearly Upgrade Stacking (P1, Decision A1):** Upgrading from an active `starter_monthly` to `starter_yearly` charges the fixed `1.990.000đ` yearly price and stacks `+365` days onto the existing `current_period_end` (preserving every paid day remaining, clean fixed VietQR matching).
6. **Backend Expired Entitlement Policy (P0, Decision A2 — Section 3.3):**
   - Allowed when expired: view store/subscription/payments/orders, download past PO exports & PDF billing receipts, renew via `/app/checkout`, submit refund requests, self-delete account.
   - Blocked (`HTTP 402`) when expired: KiotViet sync/config/discover/test, creating/optimizing/confirming/receiving POs, SKU overrides, Morning Digest test, **`GET /api/v1/forecast`**, `POST /api/v1/datasets/inspect-headers`, and new/mutating Copilot endpoints (`POST /copilot/ask*`, `POST /copilot/simulate-budget`, `POST /copilot/actions/*/confirm`, `POST/PATCH /copilot/sessions`, `POST/PATCH/DELETE /copilot/memories`, `POST /copilot/messages/*/feedback`). Read-only past Copilot history & deleting own chat sessions remain allowed.
7. **Automated Subscription Lifecycle Scheduler & Branded Billing Emails (P0 + P1):**
   - Extend `PosSyncScheduler` with `run_subscription_lifecycle_checks()` to expire elapsed `PaymentOrder` and `Subscription` rows in DB and send deduped branded HTML emails via Phase 01's `email_service.py`: `payment_success`, `payment_failed`, `trial_ending` (3d & 1d), `subscription_expiring` (7d & 3d), `subscription_expired`, and `refund_status_updated`.
8. **Downloadable PDF Payment Receipts (P1):** Offline Vietnamese Unicode PDF receipt (`Biên nhận thanh toán`) reusing `reportlab` + `ensure_vietnamese_fonts()` (`GET /api/v1/billing/payments/{tx_id}/receipt`).
9. **Refund Request Management (P1):** `refund_requests` table + customer submit/list API + Settings UI + Admin review/approve/reject/mark-refunded endpoints and UI with audit logging & email notifications.

### 1.3 Non-Goals (Deferred to Phase 03–05 & P2)
- Full Admin Portal redesign (`/admin/*` multi-page layout, MRR/ARR charts, KiotViet sync dashboard, Support Tickets, Feature Flags, Announcements) → **Phase 03**. *(Phase 02 adds only the minimal Admin reconciliation, order-approval, and refund-decision controls needed to operate Billing safely without touching DB!)*
- Promo/discount codes, Referral/Affiliate program, automatic recurring card/wallet billing → **P2** (intentionally excluded; product explicitly promises *"Không tự động thu phí"*).
- Official Vietnamese e-invoice (Hóa đơn điện tử GTGT / VNPT / MISA) API integration → **Post-commercial legal review** (PDF receipt clearly states *"Chứng từ xác nhận thanh toán điện tử — không thay thế hóa đơn GTGT"*).
- Standalone `/refund-policy`, `/terms`, `/privacy`, `/help` pages → **Phase 05**.

### 1.4 Anti-Goals
- **Never trust frontend payment confirmation:** Clicking *"Tôi đã chuyển khoản"* only transitions `PaymentOrder` to `awaiting_review` and NEVER activates or extends a subscription.
- **Zero double-activation across channels:** Even if a SePay webhook arrives simultaneously with an Admin manual approval click on the same order/transfer, DB atomic state claim + unique constraints guarantee the subscription extends **exactly once**.
- **No breaking existing webhook & billing clients:** Legacy bank memos (`RP<store_id>` or `RETAILPILOT <email>`) and existing `GET /api/v1/subscription/vietqr` remain backward-compatible.

---

## 2. Approaches Considered & Decisions Locked

| Decision Area | Chosen Approach | Alternatives Rejected & Trade-Offs |
| --- | --- | --- |
| **Monthly → Yearly Upgrade Math** | **Stack `+365` days onto existing `current_period_end` at fixed `1.990.000đ` (A1).** | *Prorated credit deduction* generates odd VND amounts (e.g., `1.857.333đ`) that break simple bank transfer checks and increase underpaid friction. |
| **Expired Subscription Access** | **Strict Section 3.3 Read-Only Policy (A2):** allow store info, order history, past PO/receipt downloads, renewal, refund requests, and account deletion; block (`402`) KiotViet sync/config, new orders/optimization, new forecasts (`/forecast`), and new/mutating Copilot calls. | *Unrestricted read-only forecast* lets expired users keep generating fresh 7/14/30d multi-scenario demand forecasts indefinitely without renewing. |
| **Phase 02 Scope** | **Full P0 + P1 Billing (A3):** Plan catalog, `PaymentOrder`, `/app/checkout` + `/app/payment/result`, atomic webhook/admin activation & reconciliation, lifecycle email scheduler, PDF receipt, and Refund Requests. | *P0-only* leaves paying customers with no downloadable payment receipt and no structured refund path. |

---

## 3. Business Rules

### 3.1 Plan Catalog (`subscription_plans`)
1. Seeded idempotently on startup in `create_app()` (`seed_default_subscription_plans(db, settings)`):
   - `trial`: `"Dùng thử miễn phí"`, `price_vnd=0`, `billing_cycle="trial"`, `period_days=14`, `ai_quota_monthly=settings.copilot_monthly_quota_trial` (100), `is_public=False`.
   - `starter_monthly`: `"Gói tháng"`, `price_vnd=settings.price_monthly_vnd` (199,000), `billing_cycle="monthly"`, `period_days=30`, `ai_quota_monthly=settings.copilot_monthly_quota_paid` (1,000), `is_public=True`, `sort_order=1`.
   - `starter_yearly`: `"Gói năm"`, `price_vnd=settings.price_yearly_vnd` (1,990,000), `billing_cycle="yearly"`, `period_days=365`, `ai_quota_monthly=settings.copilot_monthly_quota_paid` (1,000), `is_public=True`, `sort_order=2`.
   - `vip`: `"Gói VIP"`, `price_vnd=0`, `billing_cycle="custom"`, `period_days=365`, `ai_quota_monthly=0` (unlimited), `is_public=False`.
2. When seeding on startup, if a default plan already exists and `is_custom_price` is False (not manually edited), synchronize `price_vnd` and `ai_quota_monthly` from `Settings` so env-based test/deployment overrides continue working seamlessly!
3. `GET /api/v1/pricing` reads active `is_public=True` plans ordered by `sort_order`, computes `savings_pct` dynamically against `starter_monthly * 12`, and returns `PricingResponse` (backward-compatible schema).

### 3.2 Payment Order Creation & Lifecycle (`payment_orders`)
1. **Order code format:** `RP` + `YYMMDD` (VN timezone) + 6 random chars from unambiguous uppercase alphabet `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (14 chars total, e.g., `RP261125K9X2A4`). Transfer content: `f"RP {order_code}"` (17 chars, strictly ASCII, well within 50-char EMVCo limit).
2. **State machine:**
   - `pending` → `paid` (verified by webhook or admin approval)
   - `pending` → `awaiting_review` (customer clicked *"Tôi đã chuyển khoản"*)
   - `pending` → `expired` (elapsed `expires_at` = `created_at + 30 min`, updated lazily on read or by scheduler)
   - `pending` → `cancelled` (customer cancelled or switched plan with `force_new=True`)
   - `awaiting_review` → `paid` (webhook arrived OR admin approved)
   - `awaiting_review` → `rejected` (admin rejected with reason)
   - `pending` / `awaiting_review` / `expired` → `underpaid` (webhook matched `order_code` with `amount_vnd < order.amount_vnd`)
   - **Late transfer grace:** If a real bank transfer arrives via webhook matching an `expired` or `underpaid` order's `order_code` with `amount_vnd >= order.amount_vnd`, `apply_verified_payment()` **accepts and transitions it to `paid`** automatically so customers never lose money due to a 31-minute bank delay!
3. **Active-order reuse, Plan-Tier Guard & Idempotency (`POST /api/v1/billing/orders`):**
   - Owner-only (`require_store_owner`, allowed regardless of subscription status — including `pending_activation`, `trialing`, `active`, `expired`).
   - **Higher-tier plan guards (settled call):**
     - Reject stores with any **active `vip`** plan (both lifetime and time-limited while `status == "active"`) with `HTTP 400` (*"Cửa hàng đang sử dụng gói VIP đang hoạt động. Bạn có thể gia hạn sau khi hết hạn VIP hoặc liên hệ hỗ trợ."*).
     - Reject requesting `starter_monthly` while actively on `starter_yearly` (`status == "active"`, `plan_code == "starter_yearly"`) with `HTTP 400` (*"Cửa hàng đang dùng Gói năm còn hạn — vui lòng chọn gia hạn Gói năm hoặc chờ hết chu kỳ hiện tại."*).
   - If `Idempotency-Key` header is supplied and matches an existing `PaymentOrder(store_id, idempotency_key)` → return that order unchanged (`HTTP 200`).
   - If `not force_new` and an active `pending` order for `(store_id, plan_code)` exists with `expires_at > now + 2 min` and matching current `plan.price_vnd` → return that existing order (prevents clutter on page refresh).
   - Otherwise create a fresh `PaymentOrder` (`expires_at = now + timedelta(minutes=settings.payment_order_ttl_minutes)` default `30`), determine `order_type` (`"upgrade_to_yearly"` if active `starter_monthly` choosing `starter_yearly`; `"renewal"` if prior paid plan; else `"new"`), generate offline EMVCo VietQR SVG, and return `PaymentOrderOut`.
4. **Manual Transfer Notice (`POST /api/v1/billing/orders/{order_code}/mark-transferred`):**
   - Owner-only, tenant-scoped to `store.id`.
   - Allowed only when `order.status in {"pending", "expired"}` (allows noting a transfer even right after 30-min QR timer ticked over). If already `paid` → return current order (`200`); if `awaiting_review` → update `customer_note` cleanly (`200`).
   - Sets `order.status = "awaiting_review"`, `order.customer_note = cleaned_note`, mirrors `sub.upgrade_request_note = f"[{order.order_code}] {cleaned_note or order.plan_code}"`, `sub.upgrade_requested_at = now`, `sub.upgrade_rejected_reason = None`. **Does NOT activate subscription.**

### 3.3 Atomic Verified Payment Activation (`billing_service.apply_verified_payment`)
1. **Shared activation logic (single source of truth):**
   - **Deleted-owner guard (settled call):** Before activating any store, check `owner.deleted_at is None and owner.is_active`. If the store owner has already deleted their account, **never** reactivate a tombstoned store — persist the bank transfer as `PaymentTransaction(status="needs_review")` for Admin refund!
   - Computes `base_time`: if `sub.status == "active"` and `not sub.is_lifetime` and `as_utc(sub.current_period_end) > now` (and `extend_existing=True`), `base_time = as_utc(sub.current_period_end)`; else `base_time = now`.
   - `period_start = base_time`, `period_end = base_time + timedelta(days=period_days)`.
   - Sets `sub.plan_code = plan_code`, `sub.status = "active"`, `sub.is_lifetime = False` (unless VIP lifetime), `sub.current_period_end = period_end`, clears `upgrade_request_note` & `upgrade_rejected_reason`.
   - Generates unique `receipt_number = f"RCP-{now_vn:%Y%m%d}-{tx_seq_or_short_hex}"` (e.g. `RCP-20261125-A7K9F2`) on `PaymentTransaction`, along with `period_start`, `period_end`, and `payment_order_id`.
2. **Webhook processing (`POST /api/v1/webhooks/vietqr`) — Zero Silent Money Loss (settled call):**
   - Step 1: Check `PaymentTransaction.external_tx_id == tx_id` → if exists, return `200 duplicate_ignored` (always including `transaction_id=tx_id`).
   - Step 2: Search transfer memo for order code regex `\b(RP[A-Z0-9]{10,16})\b` (case-insensitive, uppercase normalized).
     - **If `PaymentOrder` matched:**
       - **Already `paid`, `cancelled`, or `rejected` (settled call — never silently drop real bank transfers!):** Persist a non-revenue `PaymentTransaction(status="needs_review", store_id=order.store_id, payment_order_id=order.id, plan_code=order.plan_code)` (catching `IntegrityError` -> `duplicate_ignored`), do **NOT** activate or double-extend the subscription, and return `200 status="needs_review"` so Admin sees every real incoming transfer in the reconciliation tab (whether it is a delayed webhook after manual approval or an accidental duplicate/post-cancel transfer).
       - **Underpaid (`amount_vnd < order.amount_vnd`, single-transfer policy — settled call):** Insert `PaymentTransaction(status="ignored_underpaid", store_id=order.store_id, payment_order_id=order.id, plan_code=order.plan_code)`, update `order.status = "underpaid"`, commit (catching `IntegrityError` -> `duplicate_ignored`), and queue branded `payment_failed` email stating received vs required amount and explicitly advising **not to send partial top-ups** (contact support for reconciliation or create a new order for the exact full amount).
       - **Sufficient (`amount_vnd >= order.amount_vnd`) & `status in ('pending', 'awaiting_review', 'expired', 'underpaid')`:** Check deleted-owner guard first; then atomically claim order via conditional `UPDATE payment_orders SET status='paid', paid_at=:now, updated_at=:now WHERE id=:oid AND status IN ('pending', 'awaiting_review', 'expired', 'underpaid')`. If `rowcount == 0` (concurrent race already claimed it!) → persist `PaymentTransaction(status="needs_review")` instead of dropping the transfer, and return `200 status="needs_review"` with `transaction_id=tx_id`!
       - Otherwise insert `PaymentTransaction(status="applied", payment_order_id=order.id, ...)` + link `order.payment_tx_id = tx.id` + extend `Subscription` + commit (catching `IntegrityError` with `transaction_id=tx_id`!) + queue branded `payment_success` HTML email.
     - **If NO `PaymentOrder` matched (legacy transfer fallback):**
       - Use existing `_match_store_from_transfer_content()` (`RP<store_id>` or owner email/phone) and amount-tier inference (`>= price_yearly_vnd` → yearly, `>= price_monthly_vnd` → monthly, else `ignored_underpaid` + `payment_failed` email). Apply deleted-owner guard too.
       - Wrap `unmatched`, `ignored_underpaid`, `needs_review`, and `applied` commits in `except IntegrityError:` always returning `VietQRWebhookResponse(ok=True, status="duplicate_ignored", transaction_id=tx_id, ...)` — closing the existing `HTTP 500` bug!
3. **Admin Manual Approval, Dual-Channel Sync & Reconciliation (Zero Double-Activation — settled call):**
   - `POST /api/v1/admin/payment-orders/{order_code}/approve`: atomically claims `PaymentOrder` (`WHERE status IN ('pending', 'awaiting_review', 'expired', 'underpaid')`) — if already `paid`, returns `409 Conflict` (*"Đơn thanh toán này đã được kích hoạt trước đó."*). Creates `PaymentTransaction(provider="manual_admin", external_tx_id=f"ORD-{order.order_code}", payment_order_id=order.id, status="applied")`, extends subscription, writes `AdminAuditLog("payment_order.approve")`, queues `payment_success` email.
   - `POST /api/v1/admin/payment-orders/{order_code}/reject`: requires `reason`, transitions `pending|awaiting_review|underpaid` → `rejected`, mirrors `sub.upgrade_rejected_reason = reason`, writes `AdminAuditLog("payment_order.reject")`, queues `payment_failed` email.
   - `POST /api/v1/admin/transactions/{tx_id}/reconcile`: accepts `{ store_id, plan_code, order_code?, extra_tx_ids?: list[int], note? }`. Atomically claims target `PaymentTransaction` (plus any optional `extra_tx_ids` for partial-transfer settlements) where `status IN ('unmatched', 'ignored_underpaid', 'needs_review')` — returns `409` if already `applied` or `refunded`. Links `store_id`, `plan_code`, optional `payment_order_id` (marking order `paid`), sets tx `status = "applied"`, assigns `receipt_number` + `period_start`/`period_end`, activates subscription **once**, writes `AdminAuditLog("payment_tx.reconcile")`, queues `payment_success` email.
   - `POST /api/v1/admin/subscriptions/{store_id}/activate` & `/reject-upgrade` (**dual-channel sync with `PaymentOrder` — settled call**):
     - `activate_subscription` accepts optional `Idempotency-Key` header / `payload.idempotency_key` / `payload.order_code`. Also inspects `sub.upgrade_request_note` for `[RP...]` (or latest `awaiting_review` order for that store): if matched with the same `plan_code`, atomically claims & marks that `PaymentOrder` `paid` (preventing double-activation via webhook or Tab 3); if Admin activates a *different* plan/VIP, cancels the superseded `awaiting_review` order (`status = "cancelled"`, `reject_reason = "Đã kích hoạt gói khác bởi quản trị viên"`). If `idempotency_key` already recorded a `PaymentTransaction`, returns current `SubscriptionOut` idempotently without extending days again.
     - `reject_upgrade_request` also transitions any linked `awaiting_review` `PaymentOrder` to `status = "rejected"` with `reject_reason = payload.reason`.
     - Both endpoints upgrade email delivery to `render_lifecycle_email` + `queue_or_send_email()`.

### 3.4 Backend Expired Entitlement Policy (Decision A2 — Section 3.3)
Exact enforcement audit when `effective_subscription_status(sub) == "expired"`:
- **ALLOWED (HTTP 200/201):**
  - Account & Store read/lifecycle: `GET /auth/me`, `POST /auth/logout`, `GET/DELETE /auth/sessions*`, `POST /auth/logout-all`, `PATCH /auth/profile`, `POST /auth/change-password`, `POST /auth/change-email/*`, `POST /auth/account/delete`, `GET /store`, `PATCH /store`, `GET /datasets`.
  - Read-only home/inventory summary & past order history: `GET /dashboard/summary`, `GET /dashboard/impact`, `GET /inventory`, `GET /orders`, `GET /orders/{id}`, `GET /orders/{id}/zalo-text`, `GET /orders/{id}/export/*`.
  - Read-only past Copilot history & delete own chat: `GET /copilot/sessions`, `GET /copilot/sessions/{id}/messages`, `DELETE /copilot/sessions/{id}`, `GET /copilot/usage`, `GET /copilot/audit-logs`.
  - Billing, renewal, receipts & refunds: `GET /pricing`, `GET /subscription`, `GET /subscription/payments`, `GET /subscription/vietqr`, `POST /subscription/upgrade-request`, `GET/POST /billing/orders*`, `GET /billing/payments/{tx_id}/receipt`, `GET/POST /billing/refund-requests`.
- **BLOCKED (`HTTP 402 Payment Required`):**
  - KiotViet sync & config: `PUT /pos-sync/config`, `POST /pos-sync/discover`, `POST /pos-sync/test`, `POST /pos-sync/run`, `POST /orders/{id}/push-kiotviet`, `POST /orders/{id}/reconcile-kiotviet`.
  - New data / forecast / optimization / orders: `POST /datasets/inspect-headers`, `POST /datasets/upload`, **`GET /forecast`** *(new guard)*, `POST /orders/optimize`, `POST /orders/compare-budgets`, `POST /orders/preview-export/*`, `POST /orders`, `POST /orders/{id}/receive`, `PATCH /store/sku-overrides`, `POST /store/morning-digest/send-test`.
  - New / mutating AI Copilot: `POST /copilot/ask`, `POST /copilot/ask/stream`, `POST /copilot/simulate-budget`, `POST /copilot/actions/{uid}/confirm`, **`POST /copilot/sessions`**, **`PATCH /copilot/sessions/{id}`**, **`POST /copilot/messages/{id}/feedback`**, **`POST/PATCH/DELETE /copilot/memories`** *(new guards)*.
- **Note on `pending_activation`:** `GET /forecast` and Copilot/Orders continue raising `403 X-Error-Code: TRIAL_NOT_ACTIVATED` (never `402`), while `POST /datasets/inspect-headers` uses `require_connectable_subscription` (allows `pending_activation`, blocks `expired` with `402`).

### 3.5 Automated Subscription Lifecycle Scheduler & Billing Emails
`run_subscription_lifecycle_checks(db, settings, now_utc=None)` runs inside `PosSyncScheduler._loop()` right after email retries (isolated `try/except` + `db.rollback()`):
1. **Expire pending payment orders:** Update `PaymentOrder` where `status == "pending"` and `expires_at < now` → `status = "expired"`.
2. **Persist expired subscriptions & notify once:** Query `Subscription` joined with active non-deleted owner (`User.deleted_at.is_(None)`):
   - If `sub.status in {"trialing", "active"}` and `effective_subscription_status(sub) == "expired"`:
     - Persist `sub.status = "expired"`, `sub.updated_at = now`.
     - Queue `subscription_expired` email (`dedupe_key = f"sub_expired:{store.id}:{end_date_iso}"`).
   - If `sub.status == "pending_activation"` and `effective_subscription_status(sub) == "expired"`:
     - Persist `sub.status = "expired"`, `sub.updated_at = now` (no renewal nag email needed if they never activated, or optional gentle notice — keep clean: only persist `"expired"`).
3. **Expiring reminders (strictly deduped via `EmailLog.dedupe_key`):**
   - **Trial ending (`sub.status == "trialing"`):** compute `days_left = math.ceil((trial_ends_at - now) / 86400)`.
     - If `days_left in {1, 3}` → queue `trial_ending` email (`dedupe_key = f"trial_ending:{store.id}:{trial_ends_at.date().isoformat()}:d{days_left}"`).
   - **Paid subscription expiring (`sub.status == "active"` and `not sub.is_lifetime`):** compute `days_left = math.ceil((current_period_end - now) / 86400)`.
     - If `days_left in {3, 7}` → queue `subscription_expiring` email (`dedupe_key = f"sub_expiring:{store.id}:{current_period_end.date().isoformat()}:d{days_left}"`).
4. **Upgrade existing payment emails:** Replace direct `send_transactional_email()` calls in `webhooks.py` and `admin.py` with `render_lifecycle_email("payment_success" | "payment_failed")` + `queue_or_send_email(..., contains_secret=False)` so all billing emails share the branded Vietnamese HTML design, `email_logs` persistence, and automatic retries.

### 3.6 Downloadable PDF Payment Receipt (`api/services/receipt_pdf.py`)
1. `GET /api/v1/billing/payments/{tx_id}/receipt` (requires `require_store_owner` + `get_current_store`, allowed when expired).
2. Verifies `PaymentTransaction.id == tx_id`, `store_id == store.id`, `status in {"applied", "refunded"}`, `amount_vnd > 0` (404 otherwise — **settled call:** refunded receipts remain downloadable for bookkeeping, stamped clearly with **"ĐÃ HOÀN TIỀN"**!).
3. If legacy pre-Phase-02 `applied` tx lacks `receipt_number`, synthesizes deterministic fallback `RCP-{created_at:%Y%m%d}-TX{tx.id:04d}` without failing!
4. Renders clean Vietnamese A4 PDF (`Content-Type: application/pdf`, `Content-Disposition: attachment; filename="bien-nhan-thanh-toan-{receipt_number}.pdf"`) using `reportlab` + `ensure_vietnamese_fonts()` from `api/services/pdf_export.py`. Includes store name, owner email, plan name, service period (if recorded), exact VND amount, external tx ID, linked `order_code` (if any), payment date (VN TZ), refunded status stamp when applicable, and explicit non-VAT electronic receipt disclaimer.

### 3.7 Refund Request Management (`refund_requests`) & Account Deletion Interactions
1. **Customer submission (`POST /api/v1/billing/refund-requests`):**
   - Owner-only, allowed even when expired.
   - Payload: `{ payment_tx_id: int, reason: str (10..1000 chars), bank_name: str, bank_account_no: str, bank_account_name: str }`.
   - Validations:
     - `tx` belongs to `store.id`, `tx.status == "applied"`, `tx.amount_vnd > 0`.
     - Within `settings.refund_request_window_days` (default `14` days) of `tx.created_at` → `HTTP 400` if past window.
     - No existing `RefundRequest` for `payment_tx_id` with `status in {"open", "approved", "refunded"}` → `HTTP 409` if duplicate.
   - Creates `RefundRequest(status="open", amount_vnd=tx.amount_vnd)`, logs `refund_requested` in `security_audit_logs`, queues `refund_status_updated` confirmation email to owner.
2. **Customer listing (`GET /api/v1/billing/refund-requests`):** Owner-only, returns store's refund requests ordered newest first.
3. **Admin decision (`POST /api/v1/admin/refund-requests/{request_id}/decide` — accounting settled call):**
   - Payload: `{ decision: "approved" | "rejected" | "refunded", admin_note: str (min 3 chars), revoke_subscription?: bool = False }`.
   - Enforces valid transitions: `open -> approved | rejected | refunded`, `approved -> refunded | rejected` (`409` if already `refunded` or `rejected`).
   - When `decision == "refunded"`:
     - Updates linked `PaymentTransaction.status = "refunded"` so `GET /admin/overview` & `GET /admin/transactions` revenue sums (`WHERE status == "applied"`) automatically reflect **net realized revenue** (deducting refunded transactions cleanly).
     - If `revoke_subscription=True`: sets `sub.status = "expired"`, `sub.current_period_end = now`, `sub.is_lifetime = False`.
   - Records `AdminAuditLog(action=f"refund.{decision}")`, commits, queues `refund_status_updated` email to owner.
4. **Interaction with `POST /api/v1/auth/account/delete` (settled call):**
   - If the store has any `RefundRequest` in `status in {"open", "approved"}` → block deletion with `HTTP 409` (*"Cửa hàng đang có yêu cầu hoàn tiền chưa xử lý xong. Vui lòng chờ hoàn tất hoàn tiền trước khi xóa tài khoản."*).
   - On account deletion: cancel all open `pending`/`awaiting_review` `PaymentOrder` rows (`status = "cancelled"`) and scrub personal banking PII (`bank_account_no = "[ĐÃ ẨN]"`, `bank_account_name = "[ĐÃ ẨN]"`) on already-resolved `refund_requests` rows while keeping financial audit history intact.

---

## 4. Database Schema & Safe Additive Migrations

All changes are strictly additive in `api/models.py` and `api/db.py`:

### 4.1 New Tables
1. **`subscription_plans`:**
   - `plan_code` (`String(64)`, PK)
   - `name` (`String(128)`, not null)
   - `description` (`Text`, default `""`)
   - `price_vnd` (`BigInteger`, default `0`, not null)
   - `billing_cycle` (`String(32)`, not null — `"trial" | "monthly" | "yearly" | "custom"`)
   - `period_days` (`Integer`, default `30`, not null)
   - `ai_quota_monthly` (`Integer`, default `1000`, not null — `0` = unlimited)
   - `features_json` (`JSON`, default `list`, not null)
   - `is_public` (`Boolean`, default `True`, not null)
   - `is_active` (`Boolean`, default `True`, not null)
   - `is_custom_price` (`Boolean`, default `False`, not null)
   - `sort_order` (`Integer`, default `0`, not null)
   - `updated_at` (`TZDateTime`, default `utcnow`, not null)
2. **`payment_orders`:**
   - `id` (PK int)
   - `order_code` (`String(32)`, unique, index, not null)
   - `store_id` (FK `stores.id` CASCADE, index, not null)
   - `user_id` (FK `users.id` SET NULL, nullable, index)
   - `plan_code` (`String(64)`, not null)
   - `order_type` (`String(32)`, default `"new"`, not null)
   - `amount_vnd` (`BigInteger`, not null)
   - `period_days` (`Integer`, not null)
   - `status` (`String(24)`, default `"pending"`, index, not null)
   - `bank_name` (`String(128)`, default `""`)
   - `bank_bin` (`String(16)`, default `""`)
   - `account_no` (`String(64)`, default `""`)
   - `account_name` (`String(255)`, default `""`)
   - `transfer_content` (`String(128)`, default `""`)
   - `customer_note` (`Text`, nullable)
   - `reject_reason` (`Text`, nullable)
   - `idempotency_key` (`String(128)`, nullable, index) — `UniqueConstraint("store_id", "idempotency_key", name="uq_payment_order_store_idemp")`
   - `payment_tx_id` (FK `payment_transactions.id` SET NULL, nullable, index)
   - `expires_at` (`TZDateTime`, not null, index)
   - `paid_at` (`TZDateTime`, nullable)
   - `created_at` (`TZDateTime`, default `utcnow`, index)
   - `updated_at` (`TZDateTime`, default `utcnow`, onupdate `utcnow`)
3. **`refund_requests`:**
   - `id` (PK int)
   - `store_id` (FK `stores.id` CASCADE, index, not null)
   - `user_id` (FK `users.id` SET NULL, nullable, index)
   - `payment_tx_id` (FK `payment_transactions.id` CASCADE, index, not null)
   - `amount_vnd` (`BigInteger`, not null)
   - `reason` (`Text`, not null)
   - `bank_name` (`String(128)`, not null)
   - `bank_account_no` (`String(64)`, not null)
   - `bank_account_name` (`String(255)`, not null)
   - `status` (`String(24)`, default `"open"`, index, not null)
   - `admin_note` (`Text`, nullable)
   - `resolved_by` (`String(255)`, nullable)
   - `resolved_at` (`TZDateTime`, nullable)
   - `created_at` (`TZDateTime`, default `utcnow`, index)
   - `updated_at` (`TZDateTime`, default `utcnow`, onupdate `utcnow`)

### 4.2 Additive Columns on Existing Tables
- **`payment_transactions`:**
  - `payment_order_id: Mapped[int | None]` (Integer, nullable — FK-compatible additive column)
  - `receipt_number: Mapped[str | None]` (`String(64)`, nullable, unique index when supported)
  - `period_start: Mapped[datetime | None]` (`TZDateTime`, nullable)
  - `period_end: Mapped[datetime | None]` (`TZDateTime`, nullable)

### 4.3 Additive Config (`api/config.py`)
- `payment_order_ttl_minutes: int = 30` (`PAYMENT_ORDER_TTL_MINUTES`)
- `refund_request_window_days: int = 14` (`REFUND_REQUEST_WINDOW_DAYS`)

---

## 5. API Contracts

### 5.1 Customer Billing Router (`/api/v1/billing/*`, new `api/routers/billing.py`)

| Method & Path | Auth | Request | Response & Key Errors |
| --- | --- | --- | --- |
| `POST /billing/orders` | Owner (any sub status) | `{ plan_code, force_new? }` + optional `Idempotency-Key` header | `201/200 PaymentOrderOut` (includes `order_code`, `order_type`, `amount_vnd`, `period_days`, `status`, `expires_at`, `remaining_seconds`, `bank_*`, `transfer_content`, `emv_payload`, `qr_svg_data_uri`, `projected_period_end`). `400` lifetime VIP / invalid plan. |
| `GET /billing/orders` | Owner (any sub status) | `?limit=20` | `200 list[PaymentOrderOut]` (omits SVG bytes on list for compact payload). |
| `GET /billing/orders/{order_code}` | Owner (any sub status) | — | `200 PaymentOrderDetailOut` (includes live `status`, `qr_svg_data_uri` if pending/awaiting_review, `receipt_number`, `payment_tx_id`, `subscription: SubscriptionOut`). `404` wrong tenant / missing. |
| `POST /billing/orders/{order_code}/mark-transferred` | Owner (any sub status) | `{ note? }` | `200 PaymentOrderOut` (`status="awaiting_review"`). Never activates subscription. |
| `POST /billing/orders/{order_code}/cancel` | Owner (any sub status) | — | `200 PaymentOrderOut` (`status="cancelled"`). `409` if already `paid`. |
| `GET /billing/payments/{tx_id}/receipt` | Owner (any sub status) | — | `200 application/pdf` (`Biên nhận thanh toán`). `404` if not found, wrong store, or not `applied`. |
| `GET /billing/refund-requests` | Owner (any sub status) | — | `200 list[RefundRequestOut]`. |
| `POST /billing/refund-requests` | Owner (any sub status) | `{ payment_tx_id, reason, bank_name, bank_account_no, bank_account_name }` | `201 RefundRequestOut`. `400` outside 14-day window / invalid tx, `409` duplicate active request. |

### 5.2 Admin Billing Extensions (`/api/v1/admin/*`)

| Method & Path | Auth | Request | Response & Key Errors |
| --- | --- | --- | --- |
| `GET /admin/payment-orders` | Admin | `?status=&search=&limit=100` | `200 AdminPaymentOrdersResponse` |
| `POST /admin/payment-orders/{order_code}/approve` | Admin | `{ admin_note? }` | `200 SubscriptionOut` (atomic, `409` if already `paid`). |
| `POST /admin/payment-orders/{order_code}/reject` | Admin | `{ reason }` | `200 PaymentOrderOut` (`status="rejected"`). |
| `POST /admin/transactions/{tx_id}/reconcile` | Admin | `{ store_id, plan_code, order_code?, note? }` | `200 SubscriptionOut` (`409` if tx already `applied`). |
| `GET /admin/refund-requests` | Admin | `?status=&limit=100` | `200 AdminRefundRequestsResponse` |
| `POST /admin/refund-requests/{id}/decide` | Admin | `{ decision, admin_note, revoke_subscription? }` | `200 RefundRequestOut` (`409` invalid transition). |
| `POST /admin/subscriptions/{store_id}/activate` *(updated)* | Admin | Existing + optional `Idempotency-Key` header / `idempotency_key` / `order_code` | `200 SubscriptionOut` (idempotent — zero duplicate day stacking). |

### 5.3 Backward Compatibility Preserved
- `GET /api/v1/pricing` keeps exact `PricingResponse` shape (now backed by `subscription_plans`).
- `GET /api/v1/subscription`, `GET /api/v1/subscription/payments` (expanded with additive `receipt_number`, `order_code`, `period_start`, `period_end`), `GET /api/v1/subscription/vietqr`, and `POST /api/v1/subscription/upgrade-request` remain intact.

---

## 6. UI/UX Specification

### 6.1 New Routes (`web/src/App.tsx`)
1. **`/app/checkout` (`CheckoutPage.tsx`, inside `AppShell`):**
   - Reads `?plan=starter_monthly|starter_yearly` (and optional `?order=RP...` to resume an existing pending order).
   - **Left column:** Plan selector cards (fetched live from `/api/v1/pricing`, highlighting savings %, showing exact projected new expiry date when upgrading monthly → yearly or renewing).
   - **Right column:** Active `PaymentOrder` VietQR card:
     - Dynamic EMVCo QR image (`180×180`), bank name, account number + Copy, account name, exact VND amount + Copy, unique transfer memo `RP <order_code>` + Copy.
     - Live expiry countdown (`Còn 29:45`) + live status indicator (*"Hệ thống tự động kiểm tra giao dịch mỗi 5 giây"*).
     - Automatic `useQuery(..., refetchInterval: 5000)` polling `GET /api/v1/billing/orders/{order_code}` → automatically refreshes auth context (`refreshMe()`) and redirects to `/app/payment/result?order=<order_code>` the moment `status === "paid"`!
     - Manual fallback form: optional transfer note + button **"Tôi đã chuyển khoản"** → calls `POST /mark-transferred` → navigates to `/app/payment/result?order=<order_code>`.
     - If order expires while open: clear button **"Tạo mã thanh toán mới"** (`force_new: true`).
2. **`/app/payment/result` (`PaymentResultPage.tsx`, inside `AppShell`):**
   - Reads `?order=<order_code>` and loads verified status from `GET /api/v1/billing/orders/{order_code}` (polling every 5s while `awaiting_review` in case webhook catches up!).
   - **`paid`:** Green check icon, receipt summary (plan, amount, transaction code, new expiry date), primary button **"Tải biên nhận thanh toán (PDF)"** + **"Quay lại cửa hàng"** (`/app`).
   - **`awaiting_review`:** Calm amber card *"Đã ghi nhận thông báo chuyển khoản — đang chờ đối soát"*, order code, and auto-refresh button.
   - **`underpaid` / `rejected` / `expired` / `cancelled`:** Clear explanation (including `reject_reason` if any) + primary CTA **"Tạo đơn thanh toán mới"** (`/app/checkout`).

### 6.2 Existing Components Updated
1. **`HomePage.tsx` (Expired / `pending_activation` Read-Only Guard — settled call):**
   - Set `forecastQuery` `enabled: Boolean(store?.active_upload_id) && !isExpired && !isPendingActivation` so passive visits to `/app` when expired do NOT trigger an unsolicited `402 PaywallModal` popup!
   - When `isExpired` is true, render a calm inline *"Gia hạn gói để mở lại dự báo nhu cầu & tối ưu nhập hàng"* card inside the forecast chart slot (linking to `/app/checkout`) while keeping the read-only overview intact.
2. **`PaywallModal.tsx`:** Keep as a lightweight trigger modal on `402` or *"Nâng cấp"* button: lets user pick `Gói tháng` / `Gói năm` (from `/api/v1/pricing`) and click **"Tiếp tục thanh toán VietQR →"** navigating straight to `/app/checkout?plan=<selected>` (closing the modal cleanly).
3. **`AccountPage.tsx` (`billing` section):**
   - Primary CTA buttons (*"Nâng cấp gói"*, *"Chuyển sang Gói năm"*, *"Gia hạn gói"*) navigate to `/app/checkout?plan=...`.
   - Active pending/awaiting-review orders banner with one-click *"Xem đơn thanh toán"* → `/app/checkout?order=...` or `/app/payment/result?order=...`.
   - Payment history table adds **"Tải biên nhận"** PDF download button (for `applied` & `refunded` rows, showing `"Đã hoàn tiền"` badge when refunded) + **"Yêu cầu hoàn tiền"** button (for eligible `applied` transactions within 14 days) + compact **Yêu cầu hoàn tiền đã gửi** status list.
   - Remove hardcoded `199.000đ` / `1.990.000đ` deep-link toast copy (redirect `?plan=` directly to `/app/checkout?plan=...`).
4. **`LandingPage.tsx`, `planIntent.ts`, `AdminStoresTab.tsx`:**
   - Replace hardcoded `199000` / `1990000` / `17%` price literals with live `/api/v1/pricing` query (keeping safe fallback only while loading).
   - In `AdminStoresTab.tsx`: detect `[RP...]` order code inside `upgrade_request_note` and include `order_code` when triggering approval so quick-approve stays 100% synchronized with `PaymentOrder`.
5. **`AdminTransactionsTab.tsx`:**
   - Fix status filter values (`"applied"`, `"unmatched"`, `"ignored_underpaid"`, `"needs_review"`, `"refunded"` — replacing broken `"ignored"`).
   - Add **"Đối soát"** modal for `unmatched` / `ignored_underpaid` / `needs_review` transactions calling `POST /admin/transactions/{id}/reconcile`.
   - Add compact sub-views/sections inside `AdminTransactionsTab` for **Đơn thanh toán (`PaymentOrder`)** (Approve / Reject) and **Yêu cầu hoàn tiền (`RefundRequest`)** (Approve / Reject / Mark Refunded).

---

## 7. Items Explicitly Left to Builder / Implementation Plan
- Exact modular file split for new billing frontend components (`web/src/components/billing/RefundRequestModal.tsx`, `web/src/components/admin/AdminBillingQueuePanel.tsx`) so `AccountPage.tsx` and `AdminTransactionsTab.tsx` remain focused and maintainable.
- Exact PDF table layout spacing & colors inside `api/services/receipt_pdf.py` (reusing `api/services/pdf_export.py` styles & `ensure_vietnamese_fonts()`).
