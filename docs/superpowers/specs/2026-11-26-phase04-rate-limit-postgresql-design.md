# Phase 04 Design Spec — PostgreSQL-First Unified Rate Limiting (Option A)

**Date:** 2026-11-26  
**Status:** Approved & Scheduled for Execution  
**Scope:** Platform-wide Rate Limiting ONLY (PostgreSQL multi-worker shared backend + SQLite development fallback)

---

## 1. Architecture & Backend Selection

RetailPilot AI runs multi-worker Uvicorn (`--workers 2` in `Dockerfile`) backed by PostgreSQL 16 in production (`docker-compose.prod.yml`), while local development uses single-process SQLite. An in-memory-only limiter resets on restart and doubles effective limits across workers.

Phase 04 introduces a **Hybrid Backend (`RATE_LIMIT_BACKEND`)**:
- `"auto"` (**default**): Automatically selects `DatabaseRateLimiter` when `settings.is_postgres` is `True` (`postgresql...` / `postgres...`), and fast in-memory `SlidingWindowRateLimiter` on SQLite development.
- `"db"`: Forces `DatabaseRateLimiter` even on SQLite (useful for local verification).
- `"memory"`: Forces process-local `SlidingWindowRateLimiter`.

### Environment Variables (`api/config.py` / `.env.example`)
| Variable | Default | Purpose |
| --- | --- | --- |
| `RATE_LIMIT_BACKEND` | `auto` | `auto` \| `db` \| `memory` |
| `API_GLOBAL_RATE_LIMIT_PER_MIN` | `240` | Baseline IP limit across `/api/v1/*` |
| `WEBHOOK_RATE_LIMIT_PER_MIN` | `120` | Authenticated VietQR webhook burst cap per IP |

Production startup logs a warning if `RATE_LIMIT_BACKEND=memory` is explicitly set in production.

---

## 2. Database Persistence (`rate_limit_buckets`)

ORM model `RateLimitBucket` (`__tablename__ = "rate_limit_buckets"`) in `api/models.py`:

| Column | Type | Constraints | Notes |
| --- | --- | --- | --- |
| `bucket_key` | `String(255)` | Primary Key | `<bucket>:<subject>`; keys > 240 chars normalized via `<prefix_170>:<sha256>` to avoid PG `StringDataRightTruncation` |
| `window_seconds` | `Integer` | Not Null | Window duration in seconds |
| `window_start_ts` | `Float` | Not Null | Epoch seconds aligned to `floor(now / window_seconds) * window_seconds` |
| `hit_count` | `Integer` | Not Null, default `0` | Requests counted in the current window |
| `prev_count` | `Integer` | Not Null, default `0` | Requests from immediately preceding window |
| `expires_at` | `TZDateTime` | Indexed, Not Null | `now + 2 * window_seconds + 60s` for periodic cleanup |
| `updated_at` | `TZDateTime` | Not Null | Last update UTC timestamp |

Database connection pooling in `api/db.py` (`is_postgres`) sets `pool_size=10`, `max_overflow=15`, `pool_timeout=15` so short-lived rate-limiter transactions do not starve route sessions.

---

## 3. Atomic Sliding Window Counter Algorithm (`DatabaseRateLimiter`)

1. **Transaction Isolation:** `DatabaseRateLimiter` ALWAYS opens its own short-lived session via `session_factory()` and commits/closes immediately — it **never** reuses the endpoint's business `db` session so HTTP `401`/`403` rollbacks never undo failed-auth counters.
2. **Row Creation (`upsert` without exceptions):**
   - PostgreSQL: `INSERT INTO rate_limit_buckets (...) VALUES (...) ON CONFLICT (bucket_key) DO NOTHING`.
   - SQLite (`RATE_LIMIT_BACKEND=db`): `sqlite.dialects.sqlite.insert(...).on_conflict_do_nothing(index_elements=["bucket_key"])`.
3. **Row-Level Lock:**
   - PostgreSQL acquires `SELECT ... FROM rate_limit_buckets WHERE bucket_key = :k FOR UPDATE` (<1ms lock).
   - SQLite omits `FOR UPDATE` and relies on WAL + `busy_timeout`.
4. **Sliding Window Counter Math:**
   - Align current window start; shift `prev_count = hit_count, hit_count = 0` on 1-window step, or reset both to `0` if `>= 2` windows elapsed.
   - `prev_weight = max(0.0, (window_seconds - sub_elapsed) / window_seconds)`
   - `effective = hit_count + prev_count * prev_weight`
   - If `effective >= limit`: commit any window rollover WITHOUT incrementing `hit_count`, release lock, return `RateLimitDecision(allowed=False, remaining=0, retry_after=...)`.
   - Otherwise: increment `hit_count += 1`, extend `expires_at`, commit, return `RateLimitDecision(allowed=True, remaining=..., reset_epoch=...)`.
5. **Read-Only Check (`is_limited`):** Plain `SELECT` with zero locks or writes.
6. **Graceful Fail-Over:** Any transient DB error rolls back, logs a warning, and delegates to an internal `SlidingWindowRateLimiter` fallback instead of returning HTTP 500.
7. **Garbage Collection:** `purge_expired_rate_limit_buckets(db)` runs in an isolated `try/except/rollback` block inside `PosSyncScheduler._loop()`.

---

## 4. Standard Response Headers & CORS

Every checked request records the tightest active `RateLimitDecision` (smallest `remaining`, tie-broken by smallest `limit`) on `request.state.rate_limit_headers`. Middleware flushes:
- `X-RateLimit-Limit`
- `X-RateLimit-Remaining`
- `X-RateLimit-Reset`
- `Retry-After` (on `HTTP 429` responses)

All four headers + `X-Error-Code` are exposed in `CORSMiddleware(expose_headers=...)`.

---

## 5. Endpoint Coverage Table

| Layer / Router | Endpoint(s) | Bucket | Subject | Limit / Window |
| --- | --- | --- | --- | --- |
| Middleware (`api/main.py`) | `/api/v1/*` (excl. `/health`, `/webhooks/vietqr`, `/admin*`, `OPTIONS`) | `api_global` | IP | `240 / 60s` (`API_GLOBAL_RATE_LIMIT_PER_MIN`) |
| `copilot.py` | `POST /copilot/ask`, `POST /copilot/ask-stream` | `copilot_ask` | `store:<id>` | `settings.copilot_rate_limit_per_min / 60s` |
| `copilot.py` | `POST /copilot/simulate-budget` | `copilot_simulate_budget` | `store:<id>` | `20 / 60s` |
| `copilot.py` | `POST /copilot/actions/{proposal_uid}/confirm` | `copilot_action_confirm` | `store:<id>` | `15 / 60s` |
| `pos_sync.py` | `PUT /pos-sync/config` | `pos_sync_config` | `store:<id>` | `10 / 60s` |
| `pos_sync.py` | `POST /pos-sync/discover` | `pos_sync_discover` | `store:<id>` | `10 / 60s` |
| `pos_sync.py` | `POST /pos-sync/test` | `pos_sync_test` | `store:<id>` | `10 / 60s` |
| `pos_sync.py` | `POST /pos-sync/run` | `pos_sync_run` | `store:<id>` | `5 / 60s` |
| `datasets.py` | `POST /datasets/inspect-headers` | `dataset_inspect` | `store:<id>` | `15 / 60s` |
| `datasets.py` | `POST /datasets/upload` | `dataset_upload` | `store:<id>` | `10 / 60s` |
| `webhooks.py` | `POST /webhooks/vietqr` (pre-auth fail guard + post-auth burst) | `webhook_auth_fail`, `webhook_vietqr` | IP | `20 / 60s` fail, `120 / 60s` burst |
| `orders.py` | `POST /orders/optimize` | `orders_optimize` | `store:<id>` | `20 / 60s` |
| `orders.py` | `POST /orders/compare-budgets` | `orders_compare_budgets` | `store:<id>` | `15 / 60s` |
| `orders.py` | `POST /orders/preview-export/kiotviet-excel`, `/pdf` | `orders_preview_export` | `store:<id>` | `15 / 60s` |
| `orders.py` | `POST /orders` | `orders_create` | `store:<id>` | `15 / 60s` |
| `orders.py` | `POST /orders/{order_id}/push-kiotviet` | `orders_push_kiotviet` | `store:<id>` | `10 / 60s` |
| `orders.py` | `POST /orders/{order_id}/reconcile-kiotviet` | `orders_reconcile_kiotviet` | `store:<id>` | `10 / 60s` |
| `billing.py` | `POST /billing/orders` | `billing_create_order` | `store:<id>` | `15 / 60s` |
| `billing.py` | `POST /billing/orders/{order_code}/mark-transferred` | `billing_mark_transferred` | `store:<id>` | `10 / 60s` |
| `billing.py` | `GET /billing/payments/{tx_id}/receipt` | `billing_receipt_pdf` | `store:<id>` | `20 / 60s` |
| `billing.py` | `POST /billing/refund-requests` | `billing_refund_request` | `store:<id>` | `5 / 600s` |
| `store.py` | `POST /subscription/upgrade-request` | `subscription_upgrade_request` | `store:<id>` | `10 / 60s` |
| `support.py` | `POST /support/tickets/{ticket_code}/reply` | `support_ticket_reply` | `store:<id>` | `15 / 60s` |
| `auth.py` | `DELETE /auth/sessions/{session_id}` | `auth_session_revoke` | `user:<id>` | `20 / 60s` |
| `auth.py` | `POST /auth/logout-all` | `auth_logout_all` | `user:<id>` | `10 / 60s` |
| `auth.py` | `POST /auth/account/delete` | `auth_account_delete` | `user:<id>:<ip>` | `3 / 300s` |
