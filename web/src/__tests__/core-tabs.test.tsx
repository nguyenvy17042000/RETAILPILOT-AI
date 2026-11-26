import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { AppShell } from "../components/AppShell";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { useWorkspace, WorkspaceProvider } from "../lib/workspace";
import { ForecastPage, type ForecastOut } from "../pages/ForecastPage";
import { HomePage, type DashboardSummaryOut } from "../pages/HomePage";
import { InventoryPage, type InventoryOut } from "../pages/InventoryPage";

const BANNED_JARGON = [
  "OR-Tools",
  "MIP",
  "Safe Greedy",
  "walk-forward",
  "WAPE",
  "MAPE",
  "P90",
  "FIFO",
  "PurchaseContext",
  "ở sidebar",
  "LightGBM",
];

const MOCK_ME: AuthMeResponse = {
  user: {
    id: 1,
    identifier: "0901234567",
    full_name: "Nguyễn Thị Lan",
    created_at: "2026-11-20T08:00:00Z",
  },
  store: {
    id: 10,
    owner_id: 1,
    name: "Tạp hóa Cô Lan",
    business_type: "grocery",
    pos_source: "standard",
    default_budget_vnd: 6000000,
    default_horizon_days: 7,
    column_mappings_json: {},
    ai_cloud_enabled: false,
    ai_mask_cost: true,
    active_upload_id: 101,
    is_demo_mode: false,
    created_at: "2026-11-20T08:00:00Z",
  },
  subscription: {
    id: 5,
    store_id: 10,
    plan_code: "trial",
    status: "trialing",
    trial_ends_at: "2026-12-04T08:00:00Z",
    current_period_end: null,
    upgrade_request_note: null,
    upgrade_requested_at: null,
    updated_at: "2026-11-20T08:00:00Z",
    days_remaining: 12,
  },
};

function makeDashboardSummary(horizonDays: 7 | 14 | 30): DashboardSummaryOut {
  const multiplier = horizonDays === 7 ? 1 : horizonDays === 14 ? 2 : 4;
  return {
    store_name: "Tạp hóa Cô Lan",
    owner_name: "Nguyễn Thị Lan",
    is_demo_mode: false,
    horizon_days: horizonDays,
    budget_vnd: 6000000 * multiplier,
    spend_needed_vnd: 4850000 * multiplier,
    recommended_full_spend_vnd: 5400000 * multiplier,
    low_stock_count: 3,
    overstock_count: 2,
    overstock_capital_vnd: 4200000,
    projected_revenue_vnd: 18600000 * multiplier,
    top_reorder_items: [
      {
        sku: "SKU-MILK-01",
        product_name: "Sữa tươi tiệt trùng thùng 48 hộp",
        unit: "thùng",
        supplier: "NPP Vinamilk Miền Nam",
        reason: "Còn đủ bán khoảng 2 ngày",
        order_qty: 6 * multiplier,
        subtotal_vnd: 1920000 * multiplier,
        urgent: true,
        days_of_cover: 2,
        pack_size: 2,
      },
      {
        sku: "SKU-NOODLE-02",
        product_name: "Mì tôm chua cay thùng 30 gói",
        unit: "thùng",
        supplier: "NPP Acecook",
        reason: "Bán đều cuối tuần, cần bổ sung sớm",
        order_qty: 10 * multiplier,
        subtotal_vnd: 1380000 * multiplier,
        urgent: false,
        days_of_cover: 4.5,
        pack_size: 5,
      },
    ],
    overstock_items: [
      {
        sku: "SKU-OIL-09",
        product_name: "Dầu ăn thực vật can 5L",
        unit: "can",
        opening_stock: 28,
        days_of_cover: 62,
        capital_vnd: 2800000,
        note: "Tồn kho đủ bán khoảng 62 ngày — nên bán bớt trước khi nhập thêm",
      },
    ],
    warnings:
      horizonDays === 7
        ? ["Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn)."]
        : [],
    short_history_fallback: horizonDays === 7,
  };
}

const INVENTORY_ITEMS: InventoryOut["items"] = [
  {
    sku: "SKU-MILK-01",
    product_name: "Sữa tươi tiệt trùng thùng 48 hộp",
    unit: "thùng",
    supplier: "NPP Vinamilk Miền Nam",
    status: "low",
    opening_stock: 4,
    incoming_stock: 2,
    days_of_cover: 2,
    capital_vnd: 1280000,
    purchase_unit_cost: 320000,
    ref_price: 380000,
    pack_size: 2,
    minimum_order_qty: 4,
    scaled_demand: 14,
    reason: "Còn đủ bán khoảng 2 ngày",
  },
  {
    sku: "SKU-OIL-09",
    product_name: "Dầu ăn thực vật can 5L",
    unit: "can",
    supplier: "NPP Tường An",
    status: "overstock",
    opening_stock: 28,
    incoming_stock: 0,
    days_of_cover: 62,
    capital_vnd: 2800000,
    purchase_unit_cost: 100000,
    ref_price: 125000,
    pack_size: 6,
    minimum_order_qty: 4,
    scaled_demand: 3,
    reason: "Tồn nhiều, bán chậm gần đây",
  },
  {
    sku: "SKU-RICE-03",
    product_name: "Gạo thơm ST25 túi 5kg",
    unit: "túi",
    supplier: "NPP Gạo Sạch",
    status: "healthy",
    opening_stock: 18,
    incoming_stock: 0,
    days_of_cover: 15,
    capital_vnd: 2160000,
    purchase_unit_cost: 120000,
    ref_price: 150000,
    pack_size: 5,
    minimum_order_qty: 10,
    scaled_demand: 8,
    reason: "Tồn kho đang ở mức an toàn",
  },
];

function makeForecast(horizonDays: 7 | 14 | 30): ForecastOut {
  const multiplier = horizonDays === 7 ? 1 : horizonDays === 14 ? 2 : 4;
  return {
    horizon_days: horizonDays,
    projected_revenue_vnd: 18600000 * multiplier,
    projected_units: 340 * multiplier,
    chart_points: [
      {
        label: `TB toàn kỳ (${horizonDays} ngày)`,
        revenue_vnd: 16200000 * multiplier,
        kind: "actual",
      },
      {
        label: `TB 3 tháng gần (${horizonDays} ngày)`,
        revenue_vnd: 17400000 * multiplier,
        kind: "actual",
      },
      {
        label: `Dự kiến ${horizonDays} ngày tới`,
        revenue_vnd: 18600000 * multiplier,
        kind: "forecast",
      },
    ],
    fast_movers: [
      {
        sku: "SKU-MILK-01",
        product_name: "Sữa tươi tiệt trùng thùng 48 hộp",
        unit: "thùng",
        projected_qty: 14 * multiplier,
        projected_revenue_vnd: 5320000 * multiplier,
        reason: "Sức mua ổn định hằng tuần",
      },
    ],
    slowing_items: [
      {
        sku: "SKU-OIL-09",
        product_name: "Dầu ăn thực vật can 5L",
        unit: "can",
        opening_stock: 28,
        days_of_cover: 62,
        capital_vnd: 2800000,
      },
    ],
    reliability: {
      complete_months: 6,
      method_label: "Dự báo theo lịch sử hóa đơn nhiều tháng",
      note: `Đã tổng hợp từ 6 tháng hóa đơn đầy đủ của cửa hàng để ước lượng sức bán ${horizonDays} ngày tới.`,
      short_history_fallback: false,
    },
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function assertNoBannedJargon(text: string): void {
  const lowered = text.toLowerCase();
  for (const term of BANNED_JARGON) {
    expect(lowered).not.toContain(term.toLowerCase());
  }
}

beforeAll(() => {
  globalThis.ResizeObserver = class ResizeObserver {
    private readonly callback: ResizeObserverCallback;
    constructor(callback: ResizeObserverCallback) {
      this.callback = callback;
    }
    observe(target: Element) {
      this.callback(
        [
          {
            target,
            contentRect: {
              width: 640,
              height: 260,
              top: 0,
              left: 0,
              bottom: 260,
              right: 640,
              x: 0,
              y: 0,
              toJSON: () => ({}),
            },
            borderBoxSize: [],
            contentBoxSize: [],
            devicePixelContentBoxSize: [],
          },
        ],
        this
      );
    }
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Task 7: Core Tabs (Home, Inventory, Forecast)", () => {
  it("HomePage renders streamlined overview hero without duplicate checkout checkboxes, switches 7/14/30 days, and links cleanly to /app/orders", async () => {
    const requestedHorizons: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        const h = parsed.searchParams.get("horizon_days") ?? "7";
        requestedHorizons.push(h);
        const days = h === "14" ? 14 : h === "30" ? 30 : 7;
        return jsonResponse(makeDashboardSummary(days), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    function OrdersProbe() {
      const { horizonDays } = useWorkspace();
      return (
        <div data-testid="orders-probe">
          <span data-testid="orders-horizon">{String(horizonDays)}</span>
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route index element={<HomePage />} />
                  <Route path="orders" element={<OrdersProbe />} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Tổng quan cửa hàng" })).toBeInTheDocument();
    });

    expect(screen.getByText("Đề xuất nhập hàng tuần này")).toBeInTheDocument();
    expect(screen.getByText(/2 mặt hàng · 4\.850\.000đ/)).toBeInTheDocument();
    expect(screen.getByText("3 mặt hàng có nguy cơ hết")).toBeInTheDocument();
    expect(screen.getByText(/2 mặt hàng · Cần xem xét giảm nhập/)).toBeInTheDocument();
    expect(screen.getByText("Doanh thu dự báo")).toBeInTheDocument();
    expect(screen.getByText("18,6 triệu")).toBeInTheDocument();

    // Option A de-duplication: NO duplicated checkboxes or quick-checkout card on HomePage
    expect(screen.queryByRole("region", { name: "Chốt đơn nhanh" })).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();

    // Switch horizon 7 -> 14 -> 30 -> 7
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "14 ngày" }));
    await waitFor(() => {
      expect(screen.getByText("Đề xuất nhập hàng 2 tuần tới")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "30 ngày" }));
    await waitFor(() => {
      expect(screen.getByText("Đề xuất nhập hàng tháng này")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "7 ngày" }));
    await waitFor(() => {
      expect(screen.getByText("Đề xuất nhập hàng tuần này")).toBeInTheDocument();
    });
    expect(requestedHorizons).toEqual(expect.arrayContaining(["7", "14", "30"]));

    assertNoBannedJargon(container.textContent ?? "");

    // Single primary CTA routes cleanly to /app/orders
    const ctaLink = screen.getByRole("link", { name: /Lên đơn nhập ngay/i });
    expect(ctaLink).toHaveAttribute("href", "/app/orders");
    await user.click(ctaLink);

    await waitFor(() => {
      expect(screen.getByTestId("orders-probe")).toBeInTheDocument();
    });
    expect(screen.getByTestId("orders-horizon")).toHaveTextContent("7");
  });

  it("HomePage hides mobile sticky CTA bar when top_reorder_items is empty", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        return jsonResponse(
          {
            ...makeDashboardSummary(7),
            spend_needed_vnd: 0,
            top_reorder_items: [],
          },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route index element={<HomePage />} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByText(/Kho hiện ổn định, chưa có mặt hàng cần nhập gấp/i)
      ).toBeInTheDocument();
    });

    expect(
      screen.queryByRole("region", { name: "Chốt đơn nhanh" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Tạo đơn nhập/i })
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Mở trang nhập hàng/i })).toHaveAttribute(
      "href",
      "/app/orders"
    );
  });

  it('InventoryPage filters by overstock, searches by name, and queues SKU into workspace on "+ Thêm vào đơn nhập"', async () => {
    const requestedUrls: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/inventory") {
        requestedUrls.push(parsed.search);
        const statusParam = parsed.searchParams.get("status") ?? "all";
        const qParam = (parsed.searchParams.get("q") ?? "").trim().toLowerCase();
        const supParam = (parsed.searchParams.get("supplier") ?? "").trim().toLowerCase();
        const horizon = Number(parsed.searchParams.get("horizon_days") ?? "7");

        const filtered = INVENTORY_ITEMS.filter((item) => {
          if (statusParam !== "all" && item.status !== statusParam) return false;
          if (supParam && item.supplier.toLowerCase() !== supParam) return false;
          if (qParam) {
            const hay = `${item.sku} ${item.product_name} ${item.supplier}`.toLowerCase();
            if (!hay.includes(qParam)) return false;
          }
          return true;
        });

        const payload: InventoryOut = {
          horizon_days: horizon,
          counts: { all: 3, low: 1, overstock: 1, healthy: 1 },
          suppliers: ["NPP Acecook", "NPP Gạo Sạch", "NPP Tường An", "NPP Vinamilk Miền Nam"],
          items: filtered,
        };
        return jsonResponse(payload, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    function WorkspaceObserver() {
      const { preselectedSkus, draftOverrides } = useWorkspace();
      return (
        <div data-testid="workspace-observer">
          <span data-testid="ws-skus">{preselectedSkus.join(",")}</span>
          <span data-testid="ws-overrides">{JSON.stringify(draftOverrides)}</span>
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/inventory"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <WorkspaceObserver />
                <Routes>
                  <Route path="/app/inventory" element={<InventoryPage />} />
                  <Route path="/app/orders" element={<div>Trang lên đơn</div>} />
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
      ).toBeGreaterThanOrEqual(1);
    });
    expect(screen.getByRole("heading", { name: "Hàng hóa" })).toBeInTheDocument();

    // Shows all 3 items initially, including incoming stock on SKU-MILK-01
    expect(screen.getAllByText("Dầu ăn thực vật can 5L").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Gạo thơm ST25 túi 5kg").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Chờ nhập +2")).toBeInTheDocument();

    const user = userEvent.setup();

    // Queue healthy SKU (Gạo thơm ST25 túi 5kg: pack_size=5, MOQ=10 -> max=10) into workspace via "+ Thêm đơn"
    await user.click(screen.getAllByRole("button", { name: "+ Thêm đơn" })[0]);
    expect(screen.getByTestId("ws-skus")).toHaveTextContent("SKU-RICE-03");
    expect(screen.getByTestId("ws-overrides")).toHaveTextContent('{"SKU-RICE-03":10}');

    // Confirmation toast with link to /app/orders
    const toast = screen.getByRole("status");
    expect(within(toast).getByText(/Gạo thơm ST25 túi 5kg/i)).toBeInTheDocument();
    const orderLink = within(toast).getByRole("link", { name: /Mở trang Nhập hàng/i });
    expect(orderLink).toHaveAttribute("href", "/app/orders");

    // Filter by overstock chip
    const filterGroup = screen.getByRole("group", { name: /Lọc trạng thái tồn kho/i });
    await user.click(within(filterGroup).getByRole("button", { name: /Tồn nhiều/i }));

    await waitFor(() => {
      expect(screen.queryByText("Sữa tươi tiệt trùng thùng 48 hộp")).not.toBeInTheDocument();
    });
    expect(screen.getAllByText("Dầu ăn thực vật can 5L").length).toBeGreaterThanOrEqual(1);
    expect(requestedUrls.some((s) => s.includes("status=overstock"))).toBe(true);

    // Filter by supplier dropdown (custom accessible Select combobox)
    const supplierSelect = screen.getByRole("combobox", { name: "Lọc theo nhà cung cấp" });
    await user.click(supplierSelect);
    const listbox = screen.getByRole("listbox", { name: "Lọc theo nhà cung cấp" });
    await user.click(within(listbox).getByRole("button", { name: "NPP Tường An" }));
    await waitFor(() => {
      expect(requestedUrls.some((s) => s.includes("supplier="))).toBe(true);
    });
    expect(screen.getAllByText("Dầu ăn thực vật can 5L").length).toBeGreaterThanOrEqual(1);

    // Search by product name
    const searchInput = screen.getByPlaceholderText("Tìm tên hàng hoặc mã hàng...");
    await user.type(searchInput, "Dầu ăn");

    await waitFor(() => {
      expect(requestedUrls.some((s) => s.includes("q=D%E1%BA%A7u+%C4%83n") || s.includes("q=D%E1%BA%A7u%20%C4%83n"))).toBe(true);
    });
    expect(screen.getAllByText("Dầu ăn thực vật can 5L").length).toBeGreaterThanOrEqual(1);

    // Verify valid HTML5 semantics: no block/heading elements nested inside <button>
    const inventoryList = screen.getByRole("region", { name: "Danh sách sức khỏe tồn kho" });
    const cardButtons = within(inventoryList).getAllByRole("button");
    expect(cardButtons.length).toBeGreaterThan(0);
    for (const btn of cardButtons) {
      expect(btn.querySelector("h1, h2, h3, h4, div, p, article, section")).toBeNull();
    }

    // Open detail slide-over drawer by clicking the product title button
    await user.click(screen.getAllByRole("button", { name: "Dầu ăn thực vật can 5L" })[0]);
    const drawer = screen.getByRole("dialog");
    expect(within(drawer).getByText(/Giá trị tồn & điều kiện nhập/i)).toBeInTheDocument();
    expect(within(drawer).getByText("100.000đ / can")).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Đóng chi tiết mặt hàng" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    // Also open detail slide-over via the status-aware "Xem chi tiết" button on overstock row
    await user.click(within(inventoryList).getAllByRole("button", { name: "Xem chi tiết" })[0]);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Đóng chi tiết mặt hàng" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    assertNoBannedJargon(container.textContent ?? "");
  });

  it("ForecastPage switches horizon, keeps reliability details collapsed by default, and renders zero banned jargon", async () => {
    const requestedHorizons: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/forecast") {
        const h = parsed.searchParams.get("horizon_days") ?? "7";
        requestedHorizons.push(h);
        const days = h === "14" ? 14 : h === "30" ? 30 : 7;
        return jsonResponse(makeForecast(days), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/forecast"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <ForecastPage />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("18,6 triệu")).toBeInTheDocument();
    });
    expect(screen.getByRole("heading", { name: "Dự báo bán hàng" })).toBeInTheDocument();
    expect(screen.getByText("Dự báo nhu cầu theo mặt hàng")).toBeInTheDocument();
    expect(screen.getByText("So sánh nhu cầu bán hàng")).toBeInTheDocument();

    // Method & reliability details MUST be collapsed by default
    const reliabilityToggle = screen.getByRole("button", {
      name: /Xem cách hệ thống dự báo/i,
    });
    expect(reliabilityToggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByText("Dự báo theo lịch sử hóa đơn nhiều tháng")
    ).not.toBeInTheDocument();

    assertNoBannedJargon(container.textContent ?? "");

    // Expand reliability details
    const user = userEvent.setup();
    await user.click(reliabilityToggle);
    expect(reliabilityToggle).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByText("Dự báo theo lịch sử hóa đơn nhiều tháng")
    ).toBeInTheDocument();
    expect(screen.getAllByText(/6 tháng hóa đơn đầy đủ/i).length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/ước lượng sức bán 7 ngày tới/i)
    ).toBeInTheDocument();

    // Switch horizon to 30 days
    await user.click(screen.getByRole("button", { name: "30 ngày" }));
    await waitFor(() => {
      expect(screen.getByText("74,4 triệu")).toBeInTheDocument();
    });
    expect(requestedHorizons).toEqual(expect.arrayContaining(["7", "30"]));

    assertNoBannedJargon(container.textContent ?? "");
  });

  it("AppRoutes wires HomePage, InventoryPage (/app/products), and dedicated /app/assistant route", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        return jsonResponse(makeDashboardSummary(7), 200);
      }
      if (parsed.pathname === "/api/v1/inventory") {
        return jsonResponse(
          {
            horizon_days: 7,
            counts: { all: 3, low: 1, overstock: 1, healthy: 1 },
            suppliers: ["NPP Vinamilk Miền Nam"],
            items: INVENTORY_ITEMS,
          } satisfies InventoryOut,
          200
        );
      }
      if (parsed.pathname === "/api/v1/forecast") {
        return jsonResponse(makeForecast(7), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Tổng quan cửa hàng" })).toBeInTheDocument();
    });

    // Dedicated /app/assistant route replaces floating AI Copilot FAB button
    expect(screen.queryByRole("button", { name: /Hỏi trợ lý AI/i })).not.toBeInTheDocument();

    const user = userEvent.setup();
    const desktopNav = screen.getByRole("navigation", { name: "Điều hướng chính" });
    expect(screen.getAllByRole("link", { name: "Trợ lý AI" })[0]).toHaveAttribute(
      "href",
      "/app/assistant"
    );

    await user.click(within(desktopNav).getByRole("link", { name: "Hàng hóa" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Hàng hóa" })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Hỏi trợ lý AI/i })).not.toBeInTheDocument();
  });

  it("Shows clean production upload empty state when store has no active_upload_id", async () => {
    const summarySpy = vi.fn();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(
          {
            ...MOCK_ME,
            store: {
              ...MOCK_ME.store,
              active_upload_id: null,
              is_demo_mode: false,
            },
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        summarySpy();
        return jsonResponse(makeDashboardSummary(7), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: /Kết nối KiotViet để bắt đầu nhận gợi ý nhập hàng/i })
      ).toBeInTheDocument();
    });

    const connectLink = screen.getByRole("link", { name: /Kết nối KiotViet ngay/i });
    expect(connectLink).toHaveAttribute("href", "/app/connect");
    expect(summarySpy).not.toHaveBeenCalled();
    expect(screen.queryByRole("region", { name: "Chốt đơn nhanh" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Hỏi trợ lý AI/i })).not.toBeInTheDocument();
  });
});
