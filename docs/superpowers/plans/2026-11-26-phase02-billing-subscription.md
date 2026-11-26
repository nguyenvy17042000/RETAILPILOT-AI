# RetailPilot AI Phase 02 — Billing, Subscription Lifecycle & VietQR Payment Orders Implementation Plan

> **Execution mode:** Parallel file-disjoint subagents across 2 waves (tests intentionally skipped per user instruction; verified via `py_compile`, FastAPI OpenAPI schema boot, and `npx tsc --noEmit`).

**Goal:** Deliver the complete commercial P0 + P1 Billing & Subscription lifecycle (`subscription_plans`, `payment_orders` + per-order VietQR, `/app/checkout` auto-polling + `/app/payment/result`, atomic webhook/admin idempotency & reconciliation, expired backend entitlements, automated lifecycle scheduler + 6 branded billing emails, PDF payment receipts, and refund request management).

**Spec:** [2026-11-25-phase02-billing-subscription-design.md](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/superpowers/specs/2026-11-25-phase02-billing-subscription-design.md)

## Wave 1 (Foundation — 4 Parallel Subagents, Zero File Overlap)
- **P2-W1A:** `api/config.py`, `api/models.py`, `api/db.py`, `api/services/email_templates.py`
- **P2-W1B:** `api/services/billing_service.py`, `api/services/receipt_pdf.py`
- **P2-W1C:** `api/schemas.py`, `api/routers/dashboard.py`, `api/routers/datasets.py`, `api/routers/copilot.py`, `api/routers/auth.py`
- **P2-W1D:** `web/src/lib/api.ts`, `web/src/lib/planIntent.ts`, `web/src/pages/LandingPage.tsx`, `web/src/pages/HomePage.tsx`

## Wave 2 (Routers, Scheduler & UI — 5 Parallel Subagents, Zero File Overlap)
- **P2-W2A:** `api/routers/billing.py`, `api/routers/store.py`, `api/routers/webhooks.py`, `api/main.py`, `api/services/pos_scheduler.py`
- **P2-W2B:** `api/routers/admin.py`
- **P2-W2C:** `web/src/pages/CheckoutPage.tsx`, `web/src/pages/PaymentResultPage.tsx`, `web/src/components/PaywallModal.tsx`, `web/src/App.tsx`
- **P2-W2D:** `web/src/components/billing/RefundRequestModal.tsx`, `web/src/pages/AccountPage.tsx`
- **P2-W2E:** `web/src/components/admin/types.ts`, `web/src/components/admin/AdminBillingQueuePanel.tsx`, `web/src/components/admin/AdminTransactionsTab.tsx`, `web/src/components/admin/AdminStoresTab.tsx`

## Wave 3 (Static & Boot Verification — Zero Production Mutation)
- `python -m py_compile` on all modified/created Python files
- Isolated in-memory FastAPI OpenAPI boot check verifying all new `/api/v1/billing/*` & `/api/v1/admin/*` routes
- `npx tsc --noEmit` inside `web/` confirming 0 TypeScript errors
