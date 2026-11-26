# RetailPilot AI — Phase 01: Authentication, Account Lifecycle & Transactional Email Design Specification

**Date:** 2026-11-25  
**Phase:** Commercial SaaS Phase 01 (P0 + P1 Auth & Account + Shared Email Service Foundation)  
**Architecture Style:** Modular Monolith (FastAPI + SQLAlchemy 2.0 + SQLite/PostgreSQL + React 19 SPA)  
**Related Audit:** [commercial_saas_gap_audit.md](file:///C:/Users/Nguyen%20Nguyen/.gemini/antigravity/brain/41b6fa85-8433-472a-a200-30dd15502339/commercial_saas_gap_audit.md)

---

## 1. Intent, Goals, Non-Goals & Anti-Goals

### 1.1 Intent & Why
RetailPilot AI's core business engine (KiotViet sync, demand forecasting, OR-Tools capital optimization, purchase orders, AI Copilot) is already operational. To transition from a founder-assisted pilot into a self-serve commercial SaaS product, store owners must be able to register, verify email ownership, recover and change passwords, inspect and revoke active login sessions across devices, manage personal profile/email, and safely delete their account — all without manual database intervention by developers — while preventing trial abuse and closing existing session/auth vulnerabilities.

### 1.2 Goals (In Scope for Phase 01)
1. **Email Verification Hard Gate (P0):** 6-digit OTP verification on signup (`/verify-email`) with 5-minute TTL, 60-second resend cooldown, max 5 wrong attempts per code, HMAC-SHA256 storage, IP + account rate limits, and inline ability to correct a mistyped email before verifying.
2. **Delayed 14-Day Trial Activation & Anti-Abuse (P0):** Verified new accounts enter `pending_activation` (30-day activation window); the 14-day `trialing` clock starts only on the **first successful real KiotViet sync** (or real dataset upload). A `trial_claims` HMAC ledger prevents the same KiotViet store (`retailer_name` / `client_id`) or canonical email from claiming multiple free trials.
3. **Reset-Link Password Recovery (P0):** Dedicated `/forgot-password` and `/reset-password` routes using a cryptographically random 32-byte URL-safe single-use token (15-min TTL, HMAC-SHA256 hashed, non-enumerating response), revoking all active sessions on reset and sending a `Password Changed` email.
4. **Authenticated Change Password (P0):** `POST /api/v1/auth/change-password` requiring current password, revoking all *other* active sessions while keeping the caller signed in, and sending a `Password Changed` email.
5. **Per-Device Session Management & Security Fixes (P0 + P1):**
   - Introduce `user_sessions` table and embed `sid` (session UUID) alongside `tv` (`token_version`) in HS256 JWTs.
   - `POST /auth/logout` revokes **only** the current session (fixing the existing bug where logging out on mobile kicked out desktop).
   - `GET /auth/sessions`, `DELETE /auth/sessions/{session_id}`, and `POST /auth/logout-all`.
   - **Security Fix (`NEEDS FIX`):** Validate both `tv == user.token_version` and active `user_sessions` status inside `get_admin_actor()` (`api/auth.py`).
   - Persistent per-account login lockout (5 consecutive wrong passwords → 15-minute lock + `security_alert` email).
   - `security_audit_logs` table logging auth/account lifecycle events with IP and User-Agent.
6. **Personal Profile & Verified Email Change (P1):**
   - Edit `full_name`, optional VN `phone`, and safe `avatar_url` (validated data-URI image <= 256 KB PNG/JPEG/WebP or empty/initials).
   - Two-step email change: re-authenticate with current password → 6-digit OTP sent to new email → confirm OTP → update `user.identifier`, revoke other sessions, send `Email Changed` notice to **both** old and new emails.
7. **Safe Self-Service Account Deletion (P0):**
   - Re-authenticate with current password + explicit confirmation phrase (`XÓA TÀI KHOẢN`).
   - Immediately disable auto-sync & Morning Digest, wipe & delete `PosConnection` credentials, purge uploaded tenant files from local storage (and R2 when configured), revoke all sessions, anonymize & soft-delete `User`, preserve `TrialClaim` hashes and `PaymentTransaction` / audit records for anti-abuse and accounting compliance, and send final confirmation email to the original email before anonymizing.
8. **Centralized Transactional Email Service Foundation (P0 + P1):**
   - Persist every outgoing email in `email_logs` (delivery status, provider, attempt count, dedupe key, error detail, `next_retry_at`).
   - Shared branded Vietnamese HTML + plain-text email templates (`api/services/email_templates.py`) for all Phase 01 lifecycle emails (`verify_email`, `welcome`, `reset_password`, `password_changed`, `email_change_otp`, `email_changed`, `account_deleted`, `security_alert`).
   - Non-blocking dispatch via FastAPI `BackgroundTasks` (persisting `queued` row before request returns) + retry pass in `PosSyncScheduler` (`max_attempts = 3`, backoff 2m → 10m → 30m). Delivery failure never crashes business transactions.
9. **Settings Workspace Expansion & Auth UI (P0 + P1):**
   - Add `/verify-email`, `/forgot-password`, `/reset-password` routes.
   - Expand `AccountPage.tsx` (`/app/settings`) to include **Group 1: `TÀI KHOẢN CÁ NHÂN`** (`profile`, `security`, `sessions`) and **Group 4: `DỮ LIỆU & HỖ TRỢ`** (`account-delete`) without adding top-level navigation items.
   - Fix `AccountPage.tsx:1021` misleading snapshot restore copy and add `*.db-wal`, `*.db-shm`, `.env.*` to `retailpilot_ai/.gitignore`.

### 1.3 Non-Goals (Deferred to Later Phases)
- Payment Orders, `/app/checkout`, `/app/payment/result`, Billing Entitlement fixes outside Phase 01, Refund Requests → **Phase 02**.
- Admin Portal MRR, KiotViet Monitoring Dashboard, Support Management, Feature Flags, Announcements → **Phase 03**.
- Distributed Redis rate limiting, removing `sessionStorage` dual-transport completely, full store data ZIP export, Sentry/JSON structured logs/CI-CD → **Phase 04**.
- Welcome screen, Onboarding checklist, Sample Data Mode re-enablement, In-app Notification Center bell, `/help`, `/terms`, `/privacy`, `/refund-policy` → **Phase 05**.
- Google Social Login, TOTP MFA (User & Admin) → **P2** (Admin TOTP targeted early in Phase 03/04).
- Migrating password hashes from `bcrypt` to `Argon2id` (keep existing `bcrypt` cost 12 to avoid breaking existing hashes).

### 1.4 Anti-Goals
- **Zero breakage for existing accounts:** Pre-existing rows in `users` (including seeded admins and existing test/pilot stores) MUST migrate with `email_verified = True` and keep their current `subscriptions.status` (`trialing` / `active`).
- **Zero plaintext secrets:** OTP codes, reset tokens, passwords, and KiotViet client secrets are NEVER stored in plaintext in DB or written to logs.
- **No production touch:** Do not alter live `retailpilot.db`, `web/dist`, `:8000`, or `.env` during implementation; verify in isolated temp DB and isolated frontend build.

---

## 2. Approaches Considered & Decisions Locked

| Decision Area | Chosen Approach | Alternatives Rejected & Trade-Offs |
| --- | --- | --- |
| **Email Verification & Trial Trigger** | **Hard Gate at `/verify-email` + `pending_activation` → `trialing` on first real sync + `trial_claims` HMAC ledger.** Unverified users receive a restricted session allowed only on `/auth/*` verification endpoints; all business endpoints return `HTTP 403 EMAIL_NOT_VERIFIED`. | *Immediate 14d trial at signup* wastes trial days during onboarding and allows unlimited trial farming. *Soft Gate* lets unverified bots enter `/app` and trigger store operations. |
| **Password Reset Mechanism** | **32-byte URL-safe random token sent as Reset Link** (`/forgot-password` → email link → `/reset-password?token=...`), 15-min TTL, single-use, HMAC-SHA256 hashed. | *6-digit numeric OTP* has only 10^6 combinations (weaker under distributed brute-force) and was cramped inside `/login`. |
| **Session Tracking & Revocation** | **DB-backed `user_sessions` table + `sid` & `tv` JWT claims** inside existing HS256 `HttpOnly` cookie/Bearer transport. | *Single `token_version` integer* cannot revoke individual devices (logout kills all devices). *Redis sessions* adds unnecessary infra complexity for SQLite/single-VPS pilot scale. |
| **Phase 01 Scope** | **Full P0 + P1 Auth & Account + Shared Email Service** (including profile, verified email change, device sessions, and `email_logs`/retry/HTML templates). | *P0-only* would still require refactoring sessions and Settings IA twice. |

---

## 3. Business Rules

### 3.1 Registration & Email Verification OTP (`register_verify`)
1. `POST /api/v1/auth/register` validates `full_name` (1–255 chars), `identifier` (strict email regex, lowercased, unique), `password` (8–72 UTF-8 bytes), optional `store_name` (defaults to `"Cửa hàng của bạn"`).
2. Creates `User(email_verified=False, role="owner", is_active=True)`, `Store(...)`, and `Subscription(plan_code="trial", status="pending_activation", activation_deadline_at=now + 30 days, trial_ends_at=None)`.
3. Generates 6-digit numeric OTP (`000000`–`999999`), persists HMAC-SHA256 hash in `email_verification_codes(purpose="register_verify", target_email=user.identifier, expires_at=now + 5 min, max_attempts=5)`, queues `verify_email` HTML+text email, creates a `UserSession`, and sets the `HttpOnly` session cookie (plus `access_token` in response for API parity).
4. **Hard Gate enforcement:**
   - Endpoints allowed while `email_verified == False`: `GET /auth/me`, `POST /auth/logout`, `POST /auth/verify-email`, `POST /auth/resend-verification`, `POST /auth/change-unverified-email`, `GET /pricing`, `GET /health`.
   - All store/business endpoints depend on `get_current_verified_user` (chained inside `get_current_store` and `require_store_owner`) and return:
     `HTTP 403` with `{"detail": "Vui lòng xác minh địa chỉ email trước khi tiếp tục.", "code": "EMAIL_NOT_VERIFIED"}`. *(FastAPI returns structured detail or custom header `X-Error-Code: EMAIL_NOT_VERIFIED` — use JSON `detail` string + `X-Error-Code: EMAIL_NOT_VERIFIED` header so existing `ApiError.detail` string handling in `web/src/lib/api.ts` stays 100% compatible!)*
   - Admin accounts (`role == "admin"`) are seeded/created with `email_verified = True`.
5. **OTP verification rules (`POST /api/v1/auth/verify-email`):**
   - Look up latest unused, non-expired code for `(user.id, purpose="register_verify", target_email=user.identifier)`.
   - If none exists or `attempt_count >= max_attempts` → `HTTP 400` (*"Mã xác minh không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu mã mới."*).
   - Constant-time `hmac.compare_digest` check:
     - **Mismatch:** increment `attempt_count += 1`. If `attempt_count >= 5`, set `invalidated_at = now` and tell user code is locked and to request a new code (`remaining_attempts = 0`). Otherwise return `HTTP 400` with remaining attempts count.
     - **Match:** set `used_at = now`, set `user.email_verified = True`, `user.email_verified_at = now`, log `email_verified` in `security_audit_logs`, queue `welcome` email (dedupe key `welcome:user:{user.id}`).
6. **Resend OTP rules (`POST /api/v1/auth/resend-verification`):**
   - Enforce `60s` cooldown since `created_at` of latest code for `(user.id, "register_verify")`. If within cooldown → `HTTP 429` with `Retry-After` header and message showing remaining seconds.
   - Rate limit: `5 / 15 min` per `user_id` AND `15 / 15 min` per `client_ip`.
   - Invalidates all prior unused codes (`invalidated_at = now`) before issuing a fresh 6-digit OTP.
7. **Fix mistyped email before verification (`POST /api/v1/auth/change-unverified-email`):**
   - Allowed ONLY while `user.email_verified == False`.
   - Validates new email format, checks uniqueness (409 if taken by another user), and enforces `3 / 15 min` rate limit per user + `10 / 15 min` per IP.
   - **Cooldown rule (settled call):** Allow an **immediate first typo correction** right after signup (do NOT block on the signup OTP's 60s timer). Enforce a 60s cooldown ONLY between repeated `change-unverified-email` calls (tracked via `security_audit_logs` `unverified_email_changed` timestamp or rate bucket). Once changed, the new OTP starts a fresh 60s resend cooldown for `resend-verification`.
   - Updates `user.identifier = new_email`, invalidates old OTPs, issues & dispatches a new OTP to `new_email`.
8. **Behavior when live email (`SMTP`/`Resend`) is unconfigured (settled call):**
   - In **`APP_ENV=production`** when `not settings.is_live_email_configured`: fail-closed with `HTTP 503` on `/auth/register`, `/auth/resend-verification`, `/auth/change-unverified-email`, `/auth/change-email/request`, and `/auth/forgot-password` so real production users are never trapped behind an unreachable OTP.
   - In **`development` / automated tests** (`email_provider="console"`): allow registration & email flows to proceed using the local in-memory outbox (`get_local_outbox()`).
   - `dev_verification_code` (and `dev_reset_token`/`dev_reset_url`) is returned in API JSON **only** when `settings.expose_dev_reset_code and settings.email_provider == "console" and not settings.is_production` (already guarded by `production_security_errors()`).

### 3.2 Delayed 14-Day Trial Activation & Anti-Abuse (`trial_claims`)
1. `Subscription.status` gains `"pending_activation"` with `activation_deadline_at` (default `now + 30 days`) and `trial_started_at` (nullable).
2. `effective_subscription_status(sub)` (`api/auth.py`):
   - If `sub.status == "pending_activation"`: returns `"expired"` if `activation_deadline_at < now`, else `"pending_activation"`.
   - Existing `"trialing"`, `"active"`, `"expired"` logic unchanged.
3. **Subscription Guard Matrix & Non-402 Error Contract during `pending_activation` (settled call):**
   - `require_connectable_subscription` (allows `{"pending_activation", "trialing", "active"}`): used on `PUT /pos-sync/config`, `POST /pos-sync/discover`, `POST /pos-sync/test`, `POST /pos-sync/run`, `POST /datasets/upload`. Expired stores receive `HTTP 402`.
   - `require_active_subscription` (allows `{"trialing", "active"}`, plus `"pending_activation"` ONLY when `store.is_demo_mode is True`): used on `orders/*`, `copilot/*`, `sku-overrides`, `morning-digest/send-test`.
   - **Critical UX contract:** When `eff_status == "pending_activation"` (and `not store.is_demo_mode`), `require_active_subscription` raises **`HTTP 403`** with header `X-Error-Code: TRIAL_NOT_ACTIVATED` and Vietnamese message *"Vui lòng kết nối và đồng bộ dữ liệu KiotViet lần đầu để kích hoạt gói dùng thử 14 ngày."* — **NEVER `402`** (so `web/src/lib/api.ts`'s global `402` interceptor does NOT mistakenly pop up the VietQR `PaywallModal` for brand-new users!).
   - Frontend `AuthContext` (`web/src/lib/auth.tsx`) exposes BOTH `isExpired` (`status === "expired"`) AND `isPendingActivation` (`status === "pending_activation"`), keeping `isExpired = false` during `pending_activation`.
4. **Activation trigger (`activate_trial_if_pending(db, store, user, retailer_name=None, client_id=None)`) & Startup Backfill (settled call):**
   - Called inside `execute_store_pos_sync()` (on real non-demo KiotViet sync success) and `POST /api/v1/datasets/upload` (when `is_demo=False`).
   - Only acts when `sub.status == "pending_activation"`.
   - Computes canonical HMAC-SHA256 hashes (keyed with `credential_encryption_key or jwt_secret`):
     - `canonical_email`: lowercase; strip `+alias` before `@`; for `gmail.com`/`googlemail.com` also strip `.` in local part.
     - `kiotviet_retailer`: `retailer_name.strip().lower()` (if provided).
     - `kiotviet_client`: `client_id.strip().lower()` (if provided).
   - Queries `trial_claims` for any existing match belonging to a **different** `store_id`:
     - **No prior claim found:** sets `sub.status = "trialing"`, `sub.trial_started_at = now`, `sub.trial_ends_at = now + timedelta(days=14)`, inserts `TrialClaim` rows for each computed hash.
     - **Prior claim exists (abuse detected):** sets `sub.status = "expired"`, `sub.trial_started_at = now`, `sub.trial_ends_at = now`, `sub.admin_note = "Trial already claimed by prior store"`, logs `trial_abuse_blocked` in `security_audit_logs`. Sync still saves data safely, and UI immediately prompts upgrade (*"Gian hàng hoặc email này đã sử dụng gói dùng thử 14 ngày trước đó. Vui lòng nâng cấp để tiếp tục."*).
   - **Startup backfill (`backfill_existing_trial_claims(db, settings)`):** Run idempotently once during `create_app(settings)` startup (where `settings` is already available, without changing `init_db(engine)`'s signature) to populate `trial_claims` for all pre-existing non-`pending_activation` stores (canonical owner email + existing `PosConnection.retailer_name` & decrypted `client_id`), closing the loophole where pre-existing expired stores could re-register for a fresh 14-day trial.
   - `SubscriptionOut` exposes `activation_deadline_at` and `trial_started_at` alongside `status` and `days_remaining` (for `pending_activation`, `days_remaining` reflects days left in the 30-day activation window so UI never shows `0 ngày`).
   - **Admin KPI categorization (settled call):** Add additive `pending_activation_stores: int = 0` to `AdminOverviewOut` (`api/schemas.py` & `api/routers/admin.py`) so `pending_activation` stores are counted separately and never inflate `expired_stores`. Also exclude soft-deleted users (`User.deleted_at.is_(None)`) and tombstoned stores from default Admin overview KPIs & user/store listings.

### 3.3 Login, Brute-Force Lockout & Per-Device Sessions (`user_sessions`)
1. Every successful login or registration creates a `UserSession` row:
   - `id`: 32-char hex UUID (`secrets.token_hex(16)`), embedded as JWT claim `"sid"`.
   - `user_id`, `ip_address` (via trusted-proxy `extract_client_ip`), `user_agent` (truncated 512 chars), `device_label` (parsed cleanly from UA, e.g., `"Chrome · Windows"`, `"Safari · iPhone"`, `"Trình duyệt khác"`), `created_at`, `last_seen_at`, `expires_at` (`now + jwt_expire_minutes`), `revoked_at` (nullable).
2. **Brute-force protection on `POST /api/v1/auth/login`:**
   - Keep IP rate limit (`45/min`) and `ip:ident` rate limit (`15/min`).
   - If `user` exists and `user.locked_until` is in the future → return `HTTP 429` (*"Tài khoản tạm khóa đăng nhập do nhập sai mật khẩu nhiều lần. Vui lòng thử lại sau X phút hoặc dùng Quên mật khẩu."*). Do NOT leak whether the submitted password was right.
   - If password fails → increment `user.failed_login_attempts += 1`, log `login_failed` in `security_audit_logs`. If `failed_login_attempts >= 5`, set `user.locked_until = now + timedelta(minutes=15)`, log `account_locked`, queue `security_alert` email (dedupe key `lockout:{user.id}:{locked_until_minute}`).
   - If password succeeds (and user is active & not locked) → reset `failed_login_attempts = 0`, `locked_until = None`, update `last_login_at = now`, create `UserSession`, log `login_success`.
3. **JWT validation (`get_current_user` & `get_admin_actor`):**
   - Validate signature, `exp`, `user.is_active`, `user.deleted_at is None`, and `tv == user.token_version` — **applied identically in BOTH `get_current_user()` AND `get_admin_actor()`**.
   - When JWT contains `"sid"`: query `UserSession(id=sid, user_id=user.id)`. Must exist, `revoked_at is None`, and `expires_at > now`; else `HTTP 401`.
   - Throttled `last_seen_at` update: update `session.last_seen_at = now` only when older than 5 minutes (prevents SQLite write amplification on every GET request!).
   - Backward compatibility: legacy JWTs issued before Phase 01 without `"sid"` still validate via `tv == user.token_version` until they naturally expire or are revoked.
4. **Logout & Session Endpoints:**
   - `POST /api/v1/auth/logout`: revokes ONLY the caller's `UserSession` (`revoked_at = now`); if legacy JWT had no `sid`, falls back to `token_version += 1`. Clears cookie. Logs `logout`.
   - `GET /api/v1/auth/sessions`: returns active (non-revoked, non-expired) sessions ordered by `last_seen_at desc`, with `is_current: bool` and masked/clean IP + `device_label`.
   - `DELETE /api/v1/auth/sessions/{session_id}`: revokes target session strictly belonging to `user.id` (404 if not found/other user); if revoking current session, also clears cookie. Logs `session_revoked`.
   - `POST /api/v1/auth/logout-all`: body `{ "keep_current": false }`.
     - If `keep_current=False` (default): revokes ALL active `user_sessions`, bumps `token_version += 1`, clears cookie.
     - If `keep_current=True`: revokes all active `user_sessions` EXCEPT current `sid` (does NOT bump `token_version` if caller has `sid`; if legacy token without `sid`, creates fresh session + bumps `token_version` + re-sets cookie). Logs `sessions_revoked_all`, queues `security_alert` email.

### 3.4 Forgot Password & Reset Password (Random Reset Link)
1. `POST /api/v1/auth/forgot-password`:
   - Rate limit: `5/min` per `ip:ident`, `15/min` per `ip`.
   - If `not settings.is_live_email_configured and not settings.expose_dev_reset_code`: return `HTTP 503` BEFORE querying user (no enumeration).
   - Always returns generic `HTTP 200`: *"Nếu email tồn tại trong hệ thống, liên kết đặt lại mật khẩu đã được gửi (hiệu lực 15 phút)."*
   - If user exists & `user.is_active` & `user.deleted_at is None`:
     - Enforce 60-second cooldown silently (if a token was created < 60s ago, skip creating/sending a duplicate token and return the same generic 200).
     - Invalidate all prior unused `PasswordResetToken` rows (`used_at = now`).
     - Generate `raw_token = secrets.token_urlsafe(32)`, store `code_hash = HMAC-SHA256(jwt_secret, f"pwd_reset:{raw_token}")`, `expires_at = now + 15 min`, `requested_ip = client_ip`.
     - Build `reset_url = f"{settings.app_public_url.rstrip('/')}/reset-password?token={raw_token}"`.
     - Queue `reset_password` HTML+text email.
     - Only expose `dev_reset_token` / `dev_reset_url` when `settings.expose_dev_reset_code and settings.email_provider == "console"` (blocked in production).
2. `GET /api/v1/auth/reset-password/validate?token=...`:
   - Rate limit: `20/min` per IP.
   - Hashes token, checks unused & `expires_at >= now`. Returns `{ "valid": true/false, "message": "..." }` with zero user PII.
3. `POST /api/v1/auth/reset-password`:
   - Rate limit: `10/15min` per IP.
   - Request payload: `{ "token": str, "new_password": str (8..72 bytes) }`.
   - Validates unused, non-expired token hash via DB lookup + `hmac.compare_digest`.
   - On success:
     - Mark token & all other unused reset tokens `used_at = now`.
     - Update `user.password_hash = hash_password(new_password)`.
     - Reset `user.failed_login_attempts = 0`, `user.locked_until = None`.
     - Revoke ALL `user_sessions` (`revoked_at = now`) and bump `user.token_version += 1`.
     - Log `password_reset_completed` in `security_audit_logs`.
     - Queue `password_changed` email to `user.identifier`.

### 3.5 Change Password (Authenticated)
1. `POST /api/v1/auth/change-password` (requires `get_current_verified_user`):
   - Rate limit: `5 / 15 min` per `user_id`.
   - Request payload: `{ "current_password": str, "new_password": str (8..72 bytes) }`.
   - Verifies `verify_password(current_password, user.password_hash)` → `HTTP 400` (*"Mật khẩu hiện tại không đúng."*) if mismatch.
   - Rejects `new_password == current_password` → `HTTP 400` (*"Mật khẩu mới phải khác mật khẩu hiện tại."*).
   - Updates `user.password_hash`, bumps `user.token_version += 1`, revokes all OTHER `user_sessions`, creates a fresh `UserSession` (or updates current session with fresh JWT carrying new `tv` + `sid`), sets new `HttpOnly` cookie, and returns new `access_token` + `revoked_other_sessions_count`.
   - Logs `password_changed` and queues `password_changed` email.

### 3.6 Personal Profile & Verified Email Change
1. `PATCH /api/v1/auth/profile` (requires `get_current_verified_user`):
   - Updates `full_name` (1–255 chars), `phone` (nullable, stripped, if provided must match `^(?:\+?84|0)[0-9]{8,10}$` after removing spaces/dots/dashes), `avatar_url` (nullable: must be empty/None OR valid `data:image/(png|jpeg|webp);base64,...` <= 256 KB decoded — strictly rejects `svg`, `javascript:`, or arbitrary untrusted URLs).
   - Returns updated `UserOut`.
2. `POST /api/v1/auth/change-email/request` (requires `get_current_verified_user`, owner/user only — not disabled):
   - Payload: `{ "current_password": str, "new_email": str }`.
   - Verifies `current_password` (400 if wrong), validates `new_email` regex, rejects same email (400), rejects email already registered by another active user (409).
   - Enforces 60s cooldown & `3 / 15 min` rate limit.
   - Invalidates prior unused `email_change` codes for user, creates 6-digit OTP in `email_verification_codes(purpose="email_change", target_email=new_email, expires_at=now + 5 min, max_attempts=5)`.
   - Queues `email_change_otp` email to `new_email`.
3. `POST /api/v1/auth/change-email/confirm` (requires `get_current_verified_user`):
   - Payload: `{ "new_email": str, "otp_code": str }`.
   - Same 5-attempt max & single-use rules as signup verification.
   - Re-checks `new_email` uniqueness atomically before commit.
   - Captures `old_email = user.identifier`, updates `user.identifier = new_email`, `user.email_verified = True`, `user.email_verified_at = now`.
   - Revokes all OTHER `user_sessions` (keeps current session alive).
   - Logs `email_changed` (storing masked/old+new in details) and queues `email_changed` notification to **both** `old_email` and `new_email`.

### 3.7 Safe Self-Service Account Deletion
1. `POST /api/v1/auth/account/delete` (requires `get_current_verified_user`):
   - **Role guard (settled call):** Owner-only (`role == "owner"`). Rejects `role == "admin"` and `role == "staff"` with `HTTP 403` (admins cannot self-delete; staff accounts are managed by the store owner).
   - **Active Paid / VIP plan policy (settled call — confirmable by user):** Store owners with an active paid (`starter_monthly` / `starter_yearly`) or `vip` plan **are allowed** to exercise their data deletion rights immediately (compliance with Vietnam Decree 13/2023/ND-CP), provided they explicitly acknowledge forfeiture of remaining unused days (`acknowledge_plan_forfeiture: true` required when `sub.status == "active"`, and surfaced clearly in the Danger Zone modal with remaining days & note to contact support beforehand if requesting a refund).
   - Payload: `{ "current_password": str, "confirm_text": str, "reason": str | None = None, "acknowledge_plan_forfeiture": bool = False }`.
   - Verifies `current_password` (`HTTP 400` if invalid), `confirm_text.strip().upper() == "XÓA TÀI KHOẢN"` (`HTTP 400` if mismatch), and if active paid/VIP plan exists, requires `acknowledge_plan_forfeiture is True` (`HTTP 400` otherwise).
   - Execution sequence:
     1. Capture `original_email = user.identifier`, `original_name = user.full_name`, `store_ids = [s.id for s in user.stores]`.
     2. For each owned `Store`:
        - If `PosConnection` exists: clear `encrypted_credentials = ""`, set `auto_sync_enabled = False`, delete `PosConnection` row.
        - Set `store.morning_digest_enabled = False`, `store.active_upload_id = None`, `store.name = f"Cửa hàng đã xóa #{store.id}"`.
        - **TrialClaim preservation (settled call):** Only insert `TrialClaim(canonical_email)` if a trial actually started or plan was active/expired (`sub.trial_started_at is not None or sub.status in {"trialing", "active", "expired"}`) — deleting a `pending_activation` account with 0 trial days used does NOT permanently burn that email's trial eligibility!
        - Set `subscription.status = "expired"`, `subscription.upgrade_request_note = None`.
        - Delete tenant operational & PII rows: `AnalysisSnapshot`, `DatasetUpload`, `StoreSkuOverride`, `ChatSession` (cascades `ChatMessage`), `StoreMemory`, `CopilotActionProposal`, `CopilotAuditLog` (purged because `question` contains raw store/user text), and `PurchaseOrder` — while **preserving** `PaymentTransaction` (accounting/legal obligation) and `TrialClaim` (anti-abuse) and `AdminAuditLog`.
        - **Linked staff cleanup (settled call):** Anonymize, deactivate (`is_active = False`, `deleted_at = now`), revoke all `user_sessions`, and bump `token_version += 1` for any linked `staff` users (`User.store_id == store.id`).
     3. Revoke ALL `user_sessions` and bump `user.token_version += 1`.
     4. Anonymize & soft-delete owner `User`: `is_active = False`, `deleted_at = now`, `identifier = f"deleted_{user.id}_{int(now.timestamp())}@deleted.local"`, `full_name = "Tài khoản đã xóa"`, `phone = None`, `avatar_url = None`, `password_hash = "!"`.
     5. Insert `SecurityAuditLog(event_type="account_deleted", details={"reason": reason, "store_ids": store_ids})`.
     6. Commit DB transaction.
     7. Purge local files under `settings.storage_dir / str(store_id)` (and R2 objects via `delete_store_storage()` helper when R2 is configured) — ignore missing directory errors, log any cleanup warning.
     8. Dispatch `account_deleted` confirmation email to `original_email` (captured before anonymization).
     9. Clear `HttpOnly` session cookie.

### 3.8 Centralized Transactional Email Service (`email_logs` + Templates + Retry)
1. **Unified function:** `queue_or_send_email(db, settings, background_tasks=None, *, email_type, recipient, subject, body_text, body_html, user_id=None, store_id=None, dedupe_key=None, contains_secret=False)` in `api/services/email_service.py`.
2. **Zero-Plaintext-Secrets Compliance (settled call):**
   - For **secret-bearing auth emails** (`verify_email`, `email_change_otp`, `reset_password` — `contains_secret=True`):
     - **NEVER** store plaintext OTP codes or reset tokens in `email_logs.body_text` / `body_html`! Persist `body_text = "[REDACTED: sensitive auth email]"`, `body_html = None`, and `max_attempts = 1` (disable delayed DB retry — if delivery fails, user uses *"Gửi lại mã"* or *"Quên mật khẩu"*).
     - Pass the rendered `body_text` & `body_html` **in-memory only** to `BackgroundTasks` (or immediate delivery in `console` mode).
   - For **durable non-secret lifecycle emails** (`welcome`, `password_changed`, `email_changed`, `account_deleted`, `security_alert` — `contains_secret=False`):
     - Persist `body_text` + `body_html` in `email_logs` with `max_attempts = 3`.
3. **Deduplication:** If `dedupe_key` is provided and an `EmailLog` with that `dedupe_key` and `status in {"queued", "sent"}` already exists → skip duplicate send and return existing log.
4. **Persistence-first non-blocking dispatch:**
   - Insert `EmailLog(status="queued", provider=settings.email_provider, attempt_count=0, max_attempts=1 if contains_secret else 3)` and commit.
   - If `background_tasks` is provided and `settings.email_provider != "console"`: schedule `_deliver_email_log_task(session_factory, settings, log_id, inline_text, inline_html)` via `BackgroundTasks` so HTTP latency is decoupled from Resend/SMTP network latency.
   - If `settings.email_provider == "console"` OR `background_tasks is None`: execute delivery immediately inline (keeps local outbox & automated tests 100% deterministic!).
5. **Retry policy (aligned with `PosSyncScheduler`'s 15-minute poll interval — settled call):**
   - On delivery error: increment `attempt_count`, record sanitized `last_error` (max 500 chars, secrets redacted). If `not contains_secret` and `attempt_count < max_attempts`, set `status = "retrying"` and `next_retry_at = now + [15m, 30m, 60m][attempt_count - 1]`; else set `status = "failed"`.
   - `process_pending_email_retries(db, settings)` runs on each `PosSyncScheduler` tick to retry due `retrying` non-secret rows. Never raise unhandled exceptions into auth/billing flows.
6. **Templates (`api/services/email_templates.py`):**
   - Shared clean Vietnamese HTML card wrapper (`#F6F7F6` outer canvas, `#FFFFFF` card, `#0F7B4F` accent button/header, clean footer with no fake phone/Zalo) + plain-text companion for:
     - `verify_email`, `welcome`, `reset_password`, `password_changed`, `email_change_otp`, `email_changed`, `account_deleted`, `security_alert`.

---

## 4. Database Schema & Safe Additive Migrations

All changes are strictly additive in `api/models.py` and `api/db.py` (`init_db()` works identically on SQLite and PostgreSQL without data loss):

### 4.1 Columns Added to Existing Tables
1. **`users` (`api/models.py` + `api/db.py`):**
   - `email_verified: Mapped[bool]` — ORM default `False` (for newly created signups); SQL additive migration default **`TRUE`/`1`** so all pre-existing users & admins remain verified!
   - `email_verified_at: Mapped[datetime | None]` — `TZDateTime`, nullable.
   - `phone: Mapped[str | None]` — `String(32)`, nullable.
   - `avatar_url: Mapped[str | None]` — `Text`, nullable.
   - `last_login_at: Mapped[datetime | None]` — `TZDateTime`, nullable.
   - `failed_login_attempts: Mapped[int]` — `Integer`, default `0`, not null.
   - `locked_until: Mapped[datetime | None]` — `TZDateTime`, nullable.
   - `deleted_at: Mapped[datetime | None]` — `TZDateTime`, nullable.
2. **`subscriptions`:**
   - `trial_started_at: Mapped[datetime | None]` — `TZDateTime`, nullable.
   - `activation_deadline_at: Mapped[datetime | None]` — `TZDateTime`, nullable.
3. **`password_reset_tokens`:**
   - `requested_ip: Mapped[str | None]` — `String(64)`, nullable.

### 4.2 New Tables
1. **`email_verification_codes`:**
   - `id` (PK int)
   - `user_id` (FK `users.id` CASCADE, indexed)
   - `purpose` (`String(32)`: `"register_verify"` | `"email_change"`, indexed)
   - `target_email` (`String(255)`, not null)
   - `code_hash` (`String(128)`, not null — HMAC-SHA256)
   - `attempt_count` (`Integer`, default `0`, not null)
   - `max_attempts` (`Integer`, default `5`, not null)
   - `expires_at` (`TZDateTime`, not null)
   - `used_at` (`TZDateTime`, nullable)
   - `invalidated_at` (`TZDateTime`, nullable)
   - `requested_ip` (`String(64)`, nullable)
   - `created_at` (`TZDateTime`, default `utcnow`, indexed)
2. **`user_sessions`:**
   - `id` (`String(64)`, PK — random hex UUID embedded in JWT `sid`)
   - `user_id` (FK `users.id` CASCADE, indexed)
   - `device_label` (`String(128)`, default `"Trình duyệt web"`)
   - `user_agent` (`String(512)`, default `""`)
   - `ip_address` (`String(64)`, default `""`)
   - `created_at` (`TZDateTime`, default `utcnow`, not null)
   - `last_seen_at` (`TZDateTime`, default `utcnow`, not null)
   - `expires_at` (`TZDateTime`, not null)
   - `revoked_at` (`TZDateTime`, nullable, indexed)
3. **`trial_claims`:**
   - `id` (PK int)
   - `claim_type` (`String(32)`: `"kiotviet_retailer"` | `"kiotviet_client"` | `"canonical_email"`, not null)
   - `claim_hash` (`String(128)`, not null, unique per `(claim_type, claim_hash)`)
   - `store_id` (FK `stores.id` SET NULL, nullable, indexed)
   - `created_at` (`TZDateTime`, default `utcnow`, not null)
4. **`email_logs`:**
   - `id` (PK int)
   - `user_id` (FK `users.id` SET NULL, nullable, indexed)
   - `store_id` (FK `stores.id` SET NULL, nullable, indexed)
   - `email_type` (`String(64)`, indexed)
   - `recipient` (`String(255)`, indexed)
   - `subject` (`String(255)`, not null)
   - `body_text` (`Text`, not null)
   - `body_html` (`Text`, nullable)
   - `provider` (`String(32)`, not null)
   - `status` (`String(24)`: `"queued"` | `"sent"` | `"retrying"` | `"failed"`, indexed)
   - `dedupe_key` (`String(160)`, unique, nullable)
   - `attempt_count` (`Integer`, default `0`, not null)
   - `max_attempts` (`Integer`, default `3`, not null)
   - `last_error` (`Text`, nullable)
   - `created_at` (`TZDateTime`, default `utcnow`, indexed)
   - `sent_at` (`TZDateTime`, nullable)
   - `next_retry_at` (`TZDateTime`, nullable, indexed)
5. **`security_audit_logs`:**
   - `id` (PK int)
   - `user_id` (FK `users.id` SET NULL, nullable, indexed)
   - `store_id` (FK `stores.id` SET NULL, nullable, indexed)
   - `event_type` (`String(64)`, indexed — e.g., `register`, `email_verified`, `login_success`, `login_failed`, `account_locked`, `logout`, `session_revoked`, `sessions_revoked_all`, `password_reset_requested`, `password_reset_completed`, `password_changed`, `email_change_requested`, `email_changed`, `account_deleted`, `trial_activated`, `trial_abuse_blocked`)
   - `ip_address` (`String(64)`, default `""`)
   - `user_agent` (`String(512)`, default `""`)
   - `details_json` (`JSON`, default `dict`, not null)
   - `created_at` (`TZDateTime`, default `utcnow`, indexed)

---

## 5. API Contracts (`/api/v1/auth/*`)

| Method & Path | Auth Required | Request Body / Params | Response (`2xx`) & Key Errors |
| --- | --- | --- | --- |
| `POST /auth/register` | Public | `{ identifier, password, full_name, store_name?, business_type?, pos_source? }` | `201 AuthResponse` (with `user.email_verified=false`, `subscription.status="pending_activation"`, `otp_resend_after_seconds=60`, `dev_verification_code?`). `409` duplicate email, `429` rate limit. |
| `POST /auth/verify-email` | Auth (unverified OK) | `{ otp_code: "123456" }` | `200 AuthMeResponse` (`user.email_verified=true`). `400` invalid/expired/locked (includes remaining attempts), `429` rate limit. |
| `POST /auth/resend-verification` | Auth (unverified OK) | `{}` | `200 { ok, message, resend_after_seconds: 60, dev_verification_code? }`. `400` already verified, `429` cooldown/rate limit (`Retry-After`). |
| `POST /auth/change-unverified-email` | Auth (unverified OK) | `{ new_email }` | `200 { ok, message, email, resend_after_seconds: 60, dev_verification_code? }`. `400` already verified/invalid, `409` duplicate, `429` cooldown/rate limit. |
| `POST /auth/login` | Public | `{ identifier, password }` | `200 AuthResponse` (creates `UserSession`, sets cookie). `401` bad creds, `403` locked by admin, `429` brute-force lockout / rate limit. |
| `POST /auth/logout` | Optional Auth | `{}` | `200 LogoutResponse` (revokes ONLY current `UserSession`, clears cookie). |
| `GET /auth/me` | Auth (unverified OK) | — | `200 AuthMeResponse` (expanded `UserOut`: `email_verified`, `phone`, `avatar_url`, `last_login_at`; expanded `SubscriptionOut`: `trial_started_at`, `activation_deadline_at`). |
| `POST /auth/forgot-password` | Public | `{ identifier }` | `200 ForgotPasswordResponse` (generic non-enumerating msg; sends reset link; `dev_reset_token?` & `dev_reset_url?` ONLY in console+expose dev mode). `503` if live email unconfigured in prod; `429` rate limit. |
| `GET /auth/reset-password/validate` | Public | `?token=...` | `200 { valid: bool, message: str }`. `429` rate limit. |
| `POST /auth/reset-password` | Public | `{ token, new_password }` | `200 ResetPasswordResponse` (revokes ALL sessions, bumps `token_version`, unlocks account, emails `password_changed`). `400` invalid/expired token. |
| `POST /auth/change-password` | Verified Auth | `{ current_password, new_password }` | `200 { ok, message, access_token, revoked_other_sessions }`. `400` wrong current password or identical new password, `429` rate limit. |
| `PATCH /auth/profile` | Verified Auth | `{ full_name?, phone?, avatar_url? }` | `200 UserOut`. `422` invalid phone or oversized/invalid avatar data-URI. |
| `POST /auth/change-email/request` | Verified Auth | `{ current_password, new_email }` | `200 { ok, message, target_email, resend_after_seconds: 60, dev_verification_code? }`. `400` wrong password / same email, `409` email exists, `429` cooldown/rate limit. |
| `POST /auth/change-email/confirm` | Verified Auth | `{ new_email, otp_code }` | `200 AuthMeResponse` (updates email, revokes other sessions, emails both old & new). `400` invalid/expired OTP, `409` race conflict. |
| `GET /auth/sessions` | Verified Auth | — | `200 { sessions: UserSessionOut[] }` (`id, device_label, ip_address, created_at, last_seen_at, expires_at, is_current`). |
| `DELETE /auth/sessions/{session_id}` | Verified Auth | — | `200 { ok, message, revoked_current: bool }`. `404` unknown / other user's session. |
| `POST /auth/logout-all` | Verified Auth | `{ keep_current?: bool }` | `200 { ok, message, revoked_count: int }`. |
| `POST /auth/account/delete` | Verified Owner (`role="owner"`) | `{ current_password, confirm_text, reason?, acknowledge_plan_forfeiture? }` | `200 { ok, message }` (clears cookie, revokes sessions + linked staff, purges KiotViet credentials, `CopilotAuditLog` & uploaded files, anonymizes user). `400` wrong password / confirm phrase / missing forfeiture ack on active paid plan, `403` admin or staff. |

### 5.1 Configuration (`api/config.py`)
Additive env defaults (zero breaking changes):
- `EMAIL_OTP_TTL_MINUTES` (default `5`)
- `EMAIL_OTP_RESEND_COOLDOWN_SECONDS` (default `60`)
- `EMAIL_OTP_MAX_ATTEMPTS` (default `5`)
- `PASSWORD_RESET_TTL_MINUTES` (default `15`)
- `LOGIN_LOCKOUT_THRESHOLD` (default `5`)
- `LOGIN_LOCKOUT_MINUTES` (default `15`)
- `TRIAL_ACTIVATION_WINDOW_DAYS` (default `30`)

---

## 6. UI/UX Specification

All screens follow the existing RetailPilot AI light editorial design system (`#F6F7F6` canvas, `#FFFFFF` cards, `#E3E7E4` borders, `#0F7B4F` forest green primary, `#111C16` text, `44px` minimum touch targets, `vi-VN` copy).

### 6.1 New Public / Auth Routes (`web/src/App.tsx`)
1. **`/verify-email` (`VerifyEmailPage.tsx`) — matching Mockup 1.2:**
   - Centered card (`max-w-[444px]`): green-tinted `MailCheck` icon badge, heading **"Xác minh email"**, subtitle *"Chúng tôi đã gửi mã xác minh gồm 6 chữ số đến email của bạn."*, bold user email.
   - **6 separate digit inputs** (`inputMode="numeric"`, `maxLength={1}`, auto-advance on type, Backspace moves left, Paste fills all 6 digits automatically, `aria-label="Chữ số thứ 1..6"`).
   - Full-width primary `#0F7B4F` button **"Xác minh tài khoản"** (disabled until 6 digits filled).
   - Resend row: *"Chưa nhận được mã?"* + **"Gửi lại mã"** button with live countdown (*"Gửi lại sau 59s"*).
   - Subtle expiry note: *"Mã xác minh có hiệu lực trong 5 phút."*
   - Bottom divider + **"← Thay đổi địa chỉ email"** toggle opening a compact inline email-edit form calling `POST /auth/change-unverified-email`.
   - Local dev notice box ONLY if `dev_verification_code` is returned (local console test mode).
   - Guard: If unauthenticated → `/login`; if already `email_verified === true` → `/app/connect` (if `active_upload_id === null`) or `/app`.
2. **`/forgot-password` (`ForgotPasswordPage.tsx`):**
   - Centered card with email input, submit button *"Gửi liên kết đặt lại mật khẩu"*, non-enumerating success state showing instructions + *"Quay lại đăng nhập"* link (and dev clickable link ONLY if `dev_reset_url` returned in local console mode).
3. **`/reset-password` (`ResetPasswordPage.tsx`):**
   - Reads `token` from query string. Calls `GET /api/v1/auth/reset-password/validate?token=...` on mount.
   - Valid token: shows *"Đặt mật khẩu mới"* form with New Password (min 8 chars + show/hide toggle) + Confirm Password, submits `POST /api/v1/auth/reset-password`, then redirects to `/login?reset=success` with green confirmation banner.
   - Missing/invalid/expired token: shows clear error state with CTA *"Yêu cầu liên kết mới"* → `/forgot-password`.
4. **Route Guards (`web/src/App.tsx`):**
   - `RequireAuth`: if `!user` → `/login`; if `user.role === "admin"` → `/admin`; if `!user.email_verified` → `/verify-email`.

### 6.2 Settings Workspace Expansion (`web/src/pages/AccountPage.tsx`)
Expand sidebar from 2 groups to 4 organized groups (matching Mockup Section 6, keeping existing sections and query params working):
- **`TÀI KHOẢN CÁ NHÂN`:**
  - `profile` (*Thông tin cá nhân*): Edit `full_name`, `phone`, optional avatar upload (client-side resize/compress <= 256 KB or remove back to initials), read-only verified email badge (`Đã xác minh`) + *"Thay đổi email"* modal/panel (password + 6-digit OTP to new email).
  - `security` (*Mật khẩu & bảo mật*): Change password form (`Mật khẩu hiện tại`, `Mật khẩu mới`, `Xác nhận mật khẩu mới`) + last login summary.
  - `sessions` (*Thiết bị đăng nhập*): Active sessions list (device icon, `device_label`, IP, last active time, `Thiết bị hiện tại` badge, *"Đăng xuất"* revoke button per device) + *"Đăng xuất tất cả thiết bị khác"* / *"Đăng xuất toàn bộ thiết bị"* confirmation modal.
- **`CỬA HÀNG`:** `store`, `kiotviet`, `quality` *(existing, plus fixing misleading snapshot restore text on `kiotviet`)*.
- **`DỊCH VỤ`:** `billing`, `ai` *(existing; billing displays clear badge for `pending_activation`: `"Chờ kích hoạt dùng thử 14 ngày"` with explanation that 14 days start after first KiotViet sync)*.
- **`DỮ LIỆU & HỖ TRỢ`:**
  - `danger` (*Xóa tài khoản*): Calm, transparent Danger Zone card listing exactly what is deleted immediately (KiotViet credentials, synced snapshots/files, sessions) vs what is retained minimally (payment history & anti-abuse hash), triggering a `ConfirmModal` requiring current password + typing `XÓA TÀI KHOẢN`.

### 6.3 Header / Navigation (`web/src/components/AppShell.tsx`)
- Keep the exact primary navigation items (`Tổng quan`, `Nhập hàng`, `Hàng hóa`, `Trợ lý AI`) unchanged — zero nav bloat.
- Update trial pill for `pending_activation`: `"Chờ kết nối · 14 ngày dùng thử"` (amber/neutral pill, NOT red `"Hết hạn"`).
- Add *"Tài khoản & bảo mật"* (`/app/settings?section=profile`) as the first item in the account dropdown menu.

---

## 7. Test Cases & Verification Plan

### 7.1 Backend Pytest Suite (`tests_api/test_phase01_auth_account.py` + regression updates)
1. **Signup & Email Verification OTP:**
   - Register creates `email_verified=False` and `subscription.status="pending_activation"`; `GET /store`, `GET /dashboard/summary`, `POST /pos-sync/run` all return `403 EMAIL_NOT_VERIFIED`.
   - Wrong OTP increments `attempt_count`; 5th wrong attempt locks the code and returns `remaining_attempts=0`.
   - Expired OTP (>5 min) rejected with `400`.
   - Resend within 60s returns `429` with `Retry-After`; after 60s invalidates previous OTP and sends a new one.
   - `change-unverified-email` updates email, invalidates old OTP, allows verifying new email; rejects duplicate email (`409`) and rejects once already verified (`400`).
   - Valid OTP sets `email_verified=True`, logs `email_verified`, queues `welcome` email (deduped), and unlocks `/store`.
2. **Delayed Trial Activation & Anti-Abuse:**
   - Verified store stays `pending_activation` before first real sync; allowed to call `PUT /pos-sync/config` & `POST /pos-sync/run`.
   - First successful real KiotViet sync transitions `pending_activation` → `trialing` (+14 days) and writes `TrialClaim` hashes.
   - Second fresh account connecting the **same KiotViet retailer** (or canonical Gmail `+alias`/dot variant) is immediately blocked from free trial (`status="expired"`), logging `trial_abuse_blocked`.
   - Expired `activation_deadline_at` (>30d) evaluates to `"expired"` and returns `402` on `pos-sync/discover` and `pos-sync/config`.
3. **Reset-Link Password Recovery & Change Password:**
   - `forgot-password` returns identical `200` for existing and non-existing emails; creates 32-byte random token (stored hashed, never plaintext); honors 60s silent cooldown.
   - `GET /reset-password/validate` returns `valid=True` for active token, `valid=False` after use or expiry.
   - `POST /reset-password` updates password, unlocks locked account, revokes ALL `user_sessions` + bumps `token_version`, queues `password_changed` email.
   - `POST /change-password` rejects wrong current password & identical password; updates password, keeps current session valid with new JWT/cookie, revokes other device sessions, queues `password_changed` email.
4. **Per-Device Sessions, Admin Revocation Fix & Brute-Force Lockout:**
   - Logging in from Device A & Device B creates 2 `UserSession` rows; logging out Device A revokes ONLY Device A while Device B continues returning `200 /auth/me`.
   - `DELETE /auth/sessions/{id}` cannot revoke another user's session (`404` tenant isolation).
   - `POST /auth/logout-all` revokes all sessions (or keeps current when `keep_current=True`).
   - **Admin revocation regression:** Admin logs out or resets password → old Admin Bearer JWT returns `403` on `GET /api/v1/admin/overview` (verifying `get_admin_actor()` fix!).
   - 5 consecutive wrong login passwords lock the account for 15 minutes (`429`), emit `account_locked` audit log + `security_alert` email; correct password during lockout still returns `429`; password reset clears lockout.
5. **Profile, Verified Email Change & Safe Account Deletion:**
   - `PATCH /auth/profile` updates `full_name`, VN `phone`, valid PNG data-URI avatar; rejects SVG/JS/oversized avatar (`422`).
   - Two-step `change-email/request` + `change-email/confirm` updates login email, revokes other sessions, queues `email_changed` to both old & new emails.
   - `POST /auth/account/delete` rejects wrong password / wrong phrase / admin user; on valid request clears & deletes `PosConnection`, purges uploaded files on disk, revokes all sessions, anonymizes `User`, preserves `PaymentTransaction` & `TrialClaim`, and queues `account_deleted` email to original address.
6. **Email Logs & Retry Engine:**
   - All Phase 01 emails create `EmailLog` rows with HTML + text bodies; duplicate `dedupe_key` is ignored.
   - Simulated provider failure marks `EmailLog.status="retrying"` without failing the auth endpoint; `process_pending_email_retries()` retries due rows and marks `sent` or `failed` after 3 attempts (skipping stale expired OTPs).
7. **Existing Test Suite Compatibility:**
   - Update `tests_api/conftest.py` helper `auth_headers_factory` (and affected auth test helpers) to verify OTP cleanly via `get_local_outbox()`, ensuring all 242+ existing backend tests continue passing with zero regressions.

### 7.2 Frontend Vitest & Playwright E2E
- **Vitest unit/component tests:** `VerifyEmailPage` (6-box OTP entry, paste 6 digits, resend 60s countdown, change-email inline flow), `ForgotPasswordPage` + `ResetPasswordPage`, Settings `TÀI KHOẢN CÁ NHÂN` (profile, change password, sessions list & revoke) + `Xóa tài khoản` modal.
- **Playwright E2E (`tests_e2e/`):**
  1. Fresh registration → automatic redirect to `/verify-email` → cannot visit `/app` while unverified → enter 6-digit OTP → redirect to `/app/connect` (`pending_activation` pill visible) → connect & sync KiotViet → 14-day trial activates.
  2. Forgot password via `/forgot-password` → open `/reset-password?token=...` → set new password → login with new password succeeds & old session rejected.
  3. Settings: edit profile, change password, inspect & revoke second browser session, and self-delete test account cleanly.

---

## 8. Items Explicitly Left to Implementation Plan / Builder
- Exact file split of Settings subcomponents (`web/src/components/settings/AccountProfileSection.tsx`, `AccountSecuritySection.tsx`, `AccountSessionsSection.tsx`, `AccountDeleteSection.tsx`) so `AccountPage.tsx` shrinks rather than bloats.
- Exact `User-Agent` parser helper logic for `device_label` (lightweight regex for Chrome/Edge/Firefox/Safari + Windows/macOS/Android/iPhone/iPad — no external package needed).
- Exact copy refinements within the Vietnamese brand voice (`vi-VN`, plain language for store owners).
