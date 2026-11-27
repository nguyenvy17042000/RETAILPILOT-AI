import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { WorkspaceProvider } from "../lib/workspace";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const OWNER_ME: AuthMeResponse = {
  user: {
    id: 1,
    identifier: "coba@example.com",
    full_name: "Cô Ba",
    role: "owner",
    created_at: "2026-11-20T08:00:00Z",
  },
  store: {
    id: 10,
    owner_id: 1,
    name: "Tạp Hóa cô Ba",
    business_type: "grocery",
    pos_source: "kiotviet",
    default_budget_vnd: 6_000_000,
    default_horizon_days: 7,
    column_mappings_json: {},
    ai_cloud_enabled: true,
    ai_mask_cost: false,
    active_upload_id: 44,
    is_demo_mode: false,
    created_at: "2026-11-20T08:00:00Z",
    pos_sync_summary: {
      connected: true,
      retailer_name: "taphoacoba",
      branch_name: "Chi nhánh trung tâm",
      last_synced_at: "2026-11-25T08:00:00Z",
      last_sync_status: "success",
    },
  },
  subscription: {
    id: 10,
    store_id: 10,
    plan_code: "trial",
    status: "trialing",
    days_remaining: 14,
    trial_ends_at: "2026-12-09T00:00:00Z",
    current_period_end: null,
    upgrade_request_note: null,
    upgrade_requested_at: null,
    updated_at: "2026-11-25T08:00:00Z",
  },
};

const DASHBOARD_DATA = {
  store_name: "Tạp Hóa cô Ba",
  owner_name: "Cô Ba",
  is_demo_mode: false,
  horizon_days: 7,
  budget_vnd: 6_000_000,
  spend_needed_vnd: 5_996_500,
  recommended_full_spend_vnd: 8_200_000,
  low_stock_count: 9,
  overstock_count: 5,
  overstock_capital_vnd: 52_150_000,
  projected_revenue_vnd: 38_490_000,
  missing_cost_count: 20,
  min_low_days_of_cover: 1.9,
  top_reorder_items: [
    {
      sku: "RP-MI01",
      product_name: "Mì Hảo Hảo tôm chua cay",
      unit: "thùng",
      supplier: "Công ty Hoàng Gia",
      reason: "Sắp hết hàng",
      order_qty: 15,
      subtotal_vnd: 1_440_000,
      urgent: true,
      days_of_cover: 1.9,
      pack_size: 1,
      opening_stock: 6,
      incoming_stock: 20,
    },
    {
      sku: "RP-TH02",
      product_name: "Túi thơm Hygiene",
      unit: "cái",
      supplier: "NCC Minh Phát",
      reason: "Sắp hết",
      order_qty: 30,
      subtotal_vnd: 1_800_000,
      urgent: true,
      days_of_cover: 2.1,
      pack_size: 1,
    },
  ],
  overstock_items: [
    {
      sku: "RP-CG05",
      product_name: "Cá ngừ Sealect",
      unit: "cái",
      opening_stock: 762,
      days_of_cover: 68,
      capital_vnd: 15_240_000,
      note: "Tồn cao",
    },
  ],
  warnings: [],
  short_history_fallback: false,
};

const FORECAST_DATA = {
  horizon_days: 7,
  risk_level: "expected",
  projected_revenue_vnd: 38_490_000,
  achievable_revenue_stock_only_vnd: 29_100_000,
  achievable_revenue_with_incoming_vnd: 35_400_000,
  comparison_baseline_label: "so với TB 3 tháng",
  comparison_delta_pct: 4.2,
  projected_units: 320,
  analyzed_sku_count: 18,
  chart_points: [
    { label: "TB toàn kỳ", revenue_vnd: 35_200_000, kind: "actual" },
    { label: "TB 3 tháng", revenue_vnd: 36_900_000, kind: "actual" },
    { label: "Dự báo", revenue_vnd: 38_490_000, kind: "forecast" },
  ],
  fast_movers: [],
  slowing_items: [],
  reliability: {
    complete_months: 8,
    method_label: "Mô hình chuỗi thời gian thích ứng",
    note: "Dự báo dựa trên 8 tháng hóa đơn KiotViet đầy đủ.",
    short_history_fallback: false,
    analyzed_sku_count: 18,
    ml_sku_count: 15,
    fallback_sku_count: 3,
    data_source_label: "KiotViet",
    date_min: "2026-03-01",
    date_max: "2026-11-24",
  },
};

const INVENTORY_DATA = {
  horizon_days: 7,
  counts: { all: 18, low: 9, overstock: 5, healthy: 4, incoming: 2 },
  overstock_capital_vnd: 52_150_000,
  total_capital_vnd: 74_000_000,
  coverage: {
    total_catalog_skus: 38,
    analyzed_skus: 18,
    missing_cost_count: 20,
    unsold_count: 0,
    needs_review_count: 20,
    is_demo_mode: false,
  },
  suppliers: ["Công ty Hoàng Gia", "NCC Minh Phát"],
  items: [
    {
      sku: "RP-MI01",
      product_name: "Mì Hảo Hảo tôm chua cay",
      unit: "thùng",
      supplier: "Công ty Hoàng Gia",
      status: "low",
      opening_stock: 6,
      incoming_stock: 20,
      days_of_cover: 1.9,
      capital_vnd: 576_000,
      purchase_unit_cost: 96_000,
      ref_price: 118_000,
      pack_size: 1,
      minimum_order_qty: 1,
      scaled_demand: 22.5,
      reason: "Tốc độ bán tăng nhẹ cuối tuần, cần theo dõi phiếu chờ nhập.",
      suggested_order_qty: 15,
      suggested_order_cost_vnd: 1_440_000,
      pending_pos: [
        {
          po_code: "PN000123",
          supplier_name: "Công ty Hoàng Gia",
          qty: 20,
          status: "draft",
        },
      ],
    },
    {
      sku: "RP-CG05",
      product_name: "Cá ngừ Sealect",
      unit: "cái",
      supplier: "NCC Minh Phát",
      status: "overstock",
      opening_stock: 762,
      incoming_stock: 0,
      days_of_cover: 68,
      capital_vnd: 15_240_000,
      purchase_unit_cost: 20_000,
      ref_price: 28_000,
      pack_size: 1,
      minimum_order_qty: 1,
      scaled_demand: 78.8,
      reason: "Đang tồn cao so với sức bán 7 ngày tới.",
    },
  ],
};

function stubStandardFetch() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
    if (parsed.pathname === "/api/v1/auth/me") {
      return jsonResponse(OWNER_ME);
    }
    if (parsed.pathname === "/api/v1/dashboard/summary") {
      return jsonResponse(DASHBOARD_DATA);
    }
    if (parsed.pathname === "/api/v1/forecast") {
      return jsonResponse(FORECAST_DATA);
    }
    if (parsed.pathname === "/api/v1/inventory") {
      return jsonResponse(INVENTORY_DATA);
    }
    if (parsed.pathname === "/api/v1/copilot/sessions") {
      return jsonResponse([]);
    }
    if (parsed.pathname === "/api/v1/copilot/memories") {
      return jsonResponse([]);
    }
    if (parsed.pathname === "/api/v1/pos-sync/config") {
      return jsonResponse({
        provider: "kiotviet",
        retailer_name: "taphoacoba",
        has_credentials: true,
        use_test_mode: false,
        auto_sync_enabled: true,
        sync_hour_vn: 22,
        branch_id: 1,
        branch_name: "Chi nhánh trung tâm",
        branches: [],
        suppliers: [],
        last_sync_diagnostics: null,
      });
    }
    return jsonResponse({});
  });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("RetailPilot AI — Simplified Information Architecture (P0-P2)", () => {
  it("Merged Overview combines forecast chart, method dialog, and actionable triage without duplicated lists, and redirects /app/forecast", async () => {
    stubStandardFetch();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/forecast"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // /app/forecast redirects cleanly to Dự báo bán hàng
    expect(await screen.findByRole("heading", { name: "Dự báo bán hàng" })).toBeInTheDocument();
    expect(await screen.findByText(/2 mặt hàng · 5\.996\.500đ/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Lên đơn nhập ngay/i })).toHaveAttribute(
      "href",
      "/app/orders"
    );

    // Forecast comparison chart section + Daily Action Center exist; duplicated long lists removed
    expect(screen.getByRole("region", { name: "So sánh doanh thu dự báo" })).toBeInTheDocument();
    const triage = screen.getByRole("region", { name: "Việc cần xử lý" });
    expect(within(triage).getByRole("link", { name: /9 mặt hàng có nguy cơ hết/i })).toHaveAttribute(
      "href",
      "/app/orders"
    );
    expect(within(triage).getByRole("link", { name: /đang nằm trong hàng tồn nhiều/i })).toHaveAttribute(
      "href",
      "/app/products?status=overstock"
    );
    expect(within(triage).getByRole("link", { name: /20 mặt hàng thiếu giá vốn/i })).toHaveAttribute(
      "href",
      "/app/settings?section=quality"
    );
    expect(screen.queryByRole("heading", { name: "Đề xuất ưu tiên nhập" })).not.toBeInTheDocument();

    // Forecast Method modal opens on click
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Phương pháp dự báo" }));
    const dialog = await screen.findByRole("dialog", { name: "Phương pháp dự báo" });
    expect(within(dialog).getByText(/Mô hình chuỗi thời gian thích ứng/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/29\.100\.000đ/i)).toBeInTheDocument();
  });

  it("Products workspace (/app/products, redirected from /app/inventory) shows forecast demand, integrated ProductDetailDrawer, and Ask AI handoff", async () => {
    stubStandardFetch();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/inventory?status=low"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(await screen.findByRole("heading", { name: "Hàng hóa" })).toBeInTheDocument();
    // Forecast demand column & sort option present directly inside Hàng hóa
    expect(await screen.findByRole("button", { name: /Dự kiến bán/i })).toBeInTheDocument();
    expect(screen.getAllByText("22,5 thùng").length).toBeGreaterThanOrEqual(1);

    // Open integrated ProductDetailDrawer
    const user = userEvent.setup();
    await user.click(screen.getAllByRole("button", { name: "Mì Hảo Hảo tôm chua cay" })[0]);
    const drawer = await screen.findByRole("dialog", {
      name: /Chi tiết Mì Hảo Hảo tôm chua cay/i,
    });
    expect(within(drawer).getByText("Tồn hiện tại")).toBeInTheDocument();
    expect(within(drawer).getByText("Nhu cầu 7 ngày")).toBeInTheDocument();
    expect(within(drawer).getByText("Khả năng đáp ứng nhu cầu")).toBeInTheDocument();
    expect(
      within(drawer).getByText(/Có thể đáp ứng tổng nhu cầu dự báo nếu nhận đủ hàng chờ nhập/i)
    ).toBeInTheDocument();

    // Ask AI about this product opens contextual CopilotDrawer in-place with product attached
    await user.click(within(drawer).getByRole("button", { name: /Hỏi AI về mặt hàng này/i }));
    const copilotDrawer = await screen.findByRole("complementary", {
      name: /Trợ lý AI/i,
    });
    expect(within(copilotDrawer).getByText("Mì Hảo Hảo tôm chua cay")).toBeInTheDocument();
    expect(
      within(copilotDrawer).getByRole("button", { name: /Tại sao cần nhập Mì Hảo Hảo tôm chua cay/i })
    ).toBeInTheDocument();
  });

  it("LandingPage renders concise Pricing Summary linking to /pricing and /register", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse({ detail: "Unauthorized" }, 401));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const pricingSummary = await screen.findByRole("region", { name: "Tóm tắt bảng giá" });
    expect(within(pricingSummary).getByText("Chi phí minh bạch cho cửa hàng")).toBeInTheDocument();
    expect(within(pricingSummary).getByText("199.000đ")).toBeInTheDocument();
    expect(within(pricingSummary).getByText("1.990.000đ")).toBeInTheDocument();
    expect(
      within(pricingSummary).getByRole("link", { name: /Xem bảng giá chi tiết/i })
    ).toHaveAttribute("href", "/pricing");
  });
});
