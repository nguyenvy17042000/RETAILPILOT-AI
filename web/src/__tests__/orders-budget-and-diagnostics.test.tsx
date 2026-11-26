import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SyncDiagnosticsCard } from "../components/SyncDiagnosticsCard";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { OrdersPage } from "../pages/OrdersPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeOrderPlan(budgetVnd: number, totalCostVnd: number) {
  return {
    horizon_days: 7,
    budget_vnd: budgetVnd,
    preset_mode: "balanced",
    presets: [
      { mode: "saving", label: "Tiết kiệm", budget_vnd: 3_000_000, description: "Ưu tiên món sắp hết" },
      { mode: "balanced", label: "Cân bằng", budget_vnd: budgetVnd, description: "Đủ bán 7 ngày" },
      { mode: "strong", label: "Bán mạnh", budget_vnd: 12_000_000, description: "Dự trữ rộng hơn" },
    ],
    total_cost_vnd: totalCostVnd,
    remaining_budget_vnd: Math.max(0, budgetVnd - totalCostVnd),
    projected_revenue_vnd: 12_000_000,
    projected_gross_profit_vnd: 2_400_000,
    new_purchase_gross_profit_vnd: 1_100_000,
    opening_stock_gross_profit_vnd: 1_300_000,
    selected_items_count: 1,
    solver_status: "OPTIMAL",
    warnings: [],
    missing_cost_count: 0,
    items: [
      {
        sku: "SKU-01",
        product_name: "Mì Hảo Hảo thùng 30 gói",
        unit: "thùng",
        supplier: "NPP Hoàng Gia",
        opening_stock: 4,
        incoming_stock: 10,
        demand: 20,
        unmet_need: 6,
        days_of_cover: 2.1,
        inventory_status: "low",
        purchase_unit_cost: totalCostVnd,
        ref_price: totalCostVnd + 200_000,
        pack_size: 1,
        minimum_order_qty: 1,
        lead_time_days: 2,
        recommended_qty: 1,
        order_qty: 1,
        final_qty: 1,
        subtotal_vnd: totalCostVnd,
        new_purchase_gross_profit_vnd: 200_000,
        is_negative_margin: false,
        reason: "Sắp hết hàng trong 2,1 ngày",
        decision_reason: "Ưu tiên nhập để không đứt hàng",
      },
    ],
    supplier_groups: [
      {
        supplier: "NPP Hoàng Gia",
        item_count: 1,
        total_vnd: totalCostVnd,
        items: [],
      },
    ],
  };
}

describe("Audit regression fixes: Orders remaining budget % & SyncDiagnostics completeness warnings", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("OrdersPage displays exact remaining budget % (0,0% when 0đ left; 25,0% when 25% left) and shows default terms badge in detail drawer", async () => {
    let activePlan = makeOrderPlan(8_000_000, 8_000_000); // 0đ remaining -> MUST show 0,0%, NOT 100,0%

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse({
          user: { id: 1, identifier: "owner@example.com", full_name: "Chủ tiệm", role: "owner", created_at: "2026-11-01T00:00:00Z" },
          store: {
            id: 1,
            owner_id: 1,
            name: "Tạp hóa Minh Tâm",
            business_type: "grocery",
            pos_source: "kiotviet",
            default_budget_vnd: 8_000_000,
            default_horizon_days: 7,
            column_mappings_json: {},
            ai_cloud_enabled: true,
            ai_mask_cost: false,
            active_upload_id: 10,
            is_demo_mode: false,
            created_at: "2026-11-01T00:00:00Z",
            pos_sync_summary: {
              connected: true,
              retailer_name: "taphoa",
              branch_name: "Chi nhánh chính",
              last_synced_at: "2026-11-25T05:00:00Z",
              last_sync_status: "ready",
            },
          },
          subscription: {
            id: 1,
            store_id: 1,
            plan_code: "trial",
            status: "trialing",
            trial_ends_at: "2026-12-09T00:00:00Z",
            current_period_end: null,
            upgrade_request_note: null,
            upgrade_requested_at: null,
            updated_at: "2026-11-25T00:00:00Z",
            days_remaining: 14,
          },
        });
      }
      if (parsed.pathname === "/api/v1/orders/optimize") {
        return jsonResponse(activePlan);
      }
      if (parsed.pathname === "/api/v1/orders") {
        return jsonResponse([]);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse({
          provider: "kiotviet",
          retailer_name: "taphoa",
          has_credentials: true,
          use_test_mode: false,
          auto_sync_enabled: true,
          sync_hour_vn: 22,
          branch_id: 1,
          branch_name: "Chi nhánh chính",
          branches: [],
          suppliers: [{ id: 10, code: "NCC1", name: "NPP Hoàng Gia" }],
          last_sync_diagnostics: null,
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const qc1 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = render(
      <QueryClientProvider client={qc1}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app/orders" element={<OrdersPage />} />
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Ngân sách còn lại (0,0%)")).toBeInTheDocument();
    });
    expect(screen.queryByText("Ngân sách còn lại (100,0%)")).not.toBeInTheDocument();

    // Open detail drawer and verify default buying terms badge + incoming arrival transparency
    const user = userEvent.setup();
    const itemButtons = screen.getAllByRole("button", { name: /Mì Hảo Hảo thùng 30 gói/i });
    await user.click(itemButtons[0]);
    await waitFor(() => {
      expect(screen.getByText("Mặc định hệ thống")).toBeInTheDocument();
    });
    expect(screen.getByText(/mặc định dự kiến giao sau ~2 ngày/i)).toBeInTheDocument();
    unmount();

    // Second render: 25% budget remaining (2.000.000đ out of 8.000.000đ)
    activePlan = makeOrderPlan(8_000_000, 6_000_000);
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc2}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app/orders" element={<OrdersPage />} />
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Ngân sách còn lại (25,0%)")).toBeInTheDocument();
    });
  });

  it("SyncDiagnosticsCard displays pagination/PO sync warnings and analyzed revenue coverage share", () => {
    render(
      <SyncDiagnosticsCard
        variant="full"
        diagnostics={{
          sync_mode: "full_12m",
          branch_name: "Chi nhánh chính",
          total_catalog_skus: 38,
          synced_skus: 18,
          skipped_missing_cost_count: 20,
          skipped_unsold_count: 0,
          skipped_incomplete_invoice_lines: 4,
          cancelled_invoices_excluded: 2,
          complete_months_count: 8,
          ml_available: true,
          data_truncated: true,
          incoming_po_sync_status: "failed",
          analyzed_revenue_share_pct: 84.5,
          sync_warnings: [
            "Danh mục hàng hóa KiotViet chạm giới hạn phân trang (5000/6200 mặt hàng được đọc).",
            "Không đọc được danh sách phiếu nhập tạm (/purchaseorders) từ KiotViet — số lượng Hàng đang về có thể chưa đầy đủ.",
          ],
          skipped_missing_cost_skus: [
            { sku: "SP-01", product_name: "Kẹo dẻo", reason: "Thiếu giá vốn" },
          ],
          skipped_unsold_skus: [],
        }}
      />
    );

    expect(screen.getByText(/Cảnh báo độ đầy đủ dữ liệu đồng bộ từ KiotViet/i)).toBeInTheDocument();
    expect(screen.getByText(/5000\/6200 mặt hàng được đọc/i)).toBeInTheDocument();
    expect(screen.getByText(/\/purchaseorders/i)).toBeInTheDocument();
    expect(screen.getByText(/bao phủ 84,5% doanh thu kỳ đồng bộ/i)).toBeInTheDocument();
  });
});
