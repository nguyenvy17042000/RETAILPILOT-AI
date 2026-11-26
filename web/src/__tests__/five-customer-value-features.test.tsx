import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BudgetComparisonCard } from "../components/BudgetComparisonCard";
import { ImpactReportCard } from "../components/ImpactReportCard";
import { MorningDigestSettingsCard } from "../components/MorningDigestSettingsCard";
import { OverstockReleasePanel } from "../components/OverstockReleasePanel";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { HomePage } from "../pages/HomePage";
import type { DashboardImpactOut, StoreOut, UserOut } from "../lib/api";

function makeJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const mockUser: UserOut = {
  id: 1,
  identifier: "chutiem@example.com",
  full_name: "Chị Lan",
  role: "owner",
  created_at: "2026-10-01T00:00:00Z",
};

const mockStore: StoreOut = {
  id: 1,
  owner_id: 1,
  name: "Siêu thị Mini Lan Anh",
  business_type: "grocery",
  pos_source: "kiotviet",
  default_budget_vnd: 6_000_000,
  default_horizon_days: 7,
  column_mappings_json: {},
  ai_cloud_enabled: true,
  ai_mask_cost: false,
  morning_digest_enabled: false,
  morning_digest_hour_vn: 7,
  morning_digest_last_sent_date: null,
  active_upload_id: 10,
  is_demo_mode: false,
  created_at: "2026-10-01T00:00:00Z",
  pos_sync_summary: {
    connected: true,
    retailer_name: "lananhmini",
    branch_name: "Chi nhánh trung tâm",
    last_synced_at: "2026-11-25T01:30:00Z",
    last_sync_status: "ready",
  },
};

const mockAuthMePayload = {
  user: mockUser,
  store: mockStore,
  subscription: {
    id: 1,
    store_id: 1,
    plan_code: "trial",
    status: "trialing",
    days_remaining: 12,
    trial_ends_at: "2026-12-07T00:00:00Z",
    current_period_end: null,
    upgrade_request_note: null,
    upgrade_requested_at: null,
    updated_at: "2026-11-25T00:00:00Z",
  },
};

function renderWithProviders(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/app"]}>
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

describe("Five customer-value features", () => {
  it("renders Daily Action Center with 2-day urgency and 30-day Impact Report on HomePage", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/v1/auth/me")) {
        return makeJsonResponse(mockAuthMePayload);
      }
      if (url.includes("/api/v1/dashboard/summary")) {
        return makeJsonResponse({
          store_name: mockStore.name,
          owner_name: mockUser.full_name,
          is_demo_mode: false,
          horizon_days: 7,
          budget_vnd: 6_000_000,
          spend_needed_vnd: 5_990_000,
          recommended_full_spend_vnd: 6_784_000,
          low_stock_count: 9,
          urgent_low_stock_2d_count: 3,
          overstock_count: 5,
          overstock_capital_vnd: 52_150_000,
          projected_revenue_vnd: 18_500_000,
          top_reorder_items: [],
          overstock_items: [],
          warnings: [],
          short_history_fallback: false,
          missing_cost_count: 20,
          min_low_days_of_cover: 1.5,
          last_synced_at: "2026-11-25T01:30:00Z",
        });
      }
      if (url.includes("/api/v1/forecast")) {
        return makeJsonResponse({
          horizon_days: 7,
          risk_level: "expected",
          projected_revenue_vnd: 18_500_000,
          projected_units: 350,
          analyzed_sku_count: 18,
          chart_points: [],
          demand_items: [],
          fast_movers: [],
          slowing_items: [],
          reliability: {
            complete_months: 8,
            data_source_label: "KiotViet",
            method_label: "Dự báo theo lịch sử",
          },
        });
      }
      if (url.includes("/api/v1/dashboard/impact")) {
        return makeJsonResponse({
          window_days: 30,
          orders_used_count: 12,
          total_ordered_vnd: 72_000_000,
          estimated_hours_saved: 4.5,
          time_saved_assumption_note: "Ước tính ~22,5 phút/đơn",
          snapshot_count: 5,
          has_baseline_comparison: true,
          current_overstock_capital_vnd: 43_950_000,
          baseline_overstock_capital_vnd: 52_150_000,
          overstock_capital_delta_vnd: -8_200_000,
          current_low_stock_rate_pct: 22.0,
          baseline_low_stock_rate_pct: 40.0,
          low_stock_rate_delta_pct: -18.0,
          overstock_trend: [
            {
              label: "Đầu kỳ",
              captured_at: "2026-10-27T00:00:00Z",
              overstock_capital_vnd: 52_150_000,
              low_stock_count: 8,
              total_skus: 20,
              low_stock_rate_pct: 40.0,
            },
            {
              label: "Tuần 4",
              captured_at: "2026-11-25T00:00:00Z",
              overstock_capital_vnd: 43_950_000,
              low_stock_count: 4,
              total_skus: 18,
              low_stock_rate_pct: 22.0,
            },
          ],
          baseline_note: "So sánh từ mốc đầu kỳ",
          methodology_note: "Số liệu tổng hợp từ dữ liệu thực tế.",
        } satisfies DashboardImpactOut);
      }
      return makeJsonResponse({});
    });

    renderWithProviders(<HomePage />);

    const actionRegion = await screen.findByRole("region", { name: "Việc cần xử lý" });
    expect(within(actionRegion).getByText("Việc cần làm hôm nay")).toBeInTheDocument();
    expect(within(actionRegion).getByText("9 mặt hàng có nguy cơ hết")).toBeInTheDocument();
    expect(within(actionRegion).getByText("3 mặt hàng dự kiến hết trong 2 ngày.")).toBeInTheDocument();
    expect(within(actionRegion).getByRole("link", { name: /Lên đơn nhập/i })).toHaveAttribute(
      "href",
      "/app/orders"
    );
    expect(within(actionRegion).getByText("20 mặt hàng thiếu giá vốn")).toBeInTheDocument();

    const impactRegion = await screen.findByRole("region", {
      name: "Kết quả kinh doanh trong thời gian sử dụng",
    });
    expect(within(impactRegion).getByText("12")).toBeInTheDocument();
    expect(within(impactRegion).getByText("4,5 giờ")).toBeInTheDocument();
    expect(within(impactRegion).getByText("−8,2 triệu")).toBeInTheDocument();
    expect(within(impactRegion).getByText("−18%")).toBeInTheDocument();
  });

  it("renders honest baseline state on ImpactReportCard when only 1 snapshot exists", () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(makeJsonResponse(mockAuthMePayload));
    const baselineOnly: DashboardImpactOut = {
      window_days: 30,
      orders_used_count: 0,
      total_ordered_vnd: 0,
      estimated_hours_saved: 0,
      time_saved_assumption_note: "Ước tính",
      snapshot_count: 1,
      has_baseline_comparison: false,
      current_overstock_capital_vnd: 52_150_000,
      baseline_overstock_capital_vnd: null,
      overstock_capital_delta_vnd: null,
      current_low_stock_rate_pct: 50.0,
      baseline_low_stock_rate_pct: null,
      low_stock_rate_delta_pct: null,
      overstock_trend: [
        {
          label: "Đầu kỳ",
          captured_at: "2026-11-25T00:00:00Z",
          overstock_capital_vnd: 52_150_000,
          low_stock_count: 9,
          total_skus: 18,
          low_stock_rate_pct: 50.0,
        },
      ],
      baseline_note: "Đang ghi nhận mốc đầu kỳ từ lần đồng bộ đầu tiên.",
      methodology_note: "Số liệu tổng hợp trực tiếp từ hệ thống.",
    };

    renderWithProviders(<ImpactReportCard impact={baselineOnly} />);
    expect(
      screen.getByText("Đang ghi nhận mốc đầu kỳ từ lần đồng bộ đầu tiên.")
    ).toBeInTheDocument();
    expect(screen.getAllByText("Chưa đủ dữ liệu để đánh giá")).toHaveLength(2);
  });

  it("toggles Morning Digest settings and sends test email via API", async () => {
    const user = userEvent.setup();
    const calls: Array<{ url: string; method: string; body?: string }> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      const method = init?.method || "GET";
      calls.push({ url, method, body: typeof init?.body === "string" ? init.body : undefined });

      if (url.includes("/api/v1/auth/me")) {
        return makeJsonResponse(mockAuthMePayload);
      }
      if (url.includes("/api/v1/store/morning-digest/preview")) {
        return makeJsonResponse({
          store_name: mockStore.name,
          recipient_email: "chutiem@example.com",
          enabled: false,
          send_hour_vn: 7,
          last_sent_date: null,
          has_dataset: true,
          should_send: true,
          low_stock_count: 9,
          urgent_low_stock_2d_count: 3,
          overstock_count: 5,
          overstock_capital_vnd: 52_150_000,
          recommended_budget_vnd: 5_990_000,
          missing_cost_count: 20,
          horizon_days: 7,
          subject: "[RetailPilot AI] 9 mặt hàng sắp hết",
          cta_url: "https://retailpilot.tutorhub.id.vn/app/orders",
        });
      }
      if (url.includes("/api/v1/store/morning-digest/send-test") && method === "POST") {
        return makeJsonResponse({
          sent: true,
          provider: "resend",
          recipient: "chutiem@example.com",
          subject: "[RetailPilot AI] 9 mặt hàng sắp hết",
          message: "Đã gửi bản tin buổi sáng tới chutiem@example.com.",
          preview: {
            store_name: mockStore.name,
            recipient_email: "chutiem@example.com",
            enabled: true,
            send_hour_vn: 7,
            last_sent_date: null,
            has_dataset: true,
            should_send: true,
            low_stock_count: 9,
            urgent_low_stock_2d_count: 3,
            overstock_count: 5,
            overstock_capital_vnd: 52_150_000,
            recommended_budget_vnd: 5_990_000,
            missing_cost_count: 20,
            horizon_days: 7,
            subject: "[RetailPilot AI] 9 mặt hàng sắp hết",
            cta_url: "https://retailpilot.tutorhub.id.vn/app/orders",
          },
        });
      }
      if (url.endsWith("/api/v1/store") && method === "PATCH") {
        return makeJsonResponse({
          ...mockStore,
          morning_digest_enabled: true,
          morning_digest_hour_vn: 7,
        });
      }
      return makeJsonResponse({});
    });

    renderWithProviders(<MorningDigestSettingsCard isStaff={false} />);

    expect(await screen.findByText("9 mặt hàng")).toBeInTheDocument();
    expect(screen.getByText("Xem phương án nhập hàng")).toBeInTheDocument();

    await user.click(screen.getByRole("switch", { name: /bản tin nhập hàng buổi sáng/i }));
    expect(calls.some((c) => c.method === "PATCH" && c.body?.includes('"morning_digest_enabled":true'))).toBe(
      true
    );

    await user.click(screen.getByRole("button", { name: /Gửi thử bản tin về email/i }));
    expect(calls.some((c) => c.url.includes("/send-test") && c.method === "POST")).toBe(true);
  });

  it("compares real budget tiers and applies selected tier via BudgetComparisonCard", async () => {
    const user = userEvent.setup();
    const onApplyBudget = vi.fn();

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/api/v1/auth/me")) {
        return makeJsonResponse(mockAuthMePayload);
      }
      if (url.includes("/api/v1/orders/compare-budgets")) {
        return makeJsonResponse({
          horizon_days: 7,
          risk_level: "expected",
          recommended_full_spend_vnd: 8_500_000,
          total_at_risk_before_order: 15,
          tiers: [
            {
              budget_vnd: 4_000_000,
              label: "4 triệu",
              spent_vnd: 3_950_000,
              remaining_vnd: 50_000,
              restocked_item_count: 6,
              still_at_risk_count: 12,
              total_units: 80,
              projected_gross_profit_vnd: 900_000,
              summary_text: "Với ngân sách 4 triệu, phương án bổ sung 6 mặt hàng nhưng vẫn còn 12 mặt hàng có nguy cơ thiếu.",
            },
            {
              budget_vnd: 6_000_000,
              label: "6 triệu",
              spent_vnd: 5_950_000,
              remaining_vnd: 50_000,
              restocked_item_count: 10,
              still_at_risk_count: 7,
              total_units: 125,
              projected_gross_profit_vnd: 1_400_000,
              summary_text: "Với ngân sách 6 triệu, phương án bổ sung 10 mặt hàng nhưng vẫn còn 7 mặt hàng có nguy cơ thiếu.",
            },
            {
              budget_vnd: 8_000_000,
              label: "8 triệu",
              spent_vnd: 7_960_000,
              remaining_vnd: 40_000,
              restocked_item_count: 14,
              still_at_risk_count: 3,
              total_units: 170,
              projected_gross_profit_vnd: 1_900_000,
              summary_text: "Với ngân sách 8 triệu, phương án bổ sung 14 mặt hàng nhưng vẫn còn 3 mặt hàng có nguy cơ thiếu.",
            },
            {
              budget_vnd: 10_000_000,
              label: "10 triệu",
              spent_vnd: 8_500_000,
              remaining_vnd: 1_500_000,
              restocked_item_count: 16,
              still_at_risk_count: 1,
              total_units: 195,
              projected_gross_profit_vnd: 2_100_000,
              summary_text: "Với ngân sách 10 triệu, phương án bổ sung 16 mặt hàng nhưng vẫn còn 1 mặt hàng có nguy cơ thiếu.",
            },
          ],
        });
      }
      return makeJsonResponse({});
    });

    renderWithProviders(
      <BudgetComparisonCard
        horizonDays={7}
        riskLevel="expected"
        currentBudgetVnd={6_000_000}
        enabled
        onApplyBudget={onApplyBudget}
      />
    );

    const section = await screen.findByRole("region", {
      name: "So sánh các phương án sử dụng vốn",
    });
    expect(within(section).getByText("So sánh rủi ro thiếu hàng")).toBeInTheDocument();
    expect(within(section).getByText("12 mặt hàng")).toBeInTheDocument();

    const pills = within(section).getByRole("group", { name: "Chọn mức vốn so sánh" });
    await user.click(within(pills).getByRole("button", { name: "8 triệu" }));

    expect(
      within(section).getByText(
        "Với ngân sách 8 triệu, phương án bổ sung 14 mặt hàng nhưng vẫn còn 3 mặt hàng có nguy cơ thiếu."
      )
    ).toBeInTheDocument();

    await user.click(within(section).getByRole("button", { name: /Áp dụng mức 8 triệu/i }));
    expect(onApplyBudget).toHaveBeenCalledWith(8_000_000);
  });

  it("simulates exact discount margins and warns at break-even in OverstockReleasePanel", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(makeJsonResponse(mockAuthMePayload));
    const user = userEvent.setup();
    renderWithProviders(
      <OverstockReleasePanel
        productName="Cá ngừ Sealect 165g"
        unit="hộp"
        onHandQty={762}
        daysOfCoverText="95 ngày"
        capitalVnd={15_240_000}
        unitCost={20_000}
        refPrice={25_000}
      />
    );

    expect(screen.getByText("Cá ngừ Sealect 165g")).toBeInTheDocument();
    expect(screen.getByText("Tạm dừng nhập thêm")).toBeInTheDocument();
    expect(screen.getByText("Mô phỏng giảm giá")).toBeInTheDocument();
    expect(screen.getByText("Bán theo combo")).toBeInTheDocument();
    expect(screen.getByText("Theo dõi tốc độ tiêu thụ")).toBeInTheDocument();

    // Default -10% on 25,000đ -> 22,500đ, unit profit 2,500đ, margin 11,1%
    expect(screen.getByText("22.500đ")).toBeInTheDocument();
    expect(screen.getByText("2.500đ")).toBeInTheDocument();
    expect(screen.getByText("11,1%")).toBeInTheDocument();

    // Clicking -20% hits break-even (20,000đ == unitCost) -> shows Hòa vốn gộp
    await user.click(screen.getByRole("button", { name: "-20%" }));
    expect(screen.getByText(/Hòa vốn gộp:/i)).toBeInTheDocument();
    expect(screen.getByText(/trước các chi phí vận hành khác/i)).toBeInTheDocument();
    expect(
      screen.getByText(/không tự dự đoán mức tăng sản lượng khi giảm giá/i)
    ).toBeInTheDocument();
  });
});
