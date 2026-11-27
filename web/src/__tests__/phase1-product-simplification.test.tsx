import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { getContextualPrompts } from "../components/copilot/WelcomeState";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { WorkspaceProvider } from "../lib/workspace";

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}
if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = ResizeObserverMock as unknown as typeof ResizeObserver;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAPO_ME: AuthMeResponse = {
  user: {
    id: 1,
    identifier: "owner@sapo.vn",
    full_name: "Chị Minh Tâm",
    role: "owner",
    email_verified: true,
    created_at: "2026-11-01T00:00:00Z",
  },
  store: {
    id: 10,
    owner_id: 1,
    name: "Tạp hóa Minh Tâm",
    business_type: "grocery",
    pos_source: "sapo",
    default_budget_vnd: 6_000_000,
    default_horizon_days: 7,
    column_mappings_json: {},
    ai_cloud_enabled: true,
    ai_mask_cost: false,
    active_upload_id: 11,
    is_demo_mode: false,
    pos_sync_summary: {
      connected: false,
      retailer_name: "",
      branch_name: "Cửa hàng chính",
      last_synced_at: null,
      last_sync_status: null,
    },
    created_at: "2026-11-01T00:00:00Z",
  },
  subscription: {
    id: 1,
    store_id: 10,
    plan_code: "trial",
    status: "trialing",
    trial_ends_at: "2026-12-11T00:00:00Z",
    current_period_end: null,
    upgrade_request_note: null,
    upgrade_requested_at: null,
    updated_at: "2026-11-27T00:00:00Z",
    days_remaining: 14,
  },
};

function stubPhase1Fetch() {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const rawUrl = typeof input === "string" ? input : input.toString();
    const parsed = new URL(rawUrl, "http://localhost");
    if (parsed.pathname === "/api/v1/auth/me") {
      return jsonResponse(SAPO_ME);
    }
    if (parsed.pathname === "/api/v1/store/onboarding") {
      return jsonResponse({
        dismissed: true,
        all_completed: true,
        completed_count: 4,
        total_steps: 4,
        is_demo_mode: false,
        steps: [],
      });
    }
    if (parsed.pathname === "/api/v1/system/announcements") {
      return jsonResponse([]);
    }
    if (parsed.pathname === "/api/v1/notifications") {
      return jsonResponse({ unread_count: 0, items: [] });
    }
    if (parsed.pathname === "/api/v1/dashboard/summary") {
      return jsonResponse({
        store_name: "Tạp hóa Minh Tâm",
        owner_name: "Chị Minh Tâm",
        is_demo_mode: false,
        horizon_days: 7,
        budget_vnd: 6_000_000,
        spend_needed_vnd: 4_060_000,
        recommended_full_spend_vnd: 4_060_000,
        low_stock_count: 5,
        overstock_count: 2,
        overstock_capital_vnd: 10_740_000,
        projected_revenue_vnd: 11_800_000,
        reorder_total_count: 5,
        top_reorder_items: [
          {
            sku: "SU01",
            product_name: "Sữa tươi Vinamilk 180ml",
            unit: "lốc",
            supplier: "NPP Sữa Minh",
            reason: "Dự kiến hết sau 1,8 ngày",
            order_qty: 24,
            subtotal_vnd: 636_000,
            urgent: true,
            days_of_cover: 1.8,
            pack_size: 6,
          },
        ],
        overstock_items: [],
        warnings: [],
        short_history_fallback: false,
      });
    }
    if (parsed.pathname === "/api/v1/forecast") {
      return jsonResponse({
        horizon_days: 7,
        projected_revenue_vnd: 11_800_000,
        sellable_revenue_vnd: 6_800_000,
        historical_avg_horizon_vnd: 10_200_000,
        comparison_baseline_label: "trung bình 3 tháng gần nhất",
        comparison_delta_pct: 15.7,
        chart_points: [
          { label: "TB 3 tháng", revenue_vnd: 10_200_000, kind: "actual" },
          { label: "7 ngày tới", revenue_vnd: 11_800_000, kind: "forecast" },
        ],
        items: [],
      });
    }
    if (parsed.pathname === "/api/v1/dashboard/impact") {
      return jsonResponse({
        period_days: 30,
        orders_confirmed: 1,
        overstock_capital_delta_vnd: -2_900_000,
        low_stock_ratio_delta_pct: -8.0,
      });
    }
    if (parsed.pathname === "/api/v1/inventory") {
      return jsonResponse({
        horizon_days: 7,
        counts: { all: 2, low: 1, overstock: 1, healthy: 0, incoming: 0 },
        overstock_capital_vnd: 9_100_000,
        suppliers: ["Đại lý Nước 24h", "NPP Sữa Minh"],
        items: [
          {
            sku: "BI01",
            product_name: "Bia Tiger thùng 24 lon",
            unit: "thùng",
            supplier: "Đại lý Nước 24h",
            status: "overstock",
            opening_stock: 28,
            incoming_stock: 0,
            days_of_cover: 65.3,
            capital_vnd: 9_100_000,
            purchase_unit_cost: 325_000,
            ref_price: 375_000,
            pack_size: 1,
            minimum_order_qty: 2,
            scaled_demand: 3.0,
            reason: "Tồn đủ bán hơn 60 ngày",
          },
        ],
      });
    }
    if (parsed.pathname === "/api/v1/copilot/sessions") {
      return jsonResponse([]);
    }
    if (parsed.pathname === "/api/v1/copilot/memories") {
      return jsonResponse([]);
    }
    if (parsed.pathname === "/api/v1/copilot/mentions") {
      return jsonResponse({ items: [] });
    }
    if (parsed.pathname === "/api/v1/pos-sync/config") {
      return jsonResponse({
        provider: "sapo",
        retailer_name: null,
        has_credentials: false,
        use_test_mode: false,
        auto_sync_enabled: false,
        sync_hour_vn: 22,
        branch_id: null,
        branch_name: "Cửa hàng chính",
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

describe("Phase 1 — Product Simplification (3-tab IA & Contextual AI Copilot)", () => {
  it("Enforces 3 task-oriented tabs (Dự báo, Nhập hàng, Hàng hóa) on both Desktop and Mobile and mounts contextual CopilotDrawer", async () => {
    stubPhase1Fetch();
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

    // /app/forecast redirects cleanly to /app ("Dự báo bán hàng")
    expect(await screen.findByRole("heading", { name: "Dự báo bán hàng" })).toBeInTheDocument();

    const desktopNav = screen.getByRole("navigation", { name: "Điều hướng chính" });
    expect(within(desktopNav).getAllByRole("link").map((el) => el.textContent?.trim())).toEqual([
      "Dự báo",
      "Nhập hàng",
      "Hàng hóa",
    ]);

    const mobileNav = screen.getByRole("navigation", { name: "Điều hướng dưới cùng" });
    expect(within(mobileNav).getAllByRole("link").map((el) => el.textContent?.trim())).toEqual([
      "Dự báo",
      "Nhập hàng",
      "Hàng hóa",
    ]);

    // Floating AI trigger opens contextual drawer on the Forecast screen
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Hỏi trợ lý AI" }));
    const drawer = await screen.findByRole("complementary", { name: "Trợ lý AI" });
    expect(within(drawer).getByText("Trợ lý RetailPilot")).toBeInTheDocument();
    expect(
      within(drawer).getByRole("button", { name: /Tại sao doanh thu tuần này dự kiến thay đổi/i })
    ).toBeInTheDocument();
    expect(within(drawer).getByText(/Nguồn dữ liệu: Sapo/i)).toBeInTheDocument();
    expect(within(drawer).queryByText(/Kết nối với KiotViet/i)).not.toBeInTheDocument();

    // Floating button hides while drawer is open
    expect(screen.queryByRole("button", { name: "Hỏi trợ lý AI" })).not.toBeInTheDocument();
  });

  it("Opens contextual CopilotDrawer directly from ProductDetailDrawer for overstock SKUs with clearance questions", async () => {
    stubPhase1Fetch();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/products"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const user = userEvent.setup();
    const productBtn = (await screen.findAllByRole("button", { name: "Bia Tiger thùng 24 lon" }))[0];
    await user.click(productBtn);

    const detailDrawer = await screen.findByRole("dialog", { name: /Chi tiết Bia Tiger thùng 24 lon/i });
    await user.click(within(detailDrawer).getByRole("button", { name: /Hỏi AI về mặt hàng này/i }));

    // Stays on /app/products and opens CopilotDrawer with overstock-specific prompts
    expect(screen.getByRole("heading", { name: "Hàng hóa" })).toBeInTheDocument();
    const aiDrawer = await screen.findByRole("complementary", { name: "Trợ lý AI" });
    expect(within(aiDrawer).getByText("Bia Tiger thùng 24 lon")).toBeInTheDocument();
    expect(
      within(aiDrawer).getByRole("button", { name: /Tại sao mặt hàng này bán chậm/i })
    ).toBeInTheDocument();
    expect(
      within(aiDrawer).getByRole("button", { name: /Giảm giá bao nhiêu thì không bị lỗ/i })
    ).toBeInTheDocument();
  });

  it("Generates distinct page-aware prompts for Forecast, Orders, and Products screens", () => {
    const forecastPrompts = getContextualPrompts("home");
    const ordersPrompts = getContextualPrompts("orders");
    const productsPrompts = getContextualPrompts("inventory");

    expect(forecastPrompts.map((p) => p.title)).toContain(
      "Tại sao doanh thu tuần này dự kiến thay đổi?"
    );
    expect(ordersPrompts.map((p) => p.title)).toContain(
      "Nếu chỉ có 4 triệu thì tôi nên nhập gì?"
    );
    expect(productsPrompts.map((p) => p.title)).toContain("Giảm giá bao nhiêu thì không bị lỗ?");
  });
});
