# Single Store Name Onboarding Design (Option 2)

**Date:** 2026-11-25
**Status:** Approved

## Intent & Problem

New owners currently feel forced to enter their grocery store name twice in a row:
1. On `/register` (`AuthPage.tsx`), they must fill **Tên cửa hàng** (`store_name`, e.g. `Tạp hóa Cô Lan`).
2. Immediately after registration redirects to `/app/connect` (`ConnectKiotVietPage.tsx`), Step 1 asks for **Tên gian hàng** (`retailer_name`, e.g. `taphoacolan`) without inline `.kiotviet.vn` guidance and with matching `autoComplete="organization"`.
3. In addition, `PosSyncPanel.tsx` falls back to `store.name` when `retailer_name` is empty, leaking Vietnamese display names into the KiotViet slug input.

## Technical Constraint

KiotViet Open API does not expose a human-readable Vietnamese store display name; it only accepts `retailer_name` (the ASCII slug before `.kiotviet.vn`) and returns branch names. `Store.name` (`NOT NULL`) is still used across `AppShell`, `HomePage`, `OrdersPage` Zalo/PDF slips, `AdminPage`, and `AccountPage`.

## Approaches Considered

1. **Keep both fields, clarify `/app/connect` as URL slug** — solves confusion, but still asks for a store/shop name on two consecutive screens.
2. **Remove `Tên cửa hàng` from `/register`, ask only once on `/app/connect` (Selected)** — eliminates duplicate entry during onboarding while preserving `Store.name` editing in Account Settings and full API backward compatibility.

## Approved Design

1. **Registration (`/register` + `POST /api/v1/auth/register`)**
   - Remove the **Tên cửa hàng** field from `AuthPage.tsx` (only `Họ và tên`, `Email`, `Mật khẩu` remain).
   - Make `RegisterRequest.store_name` optional (`str | None = None`, whitespace-only treated as omitted) in both `api/schemas.py` and `web/src/lib/api.ts`.
   - When `store_name` is omitted, create `Store` with `DEFAULT_STORE_NAME = "Cửa hàng của bạn"`. Explicit non-empty `store_name` values continue to work unchanged for backward compatibility.

2. **KiotViet Connection (`/app/connect` + `PUT /api/v1/pos-sync/config`)**
   - Update `/app/connect` Step 1 label to **Tên gian hàng KiotViet**, add inline helper text (`Là phần chữ đứng trước .kiotviet.vn trên thanh địa chỉ KiotViet.`), and set `autoComplete="off"`, `spellCheck={false}`, `autoCapitalize="off"`, `autoCorrect="off"`.
   - When `PUT /api/v1/pos-sync/config` saves a live KiotViet connection (`not use_test_mode` and non-empty `retailer_name`), if `store.name.strip() == DEFAULT_STORE_NAME`, automatically set `store.name = conn.retailer_name`. Never overwrite a store name the owner already customized.
   - In Demo mode (`POST /api/v1/pos-sync/demo`), `store.name` remains `"Cửa hàng của bạn"` until the owner edits it in *Cài đặt → Thông tin cửa hàng*.

3. **Settings Cleanup (`PosSyncPanel.tsx`)**
   - Remove `|| store?.name` fallback in `hydrateEditFormFromConfig` so `retailerName` initializes to `cfg.retailer_name || ""` and never leaks Vietnamese display names into the KiotViet slug input.
