# RetailPilot AI Commercial UI & SaaS Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the commercial multi-tenant SaaS web application for RetailPilot AI (Direction C mobile-first + desktop-equal UI, 5 core tabs, 2-step supplier-grouped ordering, POS upload wizard, AI Copilot drawer, trial/VietQR billing frame) powered by a FastAPI backend wrapping the existing untouched `retailpilot_ai/src/` Python engines.

**Architecture:** One Python FastAPI backend (`retailpilot_ai/api/`) handles authentication, per-store tenant isolation, SQLAlchemy persistence (SQLite dev / PostgreSQL prod), POS header adaptation, 7/14/30-day demand scaling, order optimization/export (Excel/PDF/Zalo), Copilot plain-Vietnamese narration, and admin VietQR activation while delegating all math/ML/MIP to `retailpilot_ai/src/`. A React 19 + Vite + TypeScript + Tailwind CSS + PWA frontend (`retailpilot_ai/web/`) consumes `/api/v1` and can be served statically by FastAPI in production.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.x, PyJWT, Passlib/bcrypt (or Argon2), ReportLab (Unicode TTF PDF), pandas/scikit-learn/OR-Tools/openpyxl (existing `src/`); React 19, Vite, TypeScript, Tailwind CSS v4, React Router, TanStack Query, Lucide React (`1.5px` stroke), Recharts, Vitest, Playwright (Edge `channel="msedge"`).

**Spec:** [2026-11-23-retailpilot-commercial-ui-design.md](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/superpowers/specs/2026-11-23-retailpilot-commercial-ui-design.md)

## Global Constraints

- **Core engine untouched:** Do not break any public contract or behavior of `retailpilot_ai/src/` or `retailpilot_ai/app.py`; all 71 existing pytest tests in `retailpilot_ai/tests/` must pass after every backend task.
- **No Git repository in workspace:** Do not run `git commit` or destructive file deletions; keep workspace clean by running all Python/pytest commands with `$env:PYTHONDONTWRITEBYTECODE="1"` and `pytest -p no:cacheprovider`.
- **Windows `MAX_PATH = 260`:** Keep nested paths concise; use `src.config.to_long_path()` when touching deep file storage paths.
- **Direction C visual tokens (exact):** Canvas `#F3F7F4`, cards `#FFFFFF`, primary/hero solid `#0F7B4F`, inner hero box `#0B613E`, light green tint `#E7F3ED`, primary ink `#0D1F16`, secondary ink `#4E6356`, muted hero text `#D5EDE1`, border `#DCE6DF`, warning amber `#B45309` (bg `#FFFBF2`, border `#F1DEC0`), urgent/error red `#C0362C` (bg `#FEF2F2`).
- **Typography & layout rules:** Font `Be Vietnam Pro` (400/500/600/700, fallback `system-ui, sans-serif`); `font-variant-numeric: tabular-nums` on every number/currency; spacing multiples of 4px (`4, 8, 12, 16, 24, 32`); card radius `16px`, inner tiles `12px`, touch targets `>= 44px`; desktop breakpoint `>= 1024px` (`max-w-[1200px]`, top nav `60px`), mobile `< 1024px` (5-tab bottom bar).
- **Zero AI slop & zero leaked jargon:** No gradients, no glows, no emojis, no uppercase tracked labels, no `"New ✨"` badges; never render `OR-Tools`, `MIP`, `Safe Greedy`, `walk-forward`, `WAPE`, `MAPE`, `P90`, `FIFO`, `PurchaseContext`, or `"ở sidebar"` on primary screens or Copilot responses.
- **Security & upload limits:** Tenant-scope every DB query by `store_id`; accept only `.xlsx`/`.csv` (`<= 20MB/file`); reject `.xls` with 422 guidance; platform-managed Cloud LLM only (no tenant `base_url` BYOK; default `ai_cloud_enabled=False`, `ai_mask_cost=True`); PWA caches static app shell only and logout clears TanStack Query cache completely.

## Review Focus

1. **Horizon sync & "Bán mạnh" headroom:** `horizon_days` (`7 | 14 | 30`) scales Tab 1, Tab 2, Tab 4, and Copilot consistently, and `preset_mode="strong"` (`budget = 1.30x`, `demand_delta = +0.25`) actually buys more units than `balanced` instead of capping at 100% `unmet_need` (pinned in Task 5 & Task 8).
2. **Cross-tenant isolation & logout wipe:** Store B receives `404` on Store A's orders/exports/uploads, and frontend logout calls `queryClient.clear()` so shared devices never show prior store prices (pinned in Task 1, Task 5 & Task 6).
3. **Real-world messy uploads (2-file, short history, partial errors, date drift, `.xls`):** 2-file uploads without File 3 run cleanly with synthesized defaults; `< 1` complete month falls back to daily sales rate; 3/50 bad rows keep 47 valid SKUs `ready` + warnings; 4-day stock-date drift activates with warning + `inventory_confirmed=False`; `.xls` returns friendly 422 (pinned in Task 2, Task 3 & Task 9).
4. **Strict expired-trial paywall (`402`):** Expired stores still read dashboard/inventory/forecast and view/export previously confirmed orders (`200`), while upload, optimize, create order, SKU override edits, new Zalo copy, and Copilot are blocked (`402`) (pinned in Task 1, Task 3, Task 5, Task 8 & Task 9).
5. **Copilot intent accuracy & Unicode Vietnamese PDF/Zalo:** All 3 suggested grocery prompts route accurately with zero banned jargon, and PDF exports embed a real Unicode Vietnamese font without broken diacritics (pinned in Task 5 & Task 10).

---

## File Structure Map

```text
retailpilot_ai/
├── requirements-api.txt                # API-specific Python deps (FastAPI, SQLAlchemy, PyJWT, ReportLab, etc.)
├── api/
│   ├── __init__.py
│   ├── config.py                       # Settings from env (DATABASE_URL, JWT_SECRET, ADMIN_API_KEY, VIETQR_*, LLM_*)
│   ├── db.py                           # SQLAlchemy engine, SessionLocal, Base, init_db()
│   ├── models.py                       # User, Store, StoreSkuOverride, Subscription, DatasetUpload, AnalysisSnapshot, PurchaseOrder
│   ├── schemas.py                      # Pydantic v2 request/response DTOs
│   ├── auth.py                         # Password hashing, JWT cookie/header auth, get_current_store, require_active_subscription, require_admin_key
│   ├── main.py                         # FastAPI app factory, CORS, /api/v1 routers, optional static web/dist mount
│   ├── routers/
│   │   ├── auth.py                     # /auth/register, /auth/login, /auth/logout, /auth/me
│   │   ├── store.py                    # /store, /store/sku-overrides, /subscription, /subscription/upgrade-request, /pricing
│   │   ├── admin.py                    # /admin/subscriptions/{store_id}/activate, /admin/users/{user_id}/reset-password
│   │   ├── datasets.py                 # /datasets/activate-demo, /inspect-headers, /upload, /datasets, /templates/{kind}
│   │   ├── dashboard.py                # /dashboard/summary, /inventory, /forecast
│   │   ├── orders.py                   # /orders/optimize, /orders, /orders/{id}, /export/excel, /export/pdf, /zalo-text
│   │   └── copilot.py                  # /copilot/ask
│   └── services/
│       ├── demo_seed.py                # Deterministic "Tiệm tạp hóa Lan Anh" 3-file generator run through real src/
│       ├── pos_adapters.py             # KiotViet/Sapo/iPOS header inspection, alias normalization, custom column mapping
│       ├── engine_adapter.py           # Runs src/* safely (2/3 files, partial validity, date drift, short-history fallback, 7/14/30 scaling)
│       ├── pdf_export.py               # Unicode Vietnamese PDF order slip generator (ReportLab + embedded TTF)
│       └── copilot_service.py          # Plain-Vietnamese grocery NLU + src/ math runner + optional platform Cloud LLM narration
├── tests_api/
│   ├── conftest.py                     # Isolated temp SQLite DB & TestClient fixtures
│   ├── test_auth_and_tenancy.py        # Task 1 tests
│   ├── test_engine_adapter.py          # Task 2 tests
│   ├── test_datasets_api.py            # Task 3 tests
│   ├── test_dashboard_api.py           # Task 4 tests
│   └── test_orders_and_copilot.py      # Task 5 tests
└── web/
    ├── package.json / vite.config.ts / tsconfig.json / index.html
    ├── public/manifest.webmanifest + icons/icon-192.svg + icons/icon-512.svg + sw.js
    └── src/
        ├── main.tsx / App.tsx / index.css
        ├── lib/api.ts                  # Typed fetch wrapper, 402 paywall event emitter, formatters
        ├── lib/auth.tsx                # AuthProvider + logout queryClient.clear()
        ├── lib/workspace.tsx           # Shared horizonDays (7|14|30), selectedOrderSkus, draftBudget state
        ├── components/                 # AppShell.tsx, HeroBand.tsx, DemoBanner.tsx, PaywallModal.tsx, CopilotDrawer.tsx, ColumnMapperModal.tsx
        ├── pages/                      # LandingPage.tsx, PricingPage.tsx, AuthPage.tsx, HomePage.tsx, OrdersPage.tsx, InventoryPage.tsx, ForecastPage.tsx, AccountPage.tsx
        └── __tests__/                  # Vitest unit/component tests (Tasks 6-9) + e2e Playwright script (Task 10)
```

---

### Task 1: Backend Foundation, Models, Auth, Tenancy & Admin Guards

**Files:**
- Create: `retailpilot_ai/requirements-api.txt`
- Create: `retailpilot_ai/api/__init__.py`
- Create: `retailpilot_ai/api/config.py`
- Create: `retailpilot_ai/api/db.py`
- Create: `retailpilot_ai/api/models.py`
- Create: `retailpilot_ai/api/schemas.py`
- Create: `retailpilot_ai/api/auth.py`
- Create: `retailpilot_ai/api/routers/__init__.py`
- Create: `retailpilot_ai/api/routers/auth.py`
- Create: `retailpilot_ai/api/routers/store.py`
- Create: `retailpilot_ai/api/routers/admin.py`
- Create: `retailpilot_ai/api/main.py`
- Test: `retailpilot_ai/tests_api/conftest.py`
- Test: `retailpilot_ai/tests_api/test_auth_and_tenancy.py`

**Interfaces:**
- Consumes: Environment variables (`DATABASE_URL`, `JWT_SECRET`, `ADMIN_API_KEY`, `STORAGE_DIR`, `VIETQR_BANK_NAME`, `VIETQR_ACCOUNT_NO`, `VIETQR_ACCOUNT_NAME`, `PRICE_MONTHLY_VND`, `PRICE_YEARLY_VND`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`).
- Produces:
  - `api.main.create_app(settings: Settings | None = None) -> FastAPI`
  - `api.db.get_db() -> Generator[Session, None, None]`
  - `api.models`: `User`, `Store`, `StoreSkuOverride`, `Subscription`, `DatasetUpload`, `AnalysisSnapshot`, `PurchaseOrder`
  - `api.auth.get_current_user`, `api.auth.get_current_store`, `api.auth.require_active_subscription` (raises `HTTPException(402)` when effective status is `"expired"`), `api.auth.require_admin_key` (constant-time compare `X-Admin-Key`, raises `403`)
  - Endpoints: `POST /api/v1/auth/{register,login,logout}`, `GET /api/v1/auth/me`, `GET/PATCH /api/v1/store`, `GET /api/v1/subscription`, `POST /api/v1/subscription/upgrade-request`, `GET /api/v1/pricing`, `POST /api/v1/admin/subscriptions/{store_id}/activate`, `POST /api/v1/admin/users/{user_id}/reset-password`

- [ ] **Step 1: Create `requirements-api.txt` and install missing API packages**

Pin: `fastapi>=0.115.0`, `pydantic>=2.9.0`, `sqlalchemy>=2.0.35`, `pyjwt>=2.9.0`, `passlib[bcrypt]>=1.7.4` (or `bcrypt>=4.2.0`), `python-multipart>=0.0.12`, `httpx>=0.27.0`, `reportlab>=4.2.0`.
Run: `$env:PYTHONDONTWRITEBYTECODE="1"; pip install -r retailpilot_ai/requirements-api.txt`
Expected: Packages install cleanly and `python -c "import fastapi, sqlalchemy, jwt, reportlab"` exits `0`.

- [ ] **Step 2: Write the failing auth, tenancy, paywall & admin tests in `tests_api/conftest.py` and `tests_api/test_auth_and_tenancy.py`**

```python
def test_register_creates_trial_store_and_demo_mode(client):
    r = client.post("/api/v1/auth/register", json={
        "identifier": "0901234567", "password": "Password123!",
        "full_name": "Chị Lan", "store_name": "Tiệm tạp hóa Lan Anh", "business_type": "grocery",
    })
    assert r.status_code == 201
    body = r.json()
    assert body["store"]["is_demo_mode"] is True
    assert body["store"]["default_horizon_days"] == 7
    assert body["subscription"]["status"] == "trialing"

def test_cross_tenant_isolation_and_store_update(client, auth_headers_factory):
    h1 = auth_headers_factory("0901111111", "Tiệm A")
    h2 = auth_headers_factory("0902222222", "Tiệm B")
    client.patch("/api/v1/store", headers=h1, json={"default_budget_vnd": 9_000_000, "ai_cloud_enabled": True})
    s2 = client.get("/api/v1/store", headers=h2).json()
    assert s2["name"] == "Tiệm B"
    assert s2["default_budget_vnd"] != 9_000_000
    assert s2["ai_cloud_enabled"] is False
    assert s2["ai_mask_cost"] is True

def test_expired_trial_returns_402_and_admin_can_activate_and_reset_password(client, db_session, auth_headers_factory):
    h1 = auth_headers_factory("0903333333", "Tiệm Hết Hạn")
    me = client.get("/api/v1/auth/me", headers=h1).json()
    # Force trial_ends_at into the past via db_session, assert GET /subscription reports status=="expired"
    # Assert POST /api/v1/admin/subscriptions/{store_id}/activate without key -> 403, with X-Admin-Key -> 200 status=="active"
    # Assert POST /api/v1/admin/users/{user_id}/reset-password allows login with new temp password
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_auth_and_tenancy.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'api'`).

- [ ] **Step 4: Implement `api/config.py`, `api/db.py`, `api/models.py`, `api/schemas.py`, `api/auth.py`, routers (`auth`, `store`, `admin`), and `api/main.py`**

Implement exact tables from Spec §8.2 (`User`, `Store`, `StoreSkuOverride`, `Subscription`, `DatasetUpload`, `AnalysisSnapshot`, `PurchaseOrder`).
Key pinned behaviors:
- `POST /auth/register` normalizes `identifier` (`.strip().lower()`), hashes password with `bcrypt`, creates `Store(default_budget_vnd=6_000_000, default_horizon_days=7, is_demo_mode=True, ai_cloud_enabled=False, ai_mask_cost=True)` and `Subscription(plan_code="trial", status="trialing", trial_ends_at=utcnow + 14 days)`.
- Auth supports both `Authorization: Bearer <token>` and HttpOnly cookie `rp_session`.
- `effective_subscription_status(sub)` computes `"expired"` automatically when `sub.status == "trialing"` and `sub.trial_ends_at < utcnow()`.
- `GET /api/v1/pricing` returns plan definitions + env-configured VietQR bank info (`PRICE_MONTHLY_VND` default `199000`, `PRICE_YEARLY_VND` default `1990000`).
- `require_admin_key` checks `X-Admin-Key` via `hmac.compare_digest` (rejects with `403` if empty or mismatched).

- [ ] **Step 5: Run new API tests and all 71 existing tests**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_auth_and_tenancy.py tests`
Expected: All tests in `test_auth_and_tenancy.py` PASS and `71 passed` in `tests/`.

---

### Task 2: Core Engine Adapter & Grocery Demo Seed (`api/services/engine_adapter.py`, `demo_seed.py`)

**Files:**
- Create: `retailpilot_ai/api/services/__init__.py`
- Create: `retailpilot_ai/api/services/demo_seed.py`
- Create: `retailpilot_ai/api/services/engine_adapter.py`
- Test: `retailpilot_ai/tests_api/test_engine_adapter.py`

**Interfaces:**
- Consumes: `src.cleaner.ingest_files`, `src.planning_inputs.{read_planning_file, reconcile_planning_inputs, stock_matches_sales_cutoff}`, `src.analytics.{build_monthly_summary, build_sku_summary, detect_anomalies, build_overview_stats}`, `src.forecasting.{run_forecasting_pipeline, get_demand_map}`, `src.simulator.build_sku_items`, `src.optimizer.SkuInputItem`.
- Produces:
  - `demo_seed.build_grocery_demo_files() -> dict[str, tuple[str, bytes]]` (returns `"sales"`, `"stock"`, `"terms"` Excel tuples for `"Tiệm tạp hóa Lan Anh"` with `>= 8` grocery SKUs across 4+ complete months + 3 suppliers: `NPP Ánh Dương`, `NPP Sữa Minh`, `Đại lý Nước 24h`, including overstock items `Bột giặt Omo 800g` and `Bia Tiger thùng`).
  - `engine_adapter.run_upload_analysis(sales_file: tuple[str, bytes], stock_file: tuple[str, bytes], terms_file: tuple[str, bytes] | None, declared_branch: str = "", declared_date: str | None = None) -> AnalysisBundle`
  - `engine_adapter.scale_horizon_items(snapshot: dict, horizon_days: int, risk_level: str = "expected", sku_overrides: dict[str, dict] | None = None) -> tuple[list[SkuInputItem], dict[str, dict]]` (second return value maps `sku -> {supplier, reason, days_of_cover, capital_vnd, monthly_demand, scaled_demand}`).

- [ ] **Step 1: Write the failing engine adapter & demo seed tests in `tests_api/test_engine_adapter.py`**

```python
def test_grocery_demo_seed_runs_through_real_src_pipeline():
    files = build_grocery_demo_files()
    bundle = run_upload_analysis(files["sales"], files["stock"], files["terms"])
    assert bundle.status == "ready"
    assert len(bundle.ready_skus) >= 8
    assert bundle.short_history_fallback is False
    items_7d, meta = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    suppliers = {m["supplier"] for m in meta.values()}
    assert {"NPP Ánh Dương", "NPP Sữa Minh", "Đại lý Nước 24h"}.issubset(suppliers)

def test_two_file_upload_without_terms_synthesizes_defaults():
    files = build_grocery_demo_files()
    bundle = run_upload_analysis(files["sales"], files["stock"], terms_file=None)
    assert bundle.status == "ready"
    assert bundle.has_terms_file is False
    assert bundle.purchase_terms_confirmed is False
    items, meta = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    assert len(items) >= 8
    assert all(m["supplier"] == "Nhà cung cấp chung" for m in meta.values())

def test_short_history_under_one_month_uses_daily_rate_fallback():
    # Build 14-day sales xlsx + matching stock xlsx
    bundle = run_upload_analysis(short_sales, short_stock, terms_file=None)
    assert bundle.status == "ready"
    assert bundle.short_history_fallback is True
    items_7d, _ = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    assert any(it.base_demand > 0 for it in items_7d)

def test_partial_bad_rows_and_stock_date_drift_keep_valid_skus_ready():
    # Stock file with 2 mismatched-unit rows + stock_date 4 days after sales_through
    bundle = run_upload_analysis(sales, drifted_partial_stock, terms_file=None)
    assert bundle.status == "ready"
    assert bundle.inventory_confirmed is False
    assert len(bundle.warnings) >= 1
    assert len(bundle.reconciliation_issues) >= 2
    assert len(bundle.ready_skus) >= 6

def test_real_kiotviet_demo_three_files_succeeds():
    # Loads outputs/retailpilot-kiotviet-demo-chuan/01_*, 02_*, 03_*
    assert bundle.status == "ready"
    assert len(bundle.ready_skus) > 500
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_engine_adapter.py`
Expected: FAIL (`ModuleNotFoundError: No module named 'api.services.demo_seed'`).

- [ ] **Step 3: Implement `api/services/demo_seed.py` and `api/services/engine_adapter.py`**

Key pinned algorithm rules in `engine_adapter.py`:
- Accept `risk_level` in `{"conservative", "expected", "optimistic"}` (map `"balanced"` alias → `"expected"`).
- When `terms_file is None`, synthesize `matched_terms[sku] = {"price": ref_cost, "pack": 1, "minimum": 1, "supplier": ""}` from `sku_summary` (`avg_unit_cost` fallback `0.75 * avg_unit_price` if missing) and set `purchase_terms_confirmed = False`.
- When `stock_date` drifts `> 1` day past `sales_through`, retain matched `stock_values` directly from `PlanningFile.records` instead of zeroing them out, set `inventory_confirmed = False`, and append plain-Vietnamese warning `"Ngày chốt tồn lệch {days} ngày so với ngày bán gần nhất — bạn nhớ kiểm tra lại số tồn thực tế."`.
- For short-history datasets (`len(fc_res.complete_months) == 0` or empty `fc_res.sku_forecasts_df`), set `short_history_fallback = True` and compute `monthly_demand = (qty_sold / max(active_days, 1)) * 30.0`.
- `scale_horizon_items` scales `monthly_demand` by `horizon_days / 30.0` (rounded with `math.ceil` for positive demand so small weekly velocities don't vanish to 0) across **all `ready_skus`** (Tier A ML + Tier B/C baseline), applies `sku_overrides` (`supplier_name`, `purchase_unit_cost`, `pack_size`, `minimum_order_qty`), and computes plain-Vietnamese `reason` (*"Còn X [đvt], hết trong Y ngày"*, *"Bán chạy gần đây"*) + `days_of_cover` + `capital_vnd = opening_stock * cost`.

- [ ] **Step 4: Run tests to verify they pass (plus 71 core tests)**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_engine_adapter.py tests`
Expected: All adapter tests PASS and `71 passed` in `tests/`.

---

### Task 3: POS Column Adapters, Header Inspection & Upload API

**Files:**
- Create: `retailpilot_ai/api/services/pos_adapters.py`
- Create: `retailpilot_ai/api/routers/datasets.py`
- Modify: `retailpilot_ai/api/main.py` (register `datasets` router)
- Modify: `retailpilot_ai/api/routers/auth.py` (trigger automatic demo seed snapshot on `/auth/register`)
- Test: `retailpilot_ai/tests_api/test_datasets_api.py`

**Interfaces:**
- Consumes: `engine_adapter.run_upload_analysis`, `demo_seed.build_grocery_demo_files`, `src.cleaner.{export_customer_template_bytes, export_inventory_template_bytes}`, `api.auth.{get_current_store, require_active_subscription}`.
- Produces:
  - `pos_adapters.inspect_file_headers(filename: str, content: bytes, kind: Literal["sales", "stock", "terms"], pos_source: str, saved_mapping: dict | None = None) -> HeaderInspectResult`
  - `pos_adapters.normalize_pos_file(filename: str, content: bytes, kind: Literal["sales", "stock", "terms"], pos_source: str, column_mapping: dict[str, str] | None = None) -> tuple[str, bytes]`
  - Endpoints: `POST /api/v1/datasets/activate-demo`, `POST /api/v1/datasets/inspect-headers`, `POST /api/v1/datasets/upload` (gated `402`), `GET /api/v1/datasets`, `GET /api/v1/datasets/templates/{kind}` (`sales` | `stock` | `terms`).

- [ ] **Step 1: Write the failing upload, POS adapter & `.xls` tests in `tests_api/test_datasets_api.py`**

```python
def test_register_auto_seeds_demo_upload_and_snapshot(client, auth_headers_factory):
    h = auth_headers_factory("0911000001", "Tiệm Demo")
    r = client.get("/api/v1/datasets", headers=h)
    assert r.status_code == 200
    assert r.json()[0]["is_demo"] is True
    assert r.json()[0]["status"] == "ready"

def test_reject_legacy_xls_with_friendly_422(client, auth_headers_factory):
    h = auth_headers_factory("0911000002", "Tiệm XLS")
    r = client.post("/api/v1/datasets/inspect-headers", headers=h,
        data={"kind": "sales", "pos_source": "kiotviet"},
        files={"file": ("hoadon.xls", b"dummy", "application/vnd.ms-excel")})
    assert r.status_code == 422
    assert ".xlsx" in r.json()["detail"]

def test_sapo_headers_and_custom_column_mapping_upload(client, auth_headers_factory):
    # 1) Sapo-styled columns auto-normalize without manual mapping
    # 2) Unknown custom headers flagged by inspect-headers (missing_fields non-empty),
    #    then POST /datasets/upload with column_mappings_json succeeds -> is_demo_mode becomes False
    #    and mapping is persisted on store.column_mappings_json

def test_expired_store_gets_402_on_upload(client, db_session, auth_headers_factory):
    # Expire trial, attempt POST /api/v1/datasets/upload -> assert 402
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_datasets_api.py`
Expected: FAIL.

- [ ] **Step 3: Implement `api/services/pos_adapters.py`, `api/routers/datasets.py`, wire into `main.py` & auto-demo on register**

Key pinned behaviors:
- Validate file extension `.xlsx` / `.csv` (`.xls` → `422` with `"Định dạng .xls cũ chưa được hỗ trợ. Hãy mở file bằng Excel → Lưu dưới dạng .xlsx rồi tải lại."`) and size `<= 20 * 1024 * 1024` bytes (`413`).
- `pos_adapters.py` includes header alias dictionaries for `kiotviet`, `sapo`, `ipos`, `excel` across `sales`, `stock`, `terms`; when `column_mapping` is provided, renames DataFrame columns to canonical KiotViet/src headers and emits normalized `.xlsx` bytes in-memory before calling `engine_adapter.run_upload_analysis`.
- Persist uploaded raw files under `<STORAGE_DIR>/<store_id>/<upload_id>/` (using `to_long_path`), save `DatasetUpload` + `AnalysisSnapshot`, update `store.active_upload_id` and `store.is_demo_mode = False` when `status == "ready"`.
- `GET /api/v1/datasets/templates/{kind}` returns downloadable `.xlsx` bytes for `sales`, `stock`, and a clean `terms` template (`Mã hàng`, `ĐVT`, `Giá nhập hiện tại`, `Số ĐVT mỗi kiện`, `SL đặt tối thiểu`, `Nhà cung cấp`, `Thời gian giao (ngày)`).

- [ ] **Step 4: Run dataset tests and verify pass**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_datasets_api.py tests`
Expected: PASS.

---

### Task 4: Dashboard Summary, Inventory & Forecast APIs

**Files:**
- Create: `retailpilot_ai/api/routers/dashboard.py`
- Modify: `retailpilot_ai/api/main.py` (register `dashboard` router)
- Test: `retailpilot_ai/tests_api/test_dashboard_api.py`

**Interfaces:**
- Consumes: `AnalysisSnapshot`, `StoreSkuOverride`, `engine_adapter.scale_horizon_items`, `src.optimizer.{ScenarioParams, solve_ortools_mip}`, `api.auth.get_current_store`.
- Produces:
  - `GET /api/v1/dashboard/summary?horizon_days=7` -> `{ store_name, owner_name, is_demo_mode, horizon_days, budget_vnd, spend_needed_vnd, low_stock_count, overstock_count, overstock_capital_vnd, projected_revenue_vnd, top_reorder_items, overstock_items, warnings, short_history_fallback }`
  - `GET /api/v1/inventory?horizon_days=7&status=all|low|overstock|healthy&q=&supplier=` -> `{ counts: {all, low, overstock, healthy}, suppliers: list[str], items: list[InventoryItemOut] }`
  - `GET /api/v1/forecast?horizon_days=7` -> `{ horizon_days, projected_revenue_vnd, projected_units, chart_points, fast_movers, slowing_items, reliability: { complete_months, method_label, note, short_history_fallback } }`

- [ ] **Step 1: Write the failing dashboard, inventory & forecast API tests in `tests_api/test_dashboard_api.py`**

```python
BANNED_JARGON = ("OR-Tools", "MIP", "Safe Greedy", "WAPE", "MAPE", "PurchaseContext", "ở sidebar")

def test_dashboard_and_forecast_scale_across_7_14_30_days(client, auth_headers_factory):
    h = auth_headers_factory("0922000001", "Tiệm Horizon")
    d7 = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=h).json()
    d30 = client.get("/api/v1/dashboard/summary?horizon_days=30", headers=h).json()
    assert d7["horizon_days"] == 7 and d30["horizon_days"] == 30
    assert d30["projected_revenue_vnd"] > d7["projected_revenue_vnd"] * 3.0
    assert d7["low_stock_count"] >= 1
    assert d7["overstock_count"] >= 1
    assert not any(term in str(d7) for term in BANNED_JARGON)

def test_inventory_status_filters_and_expired_read_allowed(client, db_session, auth_headers_factory):
    h = auth_headers_factory("0922000002", "Tiệm Kho")
    inv_all = client.get("/api/v1/inventory?horizon_days=7&status=all", headers=h).json()
    inv_over = client.get("/api/v1/inventory?horizon_days=7&status=overstock", headers=h).json()
    assert inv_over["counts"]["overstock"] == len(inv_over["items"]) >= 1
    # Expire trial, confirm GET /dashboard/summary, /inventory, /forecast still return 200
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_dashboard_api.py`
Expected: FAIL (`404`).

- [ ] **Step 3: Implement `api/routers/dashboard.py` and register in `api/main.py`**

Pin exact status bucket thresholds from Spec §7.3:
- `low`: `days_of_cover < 5` (and positive daily velocity)
- `overstock`: `days_of_cover > 45` (and `opening_stock > 0`)
- `healthy`: all others
Ensure every user-facing label in `reliability` and `warnings` uses plain Vietnamese (no banned terms).

- [ ] **Step 4: Run tests to verify they pass**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_dashboard_api.py`
Expected: PASS.

---

### Task 5: 2-Step Order Builder, Exports (Zalo / Excel / PDF) & Grocery AI Copilot

**Files:**
- Create: `retailpilot_ai/api/services/pdf_export.py`
- Create: `retailpilot_ai/api/services/copilot_service.py`
- Create: `retailpilot_ai/api/routers/orders.py`
- Create: `retailpilot_ai/api/routers/copilot.py`
- Modify: `retailpilot_ai/api/routers/store.py` (add `PATCH /api/v1/store/sku-overrides`)
- Modify: `retailpilot_ai/api/main.py` (register `orders` and `copilot` routers)
- Test: `retailpilot_ai/tests_api/test_orders_and_copilot.py`

**Interfaces:**
- Consumes: `engine_adapter.scale_horizon_items`, `src.optimizer.{ScenarioParams, solve_ortools_mip, evaluate_manual_plan}`, `src.simulator.{compute_approval_stamp, export_order_excel_bytes, build_audit_payload}`, `src.copilot.{LLMConfig, call_llm_api}`, `api.auth.{get_current_store, require_active_subscription}`.
- Produces:
  - `POST /api/v1/orders/optimize` (gated `402`): input `{ horizon_days: 7|14|30, preset_mode: "saving"|"balanced"|"strong"|"custom", budget_vnd?: number, risk_level?: "conservative"|"expected"|"optimistic", manual_overrides?: dict[str, int], supplier_overrides?: dict[str, str] }` -> `{ horizon_days, preset_mode, effective_budget_vnd, presets: {saving, balanced, strong}, total_cost_vnd, remaining_budget_vnd, item_count, items, supplier_groups, warnings }`
  - `PATCH /api/v1/store/sku-overrides` (gated `402`): upserts `StoreSkuOverride` entries for supplier/cost/pack edits
  - `POST /api/v1/orders` (gated `402`): confirms & persists `PurchaseOrder` with `approval_stamp` + `audit_payload_json`
  - `GET /api/v1/orders`, `GET /api/v1/orders/{order_id}`, `GET /api/v1/orders/{order_id}/export/{excel|pdf}`, `GET /api/v1/orders/{order_id}/zalo-text` (tenant-scoped `404`; allowed even when expired for previously confirmed orders)
  - `POST /api/v1/copilot/ask` (gated `402`): input `{ question: str, horizon_days: 7|14|30, current_budget_vnd?: number }` -> `{ intent, answer_text, highlights, action?: { type: "apply_budget", budget_vnd: number, horizon_days: number, label: str }, used_cloud_llm: bool }`

- [ ] **Step 1: Write the failing order builder, export, paywall, tenancy & Copilot tests in `tests_api/test_orders_and_copilot.py`**

```python
def test_strong_preset_orders_strictly_more_units_than_balanced(client, auth_headers_factory):
    h = auth_headers_factory("0933000001", "Tiệm Đơn")
    bal = client.post("/api/v1/orders/optimize", headers=h, json={"horizon_days": 7, "preset_mode": "balanced"}).json()
    strong = client.post("/api/v1/orders/optimize", headers=h, json={"horizon_days": 7, "preset_mode": "strong"}).json()
    assert sum(i["order_qty"] for i in strong["items"]) > sum(i["order_qty"] for i in bal["items"])
    assert len(bal["supplier_groups"]) >= 2

def test_manual_override_on_overstock_sku_warns_gently_and_allows_confirm_and_exports(client, auth_headers_factory):
    h = auth_headers_factory("0933000002", "Tiệm Xuất")
    # Optimize with manual_overrides adding 2 units of overstock SKU -> verify gentle Vietnamese warning
    # POST /orders -> confirm -> GET /orders/{id}/zalo-text (grouped by supplier)
    # GET /orders/{id}/export/excel (valid zip/xlsx magic bytes PK\x03\x04)
    # GET /orders/{id}/export/pdf (valid %PDF header + size > 1500 bytes)

def test_cross_tenant_order_access_404_and_expired_paywall_boundary(client, db_session, auth_headers_factory):
    # Store 1 creates order -> Store 2 GET /orders/{id} and /export/excel -> 404
    # Expire Store 1 -> GET /orders/{id}, /zalo-text, /export/excel, /export/pdf still 200
    # Expired Store 1 -> POST /orders/optimize, POST /orders, PATCH /store/sku-overrides, POST /copilot/ask -> all 402

def test_copilot_three_suggested_prompts_accurate_and_jargon_free(client, auth_headers_factory):
    h = auth_headers_factory("0933000003", "Tiệm AI")
    r1 = client.post("/api/v1/copilot/ask", headers=h, json={"question": "Nếu tuần này chỉ có 4 triệu thì nhập gì?", "horizon_days": 7}).json()
    assert r1["action"]["type"] == "apply_budget" and r1["action"]["budget_vnd"] == 4_000_000
    r2 = client.post("/api/v1/copilot/ask", headers=h, json={"question": "Món nào đang ôm vốn nhiều nhất?", "horizon_days": 7}).json()
    assert "Omo" in r2["answer_text"] or "Tiger" in r2["answer_text"]
    r3 = client.post("/api/v1/copilot/ask", headers=h, json={"question": "Vì sao khuyên nhập nhiều mặt hàng đứng đầu?", "horizon_days": 7}).json()
    assert len(r3["answer_text"]) > 20
    for resp in (r1, r2, r3):
        for banned in ("OR-Tools", "MIP", "Safe Greedy", "WAPE", "MAPE", "PurchaseContext", "sidebar"):
            assert banned.lower() not in resp["answer_text"].lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api/test_orders_and_copilot.py`
Expected: FAIL.

- [ ] **Step 3: Implement `pdf_export.py`, `copilot_service.py`, `routers/orders.py`, `routers/copilot.py`, and `PATCH /store/sku-overrides`**

Key pinned rules:
- **Presets:** First run an unconstrained `solve_ortools_mip(..., budget=1e12, time_limit_ms=1500)` on `horizon_days` items to compute `recommended_spend`. Then set:
  - `saving`: `budget = round(0.70 * recommended_spend, -3)`, `demand_delta = 0.0`
  - `balanced`: `budget = recommended_spend`, `demand_delta = 0.0`
  - `strong`: `budget = round(1.30 * recommended_spend, -3)`, `demand_delta = +0.25`
  - `custom`: `budget = req.budget_vnd`, `demand_delta = 0.0`
- **PDF Unicode:** Register a true Unicode Vietnamese TTF font in ReportLab (locate Windows `C:\Windows\Fonts\segoeui.ttf`/`segoeuib.ttf` or `arial.ttf`/`arialbd.ttf`, with Linux `DejaVuSans.ttf` fallback — never Helvetica which garbles Vietnamese diacritics).
- **Zalo text format:** Clean bulleted Vietnamese message per supplier: `ĐƠN NHẬP HÀNG — {store_name} ({date_str}, dự kiến {horizon_days} ngày)` + `Nhà cung cấp: {supplier}` + `- {product_name}: {qty} {unit} ({subtotal}đ)` + `Tổng tạm tính: {group_total}đ`.
- **Copilot service:** Parse Vietnamese currency expressions flexibly (`4 triệu`, `4tr`, `4,5tr`, `4.000.000đ` without requiring `"vốn"`/`"ngân sách"` prefix), route overstock (`ôm vốn`, `tồn nhiều`, `bán chậm`), top-item rationale (`vì sao`, `tại sao`, `đứng đầu`), and general summary intents directly against `scale_horizon_items` + `solve_ortools_mip`; optional platform Cloud LLM narration runs only if `settings.llm_api_key` and `store.ai_cloud_enabled` are both true, stripping cost figures when `store.ai_mask_cost` is true.

- [ ] **Step 4: Run all backend tests (new `tests_api/` + all 71 existing `tests/`)**

Run: `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests_api tests`
Expected: 100% PASS across `tests_api/` and `71 passed` in `tests/`.

---

### Task 6: Frontend Scaffold, Direction C Theme, PWA, Auth & Public Pages

**Files:**
- Create: `retailpilot_ai/web/package.json`, `vite.config.ts`, `tsconfig.json`, `index.html`
- Create: `retailpilot_ai/web/public/manifest.webmanifest`, `public/sw.js`, `public/icons/icon-192.svg`, `public/icons/icon-512.svg`
- Create: `retailpilot_ai/web/src/index.css`, `main.tsx`, `App.tsx`
- Create: `retailpilot_ai/web/src/lib/api.ts`, `lib/auth.tsx`, `lib/workspace.tsx`
- Create: `retailpilot_ai/web/src/components/AppShell.tsx`, `components/DemoBanner.tsx`, `components/PaywallModal.tsx`
- Create: `retailpilot_ai/web/src/pages/LandingPage.tsx`, `pages/PricingPage.tsx`, `pages/AuthPage.tsx`
- Modify: `retailpilot_ai/api/main.py` (serve `web/dist` if built + SPA fallback for non-`/api` routes)
- Test: `retailpilot_ai/web/src/__tests__/auth-and-shell.test.tsx`

**Interfaces:**
- Consumes: `/api/v1/auth/*`, `/api/v1/store`, `/api/v1/subscription`, `/api/v1/pricing`.
- Produces:
  - `apiRequest<T>(path, opts)` (emits `paywall` event on HTTP `402` and formats VND via `formatVnd(n)`)
  - `useAuth()` (`user`, `store`, `subscription`, `login`, `register`, `logout` calling `queryClient.clear()`, `refreshMe`)
  - `useWorkspace()` (`horizonDays: 7|14|30`, `setHorizonDays`, `preselectedSkus`, `setPreselectedSkus`, `draftBudgetVnd`, `setDraftBudgetVnd`, `copilotOpen`, `setCopilotOpen`)
  - `AppShell` wrapping `/app/*` routes with exact 5-tab mobile bottom nav + desktop 60px top nav + DemoBanner + PaywallModal + floating `"Hỏi trợ lý AI"` trigger.

- [ ] **Step 1: Initialize `retailpilot_ai/web/` with Vite + React 19 + TypeScript + Tailwind v4 + Vitest + Testing Library**

Install deps: `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `lucide-react`, `recharts`, and dev deps `vite`, `@vitejs/plugin-react`, `tailwindcss`, `@tailwindcss/vite`, `typescript`, `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`.
Run: `cd retailpilot_ai/web; npm install`
Expected: Installs cleanly with 0 errors.

- [ ] **Step 2: Write the failing auth, logout cache-wipe & 402 paywall tests in `web/src/__tests__/auth-and-shell.test.tsx`**

```tsx
test("logout clears TanStack Query cache completely", async () => {
  // Seed queryClient with ['dashboard'] cost data, trigger logout()
  // Assert queryClient.getQueryData(['dashboard']) === undefined
});

test("HTTP 402 triggers PaywallModal with VietQR upgrade CTA", async () => {
  // Mock fetch returning 402, render AppShell, invoke apiRequest -> expect VietQR modal visible
});

test("AppShell renders exact 5 navigation tabs and DemoBanner when is_demo_mode is true", () => {
  // Assert Trang chủ, Nhập hàng, Tồn kho, Dự báo, Tài khoản + "Đang xem dữ liệu mẫu" banner
});
```

- [ ] **Step 3: Run Vitest to verify it fails**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/auth-and-shell.test.tsx`
Expected: FAIL.

- [ ] **Step 4: Implement Direction C design tokens (`index.css`), PWA shell (`manifest.webmanifest`, `sw.js` caching static shell only), `api.ts`, `auth.tsx`, `workspace.tsx`, `AppShell.tsx`, `DemoBanner.tsx`, `PaywallModal.tsx`, `LandingPage.tsx`, `PricingPage.tsx`, `AuthPage.tsx`, and `App.tsx`**

Pin Direction C rules strictly: solid `#0F7B4F` hero blocks, `#F3F7F4` canvas, `16px` cards, `Be Vietnam Pro` Google font link in `index.html`, `tabular-nums`, `lucide-react` `strokeWidth={1.5}`, zero gradients/glows/emojis/uppercase-tracked labels. Login screen includes support line *"Quên mật khẩu? Nhắn Zalo/Hotline hỗ trợ để đặt lại"*.

- [ ] **Step 5: Run Vitest + TypeScript check**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/auth-and-shell.test.tsx; npx tsc --noEmit`
Expected: All tests PASS and 0 TypeScript errors.

---

### Task 7: Tab 1 (Trang chủ), Tab 3 (Tồn kho) & Tab 4 (Dự báo bán hàng)

**Files:**
- Create: `retailpilot_ai/web/src/components/HorizonSwitcher.tsx`
- Create: `retailpilot_ai/web/src/pages/HomePage.tsx`
- Create: `retailpilot_ai/web/src/pages/InventoryPage.tsx`
- Create: `retailpilot_ai/web/src/pages/ForecastPage.tsx`
- Modify: `retailpilot_ai/web/src/App.tsx` (mount routes `/app`, `/app/inventory`, `/app/forecast`)
- Test: `retailpilot_ai/web/src/__tests__/core-tabs.test.tsx`

**Interfaces:**
- Consumes: `GET /api/v1/dashboard/summary`, `GET /api/v1/inventory`, `GET /api/v1/forecast`, `useWorkspace()`, `useAuth()`.
- Produces:
  - `HorizonSwitcher` (`7 ngày | 14 ngày | 30 ngày` pill group syncing `workspace.horizonDays`)
  - `HomePage` (Direction C hero `"Tuần này nên nhập gì?"`, budget progress bar, 3 KPI cards, checkable top reorder list, overstock panel, CTA `"Tạo đơn nhập (N mặt hàng)"` navigating to `/app/orders` with `preselectedSkus`)
  - `InventoryPage` (3 status filter tabs + search + supplier filter + SKU detail drawer + `"+ Thêm vào đơn nhập"` adding SKU to `preselectedSkus` and navigating/toast)
  - `ForecastPage` (synced horizon, revenue/unit KPIs, 1 clean Recharts bar chart `#0F7B4F` vs `#CBD5E1`, fast/slow lists, collapsible reliability panel)

- [ ] **Step 1: Write the failing core-tabs tests in `web/src/__tests__/core-tabs.test.tsx`**

```tsx
test("HomePage renders Direction C hero, toggles items, updates CTA count, and switches 7/14/30 days", async () => {
  // Mock /dashboard/summary; uncheck 1 of 6 items -> CTA reads "Tạo đơn nhập (5 mặt hàng)"
  // Click "14 ngày" -> verifies fetch called with horizon_days=14
});

test("InventoryPage filters by overstock and queues SKU into order builder on click", async () => {
  // Click "Đang ôm vốn", click "+ Thêm vào đơn nhập" -> verifies workspace preselectedSkus includes SKU
});

test("ForecastPage hides technical reliability details inside collapsible disclosure", async () => {
  // Verify summary visible, reliability detail collapsed by default, zero banned jargon on screen
});
```

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/core-tabs.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `HorizonSwitcher.tsx`, `HomePage.tsx`, `InventoryPage.tsx`, `ForecastPage.tsx`, and wire routes in `App.tsx`**

Follow Direction C proportions verified in `style-C.png` (2-column desktop ~65%/35%, 1-column mobile cards with sticky CTA above bottom tab bar, minimum `44px` tap controls).

- [ ] **Step 4: Run Vitest + TypeScript check**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/core-tabs.test.tsx; npx tsc --noEmit`
Expected: PASS and 0 TypeScript errors.

---

### Task 8: Tab 2 — 2-Step Order Builder & Zalo / Excel / PDF Export

**Files:**
- Create: `retailpilot_ai/web/src/pages/OrdersPage.tsx`
- Create: `retailpilot_ai/web/src/components/SupplierSlipCard.tsx`
- Modify: `retailpilot_ai/web/src/App.tsx` (mount `/app/orders`)
- Test: `retailpilot_ai/web/src/__tests__/orders-flow.test.tsx`

**Interfaces:**
- Consumes: `POST /api/v1/orders/optimize`, `PATCH /api/v1/store/sku-overrides`, `POST /api/v1/orders`, `GET /api/v1/orders/{id}/export/{excel|pdf}`, `useWorkspace()`, `useAuth()`.
- Produces:
  - `OrdersPage` implementing the approved 2-step flow:
    - **Step 1:** Progress header `1. Chọn vốn & rà hàng → 2. Gửi nhà cung cấp`, 3 preset buttons (`Tiết kiệm`, `Vừa đủ`, `Bán mạnh`) + inline custom VND input + `HorizonSwitcher` + collapsible risk selector, search/filter chips, item cards with `44px` `− / +` steppers respecting `pack_size`, soft-override warnings, sticky bottom bar + `"Xem phiếu theo nhà cung cấp →"`.
    - **Step 2:** Supplier cards (`SupplierSlipCard`) with inline supplier rename/assign (`PATCH /store/sku-overrides`), 1-tap **"Copy gửi Zalo"** (blocked with PaywallModal if `subscription.status === "expired"`), **"Tải Excel đơn nhập"**, **"In / Tải PDF phiếu nhập"**, and **"Chốt & lưu đơn"** (`POST /orders`).

- [ ] **Step 1: Write the failing 2-step orders flow tests in `web/src/__tests__/orders-flow.test.tsx`**

```tsx
test("Step 1 switches presets (saving/balanced/strong) and steppers increment by pack_size", async () => {
  // Click "Bán mạnh" -> POST /orders/optimize receives preset_mode="strong"
  // Click "+" on pack_size=5 item -> manual_overrides increments by 5
});

test("Step 2 groups by supplier, copies Zalo message, and persists order on confirm", async () => {
  // Advance to Step 2, click "Copy gửi Zalo" -> navigator.clipboard.writeText called with supplier items
  // Click "Chốt & lưu đơn" -> POST /orders called and confirmed state with Excel/PDF links appears
});

test("Expired subscription blocks new optimization and Step 2 Zalo copy with paywall", async () => {
  // Render with subscription.status="expired" -> assert upgrade prompt shown instead of copying
});
```

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/orders-flow.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `SupplierSlipCard.tsx`, `OrdersPage.tsx`, and mount `/app/orders` in `App.tsx`**

- [ ] **Step 4: Run Vitest + TypeScript check**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/orders-flow.test.tsx; npx tsc --noEmit`
Expected: PASS and 0 TypeScript errors.

---

### Task 9: Tab 5 (Tài khoản, POS Upload + Column Mapper, Lịch sử, Gói cước) & Global AI Copilot Drawer

**Files:**
- Create: `retailpilot_ai/web/src/components/ColumnMapperModal.tsx`
- Create: `retailpilot_ai/web/src/components/CopilotDrawer.tsx`
- Create: `retailpilot_ai/web/src/pages/AccountPage.tsx`
- Modify: `retailpilot_ai/web/src/components/AppShell.tsx` (mount `CopilotDrawer` globally)
- Modify: `retailpilot_ai/web/src/App.tsx` (mount `/app/account` and `/app/account/data`)
- Test: `retailpilot_ai/web/src/__tests__/account-and-copilot.test.tsx`

**Interfaces:**
- Consumes: `/api/v1/datasets/*`, `/api/v1/orders`, `/api/v1/store`, `/api/v1/subscription*`, `/api/v1/copilot/ask`, `useAuth()`, `useWorkspace()`.
- Produces:
  - `AccountPage` with 4 clear sections: (1) Nạp dữ liệu POS (`KiotViet`, `Sapo`, `iPOS`, `Excel mẫu`, 3-step export guide, template download buttons, 2 required + 1 optional dropzones, `ColumnMapperModal` when `inspect-headers` reports missing columns, reconciliation warnings, upload history, switch back to demo), (2) Lịch sử đơn nhập đã chốt (view/re-copy Zalo/re-download Excel & PDF even when expired), (3) Cửa hàng & Gói cước (edit name/budget/horizon, VietQR upgrade request), (4) Cài đặt Trợ lý AI (`ai_cloud_enabled`, `ai_mask_cost`).
  - `CopilotDrawer` (right slide-over `420px` on desktop, `75vh` bottom sheet on mobile; 3 starter prompts; action button `"Áp dụng mức vốn này vào đơn nhập"` setting `workspace.draftBudgetVnd` and navigating to `/app/orders`).

- [ ] **Step 1: Write the failing account, column-mapper & Copilot tests in `web/src/__tests__/account-and-copilot.test.tsx`**

```tsx
test("Upload wizard opens ColumnMapperModal when inspect-headers returns missing fields", async () => {
  // Select file -> mocked inspect-headers returns missing ["Mã hàng"] -> modal opens -> submit mapping -> upload called
});

test("CopilotDrawer starter prompt renders plain-Vietnamese answer and applies budget action to /app/orders", async () => {
  // Open drawer, click "Nếu tuần này chỉ có 4 triệu thì nhập gì?", click action button -> navigates to /app/orders with 4_000_000
});

test("Expired store sees saved order history with active re-export buttons while upload shows upgrade banner", async () => {
  // Render AccountPage with expired status -> confirmed order Zalo/Excel buttons enabled, upload disabled with upgrade CTA
});
```

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `cd retailpilot_ai/web; npx vitest run src/__tests__/account-and-copilot.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `ColumnMapperModal.tsx`, `CopilotDrawer.tsx`, `AccountPage.tsx`, and wire into `AppShell.tsx` & `App.tsx`**

- [ ] **Step 4: Run full frontend test suite + production build**

Run: `cd retailpilot_ai/web; npx vitest run; npx tsc --noEmit; npm run build`
Expected: All Vitest tests PASS, 0 TypeScript errors, `web/dist/` builds cleanly.

---

### Task 10: End-to-End Integration, Dual-Viewport Playwright Visual Verification & Unslop Audit

**Files:**
- Create: `retailpilot_ai/scripts/verify_e2e_ui.py` (Playwright Edge verification script saving desktop `1440x900` + mobile `390x844` screenshots to artifact `scratch/verify/`)
- Modify: any `retailpilot_ai/web/src/*` or `retailpilot_ai/api/*` polish defects discovered during visual inspection

**Interfaces:**
- Consumes: Running FastAPI server (`uvicorn api.main:app`) serving built `web/dist/` + live SQLite test DB + real `outputs/retailpilot-kiotviet-demo-chuan/` files.
- Produces: Verified end-to-end screenshots across all public + 5 authenticated screens + 2-step order flow + Copilot drawer on both Desktop (`1440×900`) and Mobile (`390×844`), zero visual/functional regressions.

- [ ] **Step 1: Run complete backend regression (`tests/` + `tests_api/`) and frontend build**

Run:
```powershell
$env:PYTHONDONTWRITEBYTECODE="1"
cd retailpilot_ai
python -m pytest -p no:cacheprovider -q tests tests_api
cd web
npx vitest run
npx tsc --noEmit
npm run build
```
Expected: `71 passed` in `tests/`, 100% pass in `tests_api/`, all Vitest tests pass, clean `web/dist/` build.

- [ ] **Step 2: Run live full-stack Playwright E2E + dual-viewport screenshot verification**

Start `uvicorn api.main:app` against an isolated temp SQLite DB, then run `scripts/verify_e2e_ui.py` using Playwright with `channel="msedge"` at `1440×900` (desktop) and `390×844` (mobile):
- Verify Landing (`/`) & Pricing (`/pricing`)
- Register a new grocery account → land on Demo Home (`/app`) with warm-amber banner
- Switch horizon `7 -> 14 -> 7` days, navigate to `/app/orders`, switch to `Bán mạnh`, advance to Step 2, verify supplier cards + Zalo copy toast + Confirm order + download Excel & PDF
- Open `/app/inventory`, `/app/forecast`, `/app/account` (verify saved order in history + upload real 3-file `outputs/retailpilot-kiotviet-demo-chuan/` transitioning off Demo Mode)
- Open floating `"Hỏi trợ lý AI"` drawer, click `"Nếu tuần này chỉ có 4 triệu thì nhập gì?"`, verify response has zero banned jargon and action button works
- Assert zero console errors, zero horizontal page overflow (`scrollWidth <= clientWidth`), and capture screenshots.

- [ ] **Step 3: Visually inspect captured Desktop & Mobile screenshots via `read_file` against the `unslop` checklist**

Confirm across all screenshots:
- Crisp Vietnamese diacritics in `Be Vietnam Pro`
- Zero gradients, zero glows, zero emojis, zero uppercase tracked labels
- Zero clipped/overlapping text on both `1440×900` and `390×844`
- Mobile floating AI trigger never overlaps sticky primary CTA or bottom 5-tab bar
- Fix any visual defects found, rebuild `web/`, and re-verify affected screenshots.

- [ ] **Step 4: Clean workspace hygiene check**

Verify zero `__pycache__` or `.pytest_cache` directories exist under `retailpilot_ai/`, and re-run `$env:PYTHONDONTWRITEBYTECODE="1"; cd retailpilot_ai; python -m pytest -p no:cacheprovider -q tests tests_api` as the final green verification gate.
Expected: All tests PASS with clean workspace.
