# RetailPilot AI — Information Architecture (IA) Simplification Design

Date: 2026-11-25  
Positioning: **KiotViet helps shop owners run daily store operations. RetailPilot AI helps shop owners decide what to reorder and how to allocate capital.** ("Simple frontend, deep backend.")

## Confirmed Product Decisions
1. **AI Assistant Form:** Single dedicated **AI Workspace** (`/app/assistant`) accessed via a distinct `✦ Trợ lý AI` button in the Header and via contextual `"✦ Hỏi AI về mặt hàng này"` triggers (e.g. `ProductDetailDrawer`). No floating quick-copilot drawer in `AppShell`.
2. **Public Pricing:** Keep standalone `/pricing` page intact (full 3-tier comparison + FAQ + plan deep-link) AND add a concise Pricing Summary section directly on `LandingPage.tsx`.
3. **Full Scope (P0 + P1 + P2):** Execute all IA consolidation across `/app`, route modernization with backward-compatible redirects, Settings consolidation, and Landing pricing summary.

## New Route Map & Backward Compatibility

| Surface | Canonical Route | Legacy Redirects (Preserve Query String) |
| --- | --- | --- |
| Public Landing | `/` | — |
| Public Pricing | `/pricing` | — |
| Auth | `/login`, `/register` | — |
| KiotViet Onboarding | `/app/connect` | — |
| 01. Tổng quan (Overview + Overall Forecast) | `/app` | `/app/forecast` -> `/app` |
| 02. Nhập hàng (PO Lifecycle + History) | `/app/orders` (`?tab=new\|history`) | `/app/account?section=history\|orders` -> `/app/orders?tab=history` |
| 03. Hàng hóa (Inventory + SKU Forecast + Drawer) | `/app/products` (`?status=low\|overstock\|healthy\|incoming`) | `/app/inventory` -> `/app/products` |
| 04. Trợ lý AI (AI Workspace) | `/app/assistant` | `/app/copilot` -> `/app/assistant` |
| 05. Cài đặt (Store, KiotViet & Data Quality, Billing, AI & Rules) | `/app/settings` (`?section=store\|kiotviet\|quality\|billing\|ai`) | `/app/account`, `/app/account/data` -> `/app/settings` |
| Admin Console | `/admin` | — |

## Screen-by-Screen Design

### 1. Header Navigation & Store Dropdown (`AppShell.tsx`)
- **Primary Desktop Nav (`aria-label="Điều hướng chính"`):** Strictly **3 operational tabs**:
  1. `Tổng quan` (`/app`)
  2. `Nhập hàng` (`/app/orders`)
  3. `Hàng hóa` (`/app/products`)
- **Dedicated AI Button (separate from the 3 operational tabs):** Outlined emerald pill `✦ Trợ lý AI` linking to `/app/assistant` (highlighted solid tint when active).
- **Compact Right Utilities:**
  - Compact KiotViet live sync button (`● KiotViet` + sync time on hover/label, click for quick sync).
  - Upgraded **Store Dropdown** (`role="menu"`, `aria-label="Menu cửa hàng và tài khoản"`):
    - Header: Store name + KiotViet branch name (when connected) + KiotViet connected status badge (`Đã kết nối KiotViet` / `Chưa kết nối KiotViet`) + subscription status pill (`Dùng thử còn X ngày` / `Gói VIP` / `Gói đang hoạt động` / `Hết hạn dùng thử`) + `Nâng cấp` link (hidden for lifetime VIP).
    - Menu items leading to `/app/settings?section=...`:
      - `Cài đặt cửa hàng` (`/app/settings?section=store`)
      - `Kết nối & dữ liệu KiotViet` (`/app/settings?section=kiotviet`)
      - `Gói cước & thanh toán` (`/app/settings?section=billing`)
      - `Trợ lý AI & bảo mật` (`/app/settings?section=ai`)
    - Separator + `Đăng xuất`.
- **Mobile Bottom Bar (`< 1024px`):** Clean 4-column bar (`Tổng quan`, `Nhập hàng`, `Hàng hóa`, `Trợ lý AI`).

### 2. Tổng quan (`HomePage.tsx`) — Merged Dashboard + Overall Forecast
Answers exactly three questions: *How is the store doing? What is coming next? What should I do today?*
- **Top Header:** `Tổng quan cửa hàng` + concise subtitle + `HorizonSwitcher` (`7 ngày` / `14 ngày` / `30 ngày`).
- **Primary Decision Banner (Green Hero Card):**
  - `Đề xuất nhập hàng {tuần này / 2 tuần tới / tháng này}`
  - Headline: `{N} mặt hàng · {spendNeeded}` (with budget caption `Phương án theo ngân sách {budgetVnd}` and optional full-need hint if `fullNeed > budget`)
  - Primary CTA button: `Lên đơn nhập ngay →` (`/app/orders`, pre-hydrating `draftBudgetVnd`)
- **3 Decision KPI Cards:**
  1. `Doanh thu dự báo` (formatted compact VND + trend delta % vs baseline from `/api/v1/forecast` + info trigger for Forecast Method & Scope modal)
  2. `Hàng sắp hết` (`{low_stock_count} mặt hàng` + soonest stockout hint -> links to `/app/products?status=low`)
  3. `Vốn trong hàng tồn nhiều` (`{overstock_capital_vnd}` + `{overstock_count} mặt hàng` -> links to `/app/products?status=overstock`)
- **Balanced 2-Column Analytical + Action Row (eliminates duplicated long reorder & overstock lists):**
  - **Left (7 cols): `So sánh doanh thu dự báo`**
    - Clean Recharts `BarChart` comparing historical baselines (`TB toàn kỳ`, `TB 3 tháng`, etc.) vs `Dự báo` normalized to `{horizonDays}` days.
    - Subtle button `Phương pháp dự báo` opening a clean **Forecast Method & Reliability Modal** (showing source, complete months, ML vs fallback breakdown, potential vs achievable revenue — replacing noisy top banners).
  - **Right (5 cols): `Việc cần xử lý`** (Triage Action List, each row clickable with status dot & chevron):
    - `{low_stock_count} mặt hàng có nguy cơ hết` -> `/app/products?status=low`
    - `{overstock_count} mặt hàng tồn quá nhiều` -> `/app/products?status=overstock`
    - `{missing_cost_count} mã thiếu giá vốn` (shown when `!isDemoMode && missingCostCount > 0`) -> `/app/settings?section=quality`
    - Clean positive state when zero urgent issues exist.
- **Quiet 1-line Data Source Footer:** `Nguồn dữ liệu: KiotViet · {analyzed}/{total} mặt hàng đủ điều kiện phân tích` (linking to `/app/settings?section=quality` if issues exist).

### 3. Hàng hóa (`InventoryPage.tsx` -> Products Workspace) & `ProductDetailDrawer.tsx`
- **Page Heading:** `Hàng hóa` — `Phân tích tồn kho và nhu cầu bán trong {horizonDays} ngày tới`.
- **Filter Chips:** `Tất cả`, `Sắp hết`, `Tồn nhiều`, `Ổn định`, `Chờ nhập` (matching wireframe & existing backend counts).
- **Sort Options:** Add `Bán chạy nhất (nhu cầu cao)` (`demand_desc`) alongside `Sắp hết trước`, `Vốn tồn cao nhất`, etc., replacing the standalone "Fast Movers" list from the deleted Forecast page.
- **Desktop Table Columns:**
  `Sản phẩm` (name + inline status badge + SKU/supplier) | `Tồn kho` | `Chờ nhập` | `Dự kiến bán` (`scaled_demand` + unit, sortable) | `Đủ bán` (sortable) | `Vốn tồn` (sortable) | `Hành động`.
- **Upgraded `ProductDetailDrawer.tsx`:**
  - **2x2 Top Metrics:** `Tồn hiện tại` | `Chờ nhập` | `Nhu cầu {horizonDays} ngày` | `Dự kiến đủ bán`.
  - **Demand Coverage Bar (`Khả năng đáp ứng nhu cầu`):** Visual stacked progress bar comparing `Tồn thực tế` + `Hàng chờ nhập` against `Nhu cầu {horizonDays} ngày`, with a plain-Vietnamese coverage conclusion (sufficient on hand / sufficient if incoming arrives on time / shortage requiring reorder).
  - **Footer CTAs:**
    - Secondary button: `✦ Hỏi AI về mặt hàng này` — sets `selectedProduct`, navigates to `/app/assistant` with a prefilled product analysis prompt.
    - Primary button: `+ Thêm vào đơn nhập` / `Xem phương án nhập hàng` (respecting negative-margin lock & overstock confirmation).

### 4. Nhập hàng (`OrdersPage.tsx`)
- Kept as the central Purchase Order Lifecycle workspace (`Lập đơn mới` + `Lịch sử đơn nhập`), updating internal links pointing to `/app/settings?section=quality`.

### 5. Trợ lý AI (`CopilotPage.tsx`) & Cài đặt (`AccountPage.tsx`)
- **Single Source of Truth for Store Rules:**
  - Enhance `StoreRulesPanel.tsx` with `embedded?: boolean` mode (`StoreRulesCard`) rendering inline inside `AccountPage.tsx` under `section="ai"` (`Trợ lý AI & bảo mật`), right below AI Mode / Masking and above `AiUsageAndAuditPanel`.
  - Remove the duplicate slide-over `StoreRulesPanel` from `CopilotPage.tsx` sidebar; replace sidebar's `Quy tắc cửa hàng` button with a clean `<Link to="/app/settings?section=ai#store-rules">` carrying the active rule count badge, and update `ContextBar` memory pill click to navigate to `/app/settings?section=ai#store-rules`.
  - Handle incoming navigation state `{ askProductPrompt?: string; product?: SelectedProductContext }` in `CopilotPage.tsx` so clicking `"✦ Hỏi AI về mặt hàng này"` from `ProductDetailDrawer` starts with the product context pill active and the question prefilled (ready to send or inspect).
- **Settings Page (`AccountPage.tsx`, canonical `/app/settings`):**
  - Heading: `Cài đặt`.
  - Clean sidebar navigation keeping all 5 sections (`Thông tin cửa hàng`, `Kết nối KiotViet`, `Chất lượng dữ liệu`, `Gói cước & thanh toán`, `Trợ lý AI & bảo mật`) using `/app/settings?section=...`.

### 6. Public Landing Page (`LandingPage.tsx`)
- Keep `/pricing` standalone page intact (updating logged-in plan link to `/app/settings?section=billing&plan=...`).
- Add a calm, scannable **Pricing Summary** section (`Chi phí minh bạch cho cửa hàng`) before the closing CTA band on `LandingPage.tsx` summarizing `Dùng thử 14 ngày (0đ)`, `Gói tháng (199.000đ/tháng)`, `Gói năm (1.990.000đ/năm · Tiết kiệm 17%)`, with CTA links to `/register` and `/pricing`.

## Verification Criteria
- `npm run typecheck` passes with 0 errors.
- `npm run build` succeeds cleanly.
- Dedicated IA tests verify:
  - 3 operational nav tabs + separate `Trợ lý AI` header link + upgraded Store Dropdown + legacy redirects (`/app/forecast` -> `/app`, `/app/inventory?status=low` -> `/app/products?status=low`, `/app/copilot` -> `/app/assistant`, `/app/account?section=billing` -> `/app/settings?section=billing`).
  - Merged `Tổng quan` renders Decision Hero, 3 KPIs, `So sánh doanh thu dự báo` chart, `Phương pháp dự báo` modal, and `Việc cần xử lý` triage list (without duplicated long reorder/overstock lists).
  - `Hàng hóa` displays `Dự kiến bán` column, `Bán chạy nhất` sort, and `ProductDetailDrawer` with 4 top metrics (`Tồn hiện tại`, `Chờ nhập`, `Nhu cầu X ngày`, `Dự kiến đủ bán`), `Khả năng đáp ứng nhu cầu` bar, and `Hỏi AI về mặt hàng này` handoff to `/app/assistant`.
  - `Cài đặt → Trợ lý AI & bảo mật` hosts inline Store Rules CRUD, while `CopilotPage` links there cleanly.
  - `LandingPage` includes concise Pricing Summary while keeping all existing `auth-and-shell.test.tsx`, `admin-commercial-console.test.tsx`, `copilot-provider.test.tsx`, `copilot-v3-components.test.tsx`, `copilot-v3-pages.test.tsx`, `orders-handoff.test.tsx` passing.
