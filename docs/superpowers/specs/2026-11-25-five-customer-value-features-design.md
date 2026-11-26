# Five Customer-Value Features (Phương án B) — Design Spec

**Date:** 2026-11-25  
**Scope:** Phương án B — Implement the 5 customer-value features on top of RetailPilot AI's existing KiotViet-API-only architecture & Simplified IA, without re-enabling manual Excel upload or modifying KiotViet cost-filtering logic.

---

## 1. Intent & Goals

Shift RetailPilot AI's day-to-day owner experience from passive reporting to **daily decision execution & working-capital trade-off visibility**:
1. **Daily Action Center (`/app`):** Surface today's concrete actions (`Việc cần làm hôm nay`) first—low-stock urgency (`<= 2` days), capital tied in overstock, missing-cost data gaps, and KiotViet sync freshness.
2. **Proactive Morning Digest (`Bản tin nhập hàng buổi sáng`):** Opt-in daily email via existing Resend/SMTP pipeline + `PosSyncScheduler` (default `07:00` VN time, only when actionable issues exist), with live preview & send-test button in `/app/settings`.
3. **Budget Trade-off Comparison (`So sánh các phương án sử dụng vốn` on `/app/orders`):** Run real OR-Tools MIP across 4 budget tiers around store demand and show spend, remaining capital, restocked SKUs, and **remaining at-risk SKUs** side-by-side.
4. **Overstock Capital Release Plan (`ProductDetailDrawer` on `/app/products`):** Provide 4 concrete handling actions + an honest, deterministic **discount margin simulator** (unit profit & break-even discount, never fabricating sales-lift percentages).
5. **30-Day Real Impact Report (`Hiệu quả sử dụng RetailPilot AI` on `/app`):** Aggregate real confirmed `PurchaseOrder` rows and real `AnalysisSnapshot` history over 30 days with honest baseline handling when `< 2` snapshots exist.

## 2. Non-Goals & Constraints

- **No Excel upload UI:** Keep `/app/connect` 100% KiotViet API-only.
- **No KiotViet sync cost-filter changes:** Keep existing `pos_sync_service.py` filtering intact.
- **No fabricated numbers:** Every KPI comes from real OR-Tools / DB snapshots / POs; assumptions (e.g., 22.5 min saved per confirmed order) and baseline limitations are explicitly disclosed.
- **Preserve Simplified IA:** Keep the 4-item navigation shell (`/app`, `/app/orders`, `/app/products`, `/app/assistant`) + `/app/settings`.
- **Zero regressions:** Preserve all existing accessibility landmarks (including `aria-label="Việc cần xử lý"` on `/app`, existing preset buttons on `/app/orders`, existing 4 settings sections on `/app/settings`) and keep 100% of existing 223 backend + 108 frontend tests passing.

## 3. Approaches Considered

- **Approach A (5 features + KiotViet Excel fallback + price-source/missing-cost overhaul):** Broader commercial coverage for lower KiotViet tiers, but adds upload UX & alters sync semantics.
- **Approach B (Selected — Pure 5 features on existing KiotViet API-only core):** Focused, zero disruption to KiotViet sync/cost pipelines, leverages existing OR-Tools MIP, Resend email, `PosSyncScheduler`, `AnalysisSnapshot`, and `PurchaseOrder` tables directly.

## 4. Technical Design

### 4.1. Feature 1 — Daily Action Center
- **Backend:** Extend `DashboardSummaryOut` (`api/schemas.py`, `api/routers/dashboard.py`) with additive fields:
  - `urgent_low_stock_2d_count: int = 0` (SKUs classified `"low"` with `days_of_cover <= 2.0`).
  - `last_synced_at: datetime | None = None` (from `PosConnection.last_synced_at` or active `DatasetUpload.created_at`).
- **Frontend:** Upgrade `HomePage.tsx` action block (preserving `aria-label="Việc cần xử lý"`) with heading `Việc cần làm hôm nay`, formatted VN weekday/date (`Thứ ..., dd/MM`), 3 structured action rows (`Lên đơn nhập →`, `Xem hàng hóa →`, `Kiểm tra dữ liệu →`), and sync freshness footer.

### 4.2. Feature 2 — Proactive Morning Digest Email
- **Schema / DB (`api/models.py`, `api/db.py`):** Add safe additive columns on `stores`:
  - `morning_digest_enabled` (`BOOLEAN NOT NULL DEFAULT FALSE`)
  - `morning_digest_hour_vn` (`INTEGER NOT NULL DEFAULT 7`, range `5..10`)
  - `morning_digest_last_sent_date` (`VARCHAR(16) NULL`, VN `YYYY-MM-DD` idempotency guard)
- **Service (`api/services/morning_digest_service.py`):**
  - `build_morning_digest_preview(db, store)` computes real low-stock count, urgent `<= 2d` count, overstock count & capital, balanced OR-Tools recommended budget, missing-cost count, and `should_send`.
  - `render_morning_digest_email(...)` renders clean Vietnamese plain text + HTML card with CTA `{app_public_url}/app/orders`.
  - `send_store_morning_digest(db, settings, store, *, force=False, now_utc=None)` delivers via `send_transactional_email` (Resend / SMTP / local outbox) and updates `morning_digest_last_sent_date`.
  - `run_due_morning_digests(db, settings, now_utc=None)` wired into `PosSyncScheduler._loop()` under the same PostgreSQL advisory lock.
- **Endpoints (`api/routers/store.py`):**
  - Extend `GET/PATCH /api/v1/store` with `morning_digest_enabled`, `morning_digest_hour_vn`, `morning_digest_last_sent_date`.
  - `GET /api/v1/store/morning-digest/preview`
  - `POST /api/v1/store/morning-digest/send-test` (owner-only, `force=True`)
- **Frontend (`web/src/pages/AccountPage.tsx`):** Add `Bản tin nhập hàng buổi sáng` settings card inside the `store` section with enable toggle, VN hour selector (`06:00–09:00`), live preview card, and `Gửi thử bản tin ngay` button.

### 4.3. Feature 3 — Budget Trade-off Comparison
- **Backend (`api/schemas.py`, `api/routers/orders.py`):**
  - `POST /api/v1/orders/compare-budgets` (`OrderCompareBudgetsRequest` → `OrderCompareBudgetsResponse`):
    - Accepts `horizon_days` (`7|14|30`), `risk_level` (`expected|optimistic`), optional `budgets_vnd` (2–6 positive VND tiers).
    - When `budgets_vnd` omitted, derives 4 clean rounded tiers (`~55%`, `~80%`, `~105%`, `~130%` of unconstrained `recommended_spend`, rounded cleanly to `500_000` or `100_000`, strictly ascending & unique).
    - Runs real `solve_ortools_mip` per tier and returns: `budget_vnd`, `label`, `spent_vnd`, `remaining_vnd`, `restocked_item_count`, `still_at_risk_count` (SKUs with positive `unmet_need` whose post-order supply `< demand`, excluding negative-margin/late-delivery-blocked SKUs), `projected_gross_profit_vnd`, and deterministic Vietnamese `summary_text`.
- **Frontend (`web/src/components/BudgetComparisonCard.tsx`, `web/src/pages/OrdersPage.tsx`):**
  - Interactive budget pills + 4-tile readout (`Tiền nhập dự kiến`, `Vốn còn lại`, `Mặt hàng được bổ sung`, `Hàng còn nguy cơ thiếu`) + horizontal comparison bars (`So sánh rủi ro thiếu hàng`) + 1-click button to apply the selected tier as custom budget in `/app/orders`.

### 4.4. Feature 4 — Overstock Capital Release Plan & Discount Margin Simulator
- **Frontend (`web/src/components/OverstockReleasePanel.tsx`, `web/src/components/ProductDetailDrawer.tsx`):**
  - Shown for any SKU with `item.status === "overstock"`.
  - Displays current stock, tied-up capital, 4 structured actions (`Tạm dừng nhập thêm`, `Mô phỏng giảm giá`, `Bán theo combo`, `Theo dõi tốc độ tiêu thụ`), and interactive discount simulator (`0% / 5% / 10% / 15% / 20%` + custom `%`):
    - New unit price, unit gross profit (`newPrice - unitCost`), gross margin `%`, max break-even discount `%`, explicit loss warning when `newPrice <= unitCost`, and explicit honesty disclaimer (does not guess sales-lift elasticity).

### 4.5. Feature 5 — 30-Day Real Impact Report
- **Backend (`api/schemas.py`, `api/routers/dashboard.py`):**
  - `GET /api/v1/dashboard/impact?days=30` (`DashboardImpactOut`):
    - Counts non-cancelled `PurchaseOrder` rows in `[now - days, now]` (`orders_used_count`, `total_ordered_vnd`, `estimated_hours_saved = round(orders_used_count * 0.375, 1)` with explicit assumption text).
    - Scans `AnalysisSnapshot` rows for `store.id` in window (or latest snapshots), computing each snapshot's real `overstock_capital_vnd` and `low_stock_rate_pct` using existing `_classify_inventory_status` logic.
    - Deduplicates cleanly into chronological trend points (`overstock_trend`), computing real `overstock_capital_delta_vnd` and `low_stock_rate_delta_pct` ONLY when `>= 2` snapshots exist; otherwise sets `has_baseline_comparison = False` and `None` deltas.
- **Frontend (`web/src/components/ImpactReportCard.tsx`, `web/src/pages/HomePage.tsx`):**
  - Placed cleanly at the bottom of `/app`: 4 KPI cards (`Phương án đã sử dụng`, `Thời gian lập đơn tiết kiệm`, `Vốn trong hàng tồn nhiều`, `Tỷ lệ mặt hàng thiếu hàng`) + Recharts `LineChart` of `Vốn trong nhóm hàng tồn nhiều` + honest provenance/baseline note.
