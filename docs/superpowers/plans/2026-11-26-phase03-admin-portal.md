# RetailPilot AI Phase 03 — Admin Portal & SaaS Platform Operations Implementation Plan

> **For agentic workers:** Execution uses parallel file-disjoint `phase03-implementer` subagents across **2 Waves (5 subagents per wave)**, followed by static compile, isolated `sqlite:///:memory:` OpenAPI boot check, and `npx tsc --noEmit`. **No test files are written or executed per explicit user instruction.**

**Goal:** Transform `/admin` from a 4-tab console into a 10-module commercial SaaS Admin Portal (`Tổng quan` with MRR/ARR + charts + action queue, `Khách hàng`, `Cửa hàng` + scoped Read-Only Diagnostics, `Gói dịch vụ` 4-plan editor + DB sync, `Thanh toán`, `Kết nối KiotViet` + single-store manual sync, `AI Usage` with real token telemetry + cost estimation, `Hỗ trợ khách hàng` tickets + customer `?section=support`, `Nhật ký hệ thống` Admin/Security/Email + retry, and `Cấu hình` System Health + Announcements + Feature Flags).

**Architecture:** Companion-router Modular Monolith — keep existing `api/routers/admin.py` intact (fixing VIP/paid counting, MRR/ARR, user verification/lock/session metadata, audit search `q`) while splitting new capabilities cleanly into `api/routers/admin_ops.py`, `api/routers/admin_platform.py`, `api/routers/support.py`, and shared helpers `api/services/admin_audit.py` + `api/services/feature_flags.py`. Upgrade `AdminPage.tsx` to a responsive 10-item left sidebar (`/admin?section=...`) reusing Phase 02 billing/queue components and adding minimal customer hooks (`SystemAnnouncementBanner` + `AccountSupportSection`).

**Tech Stack:** FastAPI, SQLAlchemy 2.0 (SQLite WAL + PostgreSQL dual-compatible), Python stdlib, React 19, TypeScript 5.7, TanStack Query v5, Recharts 2.15, Tailwind CSS v4, Lucide Icons.

**Spec:** [2026-11-26-phase03-admin-portal-design.md](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/superpowers/specs/2026-11-26-phase03-admin-portal-design.md)

## Global Constraints
- **NEVER write or execute tests** (`pytest`, `vitest`, `playwright`) in any task.
- **NEVER touch live production artifacts:** `retailpilot.db`, `web/dist`, `.env`, `:8000`, `cloudflared.exe`. Any Python import check of `api.main` MUST set `DATABASE_URL=sqlite:///:memory:`, `APP_ENV=development`, and `POS_SYNC_SCHEDULER_ENABLED=false` first.
- **Strict Admin Privacy / Anti-Goals:** NEVER expose `password_hash`, OTP codes/hashes, session IDs/tokens, `PosConnection.encrypted_credentials`, KiotViet `client_secret`, `EmailLog.body_text`/`body_html`, raw `CopilotAuditLog.question`, or raw SKU arrays (`skipped_missing_cost_skus`/`skipped_unsold_skus`) in any Admin endpoint or UI.
- **VIP vs Paid Segregation:** NEVER count `plan_code == "vip"` in `active_paid_stores` or `mrr_vnd`.
- **Core Plan Preservation:** Only the 4 built-in plans (`trial`, `starter_monthly`, `starter_yearly`, `vip`) exist; keep 4-plan `Literal` allowlists intact, set `is_custom_price=True` on Admin price/quota edits (unless `reset_to_env_default=True`), and never invent fake support phone numbers or Zalo IDs.
- **100% Disjoint File Ownership:** Edit ONLY files explicitly listed under your assigned task.

## Review Focus (High-Risk Failure Modes to Prevent)
1. **Docker Multi-Container Scheduler Blindness:** `app` disables `POS_SYNC_SCHEDULER_ENABLED`, so scheduler heartbeats MUST persist into `system_heartbeats` at the end of every `PosSyncScheduler._loop()` tick and `GET /api/v1/admin/system/health` MUST read DB `SystemHeartbeat` (`pos_scheduler`).
2. **Double Rate-Limit Invocation on `/admin/*`:** `require_admin_key` MUST delegate via `Depends(get_admin_actor)` + `request.state.admin_rl_checked` flag so `admin_write` (40/min) and `admin_auth_fail` (20/60s) are never counted twice; `is_limited()` peeks `admin_auth_fail` BEFORE checking credentials to fail fast with `429 Retry-After`.
3. **Copilot v3 Token Tracking & Pre-Fallback Cost Accounting:** Live chat runs in `copilot_agent.py` (up to `MAX_AGENT_TOOL_ROUNDS = 5`), NOT just `copilot_service.py`; blocked turns in `copilot.py:920-962` MUST pass `token_source="none"` (matching DB default `"none"`), while stream aborts (`:1253`) MUST respect `ai_cloud_copilot` feature flag.
4. **VIP/Paid Filter Parity & Diagnostic Privacy:** Fix `AdminStoresTab.tsx` `"paid"` filter (`st.subscription_status === "active" && st.plan_code !== "vip"`) to match `data.active_paid_stores`, and strip `skipped_missing_cost_skus`/`skipped_unsold_skus` inside `POST /admin/stores/{store_id}/diagnostics`.
5. **Public Banner Fail-Soft Auth & Query Cache Isolation:** `get_optional_current_user` MUST NEVER raise `401` on invalid/expired cookies; banner/feature queries MUST key on `(user?.id, store?.id, subscription?.plan_code, subscription?.status)`; `AdminPage` logout MUST purge `["admin-*"]` from React Query cache.

---

## Cross-Wave File Map & Locked Contracts

| Wave | Task | Owned Files (Strictly Disjoint) |
| :-: | --- | --- |
| W1 | **P3-W1A** | `api/config.py`, `api/models.py`, `api/db.py`, `api/services/email_templates.py` |
| W1 | **P3-W1B** | `api/services/rate_limit.py`, `api/auth.py`, `api/services/admin_audit.py` *(new)*, `api/services/feature_flags.py` *(new)*, `api/services/pos_scheduler.py` |
| W1 | **P3-W1C** | `api/schemas.py`, `api/services/copilot_agent.py`, `api/services/copilot_service.py`, `cloudflare/worker.js` |
| W1 | **P3-W1D** | `api/routers/copilot.py`, `api/routers/store.py`, `api/services/morning_digest_service.py`, `api/routers/orders.py`, `api/routers/billing.py`, `api/routers/auth.py` |
| W1 | **P3-W1E** | `web/src/components/admin/types.ts`, `web/src/lib/api.ts`, `web/src/components/SystemAnnouncementBanner.tsx` *(new)*, `web/src/components/PublicLayout.tsx`, `web/src/components/AppShell.tsx`, `web/src/components/settings/AccountSupportSection.tsx` *(new)*, `web/src/pages/AccountPage.tsx`, `web/src/pages/PricingPage.tsx` |
| W2 | **P3-W2A** | `api/routers/admin.py`, `api/routers/admin_ops.py` *(new)* |
| W2 | **P3-W2B** | `api/routers/admin_platform.py` *(new)*, `api/routers/support.py` *(new)*, `api/main.py` |
| W2 | **P3-W2C** | `web/src/pages/AdminPage.tsx`, `web/src/components/admin/AdminOverviewTab.tsx` *(new)*, `web/src/components/admin/AdminUsersTab.tsx`, `web/src/components/admin/AdminStoresTab.tsx`, `web/src/components/admin/AdminStoreDiagnosticsModal.tsx` *(new)* |
| W2 | **P3-W2D** | `web/src/components/admin/AdminPlansTab.tsx` *(new)*, `web/src/components/admin/AdminKiotVietTab.tsx` *(new)*, `web/src/components/admin/AdminAiUsageTab.tsx` *(new)* |
| W2 | **P3-W2E** | `web/src/components/admin/AdminSupportTab.tsx` *(new)*, `web/src/components/admin/AdminLogsTab.tsx` *(new)*, `web/src/components/admin/AdminConfigTab.tsx` *(new)* |

### Locked Python & API Symbols Produced in Wave 1
- **Models (`api/models.py`):** `SupportTicket`, `SupportTicketMessage`, `SystemAnnouncement`, `FeatureFlag`, `SystemHeartbeat`; `Store.support_tickets` relationship; `CopilotAuditLog` columns `prompt_tokens`, `completion_tokens`, `token_source`, `model_name`.
- **Config (`api/config.py`):** `Settings.admin_rate_limit_read_per_min=120`, `admin_rate_limit_write_per_min=40`, `ai_input_cost_per_1m_usd=0.59`, `ai_output_cost_per_1m_usd=0.79`, `usd_to_vnd_rate=25500` (with `_env_float` helper & `.from_env()` wiring).
- **Email template (`api/services/email_templates.py`):** `"support_ticket_reply"` added to `SUPPORTED_LIFECYCLE_EMAIL_TYPES` (15 total).
- **Rate limit & Auth (`api/services/rate_limit.py`, `api/auth.py`):** `SlidingWindowRateLimiter.is_limited(key, *, limit, window_seconds) -> bool`; `is_rate_limit_exceeded(...)`; `get_optional_current_user(request, db) -> User | None`; deduplicated `get_admin_actor` + `require_admin_key` enforcing `admin_auth_fail` (`429`), `admin_read` (`120/60s`), `admin_write` (`40/60s`).
- **Helpers (`api/services/admin_audit.py`, `api/services/feature_flags.py`, `api/services/pos_scheduler.py`):**
  - `record_admin_audit(db, actor, *, action, target_type, target_id, target_label, details=None) -> AdminAuditLog`
  - `seed_default_feature_flags(db) -> int`
  - `resolve_effective_plan_code(sub: Subscription | None) -> str`
  - `is_feature_enabled(db, flag_key: str, *, store_id: int | None = None, plan_code: str | None = None) -> bool`
  - `evaluate_flags_for_store(db, *, store_id: int | None = None, plan_code: str | None = None) -> dict[str, bool]`
  - `read_scheduler_heartbeat(db: Session, settings: Settings, inline_scheduler: Any | None = None) -> dict[str, Any]`
  - `PosSyncScheduler.status_snapshot(db: Session | None = None) -> dict[str, Any]`

---

## Wave 1 — Foundation Tasks (Run 5 Subagents in Parallel)

### Task P3-W1A: Config, Schema Models, DB Migrations & Support Reply Email Template
**Files:** `api/config.py`, `api/models.py`, `api/db.py`, `api/services/email_templates.py`
**Produces:** Settings fields (`admin_rate_limit_*`, `ai_*_cost_per_1m_usd`, `usd_to_vnd_rate`), 5 ORM models, additive `copilot_audit_logs` columns, `"support_ticket_reply"` template.

- [ ] **Step 1:** Update `api/config.py` with `_env_float`, the 5 new `Settings` fields + `from_env()` bindings.
- [ ] **Step 2:** Add `SupportTicket`, `SupportTicketMessage`, `SystemAnnouncement`, `FeatureFlag`, `SystemHeartbeat` to `api/models.py`; add `Store.support_tickets` (`cascade="all, delete-orphan"`) and the 4 telemetry columns (`prompt_tokens`, `completion_tokens`, `token_source` default `"none"`, `model_name`) to `CopilotAuditLog`.
- [ ] **Step 3:** Update `api/db.py` `init_db()` `_ensure_columns(engine, "copilot_audit_logs", ...)` for `prompt_tokens`, `completion_tokens`, `token_source VARCHAR(16) NOT NULL DEFAULT 'none'`, `model_name VARCHAR(128)`. Keep dual SQLite + PostgreSQL compatibility.
- [ ] **Step 4:** Add `"support_ticket_reply"` to `SUPPORTED_LIFECYCLE_EMAIL_TYPES` and `render_lifecycle_email()` in `api/services/email_templates.py` using `_wrap_html_email`, `_esc`, `_render_callout`, `_render_cta_button`, `_safe_http_url`, HTML-escaped `reply_preview[:360]`, `ticket_code`, `status_label`.
- [ ] **Step 5:** Verify `python -m py_compile api/config.py api/models.py api/db.py api/services/email_templates.py`.

### Task P3-W1B: Admin Rate Limit Guard, Shared Audit/Feature-Flag Services & Scheduler DB Heartbeat
**Files:** `api/services/rate_limit.py`, `api/auth.py`, `api/services/admin_audit.py` *(new)*, `api/services/feature_flags.py` *(new)*, `api/services/pos_scheduler.py`
**Consumes:** Task P3-W1A models/config fields (`FeatureFlag`, `SystemHeartbeat`, `AdminAuditLog`, `Settings.admin_rate_limit_*`).
**Produces:** `is_limited`, `get_optional_current_user`, deduped `get_admin_actor`/`require_admin_key`, `record_admin_audit`, `seed_default_feature_flags`, `resolve_effective_plan_code`, `is_feature_enabled`, `evaluate_flags_for_store`, `read_scheduler_heartbeat`.

- [ ] **Step 1:** Add `SlidingWindowRateLimiter.is_limited()` (read-only prune + count check returning `tuple[bool, int]` with `retry_after`) and module helper `is_rate_limit_exceeded()` in `api/services/rate_limit.py`.
- [ ] **Step 2:** Update `api/auth.py`: add `get_optional_current_user(request, db) -> User | None` failing soft on any missing/expired/revoked auth; update `get_admin_actor()` to check `admin_auth_fail` `is_rate_limit_exceeded` BEFORE auth (`limit=20, window=60`), hit `admin_auth_fail` on invalid creds/key before raising `403`, enforce `admin_read`/`admin_write` after auth deduped via `request.state.admin_rl_checked`; change `require_admin_key` to take `actor: tuple[int | None, str] = Depends(get_admin_actor)`.
- [ ] **Step 3:** Create `api/services/admin_audit.py` exporting `record_admin_audit(...)` mirroring `AdminAuditLog` creation without committing (caller commits).
- [ ] **Step 4:** Create `api/services/feature_flags.py` exporting `DEFAULT_FEATURE_FLAGS`, `seed_default_feature_flags(db)`, `resolve_effective_plan_code(sub)`, `is_feature_enabled(db, flag_key, *, store_id=None, plan_code=None)`, `evaluate_flags_for_store(db, *, store_id=None, plan_code=None)` matching Spec §4.8 precedence (`blocked_store_ids` -> `allowed_store_ids` -> `all` -> `plans` -> `stores`).
- [ ] **Step 5:** Update `api/services/pos_scheduler.py` to upsert `SystemHeartbeat(service_name="pos_scheduler")` safely after every `_loop()` tick (recording `last_tick_at`, `last_tick_duration_ms`, sanitized `last_tick_summary_json`, `last_tick_error`) with an isolated `try/except/rollback` so tick errors never crash the loop; export `read_scheduler_heartbeat(db, settings, inline_scheduler=None)` and `PosSyncScheduler.status_snapshot(db=None)`.
- [ ] **Step 6:** Verify `python -m py_compile` on all 5 files.

### Task P3-W1C: Pydantic Schemas & Copilot Real Token Telemetry + Cloudflare Worker Usage Pass-Through
**Files:** `api/schemas.py`, `api/services/copilot_agent.py`, `api/services/copilot_service.py`, `cloudflare/worker.js`
**Consumes:** `feature_flags.is_feature_enabled` / `resolve_effective_plan_code` signatures.
**Produces:** All Phase 03 Pydantic request/response schemas (including expanded `PricingPlanOut`, `PricingResponse`, `CopilotAskResponse`, `AdminStoreRowOut`, `AdminUserRowOut`, `AdminOverviewOut`), actual token + model + flag gating in `copilot_agent.py` & `copilot_service.py`, and SSE `usage` pass-through in `cloudflare/worker.js`.

- [ ] **Step 1:** Update existing schemas in `api/schemas.py`: add optional `ai_quota_monthly: int | None = None` to `PricingPlanOut`, `trial_ai_quota: int = 100` to `PricingResponse`, optional telemetry (`prompt_tokens`, `completion_tokens`, `token_source`, `model_name`) to `CopilotAskResponse`, `kiotviet_*` fields to `AdminStoreRowOut`, `email_verified`/`locked_until`/`active_sessions_count` to `AdminUserRowOut`, and `mrr_vnd`/`arr_vnd`/`pending_payment_orders`/`open_refund_requests`/`kiotviet_error_stores`/`open_support_tickets` to `AdminOverviewOut`.
- [ ] **Step 2:** Append all new Phase 03 schemas to `api/schemas.py`: `AdminMonthlyMetricPointOut`, `AdminActionQueueOut`, `AdminRecentCustomerOut`, `AdminDashboardAnalyticsOut`, `AdminKiotVietConnectionRowOut`, `AdminKiotVietConnectionsResponse`, `AdminStoreSyncRequest`, `AdminStoreSyncResponse`, `AdminAiDailyPointOut`, `AdminAiStoreUsageOut`, `AdminAiDeniedReasonOut`, `AdminAiUsageResponse`, `AdminStoreDiagnosticsRequest`, `AdminStoreDiagnosticsOut`, `AdminRevokeSessionsResponse`, `AdminSecurityLogOut`, `AdminSecurityLogsResponse`, `AdminEmailLogOut`, `AdminEmailLogsResponse`, `AdminSystemHealthOut`, `AdminPlanOut`, `AdminPlanUpdateRequest`, `SystemAnnouncementOut`, `SystemAnnouncementCreateRequest`, `SystemAnnouncementUpdateRequest`, `FeatureFlagOut`, `FeatureFlagUpdateRequest`, `SystemFeaturesOut`, `SupportTicketMessageOut`, `SupportTicketSummaryOut`, `SupportTicketDetailOut`, `SupportTicketCreateRequest`, `SupportTicketReplyRequest`, `AdminSupportTicketRowOut`, `AdminSupportTicketsResponse`, `AdminSupportTicketDetailOut`, `AdminSupportTicketReplyRequest`, `AdminSupportTicketUpdateRequest`. Validate `cta_url` strictly (allow `None` or relative `/` or `https://`/`http://`; reject `javascript:`/`data:`).
- [ ] **Step 3:** Update `api/services/copilot_agent.py`:
  - Check `is_feature_enabled(db, "ai_cloud_copilot", store_id=store.id, plan_code=...)` at cloud activation gates in both `run_copilot_agent_stream()` and `run_copilot_agent()` (falling back cleanly to internal mode when disabled).
  - Add `"stream_options": {"include_usage": True}` in `_stream_openai_chat_completion()`, read trailing SSE `usage` & `model`, extract `usageMetadata` + `modelVersion` in `_call_gemini_tool_chat()`, accumulate `(prompt_tokens, completion_tokens, model_name)` across all `MAX_AGENT_TOOL_ROUNDS = 5` + final synthesis (preserving pre-fallback actual tokens even if a final cloud step falls back to local), and include those telemetry fields on both SSE `"done"`/`"meta"` events and `CopilotAskResponse`.
- [ ] **Step 4:** Apply parallel telemetry + `ai_cloud_copilot` flag enforcement to `api/services/copilot_service.py` (`_call_openai_tool_chat`, `_run_cloud_tool_calling_agent`, `ask_grocery_copilot`).
- [ ] **Step 5:** Update `cloudflare/worker.js` `createWorkersAiToOpenAiSseStream` so upstream `parsed.usage` (when present) is forwarded cleanly on the trailing SSE chunk right before `data: [DONE]`.
- [ ] **Step 6:** Verify `python -m py_compile api/schemas.py api/services/copilot_agent.py api/services/copilot_service.py` (and `node --check cloudflare/worker.js` if `node` exists).

### Task P3-W1D: Dynamic Quota/Price Wiring, Feature Enforcement Hooks & Account-Delete Ticket Cleanup
**Files:** `api/routers/copilot.py`, `api/routers/store.py`, `api/services/morning_digest_service.py`, `api/routers/orders.py`, `api/routers/billing.py`, `api/routers/auth.py`
**Consumes:** `CopilotAuditLog` telemetry columns, `feature_flags.py` helpers, `CopilotAskResponse` telemetry attrs, `SupportTicket`/`SupportTicketMessage`.

- [ ] **Step 1:** Update `api/routers/copilot.py`:
  - Rewrite `_compute_monthly_quota(db, store_id, sub, settings)` to query `SubscriptionPlan.ai_quota_monthly` for `sub.plan_code` (priority: `sub.custom_ai_quota_monthly` > `SubscriptionPlan.ai_quota_monthly` > `Settings` fallback; preserve `trial` lifetime-of-trial vs non-`trial` calendar month reset) and make quota-exceeded messages dynamic (`f"{monthly_limit:,}"`).
  - Pass `token_source="none"` and `estimated_tokens=0` in `_prepare_copilot_turn()` blocked inserts (`:920-962`), enforce `ai_cloud_copilot` feature flag at `:1253` abort handler, and persist `prompt_tokens`, `completion_tokens`, `token_source`, `model_name`, and updated `estimated_tokens` inside `_persist_copilot_turn()`.
- [ ] **Step 2:** Update `api/routers/store.py`:
  - `GET /api/v1/pricing`: include `ai_quota_monthly=int(plan.ai_quota_monthly)` on each `PricingPlanOut` and `trial_ai_quota` on `PricingResponse`.
  - `GET /api/v1/subscription/vietqr`: resolve `amount_vnd` from `get_plan_by_code(db, settings, target_plan)` instead of `settings.price_*`.
  - `POST /api/v1/store/morning-digest/send-test`: check `is_feature_enabled(db, "morning_digest", store_id=store.id, plan_code=resolve_effective_plan_code(sub))` → raise `403` when disabled.
- [ ] **Step 3:** Update `api/services/morning_digest_service.py` (`run_due_morning_digests`): skip stores where `is_feature_enabled(db, "morning_digest", store_id=store.id, plan_code=resolve_effective_plan_code(sub))` is `False` (count as `skipped`).
- [ ] **Step 4:** Update `api/routers/orders.py` (`push_order_to_kiotviet`) and `api/routers/billing.py` (`create_refund_request`): check `is_feature_enabled(..., "kiotviet_po_push", ...)` and `is_feature_enabled(..., "self_serve_refunds", ...)` respectively, raising `HTTP 403` with clear Vietnamese detail when disabled.
- [ ] **Step 5:** Update `api/routers/auth.py` `delete_account`: close any `SupportTicket` for `store.id` (`status="closed"`, `closed_at=now`) and scrub `SupportTicketMessage.sender_label = "[Người dùng đã xóa]"` where `sender_role == "customer"`.
- [ ] **Step 6:** Verify `python -m py_compile` across all 6 files.

### Task P3-W1E: Frontend Shared Types, Dynamic Quotas, Announcement Banner & Customer Support Section
**Files:** `web/src/components/admin/types.ts`, `web/src/lib/api.ts`, `web/src/components/SystemAnnouncementBanner.tsx` *(new)*, `web/src/components/PublicLayout.tsx`, `web/src/components/AppShell.tsx`, `web/src/components/settings/AccountSupportSection.tsx` *(new)*, `web/src/pages/AccountPage.tsx`, `web/src/pages/PricingPage.tsx`

- [ ] **Step 1:** Expand `web/src/components/admin/types.ts` with all Phase 03 Admin TypeScript interfaces (exact parity with `api/schemas.py` §4-5 contracts), updated `AdminOverviewOut` / `AdminStoreRowOut` / `AdminUserRowOut`, and complete Vietnamese label mappings in `formatAuditActionLabel` + `formatKiotVietHealthLabel`, `formatTicketStatusLabel`, `formatTicketCategoryLabel`, `formatTicketPriorityLabel`.
- [ ] **Step 2:** Expand `web/src/lib/api.ts` (`PricingPlanOut.ai_quota_monthly?`, `PricingResponse.trial_ai_quota?`, `SystemAnnouncementOut`, `SystemFeaturesOut`, `SupportTicketSummaryOut`, `SupportTicketDetailOut`, `SupportTicketMessageOut`).
- [ ] **Step 3:** Create `web/src/components/SystemAnnouncementBanner.tsx`: fetches `GET /api/v1/system/announcements/active` keyed by `(user?.id ?? "anon", subscription?.plan_code ?? "none", subscription?.status ?? "none")`, persists dismissed IDs in `localStorage`, validates safe CTA URLs (`/` or `https://`), styles cleanly by `severity` (`maintenance | warning | info | success`). Mount inside both `web/src/components/PublicLayout.tsx` and `web/src/components/AppShell.tsx`.
- [ ] **Step 4:** Create `web/src/components/settings/AccountSupportSection.tsx` + wire `"support"` into `AccountPage.tsx` (`AccountSection`, `parseSectionParam`, `navGroups["DỮ LIỆU & HỖ TRỢ"]`, `activeAccountSection` in `AppShell.tsx` + account menu link). Include `GET /api/v1/system/features` query keyed by `(user?.id, store?.id, subscription?.plan_code, subscription?.status)` respecting `support_tickets` flag.
- [ ] **Step 5:** Update `web/src/pages/PricingPage.tsx` and `web/src/pages/AccountPage.tsx` to display dynamic `trial_ai_quota`, `monthlyPlan.ai_quota_monthly`, and `features` from `/api/v1/pricing` instead of hardcoded `"1.000 lượt"` / `"100 lượt"` copy; format `0` as *"Không giới hạn lượt hỏi AI"*.
- [ ] **Step 6:** Verify `Set-Location "retailpilot_ai\web"; npx tsc --noEmit` exits cleanly (`0`).

---

## Wave 2 — Companion Routers & Admin 10-Module Workspace (Run 5 Subagents in Parallel)

### Task P3-W2A: Patch `admin.py` (Bugfixes #6 + KiotViet/Session Summary) & Build `admin_ops.py`
**Files:** `api/routers/admin.py`, `api/routers/admin_ops.py` *(new)*
**Consumes:** Wave 1 models, `admin_audit.record_admin_audit`, `pos_scheduler.execute_store_pos_sync` + `read_scheduler_heartbeat`, `email_service._deliver_email_log_row`, `billing_service.get_plan_by_code`, `schemas.py` Wave 1 DTOs.

- [ ] **Step 1:** Minimal surgical edits in `api/routers/admin.py`:
  - Replace local `_record_admin_audit` calls with `record_admin_audit` imported from `api.services.admin_audit` (keep wrapper alias if internal helpers call it cleanly).
  - Fix `get_admin_overview` (`active_paid_stores` excludes `vip`; calculate `mrr_vnd` & `arr_vnd` from `SubscriptionPlan`; populate `pending_payment_orders`, `open_refund_requests`, `kiotviet_error_stores`, `open_support_tickets`; attach sanitized `kiotviet_connected`, `kiotviet_retailer`, `kiotviet_last_sync_status`, `kiotviet_last_synced_at` onto `AdminStoreRowOut`).
  - Update `_resolve_effective_ai_quota` to inspect `SubscriptionPlan.ai_quota_monthly` dynamically.
  - Enrich `list_admin_users` / `_serialize_admin_user` with `email_verified`, `locked_until`, and live `active_sessions_count` (`UserSession` where `revoked_at is None` and `expires_at > now`).
  - Add optional `q: str = Query(default="")` filter to `GET /api/v1/admin/audit-logs`.
- [ ] **Step 2:** Create `api/routers/admin_ops.py` (`APIRouter(prefix="/admin", tags=["admin-ops"], dependencies=[Depends(require_admin_key)])`) implementing all 10 routes:
  - `GET /analytics/dashboard?months=6` (VN UTC+7 monthly series `3..12` months, MRR/ARR, `action_queue`, `recent_customers`)
  - `GET /kiotviet/connections?status=all&q=` (no credential decryption!)
  - `POST /kiotviet/{store_id}/sync` (`409` on running lock, `502` on upstream failure, `admin_audit` `"kiotviet.manual_sync"`)
  - `GET /ai-usage?days=30` (tokens actual vs fallback, USD/VND cost via `Settings`, daily series, top 10 stores, denied reasons, NO raw questions)
  - `POST /stores/{store_id}/diagnostics` (requires `reason` 10..500 chars, logs `"store.diagnostics_view"`, strips `skipped_missing_cost_skus` & `skipped_unsold_skus` into counts-only `sync_diagnostics_summary`, returns strictly non-PII/non-secret metadata)
  - `POST /users/{user_id}/revoke-sessions` (`revoke_all_user_sessions` + audit `"user.revoke_sessions"`)
  - `GET /logs/security?event_type=all&limit=100`
  - `GET /logs/emails?status=all&email_type=all&limit=100` (omits body; computes `can_retry = (status != "sent" and body_text != REDACTED_SECRET_EMAIL_BODY)`)
  - `POST /logs/emails/{log_id}/retry` (blocks redacted/sent with `400`, calls `_deliver_email_log_row`, logs `"email.retry"`)
  - `GET /system/health?probe_edge=false` (live `SELECT 1` DB latency, `read_scheduler_heartbeat`, EmailLog 24h metrics, KiotViet status counts, optional `fetch_cloudflare_edge_health`).
- [ ] **Step 3:** Verify `python -m py_compile api/routers/admin.py api/routers/admin_ops.py`.

### Task P3-W2B: Build `admin_platform.py`, `support.py` & Wire `api/main.py`
**Files:** `api/routers/admin_platform.py` *(new)*, `api/routers/support.py` *(new)*, `api/main.py`
**Consumes:** Wave 1 ORM models, `feature_flags.py`, `admin_audit.py`, `email_templates.render_lifecycle_email`, `email_service.queue_or_send_email`, `auth.get_optional_current_user`, `rate_limit.enforce_rate_limit`.

- [ ] **Step 1:** Create `api/routers/admin_platform.py` (prefix `""` with explicit per-route `Depends(require_admin_key)` for admin routes, mounted at `/api/v1` in `main.py`):
  - `GET /admin/plans` (returns all 4 core plans ordered cleanly)
  - `PATCH /admin/plans/{plan_code}` (restricts to `{trial, starter_monthly, starter_yearly, vip}`, blocks disabling `trial`/`starter_monthly`/`starter_yearly`, sets `is_custom_price=True` on price/quota edits unless `reset_to_env_default=True`, audits `"plan.update"`)
  - `GET /admin/announcements`, `POST /admin/announcements`, `PATCH /admin/announcements/{announcement_id}`, `DELETE /admin/announcements/{announcement_id}` (with `"announcement.create|update|delete"` audits)
  - `GET /admin/feature-flags`, `PATCH /admin/feature-flags/{flag_key}` (`"feature_flag.update"` audit)
  - `GET /system/announcements/active` (`Optional` user via `get_optional_current_user` — returns time-windowed active banners matching `all` or user's `authenticated` + `trial|paid|expired` audience)
  - `GET /system/features` (`Depends(get_current_verified_user)` + `Depends(get_current_store)` -> `{ "flags": evaluate_flags_for_store(...) }` using `resolve_effective_plan_code(sub)`).
- [ ] **Step 2:** Create `api/routers/support.py` (prefix `""`, explicit per-route guards, mounted at `/api/v1` in `main.py`):
  - Customer endpoints (any subscription status, verified user + store):
    - `GET /support/tickets`, `POST /support/tickets` (rate limit 5/10min per store+IP, checks `support_tickets` flag -> `403`, generates `TK-YYMMDD-XXXX`, creates initial message), `GET /support/tickets/{ticket_code}` (strips `is_internal=True`), `POST /support/tickets/{ticket_code}/reply` (`409` on `closed`, reopens `waiting_customer`/`resolved` -> `open`).
  - Admin endpoints (`Depends(require_admin_key)`):
    - `GET /admin/support/tickets?status=all&category=all&priority=all&q=`
    - `GET /admin/support/tickets/{ticket_code}` (includes `is_internal` notes & store context)
    - `POST /admin/support/tickets/{ticket_code}/reply` (handles `is_internal`; if public, advances `open|in_progress` -> `waiting_customer` unless `new_status` given, queues `"support_ticket_reply"` email to active store owner + active `staff` creator deduped by email; logs `AdminAuditLog("support.reply")`)
    - `PATCH /admin/support/tickets/{ticket_code}` (sets `resolved_at`/`closed_at`, logs `AdminAuditLog("support.update")`).
- [ ] **Step 3:** Update `api/main.py` to import & mount `admin_ops_router`, `admin_platform_router`, `support_router` under `/api/v1`, and call `seed_default_feature_flags` on startup alongside `seed_default_subscription_plans`.
- [ ] **Step 4:** Verify `python -m py_compile api/routers/admin_platform.py api/routers/support.py api/main.py`.

### Task P3-W2C: Upgrade `AdminPage.tsx` (10-Item Sidebar), `AdminOverviewTab`, Enhanced `AdminUsersTab` / `AdminStoresTab` & `AdminStoreDiagnosticsModal`
**Files:** `web/src/pages/AdminPage.tsx`, `web/src/components/admin/AdminOverviewTab.tsx` *(new)*, `web/src/components/admin/AdminUsersTab.tsx`, `web/src/components/admin/AdminStoresTab.tsx`, `web/src/components/admin/AdminStoreDiagnosticsModal.tsx` *(new)*

- [ ] **Step 1:** Create `AdminOverviewTab.tsx` rendering 4 headline KPIs (`MRR` + ARR subtitle, `Khách trả phí` + `VIP` badge separated, `Đang dùng thử`, `Tổng cửa hàng` / `Tổng user`), `months` toggle (`6` / `12`) Recharts revenue & new-store chart, clickable `Cần xử lý` queue card jumping straight to `payments`/`kiotviet`/`support`/`logs`, and Recent Customers table.
- [ ] **Step 2:** Create `AdminStoreDiagnosticsModal.tsx` requiring reason (`>= 10` chars) before calling `POST /api/v1/admin/stores/{storeId}/diagnostics` and displaying strictly read-only store/KiotViet/upload/order/AI-summary/ticket diagnostics cleanly.
- [ ] **Step 3:** Enhance `AdminUsersTab.tsx` (email verification badge, `locked_until` status, active sessions count, button calling `POST /api/v1/admin/users/{id}/revoke-sessions` with confirmation).
- [ ] **Step 4:** Enhance `AdminStoresTab.tsx` (fix `"paid"` filter excluding `"vip"`, add KiotViet sync status badge column, add `"Chẩn đoán"` button opening `AdminStoreDiagnosticsModal`).
- [ ] **Step 5:** Overhaul `AdminPage.tsx` into the 10-item left sidebar + mobile drawer (`overview`, `users`, `stores`, `plans`, `payments`, `kiotviet`, `ai`, `support`, `logs`, `config`) synced via `useSearchParams` (`?section=...`, default `overview`), keeping login/key auth intact and clearing all `["admin-*"]` queries from `queryClient` on logout.

### Task P3-W2D: Build `AdminPlansTab.tsx`, `AdminKiotVietTab.tsx` & `AdminAiUsageTab.tsx`
**Files:** `web/src/components/admin/AdminPlansTab.tsx` *(new)*, `web/src/components/admin/AdminKiotVietTab.tsx` *(new)*, `web/src/components/admin/AdminAiUsageTab.tsx` *(new)*

- [ ] **Step 1:** Build `AdminPlansTab.tsx` consuming `GET /api/v1/admin/plans` & `PATCH /api/v1/admin/plans/{plan_code}` — edit name, description, `price_vnd`, `ai_quota_monthly` (`0` = unlimited), multiline `features`, `is_public`, plus `"Khôi phục mặc định (.env)"` button (`reset_to_env_default: true`). No custom-plan creation form.
- [ ] **Step 2:** Build `AdminKiotVietTab.tsx` consuming `GET /api/v1/admin/kiotviet/connections` & `POST /api/v1/admin/kiotviet/{store_id}/sync` — filter chips (`all | failed | stale | never_synced | healthy | disconnected`), search box, sync diagnostics summary, and per-store `"Đồng bộ ngay"` button (plus optional full-backfill toggle).
- [ ] **Step 3:** Build `AdminAiUsageTab.tsx` consuming `GET /api/v1/admin/ai-usage?days=...` — window selector (`7 | 30 | 90` days), KPI cards (lượt hỏi, cloud/nội bộ, actual vs estimated tokens, chi phí VND & USD, avg latency ms), Recharts daily chart, Top 10 stores table with quota progress bar, and denied-reason breakdown.

### Task P3-W2E: Build `AdminSupportTab.tsx`, `AdminLogsTab.tsx` & `AdminConfigTab.tsx`
**Files:** `web/src/components/admin/AdminSupportTab.tsx` *(new)*, `web/src/components/admin/AdminLogsTab.tsx` *(new)*, `web/src/components/admin/AdminConfigTab.tsx` *(new)*

- [ ] **Step 1:** Build `AdminSupportTab.tsx` consuming `/api/v1/admin/support/tickets*` — filterable triage list + conversation pane showing public replies & highlighted amber `"Ghi chú nội bộ"` notes, toggle `"Gửi phản hồi công khai / Lưu ghi chú nội bộ"`, optional status/priority/assignee update.
- [ ] **Step 2:** Build `AdminLogsTab.tsx` (superseding `AdminOpsAndAuditTab.tsx` in the new sidebar while leaving the old file untouched or unused safely) with 3 clean sub-tabs:
  1. `Nhật ký quản trị` (`GET /api/v1/admin/audit-logs?action=...&q=...`) with search input
  2. `Nhật ký bảo mật` (`GET /api/v1/admin/logs/security?event_type=...`)
  3. `Nhật ký Email` (`GET /api/v1/admin/logs/emails?status=...&email_type=...`) showing metadata + `"Gửi lại"` button for eligible `can_retry` rows.
- [ ] **Step 3:** Build `AdminConfigTab.tsx` organized into 3 cards:
  1. `Sức khỏe hệ thống` (`GET /api/v1/admin/system/health?probe_edge=...`, DB latency, Scheduler DB heartbeat, Email queue, Cloudflare Edge live probe button, and trigger global `POST /api/v1/admin/pos-sync/run-scheduled`)
  2. `Thông báo hệ thống` (CRUD modal/form for `SystemAnnouncement`)
  3. `Feature Flags` (toggle & rollout editor `all | plans | stores | off`, `allowed_plans`, `allowed_store_ids`, `blocked_store_ids` for the 5 core flags).

---

## Self-Review Checklist (Passed)
- **Spec coverage:** Every single item from `2026-11-26-phase03-admin-portal-design.md` (§3 DB tables/columns/config/template, §4.1–§4.8 business/security/quota/diagnostic rules, §5.1 all routers & endpoints, §6.1–§6.2 10-module sidebar & customer banner/support) maps 1:1 to Tasks `P3-W1A`..`P3-W2E`.
- **Zero file collisions:** Verified across all 10 tasks — no file appears in more than one task across either wave.
- **Type consistency:** Shared DTO names (`AdminPlanOut`, `AdminDashboardAnalyticsOut`, `AdminSystemHealthOut`, `AdminAiUsageResponse`, `AdminStoreDiagnosticsOut`, `AdminKiotVietConnectionsResponse`, `SystemAnnouncementOut`, `FeatureFlagOut`, `AdminSupportTicketDetailOut`, etc.) match 1:1 between `P3-W1C`/`P3-W1E`/`P3-W2A..E`.
- **Execution mode:** Parallel subagents in 2 waves, **no tests written or executed**, **zero production mutation**, verified via `py_compile`, isolated `sqlite:///:memory:` OpenAPI + DB seed check, and `npx tsc --noEmit`.
