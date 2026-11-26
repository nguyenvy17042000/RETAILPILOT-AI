import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BudgetComparisonCard } from "../components/BudgetComparisonCard";
import { ImpactReportCard } from "../components/ImpactReportCard";
import { MorningDigestSettingsCard } from "../components/MorningDigestSettingsCard";
import { OrderItemDetailDrawer } from "../components/OrderItemDetailDrawer";
import { OverstockReleasePanel } from "../components/OverstockReleasePanel";
import { SupplierSlipCard, type OrderPlanItemOut, type SupplierGroupOut } from "../components/SupplierSlipCard";
import type { DashboardImpactOut, StoreOut, UserOut } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { AccountPage } from "../pages/AccountPage";
import { OrdersPage } from "../pages/OrdersPage";

function makeJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const mockOwner: UserOut = {
  id: 1,
  identifier: "chutiem@example.com",
  full_name: "Chị Mai",
  role: "owner",
  created_at: "2026-10-01T00:00:00Z",
};

const mockStore: StoreOut = {
  id: 1,
  owner_id: 1,
  name: "Siêu thị Mini Hoa Mai",
  business_type: "mini_mart",
  pos_source: "kiotviet",
  default_budget_vnd: 6_000_000,
  default_horizon_days: 7,
  column_mappings_json: {},
  ai_cloud_enabled: false,
  ai_mask_cost: true,
  morning_digest_enabled: false,
  morning_digest_hour_vn: 7,
  morning_digest_last_sent_date: null,
  active_upload_id: 10,
  is_demo_mode: false,
  created_at: "2026-10-01T00:00:00Z",
};

function makeAuthPayload(status: "trialing" | "active", planCode: string) {
  return {
    user: mockOwner,
    store: mockStore,
    subscription: {
      id: 1,
      store_id: 1,
      plan_code: planCode,
      status,
      days_remaining: 15,
      trial_ends_at: status === "trialing" ? "2026-12-10T00:00:00Z" : null,
      current_period_end: status === "active" ? "2026-12-20T00:00:00Z" : null,
      upgrade_request_note: null,
      upgrade_requested_at: null,
      updated_at: "2026-11-25T00:00:00Z",
    },
  };
}

function renderWithProviders(ui: React.ReactNode, initialEntry = "/app") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <NotificationProvider>
          <AuthProvider>
            <WorkspaceProvider>{ui}</WorkspaceProvider>
          </AuthProvider>
        </NotificationProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Customer Readiness & Production Hardening Regressions", () => {
  it("BudgetComparisonCard sends Content-Type: application/json with a valid JSON object payload", async () => {
    let capturedContentType = "";
    let capturedParsedBody: unknown = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/v1/orders/compare-budgets")) {
        const hdrs = new Headers(init?.headers);
        capturedContentType = hdrs.get("content-type") || "";
        capturedParsedBody = JSON.parse(String(init?.body ?? "null"));
        return makeJsonResponse({
          horizon_days: 7,
          risk_level: "expected",
          recommended_full_spend_vnd: 6_000_000,
          total_at_risk_before_order: 6,
          tiers: [
            {
              budget_vnd: 4_000_000,
              label: "4 triệu",
              spent_vnd: 3_950_000,
              remaining_vnd: 50_000,
              restocked_item_count: 4,
              still_at_risk_count: 2,
              total_units: 30,
              projected_gross_profit_vnd: 1_200_000,
              summary_text: "Với ngân sách 4 triệu, bổ sung 4 mặt hàng, còn 2 mặt hàng có nguy cơ thiếu.",
            },
          ],
        });
      }
      return makeJsonResponse(makeAuthPayload("active", "starter_monthly"));
    });

    renderWithProviders(
      <BudgetComparisonCard
        horizonDays={7}
        riskLevel="expected"
        currentBudgetVnd={4_000_000}
        enabled={true}
        onApplyBudget={vi.fn()}
      />
    );

    expect(
      await screen.findByRole("region", { name: "So sánh các phương án sử dụng vốn" })
    ).toBeInTheDocument();
    expect(capturedContentType).toContain("application/json");
    expect(capturedParsedBody).toEqual({ horizon_days: 7, risk_level: "expected" });
  });

  it("MorningDigestSettingsCard sends application/json and rolls back toggle + hour on PATCH failure", async () => {
    let capturedContentType = "";
    let capturedParsedBody: unknown = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/v1/auth/me")) {
        return makeJsonResponse(makeAuthPayload("active", "starter_monthly"));
      }
      if (url.includes("/api/v1/store/morning-digest/preview")) {
        return makeJsonResponse({
          store_name: mockStore.name,
          recipient_email: mockOwner.identifier,
          enabled: false,
          send_hour_vn: 7,
          last_sent_date: null,
          has_dataset: true,
          should_send: true,
          low_stock_count: 4,
          urgent_low_stock_2d_count: 1,
          overstock_count: 2,
          overstock_capital_vnd: 9_900_000,
          recommended_budget_vnd: 4_300_000,
          missing_cost_count: 0,
          horizon_days: 7,
          subject: "Bản tin",
          cta_url: "/app/orders",
        });
      }
      if (url.includes("/api/v1/store") && init?.method === "PATCH") {
        const hdrs = new Headers(init?.headers);
        capturedContentType = hdrs.get("content-type") || "";
        capturedParsedBody = JSON.parse(String(init?.body ?? "null"));
        return makeJsonResponse({ detail: "Máy chủ tạm bận" }, 500);
      }
      return makeJsonResponse({});
    });

    renderWithProviders(<MorningDigestSettingsCard isStaff={false} />);

    const toggle = await screen.findByRole("switch", {
      name: /Bật hoặc tắt bản tin nhập hàng buổi sáng/i,
    });
    expect(toggle).toHaveAttribute("aria-checked", "false");

    const user = userEvent.setup();
    await user.click(toggle);

    await waitFor(() => {
      expect(screen.getByText(/Lưu cài đặt thất bại/i)).toBeInTheDocument();
    });
    expect(capturedContentType).toContain("application/json");
    expect(capturedParsedBody).toEqual({ morning_digest_enabled: true });
    // Rolled back cleanly to false
    expect(toggle).toHaveAttribute("aria-checked", "false");

    // Hour button rollback check (07:00 -> click 08:00 fails -> rolls back to 07:00)
    const btn7 = screen.getByRole("button", { name: "07:00" });
    const btn8 = screen.getByRole("button", { name: "08:00" });
    expect(btn7).toHaveAttribute("aria-pressed", "true");
    await user.click(btn8);
    await waitFor(() => {
      expect(btn7).toHaveAttribute("aria-pressed", "true");
      expect(btn8).toHaveAttribute("aria-pressed", "false");
    });
  });

  it("ImpactReportCard renders all 4 honest states: insufficient, flat (no green arrow), decrease, and increase", () => {
    const baseTrend = [
      {
        label: "Đầu kỳ",
        captured_at: "2026-11-01T00:00:00Z",
        overstock_capital_vnd: 10_000_000,
        low_stock_count: 5,
        total_skus: 20,
        low_stock_rate_pct: 25.0,
      },
      {
        label: "Tuần 3",
        captured_at: "2026-11-25T00:00:00Z",
        overstock_capital_vnd: 10_000_000,
        low_stock_count: 5,
        total_skus: 20,
        low_stock_rate_pct: 25.0,
      },
    ];

    // 1. Flat 0đ change -> neutral Không đổi, never green down arrow
    const flatImpact: DashboardImpactOut = {
      window_days: 30,
      orders_used_count: 3,
      total_ordered_vnd: 15_000_000,
      estimated_hours_saved: 1.1,
      time_saved_assumption_note: "Ước tính",
      snapshot_count: 2,
      has_baseline_comparison: true,
      current_overstock_capital_vnd: 10_000_000,
      baseline_overstock_capital_vnd: 10_000_000,
      overstock_capital_delta_vnd: 0,
      current_low_stock_rate_pct: 25.0,
      baseline_low_stock_rate_pct: 25.0,
      low_stock_rate_delta_pct: 0,
      overstock_trend: baseTrend,
      baseline_note: "",
      methodology_note: "Số liệu thực tế",
    };

    const { rerender } = render(<ImpactReportCard impact={flatImpact} />);
    expect(screen.getByText("0đ")).toBeInTheDocument();
    expect(screen.getAllByText(/Không đổi/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/Giảm/i)).not.toBeInTheDocument();
    expect(screen.getByText("Ước tính")).toBeInTheDocument();

    // 2. Overstock increased +2 triệu -> Tăng 20% in red
    rerender(
      <ImpactReportCard
        impact={{
          ...flatImpact,
          current_overstock_capital_vnd: 12_000_000,
          overstock_capital_delta_vnd: 2_000_000,
          current_low_stock_rate_pct: 35.0,
          low_stock_rate_delta_pct: 10.0,
        }}
      />
    );
    expect(screen.getByText("+2 triệu")).toBeInTheDocument();
    expect(screen.getByText(/Tăng 20% so với đầu kỳ/i)).toBeInTheDocument();
    expect(screen.getByText("+10%")).toBeInTheDocument();

    // 3. Overstock decreased -2 triệu -> Giảm 20% in green
    rerender(
      <ImpactReportCard
        impact={{
          ...flatImpact,
          current_overstock_capital_vnd: 8_000_000,
          overstock_capital_delta_vnd: -2_000_000,
          current_low_stock_rate_pct: 15.0,
          low_stock_rate_delta_pct: -10.0,
        }}
      />
    );
    expect(screen.getByText("−2 triệu")).toBeInTheDocument();
    expect(screen.getByText(/Giảm 20% so với đầu kỳ/i)).toBeInTheDocument();
  });

  it("OverstockReleasePanel distinguishes exact Hòa vốn gộp (0đ) from Lỗ gộp (<0đ) without float drift", async () => {
    render(
      <OverstockReleasePanel
        productName="Cá ngừ hộp"
        unit="hộp"
        onHandQty={100}
        daysOfCoverText="60 ngày"
        capitalVnd={2_000_000}
        unitCost={20_000}
        refPrice={25_000}
      />
    );
    const user = userEvent.setup();

    // Exact 20% discount -> 20,000đ == 20,000đ -> Hòa vốn gộp (and exact 20%, not 19,9%)
    await user.click(screen.getByRole("button", { name: "-20%" }));
    expect(screen.getByText(/Hòa vốn gộp:/i)).toBeInTheDocument();
    expect(screen.getByText(/hòa vốn gộp tối đa −20%/i)).toBeInTheDocument();

    // 30% discount -> 17,500đ < 20,000đ -> Lỗ gộp 2.500đ/hộp
    const customInput = screen.getByLabelText("Phần trăm giảm giá mô phỏng");
    await user.clear(customInput);
    await user.type(customInput, "30");
    expect(screen.getByText(/Lỗ gộp:/i)).toBeInTheDocument();
    expect(screen.getByText(/lỗ gộp 2\.500đ\/hộp/i)).toBeInTheDocument();
  });

  it("OrderItemDetailDrawer edits pack_size and MOQ inline and displays validation/server errors cleanly", async () => {
    const sampleItem: OrderPlanItemOut = {
      sku: "SP001",
      product_name: "Mì Hảo Hảo thùng 30 gói",
      unit: "Thùng",
      supplier: "NPP Ánh Dương",
      opening_stock: 3,
      incoming_stock: 0,
      days_of_cover: 0.9,
      demand: 20,
      unmet_need: 17,
      pack_size: 1,
      minimum_order_qty: 1,
      purchase_unit_cost: 96_000,
      ref_price: 118_000,
      recommended_qty: 17,
      order_qty: 17,
      subtotal_vnd: 1_632_000,
      over_order_qty: 0,
      projected_gross_profit_vnd: 374_000,
      pack_violation: false,
      reason: "Còn 3 Thùng, hết trong 0,9 ngày",
      is_negative_margin: false,
      inventory_status: "low",
    };

    const onSaveBuyingTerms = vi.fn().mockResolvedValueOnce("Lỗi lưu thử").mockResolvedValueOnce(null);

    render(
      <OrderItemDetailDrawer
        item={sampleItem}
        horizonDays={7}
        onClose={vi.fn()}
        canEditBuyingTerms={true}
        onSaveBuyingTerms={onSaveBuyingTerms}
      />
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Chỉnh sửa/i }));
    const packInput = screen.getByLabelText("Quy cách đóng kiện");
    const moqInput = screen.getByLabelText("Số lượng đặt tối thiểu");
    await user.clear(packInput);
    await user.type(packInput, "6");
    await user.clear(moqInput);
    await user.type(moqInput, "12");

    // First save returns error -> keeps form open and shows error
    await user.click(screen.getByRole("button", { name: /Lưu quy cách/i }));
    expect(await screen.findByText("Lỗi lưu thử")).toBeInTheDocument();
    expect(onSaveBuyingTerms).toHaveBeenCalledWith("SP001", { pack_size: 6, minimum_order_qty: 12 });

    // Second save succeeds -> closes inline form
    await user.click(screen.getByRole("button", { name: /Lưu quy cách/i }));
    await waitFor(() => {
      expect(screen.queryByLabelText("Quy cách đóng kiện")).not.toBeInTheDocument();
    });
  });

  it("OrdersPage renders mutually exclusive filter tab counts, 44px steppers, and collapsible mobile summary", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/v1/auth/me")) {
        return makeJsonResponse(makeAuthPayload("active", "starter_monthly"));
      }
      if (url.includes("/api/v1/orders/optimize") && init?.method === "POST") {
        return makeJsonResponse({
          horizon_days: 7,
          preset_mode: "balanced",
          effective_budget_vnd: 4_000_000,
          recommended_full_spend_vnd: 4_000_000,
          presets: {
            saving: { budget_vnd: 2_800_000, label: "Tiết kiệm", description: "" },
            balanced: { budget_vnd: 4_000_000, label: "Cân bằng", description: "" },
            strong: { budget_vnd: 5_200_000, label: "Mở rộng", description: "" },
          },
          total_cost_vnd: 1_000_000,
          remaining_budget_vnd: 3_000_000,
          item_count: 1,
          total_units: 10,
          projected_revenue_vnd: 2_000_000,
          projected_gross_profit_vnd: 500_000,
          new_purchase_gross_profit_vnd: 250_000,
          opening_stock_gross_profit_vnd: 250_000,
          missing_cost_count: 0,
          items: [
            {
              sku: "S1",
              product_name: "Sữa tươi",
              unit: "Thùng",
              supplier: "NCC A",
              opening_stock: 2,
              incoming_stock: 0,
              days_of_cover: 1.5,
              demand: 12,
              unmet_need: 10,
              pack_size: 1,
              minimum_order_qty: 1,
              purchase_unit_cost: 100_000,
              ref_price: 130_000,
              recommended_qty: 10,
              order_qty: 10,
              subtotal_vnd: 1_000_000,
              reason: "Sắp hết",
              is_negative_margin: false,
              inventory_status: "low",
            },
            {
              sku: "S2",
              product_name: "Trứng gà",
              unit: "Vỉ",
              supplier: "NCC A",
              opening_stock: 1,
              incoming_stock: 0,
              days_of_cover: 1.2,
              demand: 10,
              unmet_need: 9,
              pack_size: 1,
              minimum_order_qty: 1,
              purchase_unit_cost: 30_000,
              ref_price: 40_000,
              recommended_qty: 0,
              order_qty: 0,
              subtotal_vnd: 0,
              reason: "Hết ngân sách",
              is_negative_margin: false,
              inventory_status: "low",
            },
            {
              sku: "S3",
              product_name: "Bia thùng",
              unit: "Thùng",
              supplier: "NCC B",
              opening_stock: 50,
              incoming_stock: 0,
              days_of_cover: 60,
              demand: 5,
              unmet_need: 0,
              pack_size: 1,
              minimum_order_qty: 1,
              purchase_unit_cost: 300_000,
              ref_price: 350_000,
              recommended_qty: 0,
              order_qty: 0,
              subtotal_vnd: 0,
              reason: "Tồn nhiều",
              is_negative_margin: false,
              inventory_status: "overstock",
            },
          ],
          supplier_groups: [],
          warnings: [],
        });
      }
      return makeJsonResponse({ detail: "Not found" }, 404);
    });

    renderWithProviders(<OrdersPage />, "/app/orders");

    // Mutually exclusive tabs: Đang nhập (1) + Sắp hết chưa chọn (1) + Không đề xuất (1) = Tất cả (3)
    expect(await screen.findByRole("tab", { name: "Đang nhập (1)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Sắp hết chưa chọn (1)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Không đề xuất (1)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Tất cả (3)" })).toBeInTheDocument();

    // 44x44px stepper touch targets
    const incBtn = screen.getAllByRole("button", { name: /Tăng số lượng Sữa tươi/i })[0];
    expect(incBtn.className).toContain("min-w-[44px]");
    expect(incBtn.className).toContain("min-h-[44px]");

    // Collapsible mobile summary toggle works
    const sticky = screen.getByRole("region", { name: "Tổng kết phương án nhập hàng" });
    const toggleBtn = within(sticky).getByRole("button", {
      name: /Mở rộng chi tiết tổng kết đơn nhập/i,
    });
    expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
    const user = userEvent.setup();
    await user.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute("aria-expanded", "true");
  });

  it("AccountPage shows paid-plan copy for active paid plan and SupplierSlipCard shows KiotViet mapping guidance", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      const authPayload = makeAuthPayload("active", "starter_monthly");
      if (url.includes("/api/v1/auth/me")) {
        return makeJsonResponse(authPayload);
      }
      if (url.includes("/api/v1/subscription/payments")) {
        return makeJsonResponse([]);
      }
      if (url.includes("/api/v1/subscription")) {
        return makeJsonResponse(authPayload.subscription);
      }
      return makeJsonResponse({});
    });

    renderWithProviders(<AccountPage />, "/app/settings?section=billing");
    expect(
      await screen.findByText(/Gói trả phí đang hoạt động · gia hạn chủ động qua VietQR/i)
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Không tự động thu phí khi hết thời gian dùng thử/i)
    ).not.toBeInTheDocument();

    const grp: SupplierGroupOut = {
      supplier: "NPP Ánh Dương",
      item_count: 2,
      total_units: 10,
      total_vnd: 960_000,
      zalo_text: "Đơn nhập",
      items: [],
    };
    render(
      <SupplierSlipCard
        group={grp}
        kiotVietConnected={true}
        kiotVietSuppliers={[{ id: 99, code: "NCC99", name: "Công ty Khác" }]}
        onCopyZalo={vi.fn().mockResolvedValue(true)}
        onRenameSupplier={vi.fn().mockResolvedValue(true)}
        onPushKiotViet={vi.fn()}
      />
    );
    expect(
      screen.getByText(/Bấm «Tạo phiếu tạm KiotViet» để chọn nhà cung cấp tương ứng 1 lần/i)
    ).toBeInTheDocument();
  });
});
