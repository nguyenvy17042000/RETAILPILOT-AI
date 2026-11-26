# RetailPilot AI Phase 01 — Authentication, Account Lifecycle & Transactional Email Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the complete commercial SaaS Phase 01 Auth, Account Lifecycle, Delayed Trial Activation, Per-Device Sessions, and Centralized Transactional Email system across FastAPI backend and React frontend without disrupting existing core business modules or live production.

**Architecture:** Additive SQLAlchemy 2.0 schema migrations (`api/db.py` + `api/models.py`) inside the existing Modular Monolith, introducing DB-backed `user_sessions`, `email_verification_codes`, `trial_claims`, `email_logs`, and `security_audit_logs`. Backend auth/trial/email logic splits into focused services (`email_templates.py`, `email_service.py`, `account_security.py`, `trial_service.py`) wired into `api/auth.py`, `api/routers/auth.py`, `api/routers/pos_sync.py`, `api/routers/datasets.py`, and `api/services/pos_scheduler.py`. Frontend adds dedicated auth routes (`/verify-email`, `/forgot-password`, `/reset-password`) and modular Settings sections under `web/src/components/settings/`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0, SQLite WAL / PostgreSQL, PyJWT, bcrypt, Pytest; React 19, TypeScript, Vite, React Router, TanStack Query, Vitest, Playwright.

**Spec:** [2026-11-25-phase01-auth-account-design.md](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/superpowers/specs/2026-11-25-phase01-auth-account-design.md)

## Global Constraints

- **Zero production mutation:** Never modify live `retailpilot.db`, `web/dist`, `:8000`, `cloudflared.exe`, or `.env`; test strictly against isolated temp DBs and isolated frontend candidate build (`scratch/qa_dist`).
- **Pre-existing user safety:** Additive SQL migration MUST default `users.email_verified` to `1`/`TRUE` for pre-existing rows while ORM `User.email_verified` defaults to `False` for newly registered rows; seeded admins default `email_verified=True`.
- **Zero plaintext secrets in DB/logs:** Never store plaintext OTPs, reset tokens, passwords, or KiotViet secrets in DB; `email_logs` for `verify_email`, `email_change_otp`, `reset_password` MUST store `"[REDACTED: sensitive auth email]"` in `body_text`, `None` in `body_html`, and `max_attempts=1`.
- **Exact business rule defaults (all configurable in `Settings`):** OTP TTL `5 min`, OTP resend cooldown `60s`, OTP max wrong attempts `5`, Reset Link token `secrets.token_urlsafe(32)` with `15 min` TTL, Login lockout `5` consecutive failures → `15 min`, Trial activation window `30 days`, Trial duration `14 days`, Account delete confirm phrase `"XÓA TÀI KHOẢN"`, Avatar data-URI max `256 KB` (`png`/`jpeg`/`webp` only).
- **Production fail-closed email gate:** When `APP_ENV=production` and `not settings.is_live_email_configured`, fail closed (`HTTP 503`) on `/auth/register`, `/auth/resend-verification`, `/auth/change-unverified-email`, `/auth/change-email/request`, `/auth/forgot-password`; `dev_verification_code` / `dev_reset_token` / `dev_reset_url` ONLY returned when `expose_dev_reset_code and email_provider == "console" and not is_production`.
- **No fabricated contact details:** Never add fake support phone numbers or Zalo IDs to email templates or UI.
- **Locale & UI tokens:** `vi-VN` copy, `#F6F7F6` canvas, `#FFFFFF` cards, `#E3E7E4` borders, `#0F7B4F` primary green, `#111C16` ink, `>= 44px` touch targets, no new top-level navigation items.

## Review Focus

1. **OTP & Reset Token Replay Safety:** Replaying a used/invalidated 6-digit OTP or 32-byte reset token must always return `400` without mutating user state or raising `500` — pinned in Task 4 & Task 5 tests.
2. **Gmail Dot/`+alias` Trial Farming + Delete-Re-Register Loop:** Registering `shop.owner+1@gmail.com`, syncing KiotViet `tiem_abc`, self-deleting, and re-registering `shopowner+2@gmail.com` must be caught by `trial_claims` and transition the second store to `expired`, while deleting a `pending_activation` (0-day) account must NOT burn trial eligibility — pinned in Task 5 & Task 6 tests.
3. **Unverified Session Escape Boundaries:** An authenticated user with `email_verified=False` calling `/api/v1/store`, `/api/v1/dashboard/summary`, `/api/v1/pos-sync/config`, `/api/v1/auth/change-password`, or `/api/v1/auth/account/delete` must receive `HTTP 403` with header `X-Error-Code: EMAIL_NOT_VERIFIED`, while still able to call `/auth/me`, `/auth/verify-email`, `/auth/resend-verification`, `/auth/change-unverified-email`, and `/auth/logout` — pinned in Task 4 tests.
4. **Multi-Device & Admin Revocation Isolation:** Logging out Device A keeps Device B alive; revoking another user's `session_id` returns `404` without touching it; logging out or resetting an Admin password immediately rejects the old Admin Bearer JWT (`403`) on `/api/v1/admin/overview` — pinned in Task 3 & Task 4 tests.
5. **Pre-Sync `pending_activation` Non-402 UX Contract:** Calling `/api/v1/orders/optimize` or `/api/v1/copilot/ask` during `pending_activation` must return `HTTP 403` with `X-Error-Code: TRIAL_NOT_ACTIVATED` (never `402`), keeping `AuthContext.isExpired === false` and `isPendingActivation === true` so the VietQR `PaywallModal` never pops up prematurely — pinned in Task 3, Task 6, and Task 7 tests.

---

## File Structure Map

### Backend Files
- Modify: `retailpilot_ai/.gitignore` (add `*.db-wal`, `*.db-shm`, `.env.*`)
- Modify: `retailpilot_ai/api/config.py` (7 Phase 01 env settings)
- Modify: `retailpilot_ai/api/models.py` (columns on `User`, `Subscription`, `PasswordResetToken`; 5 new ORM models)
- Modify: `retailpilot_ai/api/db.py` (additive `_ensure_columns` migrations for SQLite & PostgreSQL)
- Create: `retailpilot_ai/api/services/email_templates.py` (branded HTML + plain-text renderers for 8 lifecycle emails)
- Modify: `retailpilot_ai/api/services/email_service.py` (`queue_or_send_email`, non-blocking `BackgroundTasks` delivery, secret redaction, dedupe, `process_pending_email_retries`)
- Create: `retailpilot_ai/api/services/account_security.py` (`parse_device_label`, `create_user_session`, `revoke_session`, `revoke_all_user_sessions`, `record_security_event`, `hash_otp`, `hash_reset_token`)
- Create: `retailpilot_ai/api/services/trial_service.py` (`canonicalize_email`, `compute_trial_claim_hash`, `activate_trial_if_pending`, `backfill_existing_trial_claims`)
- Modify: `retailpilot_ai/api/services/storage_service.py` (`delete_store_storage` for local disk + R2 Edge)
- Modify: `retailpilot_ai/api/auth.py` (`sid` in JWT, `UserSession` validation + throttled `last_seen_at`, `get_admin_actor` checking `tv` + `sid`, `get_current_verified_user`, `require_connectable_subscription`, `pending_activation` in `effective_subscription_status` & `require_active_subscription`)
- Modify: `retailpilot_ai/api/main.py` (call `backfill_existing_trial_claims` on startup; mark seeded admin `email_verified=True`)
- Modify: `retailpilot_ai/api/schemas.py` (expanded `UserOut`, `SubscriptionOut`, `AdminOverviewOut`; request/response DTOs for all Phase 01 auth endpoints)
- Modify: `retailpilot_ai/api/routers/auth.py` (all Phase 01 auth, OTP, reset link, sessions, profile, email change, account delete endpoints)
- Modify: `retailpilot_ai/api/routers/admin.py` (`pending_activation_stores`, filter out `deleted_at IS NOT NULL` users/tombstoned stores, admin create/seed sets `email_verified=True`)
- Modify: `retailpilot_ai/api/routers/pos_sync.py` (`require_connectable_subscription` on `config`, `discover`, `test`, `run`)
- Modify: `retailpilot_ai/api/routers/datasets.py` (`require_connectable_subscription` + `activate_trial_if_pending` on non-demo ready upload)
- Modify: `retailpilot_ai/api/services/pos_scheduler.py` (`activate_trial_if_pending` in `execute_store_pos_sync` + `process_pending_email_retries` in `_loop`)
- Modify: `retailpilot_ai/tests_api/conftest.py` (OTP verification helper in `auth_headers_factory`)
- Create: `retailpilot_ai/tests_api/test_phase01_auth_account.py`

### Frontend Files
- Modify: `retailpilot_ai/web/src/lib/api.ts` (`ApiError.code` & `retryAfterSeconds`, updated DTO interfaces)
- Modify: `retailpilot_ai/web/src/lib/auth.tsx` (`isPendingActivation`, accurate `isExpired`, `applySession` / `refreshMe`)
- Modify: `retailpilot_ai/web/src/App.tsx` (verified gate in `RequireAuth`, `/verify-email`, `/forgot-password`, `/reset-password` routes)
- Modify: `retailpilot_ai/web/src/components/AppShell.tsx` (`pending_activation` pill, *"Tài khoản & bảo mật"* dropdown item)
- Create: `retailpilot_ai/web/src/pages/VerifyEmailPage.tsx` (6-box OTP UI per Mockup 1.2 + resend countdown + inline change email)
- Create: `retailpilot_ai/web/src/pages/ForgotPasswordPage.tsx`
- Create: `retailpilot_ai/web/src/pages/ResetPasswordPage.tsx`
- Modify: `retailpilot_ai/web/src/pages/AuthPage.tsx` (link to `/forgot-password`, post-register/unverified redirect to `/verify-email`)
- Create: `retailpilot_ai/web/src/components/settings/AccountProfileSection.tsx`
- Create: `retailpilot_ai/web/src/components/settings/AccountSecuritySection.tsx`
- Create: `retailpilot_ai/web/src/components/settings/AccountSessionsSection.tsx`
- Create: `retailpilot_ai/web/src/components/settings/AccountDeleteSection.tsx`
- Modify: `retailpilot_ai/web/src/pages/AccountPage.tsx` (4 Settings sidebar groups, `pending_activation` billing state, fix snapshot restore copy at L1021)
- Modify: `retailpilot_ai/web/src/pages/ConnectKiotVietPage.tsx` (clear `pending_activation` 14-day activation copy)
- Create: `retailpilot_ai/web/src/__tests__/phase01-auth-pages.test.tsx`
- Create: `retailpilot_ai/web/src/__tests__/phase01-settings-account.test.tsx`
- Create: `retailpilot_ai/tests_e2e/test_phase01_auth_e2e.py`

---

### Task 1: Config, ORM Models, Additive Migrations & `.gitignore`

**Files:**
- Modify: `retailpilot_ai/.gitignore`
- Modify: `retailpilot_ai/api/config.py:118-124, 288-293`
- Modify: `retailpilot_ai/api/models.py:28-46, 132-157, 385-399`
- Modify: `retailpilot_ai/api/db.py:110-135`
- Test: `retailpilot_ai/tests_api/test_phase01_auth_account.py`

**Interfaces:**
- Produces:
  - `Settings` fields: `email_otp_ttl_minutes: int = 5`, `email_otp_resend_cooldown_seconds: int = 60`, `email_otp_max_attempts: int = 5`, `password_reset_ttl_minutes: int = 15`, `login_lockout_threshold: int = 5`, `login_lockout_minutes: int = 15`, `trial_activation_window_days: int = 30`.
  - ORM models in `api.models`: `EmailVerificationCode`, `UserSession`, `TrialClaim`, `EmailLog`, `SecurityAuditLog`, plus additive columns on `User`, `Subscription`, `PasswordResetToken`.

- [ ] **Step 1: Write failing schema & additive migration test**

Create `retailpilot_ai/tests_api/test_phase01_auth_account.py` with `test_phase01_additive_migration_preserves_existing_verified_users(tmp_path)`:
- Build a pre-Phase-01 SQLite DB with legacy `users` (no `email_verified` column) and `subscriptions` (no `trial_started_at` column) containing 1 pre-existing user row.
- Call `init_db(engine)`.
- Assert all 5 new tables (`email_verification_codes`, `user_sessions`, `trial_claims`, `email_logs`, `security_audit_logs`) exist.
- Assert the pre-existing user row migrated with `email_verified == True`, `failed_login_attempts == 0`, `deleted_at is None`, while a newly instantiated `User(...)` defaults to `email_verified is False`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py::test_phase01_additive_migration_preserves_existing_verified_users -v`
Expected: FAIL (`ImportError` or missing columns/tables).

- [ ] **Step 3: Update `.gitignore`, `api/config.py`, `api/models.py`, and `api/db.py`**

- Append `*.db-wal`, `*.db-shm`, `.env.*`, `!.env.example` to `retailpilot_ai/.gitignore`.
- Add the 7 `Settings` fields and `from_env()` env loaders in `api/config.py`.
- Add columns to `User` (`email_verified` ORM default `False`, `email_verified_at`, `phone`, `avatar_url`, `last_login_at`, `failed_login_attempts` default `0`, `locked_until`, `deleted_at`), `Subscription` (`trial_started_at`, `activation_deadline_at`), `PasswordResetToken` (`requested_ip`).
- Define `EmailVerificationCode`, `UserSession`, `TrialClaim` (`UniqueConstraint("claim_type", "claim_hash", name="uq_trial_claim_type_hash")`), `EmailLog` (`dedupe_key` unique nullable), `SecurityAuditLog` in `api/models.py`.
- Add matching `_ensure_columns` calls in `api/db.py:init_db()` with `("email_verified", f"BOOLEAN NOT NULL DEFAULT {bool_true}")` so pre-existing users migrate as verified.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py::test_phase01_additive_migration_preserves_existing_verified_users -v`
Expected: PASS.

---

### Task 2: Centralized Transactional Email Service, Branded HTML Templates & Retry Engine

**Files:**
- Create: `retailpilot_ai/api/services/email_templates.py`
- Modify: `retailpilot_ai/api/services/email_service.py:1-132`
- Modify: `retailpilot_ai/api/services/pos_scheduler.py:786-806`
- Test: `retailpilot_ai/tests_api/test_phase01_auth_account.py`

**Interfaces:**
- Consumes: `EmailLog` (`api.models`), `Settings` (`api.config`), `redact_output_secrets` (`api.services.copilot_security`).
- Produces:
  - `api.services.email_templates.render_lifecycle_email(email_type: str, context: dict[str, Any]) -> tuple[str, str, str]` returning `(subject, body_text, body_html)` for `"verify_email"`, `"welcome"`, `"reset_password"`, `"password_changed"`, `"email_change_otp"`, `"email_changed"`, `"account_deleted"`, `"security_alert"`.
  - `api.services.email_service.queue_or_send_email(db: Session, settings: Settings, *, email_type: str, recipient: str, subject: str, body_text: str, body_html: str | None = None, user_id: int | None = None, store_id: int | None = None, dedupe_key: str | None = None, contains_secret: bool = False, background_tasks: BackgroundTasks | None = None, session_factory: sessionmaker[Session] | None = None) -> EmailLog`
  - `api.services.email_service.process_pending_email_retries(db: Session, settings: Settings, now_utc: datetime | None = None) -> dict[str, int]`

- [ ] **Step 1: Write failing tests for templates, secret redaction, dedupe, and retry backoff**

Add to `tests_api/test_phase01_auth_account.py`:
- `test_email_service_redacts_secret_bodies_and_retries_only_durable_emails(db_session, test_settings, monkeypatch)`:
  - Queue a `verify_email` (`contains_secret=True`, OTP `"482910"`) via `queue_or_send_email` → assert `EmailLog.body_text == "[REDACTED: sensitive auth email]"`, `EmailLog.body_html is None`, `EmailLog.max_attempts == 1`, `"482910" not in (log.body_text or "")`, while `get_local_outbox()` received the actual `"482910"`.
  - Queue a `welcome` email twice with same `dedupe_key="welcome:user:1"` → assert only 1 `EmailLog` row created and only 1 email sent.
  - Simulate Resend failure on `password_changed` (`contains_secret=False`) → assert `status == "retrying"`, `attempt_count == 1`, `next_retry_at` ~15 min ahead, and no exception raised; advance clock + restore delivery + call `process_pending_email_retries()` → assert `status == "sent"`, `attempt_count == 2`.
  - Simulate failure on `verify_email` (`contains_secret=True`) → assert `status == "failed"` immediately (`attempt_count == 1`, `next_retry_at is None`, never retried).

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py::test_email_service_redacts_secret_bodies_and_retries_only_durable_emails -v`
Expected: FAIL.

- [ ] **Step 3: Implement `email_templates.py`, upgrade `email_service.py`, and hook retry tick into `pos_scheduler.py`**

- In `email_templates.py`: shared HTML card wrapper (`#F6F7F6` background, `#FFFFFF` card, `#0F7B4F` header/CTA button, HTML-escaped dynamic variables, zero fake support phone/Zalo) + plain-text renderer for all 8 email types.
- In `email_service.py`: keep existing `send_transactional_email`, `get_local_outbox`, `clear_local_outbox`; add `queue_or_send_email`, `_deliver_email_log_row`, `_deliver_email_log_background`, and `process_pending_email_retries` (backoff `[15, 30, 60]` minutes). Sanitize `last_error` via `redact_output_secrets(str(exc))[:500]`.
- In `pos_scheduler.py:_loop()`: invoke `process_pending_email_retries(db=db, settings=self._settings)` inside its own `try/except` with `db.rollback()` after morning digest tick.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py::test_email_service_redacts_secret_bodies_and_retries_only_durable_emails -v`
Expected: PASS.

---

### Task 3: Session Service, Trial Activation & Anti-Abuse Service, Auth Guards & Admin Fixes

**Files:**
- Create: `retailpilot_ai/api/services/account_security.py`
- Create: `retailpilot_ai/api/services/trial_service.py`
- Modify: `retailpilot_ai/api/auth.py:54-268`
- Modify: `retailpilot_ai/api/main.py:85-150`
- Modify: `retailpilot_ai/api/schemas.py:31-168, 1554-1620`
- Modify: `retailpilot_ai/api/routers/admin.py:152-265, 730-845`
- Test: `retailpilot_ai/tests_api/test_phase01_auth_account.py`

**Interfaces:**
- Consumes: ORM models from Task 1; `decrypt_credentials` (`api.services.pos_sync_service`); `extract_client_ip` (`api.services.rate_limit`).
- Produces:
  - `account_security.py`: `parse_device_label(user_agent: str) -> str`, `hash_otp(secret: str, purpose: str, user_id: int, target_email: str, code: str) -> str`, `hash_reset_token(secret: str, raw_token: str) -> str`, `create_user_session(db: Session, user: User, settings: Settings, request: Request | None = None) -> UserSession`, `revoke_session(db: Session, session_id: str, user_id: int) -> bool`, `revoke_all_user_sessions(db: Session, user_id: int, *, exclude_session_id: str | None = None, bump_token_version: bool = False) -> int`, `record_security_event(db: Session, *, event_type: str, user_id: int | None = None, store_id: int | None = None, request: Request | None = None, details: dict[str, Any] | None = None) -> SecurityAuditLog`.
  - `trial_service.py`: `canonicalize_email(email: str) -> str`, `compute_trial_claim_hash(settings: Settings, claim_type: str, raw_value: str) -> str`, `activate_trial_if_pending(db: Session, settings: Settings, store: Store, user: User | None = None, *, retailer_name: str | None = None, client_id: str | None = None, now_utc: datetime | None = None) -> Literal["activated", "abuse_blocked", "not_pending"]`, `backfill_existing_trial_claims(db: Session, settings: Settings) -> int`.
  - `api/auth.py`: `create_access_token(..., session_id: str | None = None)`, `get_current_verified_user`, `require_connectable_subscription`, updated `get_current_user` (checks `deleted_at`, `tv`, `sid` + 5-min throttled `last_seen_at`), updated `get_admin_actor` (checks `deleted_at`, `tv`, `sid`), updated `effective_subscription_status` & `require_active_subscription` (`403` + `X-Error-Code: TRIAL_NOT_ACTIVATED` for `pending_activation`).

- [ ] **Step 1: Write failing tests for admin JWT revocation fix, `pending_activation` 403 contract, trial canonicalization/anti-abuse, and Admin overview metrics**

Add to `tests_api/test_phase01_auth_account.py`:
- `test_admin_jwt_revocation_enforced_in_get_admin_actor(app, client, db_session)`: Create admin user with active `UserSession`, verify `GET /api/v1/admin/overview` returns `200`, revoke session / bump `token_version`, verify old Admin Bearer JWT immediately returns `403`.
- `test_pending_activation_returns_403_trial_not_activated_not_402(db_session, test_settings)`: Verify `effective_subscription_status` returns `"pending_activation"` before deadline and `"expired"` after deadline; verify `require_active_subscription` raises `403` with `X-Error-Code: TRIAL_NOT_ACTIVATED`; verify `canonicalize_email("A.B+promo@gmail.com") == "ab@gmail.com"` and `activate_trial_if_pending` activates first store and blocks second store with matching KiotViet retailer or canonical Gmail.
- `test_admin_overview_separates_pending_activation_and_excludes_deleted(app, client, db_session)`: Verify tombstoned user (`deleted_at` set) is excluded from `AdminOverviewOut` & `/admin/users`, and `pending_activation` store increments `pending_activation_stores` rather than `expired_stores`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py -k "admin_jwt_revocation or pending_activation_returns_403 or admin_overview_separates" -v`
Expected: FAIL.

- [ ] **Step 3: Implement `account_security.py`, `trial_service.py`, and updates to `api/auth.py`, `api/main.py`, `api/schemas.py`, `api/routers/admin.py`**

- Implement `account_security.py` and `trial_service.py` with exact signatures above.
- Update `api/auth.py`:
  - `create_access_token` adds optional `"sid": session_id` claim.
  - `_validate_user_and_session(db, user, payload)` shared by BOTH `get_current_user` and `get_admin_actor`: verifies `user.is_active`, `user.deleted_at is None`, `tv == user.token_version`, and if `sid` in payload validates `UserSession` (`revoked_at is None`, `expires_at > now`) with 5-minute throttled `last_seen_at` update.
  - `get_current_verified_user` raises `HTTP 403` with header `X-Error-Code: EMAIL_NOT_VERIFIED` if `not user.email_verified`; chain it in `get_current_store` and `require_store_owner`.
  - `require_connectable_subscription` allows `{"pending_activation", "trialing", "active"}` (blocks `"expired"` with `402`).
  - `require_active_subscription` raises `403` (`X-Error-Code: TRIAL_NOT_ACTIVATED`) when `eff_status == "pending_activation"` and `not store.is_demo_mode`; raises `402` when `"expired"`.
- Update `api/main.py` startup: seed admin with `email_verified=True, email_verified_at=now`; call `backfill_existing_trial_claims(db, settings)`.
- Update `api/schemas.py` (`UserOut`, `SubscriptionOut`, `AdminOverviewOut.pending_activation_stores: int = 0`) and `api/routers/admin.py` (exclude `User.deleted_at.is_not(None)` and tombstoned stores; set `email_verified=True` on admin-created users).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py -k "admin_jwt_revocation or pending_activation_returns_403 or admin_overview_separates" -v`
Expected: PASS.

---

### Task 4: Auth Router Part 1 — Signup OTP Gate, Resend/Fix Email, Login Lockout & Per-Device Sessions

**Files:**
- Modify: `retailpilot_ai/api/schemas.py` (add `VerifyEmailRequest`, `ResendVerificationResponse`, `ChangeUnverifiedEmailRequest`, `ChangeUnverifiedEmailResponse`, `UserSessionOut`, `UserSessionsResponse`, `LogoutAllRequest`, `LogoutAllResponse`, expand `AuthResponse`)
- Modify: `retailpilot_ai/api/routers/auth.py:1-330`
- Test: `retailpilot_ai/tests_api/test_phase01_auth_account.py`

**Interfaces:**
- Consumes: `account_security.py`, `email_templates.py`, `email_service.py`, `api/auth.py` from Tasks 1–3.
- Produces endpoints under `/api/v1/auth`:
  - `POST /register` (creates `email_verified=False`, `pending_activation`, `UserSession`, sends 6-digit OTP; fails closed `503` in production if live email unconfigured)
  - `POST /verify-email` (5 max attempts, 5m TTL, single-use, queues deduped `welcome` email)
  - `POST /resend-verification` (60s cooldown + IP/user rate limit)
  - `POST /change-unverified-email` (immediate first typo fix, 60s cooldown on repeat changes, `3/15m` limit)
  - `POST /login` (5-fail 15m persistent lockout + `security_alert` email + `UserSession`)
  - `POST /logout` (revokes ONLY current `UserSession`)
  - `GET /sessions`, `DELETE /sessions/{session_id}`, `POST /logout-all`

- [ ] **Step 1: Write failing tests covering OTP lifecycle, unverified escape boundaries, lockout, and multi-device session isolation**

Add to `tests_api/test_phase01_auth_account.py`:
- `test_signup_otp_hard_gate_attempts_cooldown_replay_and_typo_fix(client, db_session)`:
  - Register → `201`, `email_verified=False`, `subscription.status="pending_activation"`.
  - Unverified calls to `/api/v1/store`, `/api/v1/dashboard/summary`, `/api/v1/pos-sync/config` all return `403` with `X-Error-Code == "EMAIL_NOT_VERIFIED"`.
  - Immediate `POST /auth/change-unverified-email` succeeds (`200`) right after register (no 60s wait on first typo fix) and invalidates original OTP; immediate second `change-unverified-email` returns `429`.
  - Immediate `POST /auth/resend-verification` returns `429` with `Retry-After`.
  - 5 wrong OTP attempts lock the code (`400`, remaining attempts reaches `0`); even entering the previously valid code on attempt 6 fails (`400`).
  - Backdate `created_at` > 60s, call `resend-verification`, verify with fresh OTP from `get_local_outbox()` → `200`, `email_verified=True`, `welcome` email logged; replaying same OTP returns `400`; `GET /api/v1/store` now returns `200`.
- `test_login_lockout_5_failures_and_production_503_email_gate(tmp_path)`:
  - 5 failed logins → `429` on 6th attempt even with correct password, `security_alert` logged in `email_logs`, `account_locked` in `security_audit_logs`.
  - In `APP_ENV=production` with `email_provider="console"`, `POST /auth/register` returns `503`.
- `test_multi_device_sessions_single_logout_and_tenant_isolation(client)`:
  - User A logs in on Device 1 and Device 2 (`GET /auth/sessions` returns 2 items with 1 `is_current=True`).
  - User B calling `DELETE /auth/sessions/{device1_id}` returns `404` and leaves Device 1 active.
  - Device 1 calls `POST /auth/logout` → Device 1 `/auth/me` returns `401`, while Device 2 `/auth/me` still returns `200`!
  - Device 2 calls `POST /auth/logout-all` (`keep_current=False`) → Device 2 returns `401`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py -k "signup_otp or login_lockout or multi_device_sessions" -v`
Expected: FAIL.

- [ ] **Step 3: Implement schemas and Auth Router Part 1 in `api/schemas.py` and `api/routers/auth.py`**

- Follow exact business rules in Spec Sections 3.1 & 3.3, storing session `sid` in JWT & cookie, and attaching `BackgroundTasks` to `queue_or_send_email()`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py -k "signup_otp or login_lockout or multi_device_sessions" -v`
Expected: PASS.

---

### Task 5: Auth Router Part 2 — Reset Link, Change Password, Profile, Verified Email Change & Safe Account Deletion

**Files:**
- Modify: `retailpilot_ai/api/services/storage_service.py` (add `delete_store_storage`)
- Modify: `retailpilot_ai/api/schemas.py` (Reset Link, Change Password, Profile, Change Email, Account Delete DTOs)
- Modify: `retailpilot_ai/api/routers/auth.py:330-end`
- Test: `retailpilot_ai/tests_api/test_phase01_auth_account.py`

**Interfaces:**
- Consumes: `account_security.py`, `email_templates.py`, `email_service.py`, `trial_service.py`, `storage_service.py`.
- Produces:
  - `storage_service.delete_store_storage(settings: Settings, store_id: int, upload_locations: list[str] | None = None) -> int`
  - `POST /api/v1/auth/forgot-password` (32-byte random reset link, silent 60s cooldown, non-enumerating 200)
  - `GET /api/v1/auth/reset-password/validate?token=...`
  - `POST /api/v1/auth/reset-password` (`{ token, new_password }`, unlocks account, revokes all sessions, emails `password_changed`)
  - `POST /api/v1/auth/change-password` (`{ current_password, new_password }`, keeps current session via rotated JWT/cookie, revokes other sessions, emails `password_changed`)
  - `PATCH /api/v1/auth/profile` (`{ full_name?, phone?, avatar_url? }` with VN phone & `<= 256 KB` PNG/JPEG/WebP data-URI validation)
  - `POST /api/v1/auth/change-email/request` & `POST /api/v1/auth/change-email/confirm`
  - `POST /api/v1/auth/account/delete` (owner-only, password + `"XÓA TÀI KHOẢN"` + `acknowledge_plan_forfeiture` when active paid plan, purges `PosConnection`, `CopilotAuditLog`, uploads/files, linked staff sessions, preserves `PaymentTransaction` & conditional `TrialClaim`, emails original address before anonymizing)

- [ ] **Step 1: Write failing tests for Reset Link, Change Password, Profile, Change Email, and Safe Account Deletion**

Add to `tests_api/test_phase01_auth_account.py`:
- `test_reset_password_link_flow_unlocks_account_and_blocks_replay(client, db_session)`:
  - Lock account with 5 wrong logins; request `/forgot-password` for both non-existent and real email (identical generic `200`, no PII leaked); extract token from `get_local_outbox()`.
  - `GET /reset-password/validate?token=...` → `valid=True`; `POST /reset-password` → `200`, old sessions `401`, account unlocked, `password_changed` email sent, login with new password `200`; replaying token returns `400` and `/validate` returns `valid=False`.
- `test_change_password_keeps_current_session_and_revokes_other_device(client)`:
  - Log in Device A & Device B; Device A calls `POST /auth/change-password` → rejects wrong current password & identical password (`400`), succeeds on valid password (`200`), Device A's new token works (`200 /auth/me`), Device B returns `401`, `password_changed` email logged.
- `test_profile_update_and_verified_email_change_flow(client)`:
  - `PATCH /auth/profile` updates `full_name`, valid VN `phone` (`0901234567`), small valid PNG data-URI; rejects `<svg>` data-URI and >256 KB payload (`422`).
  - `POST /auth/change-email/request` + `confirm` updates login email, revokes other sessions, sends `email_changed` to both old & new emails.
- `test_safe_account_deletion_rules_and_paid_forfeiture_and_pending_trial_preservation(client, db_session, test_settings)`:
  - Admin & staff receive `403` on `/auth/account/delete`.
  - Owner deleting while `pending_activation` (0 days used) succeeds and does NOT insert `TrialClaim`, allowing email to register fresh later.
  - Owner with active paid plan receives `400` without `acknowledge_plan_forfeiture=True`; with `True` + password + `"XÓA TÀI KHOẢN"`: deletes `PosConnection`, purges local `storage/<store_id>/` file, purges `CopilotAuditLog`, revokes linked `staff` session, preserves `PaymentTransaction` & `TrialClaim`, anonymizes `User`, sends `account_deleted` to original email, and old JWT returns `401`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py -k "reset_password_link or change_password or profile_update or safe_account_deletion" -v`
Expected: FAIL.

- [ ] **Step 3: Implement `delete_store_storage` and Auth Router Part 2 endpoints**

- Implement `delete_store_storage` in `api/services/storage_service.py` (removes local `settings.storage_dir / str(store_id)` via `shutil.rmtree` + best-effort Cloudflare Edge `DELETE /r2/<key>` for `r2://` prefixes).
- Implement all 7 endpoints & Pydantic schemas per Spec Sections 3.4–3.7.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py -k "reset_password_link or change_password or profile_update or safe_account_deletion" -v`
Expected: PASS.

---

### Task 6: Wire Delayed Trial Activation into Sync/Upload + Full Backend Regression Pass

**Files:**
- Modify: `retailpilot_ai/api/routers/pos_sync.py:160-370`
- Modify: `retailpilot_ai/api/routers/datasets.py:225-338`
- Modify: `retailpilot_ai/api/services/pos_scheduler.py:555-586`
- Modify: `retailpilot_ai/tests_api/conftest.py:95-120`
- Modify: existing backend tests affected by email verification / reset-link / `pending_activation` contracts (`test_auth_and_tenancy.py`, `test_commercial_saas_features.py`, `test_pilot_readiness_audit.py`, etc.)
- Test: `retailpilot_ai/tests_api/test_phase01_auth_account.py` + full `tests/` and `tests_api/`

**Interfaces:**
- Consumes: `require_connectable_subscription` (`api.auth`), `activate_trial_if_pending` (`api.services.trial_service`).

- [ ] **Step 1: Write failing end-to-end backend trial activation & farming test**

Add `test_delayed_trial_activation_on_first_real_sync_and_anti_abuse_loop(client, db_session, monkeypatch)` to `tests_api/test_phase01_auth_account.py`:
- Register & verify `shop.owner+1@gmail.com` → stays `pending_activation`; calling `POST /orders/optimize` returns `403 TRIAL_NOT_ACTIVATED`; calling `PUT /pos-sync/config` & mocked `POST /pos-sync/run` (`retailer_name="tiem_abc"`) succeeds and promotes subscription to `trialing` with `trial_ends_at` ~14 days ahead.
- Self-delete `shop.owner+1@gmail.com`.
- Register & verify `shopowner+2@gmail.com` and run mocked `POST /pos-sync/run` (`retailer_name="tiem_abc"`) → caught by `trial_claims`, transitions immediately to `expired` with `trial_abuse_blocked` audit event; subsequent `POST /pos-sync/discover` returns `402`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_phase01_auth_account.py::test_delayed_trial_activation_on_first_real_sync_and_anti_abuse_loop -v`
Expected: FAIL.

- [ ] **Step 3: Wire `pos_sync.py`, `datasets.py`, `pos_scheduler.py`, and update test fixtures**

- `pos_sync.py`: add `_sub: Subscription = Depends(require_connectable_subscription)` to `update_pos_sync_config`, `discover_store_kiotviet`, `test_store_pos_sync`, `run_store_pos_sync`.
- `pos_scheduler.py`: inside `execute_store_pos_sync()` when `bundle.status == "ready"` and `not conn.use_test_mode`, invoke `activate_trial_if_pending(db, settings, store, retailer_name=conn.retailer_name, client_id=creds.get("client_id"), now_utc=now)`.
- `datasets.py`: switch `upload_datasets` to `Depends(require_connectable_subscription)` and call `activate_trial_if_pending(db, settings, store)` when `bundle.status == "ready"` and `not upload.is_demo`.
- `tests_api/conftest.py`: update `auth_headers_factory` to extract OTP from `get_local_outbox()` and call `POST /api/v1/auth/verify-email` cleanly (and update any direct `/auth/register` or `/auth/reset-password` tests that assert the old 6-digit reset contract).

- [ ] **Step 4: Run full backend test suite**

Run: `pytest retailpilot_ai/tests retailpilot_ai/tests_api -q`
Expected: 100% PASS (zero regressions across all 242+ existing tests plus all new Phase 01 tests).

---

### Task 7: Frontend API Client, Auth Context, Route Guards & Header Shell

**Files:**
- Modify: `retailpilot_ai/web/src/lib/api.ts`
- Modify: `retailpilot_ai/web/src/lib/auth.tsx`
- Modify: `retailpilot_ai/web/src/App.tsx`
- Modify: `retailpilot_ai/web/src/components/AppShell.tsx`
- Test: `retailpilot_ai/web/src/__tests__/phase01-auth-pages.test.tsx`

**Interfaces:**
- Produces:
  - `ApiError.code?: string` (from `X-Error-Code` header), `ApiError.retryAfterSeconds?: number` (from `Retry-After` header).
  - `UserOut` fields: `email_verified`, `email_verified_at`, `phone`, `avatar_url`, `last_login_at`.
  - `SubscriptionOut` fields: `trial_started_at`, `activation_deadline_at`.
  - `UserSessionOut` interface.
  - `AuthContextValue.isPendingActivation: boolean` (with `isExpired` strictly `status === "expired"`).
  - Routes `/verify-email`, `/forgot-password`, `/reset-password` in `AppRoutes`.

- [ ] **Step 1: Write failing Vitest test for `RequireAuth` unverified redirect and `isPendingActivation` vs `isExpired`**

Create `retailpilot_ai/web/src/__tests__/phase01-auth-pages.test.tsx` testing:
- Unverified user visiting `/app` is redirected to `/verify-email`.
- `pending_activation` subscription sets `isPendingActivation=true, isExpired=false` and renders `"Chờ kết nối · 14 ngày dùng thử"` (never `"Hết hạn dùng thử"`) in `AppShell`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd retailpilot_ai/web && npx vitest run src/__tests__/phase01-auth-pages.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement updates in `api.ts`, `auth.tsx`, `App.tsx`, and `AppShell.tsx`**

- Capture `X-Error-Code` and `Retry-After` on `ApiError` in `api.ts`; ensure `402` triggers paywall only on `status === 402`.
- Update `auth.tsx`: `isPendingActivation = subscription?.status === "pending_activation"`, `isExpired = subscription?.status === "expired"`.
- Update `App.tsx`: `RequireAuth` redirects `!user.email_verified` to `/verify-email`; add routes `/verify-email`, `/forgot-password`, `/reset-password`.
- Update `AppShell.tsx`: neutral/amber `pending_activation` pill and *"Tài khoản & bảo mật"* (`/app/settings?section=profile`) in account dropdown.

- [ ] **Step 4: Run Vitest test to verify it passes**

Run: `cd retailpilot_ai/web && npx vitest run src/__tests__/phase01-auth-pages.test.tsx`
Expected: PASS.

---

### Task 8: Frontend Dedicated Auth Screens (`/verify-email`, `/forgot-password`, `/reset-password`) & `AuthPage`

**Files:**
- Create: `retailpilot_ai/web/src/pages/VerifyEmailPage.tsx`
- Create: `retailpilot_ai/web/src/pages/ForgotPasswordPage.tsx`
- Create: `retailpilot_ai/web/src/pages/ResetPasswordPage.tsx`
- Modify: `retailpilot_ai/web/src/pages/AuthPage.tsx`
- Test: `retailpilot_ai/web/src/__tests__/phase01-auth-pages.test.tsx`

**Interfaces:**
- Consumes: `apiRequest`, `ApiError`, `useAuth`.
- Produces: `VerifyEmailPage`, `ForgotPasswordPage`, `ResetPasswordPage`.

- [ ] **Step 1: Write failing Vitest component tests for the 3 dedicated auth screens**

Add to `phase01-auth-pages.test.tsx`:
- `VerifyEmailPage`: renders email, 6 digit boxes, pasting `"123456"` populates all 6 boxes and enables *"Xác minh tài khoản"*, submitting calls `POST /api/v1/auth/verify-email`, clicking *"Gửi lại mã"* starts 60s countdown, clicking *"Thay đổi địa chỉ email"* opens inline form calling `POST /api/v1/auth/change-unverified-email`.
- `ForgotPasswordPage`: submits `POST /api/v1/auth/forgot-password` and shows generic success notice.
- `ResetPasswordPage`: calls `GET /api/v1/auth/reset-password/validate?token=...`; shows expired CTA when invalid; submits `POST /api/v1/auth/reset-password` when valid and checks password confirmation match.

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd retailpilot_ai/web && npx vitest run src/__tests__/phase01-auth-pages.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `VerifyEmailPage.tsx`, `ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx`, and update `AuthPage.tsx`**

- Build `VerifyEmailPage.tsx` faithful to Mockup 1.2 (6 separate 44×48px digit boxes, keyboard Backspace/ArrowLeft/ArrowRight + paste support, live resend countdown, inline *"← Thay đổi địa chỉ email"*).
- Build `ForgotPasswordPage.tsx` and `ResetPasswordPage.tsx` matching `AuthPage.tsx` visual card system.
- Update `AuthPage.tsx`: replace inline OTP reset panel with `<Link to="/forgot-password">Quên mật khẩu?</Link>`, show green success banner when `?reset=success`, route post-register & unverified logins to `/verify-email`.

- [ ] **Step 4: Run Vitest tests and TypeScript check**

Run: `cd retailpilot_ai/web && npx vitest run src/__tests__/phase01-auth-pages.test.tsx && npx tsc --noEmit`
Expected: PASS, 0 TS errors.

---

### Task 9: Frontend Settings Expansion (4 Groups: Profile, Security, Sessions & Account Delete) + `ConnectKiotVietPage` Copy

**Files:**
- Create: `retailpilot_ai/web/src/components/settings/AccountProfileSection.tsx`
- Create: `retailpilot_ai/web/src/components/settings/AccountSecuritySection.tsx`
- Create: `retailpilot_ai/web/src/components/settings/AccountSessionsSection.tsx`
- Create: `retailpilot_ai/web/src/components/settings/AccountDeleteSection.tsx`
- Modify: `retailpilot_ai/web/src/pages/AccountPage.tsx`
- Modify: `retailpilot_ai/web/src/pages/ConnectKiotVietPage.tsx`
- Test: `retailpilot_ai/web/src/__tests__/phase01-settings-account.test.tsx`

**Interfaces:**
- Consumes: `apiRequest`, `useAuth`, `useNotify`, `ConfirmModal`.
- Produces: Settings `?section=` support for `profile`, `security`, `sessions`, `store`, `kiotviet`, `quality`, `billing`, `ai`, `danger` (preserving all existing legacy query param aliases).

- [ ] **Step 1: Write failing Vitest tests for all 4 Settings sections and 4-group sidebar**

Create `retailpilot_ai/web/src/__tests__/phase01-settings-account.test.tsx`:
- Renders 4 sidebar groups (`TÀI KHOẢN CÁ NHÂN`, `CỬA HÀNG`, `DỊCH VỤ`, `DỮ LIỆU & HỖ TRỢ`).
- `AccountProfileSection`: saves `full_name` & `phone` via `PATCH /api/v1/auth/profile` and runs 2-step email change (`request` + `confirm`).
- `AccountSecuritySection`: validates confirm password match and submits `POST /api/v1/auth/change-password`.
- `AccountSessionsSection`: renders active devices with `Thiết bị hiện tại` badge, revokes another device via `DELETE /api/v1/auth/sessions/{id}`, triggers `POST /api/v1/auth/logout-all`.
- `AccountDeleteSection`: requires password + `"XÓA TÀI KHOẢN"` (plus forfeiture checkbox when active paid plan) before calling `POST /api/v1/auth/account/delete`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd retailpilot_ai/web && npx vitest run src/__tests__/phase01-settings-account.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement the 4 Settings subcomponents and wire into `AccountPage.tsx` & `ConnectKiotVietPage.tsx`**

- Build the 4 modular sections matching the existing `#FFFFFF` / `#E3E7E4` / `#0F7B4F` design tokens.
- Update `AccountPage.tsx`: add Groups 1 & 4 to `navGroups`, render clear `pending_activation` badge in `billing`, and fix misleading snapshot restore description at L1021 (honest read-only archived snapshot copy).
- Update `ConnectKiotVietPage.tsx`: note clearly that the 14-day free trial begins once the first KiotViet sync completes.

- [ ] **Step 4: Run full frontend test suite & TypeScript check**

Run: `cd retailpilot_ai/web && npx tsc --noEmit && npx vitest run`
Expected: 0 TS errors, 100% Vitest PASS (all existing 120 tests + new Phase 01 tests).

---

### Task 10: Isolated Candidate Build & Full Playwright E2E Verification

**Files:**
- Create: `retailpilot_ai/tests_e2e/test_phase01_auth_e2e.py`
- Modify (if selectors changed): `retailpilot_ai/tests_e2e/test_pilot_journeys_e2e.py`, `retailpilot_ai/tests_e2e/test_customer_readiness_e2e.py`

**Interfaces:**
- Verifies full stack against isolated `scratch/qa_dist` build and isolated temp SQLite DB (live `web/dist` and `retailpilot.db` untouched).

- [ ] **Step 1: Build isolated frontend candidate bundle**

Run: `cd retailpilot_ai/web && npx vite build --outDir "C:/Users/Nguyen Nguyen/.gemini/antigravity/brain/41b6fa85-8433-472a-a200-30dd15502339/scratch/qa_dist" --emptyOutDir`
Expected: Clean Vite production build exit 0.

- [ ] **Step 2: Write Playwright E2E suite `tests_e2e/test_phase01_auth_e2e.py`**

Cover 3 independent end-to-end browser journeys (zero console errors, zero unexpected 4xx/5xx):
1. **Signup → `/verify-email` Hard Gate → Typo Fix → 6-Box OTP → `/app/connect` (`pending_activation`) → KiotViet Sync → 14d `trialing` activated.**
2. **`/forgot-password` → `/reset-password?token=...` → login with new password → old session rejected.**
3. **Settings `TÀI KHOẢN CÁ NHÂN` → edit profile → change password → verify & revoke 2nd device session → self-delete test account (`XÓA TÀI KHOẢN`) → redirected to `/login` & old credentials rejected.**

- [ ] **Step 3: Run full verification suite (Backend Pytest + Frontend Vitest/TSC + Playwright E2E)**

Run:
- `pytest retailpilot_ai/tests retailpilot_ai/tests_api -q`
- `cd retailpilot_ai/web && npx tsc --noEmit && npx vitest run`
- `$env:WEB_DIST_DIR="C:/Users/Nguyen Nguyen/.gemini/antigravity/brain/41b6fa85-8433-472a-a200-30dd15502339/scratch/qa_dist"; pytest retailpilot_ai/tests_e2e -v`

Expected: 100% PASS across every backend, frontend, and E2E test with zero live production mutations.
