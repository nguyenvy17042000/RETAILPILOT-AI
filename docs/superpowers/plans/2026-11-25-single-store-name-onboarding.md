# Single Store Name Onboarding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the duplicate store name prompt from `/register`, auto-populate `Store.name` from the KiotViet retailer slug on first live connection if still default, clarify the `/app/connect` input, and stop leaking `store.name` into `PosSyncPanel`.

**Architecture:** Backend makes `RegisterRequest.store_name` optional with shared constant `DEFAULT_STORE_NAME = "Cửa hàng của bạn"` and conditionally promotes `Store.name` inside `PUT /api/v1/pos-sync/config` when still default. Frontend drops the store name input from `AuthPage`, clarifies the KiotViet slug field in `ConnectKiotVietPage`, and removes the `store?.name` fallback in `PosSyncPanel`.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy, Pytest, React 19, TypeScript, Vitest, Testing Library.

**Spec:** `retailpilot_ai/docs/superpowers/specs/2026-11-25-single-store-name-onboarding-design.md`

## Global Constraints

- Shared default store name constant: `DEFAULT_STORE_NAME = "Cửa hàng của bạn"`.
- Full backward compatibility for `POST /api/v1/auth/register` callers passing `store_name`.
- Plain Vietnamese UI copy; no technical jargon on user-facing screens.
- Strict TDD (write failing test first, watch it fail, minimal code, verify pass).

## Review Focus

1. Omitting `store_name` OR passing whitespace-only `store_name: "   "` on `POST /api/v1/auth/register` must succeed (201) and assign `DEFAULT_STORE_NAME`.
2. Saving live KiotViet config (`use_test_mode=False`) when `store.name == DEFAULT_STORE_NAME` promotes `store.name` to `retailer_name`, whereas saving in `use_test_mode=True` or with an already-customized `store.name` must NOT overwrite `store.name`.
3. `AuthPage` registration submits cleanly without any `Tên cửa hàng` field, validates the 3 remaining fields, and preserves state across Login/Register tab toggle and LegalModal open/close.
4. `ConnectKiotVietPage` renders label `Tên gian hàng KiotViet`, inline `.kiotviet.vn` helper copy, and `autoComplete="off"`.
5. `PosSyncPanel` opens with empty `retailerName` (`""`) when disconnected even if `store.name` is set.

---

### Task 1: Backend Optional `store_name` and Conditional Sync from KiotViet Config

**Files:**
- Modify: `retailpilot_ai/api/schemas.py:122-154`
- Modify: `retailpilot_ai/api/routers/auth.py:110-185`
- Modify: `retailpilot_ai/api/routers/pos_sync.py:160-214`
- Test: `retailpilot_ai/tests_api/test_auth_and_tenancy.py`
- Test: `retailpilot_ai/tests_api/test_kiotviet_first_upgrade.py`

**Interfaces:**
- Produces: `DEFAULT_STORE_NAME: str = "Cửa hàng của bạn"` in `api/schemas.py`; `RegisterRequest.store_name: str | None = None`; `PUT /api/v1/pos-sync/config` promotes `store.name` to `conn.retailer_name` iff `not conn.use_test_mode`, `conn.retailer_name`, and `(store.name or "").strip() == DEFAULT_STORE_NAME`.

- [ ] **Step 1: Write failing backend tests**
  - In `test_auth_and_tenancy.py`: `test_register_without_store_name_uses_default_store_name` testing both omitted `store_name` and whitespace-only `"   "` -> 201 and `store["name"] == "Cửa hàng của bạn"`.
  - In `test_kiotviet_first_upgrade.py`: `test_pos_sync_config_promotes_default_store_name_without_overwriting_custom` testing:
    1. Store registered without `store_name` starts as `"Cửa hàng của bạn"`.
    2. Saving `PUT /api/v1/pos-sync/config` with `use_test_mode=True` keeps `"Cửa hàng của bạn"`.
    3. Saving `PUT /api/v1/pos-sync/config` with `use_test_mode=False`, `retailer_name="taphoacolan"` updates `/api/v1/auth/me` `store.name` to `"taphoacolan"`.
    4. Changing `store.name` to `"Tạp hóa Cô Lan"` via `PATCH /api/v1/store` and then updating `PUT /api/v1/pos-sync/config` with `retailer_name="taphoacolan2"` preserves `"Tạp hóa Cô Lan"`.
- [ ] **Step 2: Run targeted pytest to verify RED**
  - Run: `pytest tests_api/test_auth_and_tenancy.py tests_api/test_kiotviet_first_upgrade.py -k "without_store_name or promotes_default_store_name" -v`
  - Expected: FAIL (422 on missing `store_name` and store name not promoted).
- [ ] **Step 3: Implement backend changes**
  - `api/schemas.py`: export `DEFAULT_STORE_NAME = "Cửa hàng của bạn"`, make `RegisterRequest.store_name: str | None = Field(default=None, max_length=255)`, normalize whitespace-only `store_name` to `None`.
  - `api/routers/auth.py`: set `name=payload.store_name or DEFAULT_STORE_NAME`.
  - `api/routers/pos_sync.py`: in `update_pos_sync_config`, if `not conn.use_test_mode and conn.retailer_name and (store.name or "").strip() == DEFAULT_STORE_NAME`, set `store.name = conn.retailer_name` and `db.add(store)`.
- [ ] **Step 4: Run targeted pytest to verify GREEN**
  - Run: `pytest tests_api/test_auth_and_tenancy.py tests_api/test_kiotviet_first_upgrade.py -v`
  - Expected: PASS.

---

### Task 2: Frontend Registration, KiotViet Connect Clarity, and `PosSyncPanel` Fix

**Files:**
- Modify: `retailpilot_ai/web/src/lib/api.ts:191-198`
- Modify: `retailpilot_ai/web/src/pages/AuthPage.tsx`
- Modify: `retailpilot_ai/web/src/pages/ConnectKiotVietPage.tsx:605-628`
- Modify: `retailpilot_ai/web/src/components/PosSyncPanel.tsx:133-148`
- Test: `retailpilot_ai/web/src/__tests__/auth-and-shell.test.tsx`
- Test: `retailpilot_ai/web/src/__tests__/kiotviet-first-upgrade.test.tsx`
- Test: `retailpilot_ai/web/src/__tests__/account-and-copilot.test.tsx`

**Interfaces:**
- Consumes: `POST /api/v1/auth/register` accepting payload without `store_name`.
- Produces: `RegisterRequest.store_name?: string`, 3-field `/register` form (`Họ và tên`, `Email`, `Mật khẩu`), `/app/connect` input labeled `Tên gian hàng KiotViet` with `.kiotviet.vn` hint and `autoComplete="off"`, `PosSyncPanel` blank `retailerName` when disconnected.

- [ ] **Step 1: Write/update failing frontend tests**
  - `auth-and-shell.test.tsx`: assert `Tên cửa hàng` is NOT rendered on `/register`, submit 3 fields, assert request body omits `store_name`, and verify `Họ và tên` is preserved when opening/closing LegalModal.
  - `kiotviet-first-upgrade.test.tsx`: update `/register` test to omit `Tên cửa hàng`, update `/app/connect` tests to look up `Tên gian hàng KiotViet`, assert helper text matching `.kiotviet.vn`, and assert `autoComplete === "off"`.
  - `account-and-copilot.test.tsx`: add assertion that when `PosSyncPanel` loads disconnected (`retailer_name: ""`, `store.name: "Tạp hóa Cô Lan"`), the `Tên gian hàng KiotViet` input value is `""` (not `"Tạp hóa Cô Lan"`).
- [ ] **Step 2: Run targeted vitest to verify RED**
  - Run: `npm test -- src/__tests__/auth-and-shell.test.tsx src/__tests__/kiotviet-first-upgrade.test.tsx src/__tests__/account-and-copilot.test.tsx`
  - Expected: FAIL on new assertions.
- [ ] **Step 3: Implement frontend changes**
  - `web/src/lib/api.ts`: change `store_name: string` to `store_name?: string` in `RegisterRequest`.
  - `web/src/pages/AuthPage.tsx`: remove `storeName` state/ref/error/validation/input block and omit `store_name` from `register(...)` call.
  - `web/src/pages/ConnectKiotVietPage.tsx`: change label to `Tên gian hàng KiotViet`, set `autoComplete="off"`, `autoCorrect="off"`, `autoCapitalize="off"`, `spellCheck={false}`, add helper `<p>` mentioning `.kiotviet.vn`.
  - `web/src/components/PosSyncPanel.tsx`: change `setRetailerName(cfg.retailer_name || store?.name || "")` to `setRetailerName(cfg.retailer_name || "")`.
- [ ] **Step 4: Run targeted vitest to verify GREEN**
  - Run: `npm test -- src/__tests__/auth-and-shell.test.tsx src/__tests__/kiotviet-first-upgrade.test.tsx src/__tests__/account-and-copilot.test.tsx`
  - Expected: PASS.

---

### Task 3: Full Verification Suite

- [ ] **Step 1:** Run full Python backend test suite (`pytest` in `retailpilot_ai/`).
- [ ] **Step 2:** Run full frontend Vitest suite (`npm test` in `retailpilot_ai/web/`).
- [ ] **Step 3:** Run TypeScript check (`npm run typecheck`) and production build (`npm run build`) in `retailpilot_ai/web/`.
