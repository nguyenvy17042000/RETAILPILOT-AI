# RetailPilot AI — KiotViet-First Upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform RetailPilot AI into a closed-loop, KiotViet-only retail decision platform with 3-step KiotViet API onboarding, single-branch sync & quality diagnostics, per-supplier KiotViet Import Excel/ZIP export, and 1-click KiotViet Draft PO (`PNxxxxxx`) push with automatic status reconciliation.

**Architecture:** Preserve `retailpilot_ai/src/`, `retailpilot_ai/app.py`, and internal `DatasetUpload`/`AnalysisSnapshot` pipelines untouched so all Walk-forward ML, OR-Tools MIP, and legacy backend upload tests remain 100% green. Extend `PosConnection` and `PurchaseOrder` via safe additive migrations (`api/db.py::_ensure_columns`), add 4 KiotViet endpoints (`discover`, `demo`, `export/kiotviet-excel`, `push-kiotviet`), and rebuild the frontend data/onboarding/order-export surfaces around KiotViet-only workflows.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 (SQLite/PostgreSQL), openpyxl, zipfile (stdlib), pytest; React 19, TypeScript, Vite, Tailwind CSS v4, TanStack Query, Vitest + React Testing Library.

**Spec:** [2026-11-24-kiotviet-first-upgrade-design.md](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20Nền%20tảng%20hỗ%20trợ%20ra%20quyết%20định%20kinh%20doanh%20ứng%20dụng%20trí%20tuệ%20nhân%20tạo-20261119T140556Z-1-001/retailpilot_ai/docs/superpowers/specs/2026-11-24-kiotviet-first-upgrade-design.md)

## Global Constraints

- Do NOT modify any file under `retailpilot_ai/src/` or `retailpilot_ai/app.py`.
- All DB schema changes MUST be additive via `api/db.py::_ensure_columns` (compatible with both SQLite and PostgreSQL; no Alembic).
- Never break existing passing tests — specifically `POST /api/v1/datasets/activate-demo` MUST keep returning `404`, `POST /api/v1/auth/register` MUST still create an empty store (`active_upload_id=None`, `is_demo_mode=False`), and legacy `use_test_mode=True` sync tests MUST stay green.
- Never log, return, or expose raw KiotViet `client_secret` or access tokens; owner-only (`require_store_owner`) RBAC on all KiotViet config, discover, demo activation, manual sync, and Draft PO push endpoints.
- KiotViet Import Excel format MUST use sheet `MauNhapHang` and exact 6 columns: `["Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Giảm giá"]` (`Giảm giá = 0`), 1 file per supplier (or `.zip` when >= 2 suppliers).
- Plain Vietnamese UI copy throughout (no English technical jargon); follow design tokens (`#0F7B4F`, `#F6F7F6`, `#E3E7E4`, `#111C16`, `#526058`, `tnum` on numeric values).
- Workspace has no Git repository; verify every task by running targeted pytest/vitest + TypeScript checks before moving on.

## Review Focus

1. **Multi-branch isolation & branch switching:** A KiotViet store with 2 branches where an SKU has `onHand=500` in Branch B and `0` in selected Branch A MUST sync `0` (not `500`), filter invoices/POs strictly to Branch A, and force a 12-month full backfill whenever `branch_id` changes. *(Pinned in Task 2).*
2. **Draft PO idempotency, unmatched supplier, and post-cancel re-push:** Duplicate push on an active `draft`/`completed` supplier slip MUST return `409`; pushing `"Nhà cung cấp chung"` or an unmatched supplier MUST return `422` with `available_suppliers`; if KiotViet cancels the draft (`status=4`), sync MUST mark it `"cancelled"` and allow re-pushing while preserving `previous_po_codes`. *(Pinned in Task 2 & Task 3).*
3. **RBAC isolation for `staff` role:** Staff users MUST get `403` on `POST /pos-sync/discover`, `POST /pos-sync/demo`, `PUT /pos-sync/config`, and `POST /orders/{id}/push-kiotviet`, while remaining able to view `GET /auth/me` sync summary and download `GET /orders/{id}/export/kiotviet-excel`. *(Pinned in Task 2 & Task 3).*
4. **Vietnamese filename sanitization & single-vs-ZIP export:** Supplier names with diacritics or slashes (`"Đại lý Hồng Phúc / Q1"`) MUST produce valid ASCII `Content-Disposition` filenames; single-supplier orders (or `?supplier=...`) return `.xlsx` with exact 6 KiotViet headers; multi-supplier unfiltered downloads return a valid `.zip` containing one `.xlsx` per supplier. *(Pinned in Task 3).*
5. **Demo-to-Live transition cleanup:** Activating demo via `POST /pos-sync/demo`, confirming a demo `PurchaseOrder`, adding a `POS-*` override, then completing a real KiotViet sync MUST clear demo-only `PurchaseOrder`s and `POS-*` overrides and set `is_demo_mode=False`, without touching real orders. *(Pinned in Task 2).*

---

## File Map

| Action | File | Responsibility |
|---|---|---|
| Modify | `retailpilot_ai/api/models.py` | Add 5 KiotViet metadata/diagnostics columns on `PosConnection` and `kiotviet_po_sync_json` on `PurchaseOrder` |
| Modify | `retailpilot_ai/api/db.py` | Additive `_ensure_columns` migrations for `pos_connections` and `purchase_orders` |
| Modify | `retailpilot_ai/api/schemas.py` | Add `PosSyncSummaryOut`, `KiotVietBranchOut`, `KiotVietSupplierOut`, `SyncDiagnosticsOut`, `PosSyncDiscoverRequest/Response`, `KiotVietPoSyncEntryOut`, `OrderPushKiotVietRequest/Response`; extend `StoreOut`, `PosSyncConfigOut/UpdateRequest`, `PosSyncRunResponse`, `PurchaseOrderOut` |
| Modify | `retailpilot_ai/api/routers/auth.py` | Populate `StoreOut.pos_sync_summary` in `_build_store_out` / auth responses |
| Modify | `retailpilot_ai/api/services/pos_sync_service.py` | Add `discover_kiotviet_store`, branch-filtered `fetch_pos_bundle` + `SyncDiagnostics` + `po_snapshot` capture |
| Modify | `retailpilot_ai/api/services/pos_scheduler.py` | Persist branch/supplier caches & diagnostics, auto full-backfill on branch change, demo-to-live cleanup, `activate_store_demo_dataset`, `reconcile_pushed_kiotviet_pos` |
| Modify | `retailpilot_ai/api/routers/pos_sync.py` | Add `POST /discover`, `POST /demo`; extend `GET/PUT /config` & `POST /run` |
| Create | `retailpilot_ai/api/services/kiotviet_po_service.py` | Pure KiotViet Import `.xlsx`/`.zip` builder + `push_supplier_draft_po_to_kiotviet` + ASCII filename slugger |
| Modify | `retailpilot_ai/api/routers/orders.py` | Add `GET /{order_id}/export/kiotviet-excel` and `POST /{order_id}/push-kiotviet`; serialize `kiotviet_po_sync` on `PurchaseOrderOut` |
| Create | `retailpilot_ai/tests_api/test_kiotviet_first_upgrade.py` | Dedicated backend test suite covering Tasks 1–3 + all 5 Review Focus cases |
| Modify | `retailpilot_ai/web/src/lib/api.ts` | Add TypeScript interfaces for `PosSyncSummaryOut`, `PosSyncConfigOut`, `SyncDiagnosticsOut`, `KiotVietPoSyncEntryOut`, `OrderPushKiotVietResponse` |
| Create | `retailpilot_ai/web/src/pages/ConnectKiotVietPage.tsx` | 3-step KiotViet onboarding wizard (`/app/connect`) + `"Xem thử với dữ liệu mẫu trước →"` button |
| Create | `retailpilot_ai/web/src/components/SyncDiagnosticsCard.tsx` | KiotViet sync quality summary + expandable skipped-SKU tabs + 12-month resync CTA |
| Modify | `retailpilot_ai/web/src/App.tsx` | Register `/app/connect` route inside `RequireAuth` |
| Modify | `retailpilot_ai/web/src/components/AppShell.tsx` | Add Header Quick Sync pill (`[↻ KiotViet · HH:MM]` / `[Kết nối KiotViet →]`) with inline sync toast |
| Modify | `retailpilot_ai/web/src/components/PosSyncPanel.tsx` | Convert to always-open KiotViet-only config card with branch selector, `Kiểm tra & tải chi nhánh`, `Đồng bộ nhanh`, `Đồng bộ lại lịch sử 12 tháng` |
| Modify | `retailpilot_ai/web/src/pages/AccountPage.tsx` | Replace `Nạp dữ liệu` upload UI with `Kết nối KiotViet` hub + `SyncDiagnosticsCard`; update `Lịch sử đơn nhập` with `PNxxxxxx` badges, KiotViet Excel/ZIP export, and KiotViet stock refresh |
| Modify | `retailpilot_ai/web/src/pages/OrdersPage.tsx` | Fix `~` → `khoảng`; add KiotViet supplier dropdown options; add `[Đẩy Phiếu tạm KiotViet]` + `[Excel nhập KiotViet]` per supplier card & `[Tải ZIP Excel KiotViet]` in footer |
| Modify | `retailpilot_ai/web/src/pages/HomePage.tsx` | Add clean KiotViet connection banner when `store.is_demo_mode` is true |
| Modify | `retailpilot_ai/web/src/pages/AuthPage.tsx` | Redirect after `/register` to `/app/connect`; update copy to KiotViet-only |
| Modify | `retailpilot_ai/web/src/pages/LandingPage.tsx`, `PricingPage.tsx`, `NoDatasetCard.tsx` | Align all marketing, pricing, and empty-state copy & CTAs to KiotViet-only |
| Create | `retailpilot_ai/web/src/__tests__/kiotviet-first-upgrade.test.tsx` | Vitest suite covering `/app/connect`, Header Quick Sync, KiotViet hub & diagnostics, Orders Step 2 dual KiotViet actions, and History `PNxxxxxx` badges |

---

### Task 1: Additive Database Schema Migrations & Pydantic DTO Contracts

**Files:**
- Modify: `retailpilot_ai/api/models.py:195-225, 341-363`
- Modify: `retailpilot_ai/api/db.py:83-128`
- Modify: `retailpilot_ai/api/schemas.py:125-185, 645-665, 978-1023`
- Modify: `retailpilot_ai/api/routers/auth.py:75-92, 160-240`
- Test: `retailpilot_ai/tests_api/test_kiotviet_first_upgrade.py`

**Interfaces:**
- Consumes: Existing `PosConnection`, `PurchaseOrder`, `Store`, `_ensure_columns`.
- Produces:
  - `PosConnection` columns: `branch_id: int | None`, `branch_name: str`, `branches_cache_json: list[dict[str, Any]]`, `suppliers_cache_json: list[dict[str, Any]]`, `last_sync_diagnostics_json: dict[str, Any]`.
  - `PurchaseOrder` column: `kiotviet_po_sync_json: dict[str, Any]`.
  - Schemas in `api/schemas.py`: `PosSyncSummaryOut`, `KiotVietBranchOut`, `KiotVietSupplierOut`, `SyncDiagnosticSkuOut`, `SyncDiagnosticsOut`, `PosSyncDiscoverRequest`, `PosSyncDiscoverResponse`, `KiotVietPoSyncEntryOut`, `OrderPushKiotVietRequest`, `OrderPushKiotVietResponse`.
  - `StoreOut.pos_sync_summary: PosSyncSummaryOut | None = None` populated on `/auth/register`, `/auth/login`, `/auth/me`.
  - `PurchaseOrderOut.kiotviet_po_sync: dict[str, KiotVietPoSyncEntryOut] = Field(default_factory=dict)`.

- [ ] **Step 1: Write failing migration & schema contract test in `tests_api/test_kiotviet_first_upgrade.py`**

Create `retailpilot_ai/tests_api/test_kiotviet_first_upgrade.py` with `test_additive_migrations_and_auth_me_pos_sync_summary(tmp_path)`:
- Creates a legacy SQLite DB missing the 6 new columns on `pos_connections` and `purchase_orders`, runs `init_db(engine)`, and asserts `inspect(engine).get_columns(...)` contains `branch_id`, `branch_name`, `branches_cache_json`, `suppliers_cache_json`, `last_sync_diagnostics_json` on `pos_connections` and `kiotviet_po_sync_json` on `purchase_orders`.
- Boots `TestClient(create_app(...))`, registers an owner, calls `GET /api/v1/auth/me`, and asserts `store["pos_sync_summary"] == {"connected": False, "retailer_name": "", "branch_name": "", "last_synced_at": None, "last_sync_status": None}`.

- [ ] **Step 2: Run test to verify it fails**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api/test_kiotviet_first_upgrade.py::test_additive_migrations_and_auth_me_pos_sync_summary -v`
Expected: FAIL (missing columns and missing `pos_sync_summary` on `StoreOut`).

- [ ] **Step 3: Add ORM columns in `api/models.py` and additive migrations in `api/db.py`**

- In `api/models.py`: add `kiotviet_po_sync_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)` to `PurchaseOrder`; add `branch_id`, `branch_name`, `branches_cache_json`, `suppliers_cache_json`, `last_sync_diagnostics_json` to `PosConnection`.
- In `api/db.py::init_db`: call `_ensure_columns` for `pos_connections` (all 5 columns with SQLite/PostgreSQL-safe defaults: `INTEGER`, `VARCHAR(255) NOT NULL DEFAULT ''`, JSON defaults `'[]'`/`'{}'`) and `purchase_orders` (`kiotviet_po_sync_json` JSON default `'{}'`).

- [ ] **Step 4: Add new Pydantic DTOs in `api/schemas.py` and populate `pos_sync_summary` in `api/routers/auth.py`**

- Add the exact DTOs listed in **Produces** to `api/schemas.py`; extend `PosSyncConfigOut` (`branch_id`, `branch_name`, `branches`, `suppliers`, `last_sync_diagnostics`), `PosSyncConfigUpdateRequest` (`branch_id`, `branch_name`), `PosSyncRunResponse` (`diagnostics: SyncDiagnosticsOut | None = None`), `StoreOut` (`pos_sync_summary`), and `PurchaseOrderOut` (`kiotviet_po_sync`).
- In `api/routers/auth.py`: add helper `_serialize_store_out(db: Session, store: Store) -> StoreOut` that queries `PosConnection` for `store.id` and attaches `PosSyncSummaryOut(connected=bool(conn and not conn.use_test_mode and conn.encrypted_credentials), retailer_name=..., branch_name=..., last_synced_at=..., last_sync_status=...)`; use it in `/register`, `/login`, `/me`.

- [ ] **Step 5: Run tests to verify PASS**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api/test_kiotviet_first_upgrade.py tests_api/test_auth_and_tenancy.py -v`
Expected: All PASS.

---

### Task 2: KiotViet Discover, Single-Branch Sync, Diagnostics, Demo Mode, Cleanup & PO Status Reconciliation

**Files:**
- Modify: `retailpilot_ai/api/services/pos_sync_service.py:488-910`
- Modify: `retailpilot_ai/api/services/pos_scheduler.py:31-210`
- Modify: `retailpilot_ai/api/routers/pos_sync.py:1-167`
- Test: `retailpilot_ai/tests_api/test_kiotviet_first_upgrade.py`

**Interfaces:**
- Consumes: Task 1 columns & DTOs (`PosConnection`, `PurchaseOrder.kiotviet_po_sync_json`, `SyncDiagnosticsOut`, `PosSyncDiscoverRequest/Response`).
- Produces:
  - `discover_kiotviet_store(*, retailer_name: str, creds: dict[str, str], sleep_fn=time.sleep) -> dict[str, Any]` in `pos_sync_service.py` returning `{ok, retailer_name, product_count, branches, suppliers, default_branch_id, message}`.
  - `fetch_pos_bundle(..., branch_id: int | None = None, diagnostics_out: dict[str, Any] | None = None, po_rows_out: list[dict[str, Any]] | None = None)` in `pos_sync_service.py` (preserving existing signature defaults for 100% backwards compatibility).
  - `activate_store_demo_dataset(*, db: Session, settings: Settings, store: Store, now_utc=None) -> PosSyncRunResponse` in `pos_scheduler.py`.
  - `reconcile_pushed_kiotviet_pos(*, db: Session, store_id: int, token: str, retailer: str, fetched_po_rows: list[dict[str, Any]], now_utc: datetime) -> int` in `pos_scheduler.py`.
  - Endpoints:
    - `POST /api/v1/pos-sync/discover` (`require_store_owner`)
    - `POST /api/v1/pos-sync/demo` (`require_store_owner`)
    - Updated `GET/PUT /api/v1/pos-sync/config` (saves `branch_id`/`branch_name`; marks branch-change full backfill needed) and `POST /api/v1/pos-sync/run` (persists caches, diagnostics, demo cleanup, PO status reconciliation).

- [ ] **Step 1: Write failing backend tests in `tests_api/test_kiotviet_first_upgrade.py`**

Add 4 focused tests pinning Review Focus #1, #2 (reconcile half), #3 (sync RBAC half), and #5:
1. `test_kiotviet_discover_and_strict_branch_filtering_and_branch_switch_backfill`:
   - Mocks `/branches` (`181055 Chi nhánh A`, `181056 Chi nhánh B`), `/suppliers`, `/products` (SKU has `onHand=0` in A and `onHand=500` in B; another SKU has `cost=0`; another SKU is unsold), `/invoices` (records `branchIds` query param; includes 1 cancelled invoice `status=2`), and `/purchaseorders`.
   - Calls `POST /api/v1/pos-sync/discover` → asserts `branches` length 2, `suppliers` returned, `default_branch_id == 181055`.
   - Saves config with `branch_id=181055`, runs `POST /api/v1/pos-sync/run` → asserts synced stock for that SKU is `0` (NOT `500`), `diagnostics["skipped_missing_cost_count"] == 1`, `diagnostics["skipped_unsold_count"] == 1`, `diagnostics["cancelled_invoices_excluded"] == 1`, `len(diagnostics["skipped_missing_cost_skus"]) == 1`, and `GET /pos-sync/config` returns cached `branches`, `suppliers`, `last_sync_diagnostics`.
   - Changes config to `branch_id=181056` and runs `POST /api/v1/pos-sync/run` without `full_backfill=true` → asserts backend automatically performed a 12-month backfill (not 14-day incremental merge) and stock updated to `500`.
2. `test_demo_endpoint_activation_and_demo_to_live_cleanup`:
   - Registers owner, asserts `POST /api/v1/datasets/activate-demo` STILL returns `404`.
   - Calls `POST /api/v1/pos-sync/demo` → asserts `200`, `store.is_demo_mode is True`, `upload.is_demo is True`, `ready_skus_count >= 8`.
   - Creates a demo `PurchaseOrder` and a `POS-MI01` `StoreSkuOverride`, then runs a live KiotViet sync (`use_test_mode=False`, mocked KiotViet) → asserts `store.is_demo_mode is False`, demo `PurchaseOrder` deleted from `GET /api/v1/orders`, and `POS-MI01` override removed.
3. `test_sync_reconciles_tracked_kiotviet_po_completed_and_cancelled`:
   - Seeds a `PurchaseOrder` with 2 supplier groups (`SupA`, `SupB`) and `kiotviet_po_sync_json` both `"draft"` (`po_id=9001`, `po_id=9002`).
   - Runs sync where mocked `/purchaseorders` returns `9001` with `status=3` (`Đã nhập hàng`) and `9002` with `status=4` (`Đã hủy`) → asserts `SupA.status == "completed"`, `SupA.completed_at is not None`, `SupB.status == "cancelled"`, `order.status == "confirmed"` (not all completed yet).
   - Updates `SupB` to a re-pushed `po_id=9003` with `status=3` and syncs again → asserts `order.status == "received"` and `order.received_at is not None`.
4. `test_staff_forbidden_on_discover_demo_and_config_update`:
   - Creates a `staff` user for the store; asserts `POST /pos-sync/discover`, `POST /pos-sync/demo`, `PUT /pos-sync/config` all return `403`.

- [ ] **Step 2: Run new tests to verify they fail**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api/test_kiotviet_first_upgrade.py -k "discover or demo_endpoint or reconciles or staff_forbidden" -v`
Expected: FAIL (`404`/`AttributeError`).

- [ ] **Step 3: Implement `discover_kiotviet_store`, branch filtering & `SyncDiagnostics` in `api/services/pos_sync_service.py`**

- Implement `discover_kiotviet_store` calling `_kiotviet_get_token`, `_kiotviet_fetch_all_pages("/branches", ...)`, `_kiotviet_fetch_all_pages("/suppliers", ...)`, and `/products?pageSize=1`.
- Extend `_kiotviet_fetch_po_metadata` with optional `branch_id: int | None = None` and `po_rows_out: list[dict[str, Any]] | None = None` (filters POs to `branchId == branch_id` when set, and appends raw PO rows to `po_rows_out` for reconciliation).
- Extend `_kiotviet_fetch_invoices_in_windows` with optional `branch_id: int | None = None` (adds `"branchIds": branch_id` query param and filters rows matching `branchId == branch_id` when present).
- Extend `fetch_pos_bundle` with optional `branch_id`, `diagnostics_out`, `po_rows_out`, `branches_out`, `suppliers_out`:
  - Filter product `inventories` strictly to `inv.get("branchId") == branch_id` when `branch_id is not None`.
  - Track `cancelled_invoices_excluded`, `skipped_missing_cost_skus` (active products with `unit_cost <= 0`, capped at 50), and `skipped_unsold_skus` (costed products absent from valid sales, capped at 50) into `diagnostics_out`.

- [ ] **Step 4: Implement demo activation, demo-to-live cleanup, branch-change backfill & PO reconciliation in `api/services/pos_scheduler.py` and wire routes in `api/routers/pos_sync.py`**

- In `pos_scheduler.py`:
  - `activate_store_demo_dataset`: builds `_generate_local_test_pos_bundle("kiotviet", store.name)`, runs `run_upload_analysis`, persists upload with `is_demo=True`, sets `store.is_demo_mode = True` and `store.active_upload_id = upload.id`.
  - `reconcile_pushed_kiotviet_pos`: scans store `PurchaseOrder` rows with any `"draft"` entry in `kiotviet_po_sync_json`, resolves `po_id` from `fetched_po_rows` or fallback `GET /purchaseorders/{po_id}` (`404` → `"cancelled"`), updates statuses + `completed_at`, transitions `order.status = "received"` when every supplier in `order.supplier_groups_json` is `"completed"`, and commits via `flag_modified`.
  - In `execute_store_pos_sync`: check branch mismatch (`prev_upload.branch != conn.branch_name`) to auto-force `full_backfill`; refresh `branches_cache_json`, `suppliers_cache_json`, `last_sync_diagnostics_json` (including `complete_months_count`, `ml_available`, `sync_mode`); when transitioning `store.is_demo_mode` from `True` to live `False`, delete demo `PurchaseOrder`s (linked to `DatasetUpload.is_demo == True`) and `POS-*` `StoreSkuOverride` rows; run `reconcile_pushed_kiotviet_pos` on live KiotViet syncs.
- In `pos_sync.py`: add `POST /discover` and `POST /demo` (both `require_store_owner`); extend `GET/PUT /config` to read/write `branch_id`, `branch_name`, cached lists, and `last_sync_diagnostics`.

- [ ] **Step 5: Run backend tests (new + existing commercial/dataset tests)**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api/test_kiotviet_first_upgrade.py tests_api/test_commercial_saas_features.py tests_api/test_datasets_api.py -v`
Expected: All PASS (including `/datasets/activate-demo` returning 404 and legacy `use_test_mode=True` tests).

---

### Task 3: KiotViet Purchase Order Import Excel/ZIP Exporter & 1-Click Draft PO Push

**Files:**
- Create: `retailpilot_ai/api/services/kiotviet_po_service.py`
- Modify: `retailpilot_ai/api/routers/orders.py:23-46, 515-565, 675-738`
- Test: `retailpilot_ai/tests_api/test_kiotviet_first_upgrade.py`

**Interfaces:**
- Consumes: Task 1 (`PurchaseOrder.kiotviet_po_sync_json`, `KiotVietPoSyncEntryOut`, `OrderPushKiotVietRequest/Response`), Task 2 (`PosConnection.branch_id`, `suppliers_cache_json`, `execute_store_pos_sync`, `_kiotviet_get_token`, `_kiotviet_fetch_all_pages`).
- Produces:
  - `slugify_ascii_filename(text: str, max_len: int = 40) -> str`
  - `build_kiotviet_import_excel_bytes(items: list[dict[str, Any]]) -> bytes` (sheet `MauNhapHang`, 6 exact columns `["Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Giảm giá"]`, `Giảm giá = 0`).
  - `build_kiotviet_import_zip_bytes(order_id: int, supplier_groups: list[dict[str, Any]]) -> bytes`
  - `push_supplier_draft_po_to_kiotviet(*, token: str, retailer: str, branch_id: int, supplier_id: int, order_id: int, horizon_days: int, items: list[dict[str, Any]], note: str | None = None) -> dict[str, Any]`
  - Endpoints:
    - `GET /api/v1/orders/{order_id}/export/kiotviet-excel` (optional `?supplier=...`, accessible to both `owner` and `staff`).
    - `POST /api/v1/orders/{order_id}/push-kiotviet` (`require_store_owner`, `require_active_subscription`).

- [ ] **Step 1: Write failing tests in `tests_api/test_kiotviet_first_upgrade.py`**

Add 3 tests pinning Review Focus #2 (push half), #3 (orders RBAC half), and #4:
1. `test_kiotviet_excel_single_supplier_and_multi_supplier_zip_export_and_staff_access`:
   - Confirms an order with 2 supplier groups (`"Đại lý Hồng Phúc / Q1"` and `"Công ty Hoàng Gia"`).
   - Calls `GET /orders/{id}/export/kiotviet-excel?supplier=Đại lý Hồng Phúc / Q1` as **staff** → asserts `200`, `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, ASCII `Content-Disposition` filename without `/` or diacritics, sheet `MauNhapHang`, header row `["Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Giảm giá"]`, every row `Giảm giá == 0`.
   - Calls `GET /orders/{id}/export/kiotviet-excel` (no `supplier`) → asserts `200`, `application/zip`, zip opens cleanly with 2 `.xlsx` files, each containing only its supplier's items.
   - Calls legacy `GET /orders/{id}/export/excel` → still returns `200`.
2. `test_push_kiotviet_draft_po_happy_path_idempotency_unmatched_supplier_and_repush_after_cancel`:
   - Demo store calling `POST /orders/{id}/push-kiotviet` → returns `400`.
   - Staff calling `POST /orders/{id}/push-kiotviet` on live store → returns `403`.
   - Live store pushing `"Nhà cung cấp chung"` without `kiotviet_supplier_id` → returns `422` containing `available_suppliers`.
   - Live store pushing `"Công ty Hoàng Gia"` (mocked KiotViet `/products`, `/suppliers`, `POST /purchaseorders` returning `{"id": 77001, "code": "PN000051", "status": 1}`) → asserts `200`, payload sent to KiotViet has `"isDraft": True`, `"branchId": 181055`, `"supplierId": 566371`, `order["kiotviet_po_sync"]["Công ty Hoàng Gia"]["po_code"] == "PN000051"`.
   - Re-pushing same supplier immediately → returns `409 Conflict`.
   - Marking `kiotviet_po_sync["Công ty Hoàng Gia"]["status"] = "cancelled"` and pushing again (mock returning `PN000055`) → returns `200`, `po_code == "PN000055"`, and `"PN000051" in previous_po_codes`.
3. `test_push_kiotviet_rejects_missing_sku_cleanly`:
   - Order includes SKU `"MISSING-99"` not in mocked KiotViet `/products` → returns `422` mentioning `"MISSING-99"` without calling `POST /purchaseorders`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api/test_kiotviet_first_upgrade.py -k "kiotviet_excel or push_kiotviet" -v`
Expected: FAIL (`404` on new routes).

- [ ] **Step 3: Create `api/services/kiotviet_po_service.py`**

Implement `slugify_ascii_filename`, `build_kiotviet_import_excel_bytes`, `build_kiotviet_import_zip_bytes`, `resolve_kiotviet_supplier`, and `push_supplier_draft_po_to_kiotviet` (reusing `_kiotviet_get_token`, `_kiotviet_fetch_all_pages`, and polite retry POST helper; raising clear `ValueError` subclasses for missing supplier vs missing SKUs).

- [ ] **Step 4: Wire endpoints & serializer in `api/routers/orders.py`**

- Update `_serialize_order(order)` to include `kiotviet_po_sync` parsed from `order.kiotviet_po_sync_json`.
- Add `GET /{order_id}/export/kiotviet-excel` (accepting `supplier: str | None = None`).
- Add `POST /{order_id}/push-kiotviet` enforcing demo guard (`400`), `409` idempotency for `"draft"`/`"completed"`, supplier & SKU resolution (`422`), persisting `kiotviet_po_sync_json` (including `previous_po_codes` on re-push), and best-effort incremental sync (or instant snapshot `incoming` bump) when `trigger_sync_after=True`.

- [ ] **Step 5: Run backend tests**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api/test_kiotviet_first_upgrade.py tests_api/test_orders_and_copilot_api.py -v`
Expected: All PASS.

---

### Task 4: Frontend Types, 3-Step KiotViet Onboarding (`/app/connect`), Header Quick Sync & Demo Banner

**Files:**
- Modify: `retailpilot_ai/web/src/lib/api.ts:9-55`
- Create: `retailpilot_ai/web/src/pages/ConnectKiotVietPage.tsx`
- Modify: `retailpilot_ai/web/src/App.tsx:1-85`
- Modify: `retailpilot_ai/web/src/components/AppShell.tsx:1-165`
- Modify: `retailpilot_ai/web/src/pages/AuthPage.tsx:195-245`
- Modify: `retailpilot_ai/web/src/pages/HomePage.tsx:125-170`
- Test: `retailpilot_ai/web/src/__tests__/kiotviet-first-upgrade.test.tsx`, `retailpilot_ai/web/src/__tests__/auth-and-shell.test.tsx`

**Interfaces:**
- Consumes: Task 1 `StoreOut.pos_sync_summary`, Task 2 `POST /api/v1/pos-sync/discover`, `PUT /api/v1/pos-sync/config`, `POST /api/v1/pos-sync/run?full_backfill=true`, `POST /api/v1/pos-sync/demo`.
- Produces:
  - Exported TS interfaces in `web/src/lib/api.ts`: `PosSyncSummaryOut`, `KiotVietBranchOut`, `KiotVietSupplierOut`, `SyncDiagnosticSkuOut`, `SyncDiagnosticsOut`, `PosSyncConfigOut`, `PosSyncDiscoverResponse`, `PosSyncRunResponse`, `KiotVietPoSyncEntryOut`, `OrderPushKiotVietResponse`.
  - Route `/app/connect` rendering `ConnectKiotVietPage` inside `RequireAuth` (outside `AppShell` bottom tabs or clean standalone shell with logout).
  - Header Quick Sync control in `AppShell` invalidating `["dashboard-summary"]`, `["inventory"]`, `["forecast"]`, `["orders-optimize"]`, `["orders-list"]`, `["pos-sync-config"]` and calling `refreshMe()`.

- [ ] **Step 1: Write failing frontend tests in `web/src/__tests__/kiotviet-first-upgrade.test.tsx`**

Add tests asserting:
1. After successful registration on `/register`, user navigates to `/app/connect`.
2. On `/app/connect`: submitting Step 1 (`Tên gian hàng`, `Client ID`, `Mã bảo mật`) calls `POST /api/v1/pos-sync/discover`, renders Step 2 branch dropdown (`Chi nhánh trung tâm`, `Chi nhánh 2`), and clicking `Lưu & đồng bộ 12 tháng` calls `PUT /pos-sync/config` + `POST /pos-sync/run?full_backfill=true` and navigates to `/app`.
3. Clicking `"Xem thử với dữ liệu mẫu trước"` calls `POST /api/v1/pos-sync/demo` and navigates to `/app`, where `HomePage` renders the KiotViet Demo banner linking to `/app/connect`.
4. `AppShell` renders `[Kết nối KiotViet →]` pill in Demo mode and clickable `[KiotViet · HH:MM]` sync button when connected live (clicking calls `POST /api/v1/pos-sync/run`).

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `Set-Location retailpilot_ai\web; npx vitest run src/__tests__/kiotviet-first-upgrade.test.tsx`
Expected: FAIL (`ConnectKiotVietPage` does not exist).

- [ ] **Step 3: Add TS DTOs in `web/src/lib/api.ts` and implement `ConnectKiotVietPage.tsx`**

- Add all DTOs listed in **Produces** to `web/src/lib/api.ts` and add `pos_sync_summary?: PosSyncSummaryOut | null` to `StoreOut`.
- Create `ConnectKiotVietPage.tsx` implementing the 3-step KiotViet onboarding wizard (`Bước 1: Nhập thông tin API` → `Bước 2: Chọn Chi nhánh & Lịch đồng bộ đêm` → `Bước 3: Đồng bộ 12 tháng & vào ứng dụng`), plus the bottom CTA `"Chưa sẵn khóa API lúc này? Xem thử với dữ liệu mẫu trước →"`.

- [ ] **Step 4: Wire `/app/connect` in `App.tsx`, post-register redirect in `AuthPage.tsx`, Quick Sync pill in `AppShell.tsx`, and Demo banner in `HomePage.tsx`**

- Update `AuthPage.tsx` registration success navigation to `navigate("/app/connect", { replace: true })`.
- Update `App.tsx` to expose `<Route path="/app/connect" element={<RequireAuth><ConnectKiotVietPage /></RequireAuth>} />`.
- Update `AppShell.tsx` header (desktop + mobile) with compact Quick Sync button (hidden or read-only badge for `staff`) and inline status feedback toast.
- Update `HomePage.tsx` to render a crisp top KiotViet connection banner whenever `store?.is_demo_mode` is true (linking to `/app/connect`).
- Update `auth-and-shell.test.tsx` if any existing test asserts post-register goes to `/app` instead of `/app/connect`.

- [ ] **Step 5: Run Vitest + TypeScript check**

Run: `Set-Location retailpilot_ai\web; npx tsc --noEmit && npx vitest run src/__tests__/kiotviet-first-upgrade.test.tsx src/__tests__/auth-and-shell.test.tsx`
Expected: `0` TypeScript errors and all Vitest tests PASS.

---

### Task 5: Frontend KiotViet Hub, Sync Diagnostics Card & KiotViet-Synced Order History

**Files:**
- Create: `retailpilot_ai/web/src/components/SyncDiagnosticsCard.tsx`
- Modify: `retailpilot_ai/web/src/components/PosSyncPanel.tsx`
- Modify: `retailpilot_ai/web/src/pages/AccountPage.tsx`
- Test: `retailpilot_ai/web/src/__tests__/kiotviet-first-upgrade.test.tsx`, `retailpilot_ai/web/src/__tests__/account-and-copilot.test.tsx`, `retailpilot_ai/web/src/__tests__/commercial-features.test.tsx`

**Interfaces:**
- Consumes: Task 4 TS types (`PosSyncConfigOut`, `SyncDiagnosticsOut`, `KiotVietPoSyncEntryOut`), Task 2 & Task 3 endpoints (`/pos-sync/discover`, `/pos-sync/config`, `/pos-sync/run`, `/orders/{id}/export/kiotviet-excel`, `/orders/{id}/push-kiotviet`).
- Produces:
  - `SyncDiagnosticsCard({ diagnostics, onResync12Months, isSyncing }: SyncDiagnosticsCardProps)` component.
  - Refactored `PosSyncPanel` (always expanded, KiotViet-only: no Sapo option, no `useTestMode` checkbox, includes branch dropdown + `Kiểm tra & tải chi nhánh` + `Đồng bộ nhanh` + `Đồng bộ lại lịch sử 12 tháng`).
  - `AccountPage`: tab 1 labeled `Kết nối KiotViet` (zero file-upload slots, zero Sapo/iPOS/Excel template guides, zero `ColumnMapperModal`); tab 2 `Lịch sử đơn nhập` displays `PNxxxxxx` badges (`Phiếu tạm` / `Đã nhập kho` / `Đã hủy trên KiotViet` + `Đẩy lại Phiếu tạm`), KiotViet Excel/ZIP download, and `Cập nhật tồn & trạng thái từ KiotViet` for live KiotViet stores.

- [ ] **Step 1: Write failing Vitest tests in `web/src/__tests__/kiotviet-first-upgrade.test.tsx`**

Add tests asserting:
1. `AccountPage` (`?section=data`) renders `Kết nối KiotViet` heading, branch selector, `Đồng bộ nhanh`, `Đồng bộ lại lịch sử 12 tháng`, and does NOT render manual file upload inputs (`input[type="file"]`) or `Sapo`/`iPOS` labels.
2. `SyncDiagnosticsCard` renders the 4 summary counts, expands skipped SKUs into `Thiếu giá vốn` and `Chưa phát sinh bán` tabs, and clicking `Đồng bộ lại lịch sử 12 tháng` inside the missing-cost tab triggers `POST /api/v1/pos-sync/run?full_backfill=true`.
3. `AccountPage` (`?section=history`) for a live KiotViet store renders `PN000051` (`Phiếu tạm`), `PN000052` (`Đã nhập kho`), `PN000053` (`Đã hủy trên KiotViet` + `Đẩy lại Phiếu tạm`), KiotViet Excel/ZIP export link, and `Cập nhật tồn & trạng thái từ KiotViet` instead of local goods receipt button.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `Set-Location retailpilot_ai\web; npx vitest run src/__tests__/kiotviet-first-upgrade.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Create `SyncDiagnosticsCard.tsx` and refactor `PosSyncPanel.tsx`**

- Build `SyncDiagnosticsCard.tsx` displaying 4 KPI pills + expandable 2-tab table (`Thiếu giá vốn` with 12-month resync CTA button, `Chưa phát sinh bán`).
- Refactor `PosSyncPanel.tsx` into the always-open KiotViet connection card: `Tên gian hàng`, `Client ID`, `Mã bảo mật`, `Kiểm tra & tải chi nhánh` (`POST /pos-sync/discover`), **Chi nhánh KiotViet** dropdown, nightly sync hour toggle, `Lưu cấu hình`, `Đồng bộ nhanh`, and `Đồng bộ lại lịch sử 12 tháng` (`?full_backfill=true`).

- [ ] **Step 4: Refactor `AccountPage.tsx` (`Kết nối KiotViet` & `Lịch sử đơn nhập`) and update affected legacy Vitest expectations**

- Remove manual 3-file upload UI, `POS_GUIDES`, `FILE_SLOTS`, template download links, and `ColumnMapperModal` import from `AccountPage.tsx`.
- Mount `<PosSyncPanel />` + `<SyncDiagnosticsCard />` cleanly inside the `Kết nối KiotViet` section (plus compact sync-history list of recent KiotViet sync runs if available).
- Upgrade `Lịch sử đơn nhập` order cards with `kiotviet_po_sync` badges (`draft`/`completed`/`cancelled`), push/re-push KiotViet action, KiotViet Excel/ZIP download link (`/api/v1/orders/${order.id}/export/kiotviet-excel`), and KiotViet stock refresh button when `store.pos_sync_summary?.connected` is true.
- Update any assertions in `account-and-copilot.test.tsx` and `commercial-features.test.tsx` that previously looked for removed upload buttons so the entire frontend test suite reflects the KiotViet-only design cleanly.

- [ ] **Step 5: Run Vitest + TypeScript check**

Run: `Set-Location retailpilot_ai\web; npx tsc --noEmit && npx vitest run src/__tests__/kiotviet-first-upgrade.test.tsx src/__tests__/account-and-copilot.test.tsx src/__tests__/commercial-features.test.tsx`
Expected: `0` TypeScript errors and all Vitest tests PASS.

---

### Task 6: Frontend Orders Page — Step 1 Polish & Step 2 KiotViet Dual Output (Excel + 1-Click Draft PO Push)

**Files:**
- Modify: `retailpilot_ai/web/src/pages/OrdersPage.tsx:50-140, 290-450, 585-620, 1480-1727`
- Test: `retailpilot_ai/web/src/__tests__/kiotviet-first-upgrade.test.tsx`, `retailpilot_ai/web/src/__tests__/orders-flow.test.tsx`

**Interfaces:**
- Consumes: Task 3 endpoints (`GET /orders/{id}/export/kiotviet-excel`, `POST /orders/{id}/push-kiotviet`), Task 4 TS types (`KiotVietPoSyncEntryOut`, `KiotVietSupplierOut`, `OrderPushKiotVietResponse`), `GET /api/v1/pos-sync/config` cached `suppliers`.
- Produces:
  - Step 1: `Lãi gộp dự kiến khoảng {formatVnd(...)}` (no tilde `~`); supplier selector includes cached real KiotViet suppliers.
  - Step 2 `SupplierSlipCard`: 3 buttons (`Đẩy Phiếu tạm KiotViet`, `Excel nhập KiotViet`, `Copy gửi Zalo`) with zero overlap against floating `Trợ lý AI` FAB; inline KiotViet supplier picker when supplier name is unmatched (`Nhà cung cấp chung`); pushed badge `Đã đẩy KiotViet · PNxxxxxx` (and `Đẩy lại Phiếu tạm` if `cancelled`).
  - Step 2 footer bar: `Chốt & lưu đơn`, `Tải ZIP Excel KiotViet ({N} NCC)` (or `Tải Excel nhập KiotViet` when 1 supplier), `Tải PDF phiếu nhập`.

- [ ] **Step 1: Write failing Vitest tests in `web/src/__tests__/kiotviet-first-upgrade.test.tsx`**

Add tests asserting:
1. Step 1 renders `Lãi gộp dự kiến khoảng` (and does NOT render `~`).
2. Step 2 renders `Đẩy Phiếu tạm KiotViet`, `Excel nhập KiotViet`, and `Copy gửi Zalo` on each supplier card, plus `Tải ZIP Excel KiotViet` when >= 2 suppliers.
3. Clicking `Đẩy Phiếu tạm KiotViet` on an unconfirmed order auto-confirms via `POST /api/v1/orders`, then calls `POST /api/v1/orders/{id}/push-kiotviet` and renders badge `Đã đẩy KiotViet · PN000051`.
4. Clicking `Đẩy Phiếu tạm KiotViet` on `"Nhà cung cấp chung"` opens an inline KiotViet supplier dropdown populated from `/pos-sync/config` `suppliers`, then submits with the selected `kiotviet_supplier_id`.

- [ ] **Step 2: Run Vitest to verify tests fail**

Run: `Set-Location retailpilot_ai\web; npx vitest run src/__tests__/kiotviet-first-upgrade.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement Step 1 polish & Step 2 KiotViet Dual Output in `web/src/pages/OrdersPage.tsx`**

- Fetch `pos-sync/config` (`suppliers`) via React Query when `store?.pos_sync_summary?.connected` to enrich `availableSuppliers` and power the inline KiotViet supplier picker.
- Replace `~` with `khoảng ` in Step 1 & Step 2 gross-profit text.
- Extend `PurchaseOrderOut` in `OrdersPage.tsx` with `kiotviet_po_sync?: Record<string, KiotVietPoSyncEntryOut>`.
- Add `handleExportKiotVietExcel(supplier?: string)` (auto-confirming order if needed, then downloading `/api/v1/orders/${orderId}/export/kiotviet-excel` with optional `?supplier=...` via authenticated blob fetch so `Authorization` header works reliably).
- Add `handlePushKiotViet(supplier: string, kiotvietSupplierId?: number)` (auto-confirming if needed, calling `POST /api/v1/orders/${orderId}/push-kiotviet`, updating `confirmedOrder` state with the returned `order`, invalidating `["inventory"]` / `["dashboard-summary"]` / `["orders-list"]`, and handling `422` missing-supplier gracefully by opening the inline supplier picker).
- Keep `OrdersPage` right-side spacing clear of the floating `Trợ lý AI` FAB.

- [ ] **Step 4: Run Vitest + TypeScript check**

Run: `Set-Location retailpilot_ai\web; npx tsc --noEmit && npx vitest run src/__tests__/kiotviet-first-upgrade.test.tsx src/__tests__/orders-flow.test.tsx`
Expected: `0` TypeScript errors and all Vitest tests PASS.

---

### Task 7: KiotViet-Only Copy Alignment, Production Build & Live End-to-End Verification

**Files:**
- Modify: `retailpilot_ai/web/src/components/NoDatasetCard.tsx`
- Modify: `retailpilot_ai/web/src/pages/LandingPage.tsx`
- Modify: `retailpilot_ai/web/src/pages/PricingPage.tsx`
- Modify: `retailpilot_ai/web/src/pages/AuthPage.tsx`
- Verify: `retailpilot_ai/web/dist/` (rebuilt via `npm run build`), full `pytest`, full `vitest`, live browser check on `http://127.0.0.1:8000` (`taphoanguyennguyen`).

**Interfaces:**
- Consumes: Tasks 1–6 completed & passing individually.
- Produces: Rebuilt `retailpilot_ai/web/dist/`, 100% green `pytest` + `vitest` + `tsc`, and live visual + functional verification on `taphoanguyennguyen@retailpilot.vn`.

- [ ] **Step 1: Update `NoDatasetCard.tsx`, `LandingPage.tsx`, `PricingPage.tsx`, and `AuthPage.tsx` copy to KiotViet-only**

- `NoDatasetCard.tsx`: Replace 3 manual Excel file cards with 3 KiotViet direct-connection steps (`Kết nối API KiotViet 1 phút` → `Tự động đồng bộ hóa đơn & tồn kho mỗi đêm` → `Xuất Excel hoặc đẩy thẳng Phiếu tạm KiotViet`); point CTA to `/app/connect` (`Kết nối KiotViet ngay`).
- `LandingPage.tsx`, `PricingPage.tsx`, `AuthPage.tsx`: remove all references to manual Excel upload, Sapo, iPOS, and CSV upload; emphasize direct KiotViet API sync, automatic nightly updates, per-supplier KiotViet import Excel, and 1-click KiotViet Draft PO push.

- [ ] **Step 2: Run full frontend type-check, test suite, and production build**

Run: `Set-Location retailpilot_ai\web; npx tsc --noEmit && npx vitest run && npm run build`
Expected: `0` tsc errors, all Vitest suites PASS, Vite builds cleanly into `web/dist`.

- [ ] **Step 3: Run full backend test suite**

Run: `Set-Location retailpilot_ai; python -m pytest tests_api -v`
Expected: 100% PASS (including all existing tests and all new `test_kiotviet_first_upgrade.py` tests).

- [ ] **Step 4: Restart local Uvicorn server and verify end-to-end in live browser on `http://127.0.0.1:8000`**

Verify at `1440×900` with `0` console/network errors on live `taphoanguyennguyen@retailpilot.vn`:
- `/`, `/pricing`, `/register` (KiotViet-only messaging)
- `/app/connect` (3-step wizard renders cleanly)
- `/app` (Header Quick Sync button works cleanly)
- `/app/account?section=data` (KiotViet hub open, branch selector populated with `Chi nhánh trung tâm`, `SyncDiagnosticsCard` showing synced vs skipped SKUs, zero file upload slots)
- `/app/orders` Step 1 (`Lãi gộp dự kiến khoảng ...` without `~`) & Step 2 (per-supplier `Excel nhập KiotViet` downloads valid 6-column `.xlsx`, `Tải ZIP Excel KiotViet` downloads `.zip`, `Đẩy Phiếu tạm KiotViet` button visible and non-overlapping with `Trợ lý AI` FAB).
