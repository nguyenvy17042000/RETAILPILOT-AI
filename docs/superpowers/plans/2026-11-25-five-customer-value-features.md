# Five Customer-Value Features (Phương án B) Implementation Plan

> **For agentic workers:** Implementing natively task-by-task with TDD & full verification before live rollout.

**Goal:** Deliver all 5 customer-value features (Daily Action Center, Proactive Morning Digest Email, OR-Tools Budget Trade-off Comparison, Overstock Capital Release & Discount Simulator, and Real 30-Day Impact Report) on RetailPilot AI's existing KiotViet-API-only SaaS stack.

**Architecture:** Additive SQLAlchemy columns (`stores` digest preferences), 1 new backend service (`api/services/morning_digest_service.py`), 4 new/extended API endpoints (`/dashboard/summary`, `/dashboard/impact`, `/orders/compare-budgets`, `/store/morning-digest/*`), and 3 focused frontend components (`BudgetComparisonCard`, `OverstockReleasePanel`, `ImpactReportCard`) integrated seamlessly into `HomePage`, `OrdersPage`, `ProductDetailDrawer`, and `AccountPage`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Google OR-Tools MIP, Resend REST API, React 19, TypeScript 5.7, Tailwind CSS v4, Recharts, Vitest, Pytest.

**Spec:** `docs/superpowers/specs/2026-11-25-five-customer-value-features-design.md`

## Global Constraints
- Keep KiotViet API-only flow intact (no Excel upload UI changes, no KiotViet cost-filtering changes).
- Never modify `.env` admin credentials (`ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_API_KEY`).
- Preserve existing accessibility labels (`aria-label="Việc cần xử lý"`, `aria-label="Điều hướng cài đặt tài khoản"`, preset buttons `Tiết kiệm / Cân bằng / Mở rộng`).
- No `<div>` or `<p>` nested inside `<button>` (use `<span>`).
- Plain Vietnamese copy without banned engineering jargon (`OR-Tools`, `MIP`, `WAPE`, `FIFO`, `ML`).

## Review Focus
- Store with `< 2` snapshots on `/api/v1/dashboard/impact`: must return `has_baseline_comparison: false`, `None` deltas, and non-crashing baseline UI (never fabricated deltas).
- Morning digest scheduler idempotency: running scheduler twice in the same VN hour/day must send at most 1 email per store, and must skip stores with `should_send == False` or non-email identifiers.
- Budget comparison with tiny or zero `recommended_spend`: must still produce valid, unique positive tiers without division-by-zero or OR-Tools errors.
- Discount margin simulator when `discount >= breakEvenDiscount`: must warn clearly of unit loss (negative margin) and never show positive profit or invented sales lift.
- Existing frontend tests that do not mock `/dashboard/impact`, `/orders/compare-budgets`, or `/store/morning-digest/preview`: components must degrade gracefully without throwing errors.

---

### Task 1: Backend — Store Digest Columns, Morning Digest Service & Scheduler Integration
**Files:**
- Modify: `api/models.py`, `api/db.py`, `api/schemas.py`, `api/routers/store.py`, `api/services/pos_scheduler.py`
- Create: `api/services/morning_digest_service.py`
- Test: `tests_api/test_five_customer_value_features.py`

### Task 2: Backend — Dashboard Summary Extensions, 30-Day Impact API & Budget Trade-off Comparison API
**Files:**
- Modify: `api/schemas.py`, `api/routers/dashboard.py`, `api/routers/orders.py`
- Test: `tests_api/test_five_customer_value_features.py`

### Task 3: Frontend — API Types, Daily Action Center & 30-Day Impact Report on HomePage
**Files:**
- Modify: `web/src/lib/api.ts`, `web/src/pages/HomePage.tsx`
- Create: `web/src/components/ImpactReportCard.tsx`
- Test: `web/src/__tests__/five-customer-value-features.test.tsx`

### Task 4: Frontend — Morning Digest Settings & Live Preview on AccountPage
**Files:**
- Modify: `web/src/pages/AccountPage.tsx`
- Test: `web/src/__tests__/five-customer-value-features.test.tsx`

### Task 5: Frontend — Budget Trade-off Comparison on OrdersPage & Overstock Release Simulator in ProductDetailDrawer
**Files:**
- Create: `web/src/components/BudgetComparisonCard.tsx`, `web/src/components/OverstockReleasePanel.tsx`
- Modify: `web/src/pages/OrdersPage.tsx`, `web/src/components/ProductDetailDrawer.tsx`
- Test: `web/src/__tests__/five-customer-value-features.test.tsx`

### Task 6: Full Automated Verification, Docs Sync, Production Build & Live Rollout
**Files:**
- Modify: `README.md`, `BAO_CAO_HIEN_TAI_RETAILPILOT_AI.md`
- Verify: `pytest tests tests_api -q`, `npm run typecheck`, `npm run test`, `npm run build`, restart Uvicorn, verify `https://retailpilot.tutorhub.id.vn/`.
