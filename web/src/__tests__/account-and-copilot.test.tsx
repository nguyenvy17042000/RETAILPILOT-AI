import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import type {
  AuthMeResponse,
  PosSyncConfigOut,
  PosSyncDiscoverResponse,
  PricingResponse,
  SyncDiagnosticsOut,
} from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { useWorkspace, WorkspaceProvider } from "../lib/workspace";
import type { OrderOptimizeRequest, OrderOptimizeResponse, PurchaseOrderOut } from "../pages/OrdersPage";
import { CopilotDrawer, type CopilotAskRequest, type CopilotAskResponse } from "../components/CopilotDrawer";
import type { DatasetUploadOut } from "../pages/AccountPage";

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
    pos_source: "kiotviet",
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

const MOCK_EXPIRED_ME: AuthMeResponse = {
  ...MOCK_ME,
  subscription: {
    ...MOCK_ME.subscription!,
    status: "expired",
    days_remaining: 0,
  },
};

const MOCK_PRICING: PricingResponse = {
  currency: "VND",
  trial_days: 14,
  plans: [
    {
      plan_code: "starter_monthly",
      name: "Gói Tháng",
      price_vnd: 199000,
      billing_cycle: "monthly",
      savings_pct: 0,
      features: ["Đầy đủ 5 màn hình phân tích & chốt đơn theo nhà cung cấp"],
    },
    {
      plan_code: "starter_yearly",
      name: "Gói Năm",
      price_vnd: 1990000,
      billing_cycle: "yearly",
      savings_pct: 17,
      features: ["Toàn bộ quyền lợi Gói Tháng trong 12 tháng"],
    },
  ],
  vietqr: {
    bank_name: "MB Bank",
    account_no: "0123456789",
    account_name: "RETAILPILOT AI",
    transfer_syntax: "RETAILPILOT <SĐT hoặc Email>",
  },
};

const MOCK_DATASETS: DatasetUploadOut[] = [
  {
    id: 101,
    store_id: 10,
    pos_source: "kiotviet",
    is_demo: false,
    status: "ready",
    data_sha256: "abc123",
    filenames_json: {
      sales: "hoa_don_thang_11.xlsx",
      stock: "ton_kho_thang_11.xlsx",
    },
    has_terms_file: false,
    inventory_confirmed: true,
    purchase_terms_confirmed: false,
    reconciliation_issues_json: [],
    warnings_json: [],
    branch: "Chi nhánh chính",
    stock_date: "2026-11-20",
    created_at: "2026-11-20T09:00:00Z",
  },
];

const MOCK_CONFIRMED_ORDER: PurchaseOrderOut = {
  id: 42,
  store_id: 10,
  upload_id: 101,
  status: "confirmed",
  horizon_days: 7,
  budget_vnd: 6000000,
  total_cost_vnd: 3300000,
  item_count: 2,
  approval_stamp: "ĐÃ XÁC NHẬN · BẢN CHỐT PO-00042 · Tồn kho đã đối chiếu",
  supplier_groups: [
    {
      supplier: "NPP Vinamilk Miền Nam",
      item_count: 1,
      total_units: 6,
      total_vnd: 1920000,
      items: [
        {
          sku: "SKU-MILK-01",
          product_name: "Sữa tươi tiệt trùng thùng 48 hộp",
          unit: "thùng",
          supplier: "NPP Vinamilk Miền Nam",
          reason: "Còn đủ bán khoảng 2 ngày",
          opening_stock: 4,
          incoming_stock: 0,
          days_of_cover: 2,
          demand: 10,
          unmet_need: 6,
          recommended_qty: 6,
          order_qty: 6,
          over_order_qty: 0,
          purchase_unit_cost: 320000,
          ref_price: 380000,
          subtotal_vnd: 1920000,
          projected_gross_profit_vnd: 360000,
          pack_size: 2,
          minimum_order_qty: 2,
          is_negative_margin: false,
          pack_violation: false,
        },
      ],
      zalo_text:
        "ĐƠN NHẬP HÀNG — Tạp hóa Cô Lan (23/11/2026, dự kiến 7 ngày)\nNhà cung cấp: NPP Vinamilk Miền Nam\n- Sữa tươi tiệt trùng thùng 48 hộp: 6 thùng (1.920.000đ)\nTổng tạm tính: 1.920.000đ",
    },
    {
      supplier: "NPP Acecook",
      item_count: 1,
      total_units: 10,
      total_vnd: 1380000,
      items: [
        {
          sku: "SKU-NOODLE-02",
          product_name: "Mì tôm chua cay thùng 30 gói",
          unit: "thùng",
          supplier: "NPP Acecook",
          reason: "Bán đều cuối tuần",
          opening_stock: 8,
          incoming_stock: 0,
          days_of_cover: 5,
          demand: 18,
          unmet_need: 10,
          recommended_qty: 10,
          order_qty: 10,
          over_order_qty: 0,
          purchase_unit_cost: 138000,
          ref_price: 165000,
          subtotal_vnd: 1380000,
          projected_gross_profit_vnd: 270000,
          pack_size: 5,
          minimum_order_qty: 5,
          is_negative_margin: false,
          pack_violation: false,
        },
      ],
      zalo_text:
        "ĐƠN NHẬP HÀNG — Tạp hóa Cô Lan (23/11/2026, dự kiến 7 ngày)\nNhà cung cấp: NPP Acecook\n- Mì tôm chua cay thùng 30 gói: 10 thùng (1.380.000đ)\nTổng tạm tính: 1.380.000đ",
    },
  ],
  items: [],
  warnings: [],
  created_at: "2026-11-23T12:15:00Z",
};

const MOCK_DASHBOARD = {
  store_name: "Tạp hóa Cô Lan",
  owner_name: "Nguyễn Thị Lan",
  is_demo_mode: false,
  horizon_days: 7,
  budget_vnd: 6000000,
  spend_needed_vnd: 4850000,
  recommended_full_spend_vnd: 5400000,
  low_stock_count: 2,
  overstock_count: 1,
  overstock_capital_vnd: 2800000,
  projected_revenue_vnd: 18600000,
  top_reorder_items: [],
  overstock_items: [],
  warnings: [],
  short_history_fallback: false,
};

function makeOptimizeResponse(req: OrderOptimizeRequest): OrderOptimizeResponse {
  const effectiveBudget =
    req.preset_mode === "custom" && req.budget_vnd ? req.budget_vnd : 6000000;
  return {
    horizon_days: req.horizon_days,
    preset_mode: req.preset_mode,
    effective_budget_vnd: effectiveBudget,
    presets: {
      saving: { budget_vnd: 4200000, label: "Tiết kiệm" },
      balanced: { budget_vnd: 6000000, label: "Cân bằng" },
      strong: { budget_vnd: 7800000, label: "Nhập mạnh" },
    },
    total_cost_vnd: 1920000,
    remaining_budget_vnd: effectiveBudget - 1920000,
    item_count: 1,
    total_units: 6,
    projected_revenue_vnd: 2280000,
    projected_gross_profit_vnd: 360000,
    items: MOCK_CONFIRMED_ORDER.supplier_groups[0].items,
    supplier_groups: [MOCK_CONFIRMED_ORDER.supplier_groups[0]],
    warnings: [],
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

function assertValidHtml5Buttons(root: HTMLElement): void {
  const buttons = root.querySelectorAll("button");
  for (const btn of Array.from(buttons)) {
    expect(btn.querySelector("h1, h2, h3, h4, div, p, article, section")).toBeNull();
  }
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Task 5 & Tab 5: KiotViet Hub, SyncDiagnosticsCard, Order History, Settings & Global AI Copilot Drawer", () => {
  it("KiotViet Hub tab renders zero file inputs or Sapo/iPOS labels, discovers branches, saves KiotViet config, and runs fast + 12-month backfill sync", async () => {
    const discoverPayloads: Record<string, unknown>[] = [];
    const savePayloads: Record<string, unknown>[] = [];
    const runUrls: string[] = [];

    let currentConfig: PosSyncConfigOut = {
      provider: "kiotviet",
      retailer_name: "",
      has_credentials: false,
      credential_hint: "",
      use_test_mode: false,
      auto_sync_enabled: false,
      sync_hour_vn: 22,
      branch_id: null,
      branch_name: "",
      branches: [],
      suppliers: [],
      last_sync_diagnostics: null,
      last_synced_at: null,
      last_sync_status: null,
      last_sync_message: null,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/datasets" && (!init?.method || init.method === "GET")) {
        return jsonResponse(MOCK_DATASETS, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config" && (!init?.method || init.method === "GET")) {
        return jsonResponse(currentConfig, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/discover" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        discoverPayloads.push(body);
        const resp: PosSyncDiscoverResponse = {
          ok: true,
          retailer_name: String(body.retailer_name ?? "taphoacolan"),
          product_count: 42,
          branches: [
            { id: 181055, name: "Chi nhánh trung tâm", is_active: true },
            { id: 181056, name: "Chi nhánh Quận 3", is_active: true },
          ],
          suppliers: [
            { id: 566371, code: "NCC001", name: "Công ty Hoàng Gia" },
          ],
          default_branch_id: 181055,
          message: "Kết nối KiotViet thành công (42 mặt hàng · 2 chi nhánh).",
        };
        return jsonResponse(resp, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config" && init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        savePayloads.push(body);
        currentConfig = {
          ...currentConfig,
          provider: "kiotviet",
          retailer_name: String(body.retailer_name ?? ""),
          has_credentials: true,
          credential_hint: "354e••••c910",
          use_test_mode: false,
          auto_sync_enabled: Boolean(body.auto_sync_enabled),
          sync_hour_vn: Number(body.sync_hour_vn ?? 22),
          branch_id: typeof body.branch_id === "number" ? body.branch_id : null,
          branch_name: String(body.branch_name ?? ""),
          branches: [
            { id: 181055, name: "Chi nhánh trung tâm", is_active: true },
            { id: 181056, name: "Chi nhánh Quận 3", is_active: true },
          ],
          suppliers: [{ id: 566371, code: "NCC001", name: "Công ty Hoàng Gia" }],
        };
        return jsonResponse(currentConfig, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/run" && init?.method === "POST") {
        runUrls.push(`${parsed.pathname}${parsed.search}`);
        return jsonResponse(
          {
            ok: true,
            provider: "kiotviet",
            mode: "live",
            upload_id: 202,
            ready_skus_count: 24,
            synced_at: "2026-11-24T03:15:00Z",
            message: parsed.searchParams.get("full_backfill") === "true"
              ? "Đã đồng bộ lại trọn 12 tháng lịch sử từ KiotViet (24 mặt hàng)."
              : "Đã đồng bộ nhanh 14 ngày từ KiotViet (24 mặt hàng).",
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

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/account/data"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Cài đặt" })).toBeInTheDocument();
    });

    const settingsAside = screen.getByLabelText("Điều hướng cài đặt tài khoản");
    expect(within(settingsAside).getByRole("button", { name: "Kết nối KiotViet" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nạp dữ liệu" })).not.toBeInTheDocument();

    // Zero manual file uploads, zero Sapo/iPOS/test-mode checkboxes anywhere
    expect(container.querySelectorAll('input[type="file"]')).toHaveLength(0);
    expect(container.textContent).not.toMatch(/Sapo|iPOS|Dùng dữ liệu mô phỏng/i);
    expect(screen.queryByRole("button", { name: "Thiết lập kết nối" })).not.toBeInTheDocument();

    const user = userEvent.setup();

    // Fill KiotViet credentials & discover branches
    const retailerInput = await screen.findByLabelText(/Tên gian hàng KiotViet/i);
    await user.clear(retailerInput);
    await user.type(retailerInput, "taphoacolan");
    await user.type(screen.getByLabelText(/Client ID/i), "354e7fc4-abc");
    await user.type(screen.getByLabelText(/Mã bảo mật/i), "secret-token-999");

    await user.click(screen.getByRole("button", { name: /Kiểm tra & tải danh sách chi nhánh/i }));

    await waitFor(() => {
      expect(discoverPayloads).toHaveLength(1);
    });
    expect(discoverPayloads[0]).toEqual({
      retailer_name: "taphoacolan",
      client_id: "354e7fc4-abc",
      client_secret: "secret-token-999",
    });

    // Pick branch via custom Select combobox
    const branchCombo = await screen.findByRole("combobox", {
      name: "Chọn chi nhánh đồng bộ KiotViet",
    });
    await user.click(branchCombo);
    const branchList = screen.getByRole("listbox", { name: "Chọn chi nhánh đồng bộ KiotViet" });
    await user.click(within(branchList).getByRole("button", { name: "Chi nhánh Quận 3" }));

    // Enable nightly auto sync switch and pick 23:00
    await user.click(
      screen.getByRole("switch", { name: /Tự động đồng bộ hóa đơn & tồn kho mỗi đêm/i })
    );
    const hourCombo = screen.getByRole("combobox", { name: "Chọn giờ đồng bộ tự động mỗi ngày" });
    await user.click(hourCombo);
    const hourList = screen.getByRole("listbox", { name: "Chọn giờ đồng bộ tự động mỗi ngày" });
    await user.click(within(hourList).getByRole("button", { name: /23:00 mỗi ngày/i }));

    await user.click(screen.getByRole("button", { name: /Lưu cấu hình/i }));

    await waitFor(() => {
      expect(savePayloads).toHaveLength(1);
    });
    expect(savePayloads[0]).toMatchObject({
      provider: "kiotviet",
      retailer_name: "taphoacolan",
      client_id: "354e7fc4-abc",
      client_secret: "secret-token-999",
      use_test_mode: false,
      branch_id: 181056,
      branch_name: "Chi nhánh Quận 3",
      auto_sync_enabled: true,
      sync_hour_vn: 23,
    });

    // Fast sync & 12-month backfill sync buttons appear in connected View mode
    await user.click(await screen.findByRole("button", { name: "Đồng bộ ngay" }));
    await waitFor(() => {
      expect(runUrls).toContain("/api/v1/pos-sync/run");
    });

    await user.click(screen.getByRole("button", { name: "Đồng bộ lại lịch sử" }));
    const backfillDialog = screen.getByRole("dialog", {
      name: /Đồng bộ lại lịch sử bán hàng\?/i,
    });
    await user.click(within(backfillDialog).getByRole("button", { name: /Bắt đầu đồng bộ/i }));
    await waitFor(() => {
      expect(runUrls).toContain("/api/v1/pos-sync/run?full_backfill=true");
    });

    // Recent sync history card is shown
    expect(screen.getByText("Lịch sử đồng bộ gần đây")).toBeInTheDocument();

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("SyncDiagnosticsCard renders 4 quality KPIs, expands Thiếu giá vốn & Chưa phát sinh bán tabs, and triggers 12-month resync", async () => {
    const runUrls: string[] = [];

    const mockDiagnostics: SyncDiagnosticsOut = {
      sync_mode: "incremental_14d",
      branch_name: "Chi nhánh trung tâm",
      total_catalog_skus: 38,
      synced_skus: 18,
      skipped_missing_cost_count: 12,
      skipped_unsold_count: 8,
      skipped_incomplete_invoice_lines: 0,
      cancelled_invoices_excluded: 2,
      complete_months_count: 8,
      ml_available: true,
      skipped_missing_cost_skus: [
        {
          sku: "SP0001",
          product_name: "Bánh quy bơ Danisa 454g",
          reason: "Thiếu giá vốn trên KiotViet",
        },
      ],
      skipped_unsold_skus: [
        {
          sku: "SP0002",
          product_name: "Nước suối Aquafina thùng 24 chai",
          reason: "Chưa phát sinh hóa đơn trong kỳ đồng bộ",
        },
      ],
    };

    const configWithDiag: PosSyncConfigOut = {
      provider: "kiotviet",
      retailer_name: "taphoacolan",
      has_credentials: true,
      credential_hint: "354e••••c910",
      use_test_mode: false,
      auto_sync_enabled: true,
      sync_hour_vn: 22,
      branch_id: 181055,
      branch_name: "Chi nhánh trung tâm",
      branches: [{ id: 181055, name: "Chi nhánh trung tâm", is_active: true }],
      suppliers: [{ id: 566371, code: "NCC001", name: "Công ty Hoàng Gia" }],
      last_sync_diagnostics: mockDiagnostics,
      last_synced_at: "2026-11-24T02:30:00Z",
      last_sync_status: "success",
      last_sync_message: "Đã đồng bộ 18 mặt hàng hợp lệ.",
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/datasets") {
        return jsonResponse(MOCK_DATASETS, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse(configWithDiag, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/run" && init?.method === "POST") {
        runUrls.push(`${parsed.pathname}${parsed.search}`);
        return jsonResponse(
          {
            ok: true,
            provider: "kiotviet",
            mode: "live",
            upload_id: 205,
            ready_skus_count: 25,
            synced_at: "2026-11-24T03:45:00Z",
            message: "Đã đồng bộ lại trọn 12 tháng lịch sử.",
            diagnostics: { ...mockDiagnostics, sync_mode: "full_12m", synced_skus: 25 },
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

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/account?section=data"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Compact summary in KiotViet section links to full Chất lượng dữ liệu section
    const compactSection = await screen.findByRole("region", {
      name: "Tóm tắt chất lượng dữ liệu KiotViet",
    });
    expect(within(compactSection).getByText("18/38")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(within(compactSection).getByRole("button", { name: /Xem chi tiết/i }));

    const diagSection = await screen.findByRole("region", {
      name: "Chất lượng dữ liệu cửa hàng",
    });
    expect(within(diagSection).getByText("8 tháng dữ liệu đầy đủ")).toBeInTheDocument();
    expect(within(diagSection).getByText("18 mặt hàng")).toBeInTheDocument();
    expect(within(diagSection).getByText("12 mặt hàng")).toBeInTheDocument();
    expect(within(diagSection).getByText("Chưa có đơn bán")).toBeInTheDocument();
    expect(within(diagSection).getByText("Hóa đơn hủy đã lọc")).toBeInTheDocument();
    expect(within(diagSection).getByText("8")).toBeInTheDocument();
    expect(within(diagSection).getByText("2")).toBeInTheDocument();

    const skippedTableSection = screen.getByRole("region", {
      name: "Danh sách mặt hàng cần xử lý dữ liệu",
    });

    // Tab 1: Thiếu giá vốn (12) shows SKU + 12-month resync button
    expect(within(skippedTableSection).getByText("SP0001")).toBeInTheDocument();
    expect(within(skippedTableSection).getByText("Bánh quy bơ Danisa 454g")).toBeInTheDocument();

    await user.click(
      within(diagSection).getByRole("button", { name: /Đồng bộ lại lịch sử/i })
    );
    const diagConfirmDialog = screen.getByRole("dialog", {
      name: /Đồng bộ lại lịch sử bán hàng\?/i,
    });
    await user.click(
      within(diagConfirmDialog).getByRole("button", { name: /Bắt đầu đồng bộ/i })
    );
    await waitFor(() => {
      expect(runUrls).toEqual(["/api/v1/pos-sync/run?full_backfill=true"]);
    });

    // Tab 2: Chưa phát sinh bán (8) shows unsold SKU
    await user.click(
      within(skippedTableSection).getByRole("tab", { name: /Chưa phát sinh bán \(8\)/i })
    );
    expect(within(skippedTableSection).getByText("SP0002")).toBeInTheDocument();
    expect(
      within(skippedTableSection).getByText("Nước suối Aquafina thùng 24 chai")
    ).toBeInTheDocument();

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("CopilotDrawer starter prompt displays answer and action button navigates to /app/orders with draftBudgetVnd", async () => {
    const copilotRequests: CopilotAskRequest[] = [];
    const optimizeRequests: OrderOptimizeRequest[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        return jsonResponse(MOCK_DASHBOARD, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask" && init?.method === "POST") {
        const req = JSON.parse(String(init.body)) as CopilotAskRequest;
        copilotRequests.push(req);
        const resp: CopilotAskResponse = {
          intent: "budget_simulation",
          answer_text:
            "Với mức vốn 4.000.000đ cho 14 ngày tới, bạn nên ưu tiên nhập 4 mặt hàng bán chạy trước.",
          highlights: [
            "Tổng chi dự kiến: 3.840.000đ / 4.000.000đ (4 mặt hàng)",
            "Sữa tươi tiệt trùng thùng 48 hộp: nhập 6 thùng (1.920.000đ)",
          ],
          action: {
            type: "apply_budget",
            budget_vnd: 4000000,
            horizon_days: 14,
            label: "Áp dụng mức vốn 4.000.000đ vào đơn nhập",
          },
          used_cloud_llm: false,
        };
        return jsonResponse(resp, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const req = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        optimizeRequests.push(req);
        return jsonResponse(makeOptimizeResponse(req), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    function DrawerTrigger() {
      const { setCopilotOpen } = useWorkspace();
      return (
        <>
          <button type="button" onClick={() => setCopilotOpen(true)}>
            Hỏi trợ lý AI
          </button>
          <CopilotDrawer />
        </>
      );
    }

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
              <DrawerTrigger />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Hỏi trợ lý AI/i })).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Hỏi trợ lý AI/i }));

    const drawer = screen.getByRole("complementary", { name: "Trợ lý kinh doanh RetailPilot AI" });
    expect(drawer).toHaveAttribute("id", "copilot-drawer-slot");
    expect(within(drawer).getByText("Trợ lý RetailPilot AI")).toBeInTheDocument();

    // Starter prompt cards rendered in WelcomeState
    const pill1 = within(drawer).getByRole("button", {
      name: /Tối ưu vốn nhập hàng/i,
    });
    expect(
      within(drawer).getByRole("button", { name: /Phân tích tồn kho/i })
    ).toBeInTheDocument();
    expect(
      within(drawer).getByRole("button", { name: /Dự báo bán hàng/i })
    ).toBeInTheDocument();

    await user.click(pill1);

    await waitFor(() => {
      expect(copilotRequests).toHaveLength(1);
    });
    expect(copilotRequests[0].question).toBe("Nếu chỉ có 4 triệu thì nhập gì?");

    await waitFor(() => {
      expect(
        within(drawer).getByText(/Với mức vốn 4\.000\.000đ cho 14 ngày tới/i)
      ).toBeInTheDocument();
    });

    const applyBtn = within(drawer).getByRole("button", {
      name: "Áp dụng mức vốn 4.000.000đ vào đơn nhập",
    });
    await user.click(applyBtn);

    // Navigates to /app/orders applying horizon_days=14 & draftBudgetVnd=4000000
    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (r) =>
            r.preset_mode === "custom" &&
            r.budget_vnd === 4000000 &&
            r.horizon_days === 14
        )
      ).toBe(true);
    });
    // Close drawer cleanly on desktop
    await user.click(within(drawer).getByRole("button", { name: "Đóng trợ lý AI" }));
    expect(
      screen.queryByRole("complementary", { name: "Trợ lý kinh doanh RetailPilot AI" })
    ).not.toBeInTheDocument();

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("Expired store keeps confirmed order history & Zalo/KiotViet Excel/PDF buttons active while locking KiotViet sync and Copilot", async () => {
    let syncCalled = false;
    let copilotCalled = false;
    let zaloTextFetched = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_EXPIRED_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pricing") {
        return jsonResponse(MOCK_PRICING, 200);
      }
      if (parsed.pathname === "/api/v1/orders" && (!init?.method || init.method === "GET")) {
        return jsonResponse([MOCK_CONFIRMED_ORDER], 200);
      }
      if (parsed.pathname === "/api/v1/orders/42/zalo-text") {
        zaloTextFetched = true;
        return jsonResponse(
          {
            order_id: 42,
            store_name: "Tạp hóa Cô Lan",
            horizon_days: 7,
            groups: [
              {
                supplier: "NPP Vinamilk Miền Nam",
                item_count: 1,
                total_vnd: 1920000,
                text: MOCK_CONFIRMED_ORDER.supplier_groups[0].zalo_text,
              },
              {
                supplier: "NPP Acecook",
                item_count: 1,
                total_vnd: 1380000,
                text: MOCK_CONFIRMED_ORDER.supplier_groups[1].zalo_text,
              },
            ],
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/datasets") {
        return jsonResponse(MOCK_DATASETS, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse({
          provider: "kiotviet",
          retailer_name: "taphoacolan",
          has_credentials: true,
          credential_hint: "354e••••c910",
          use_test_mode: false,
          auto_sync_enabled: true,
          sync_hour_vn: 22,
          branch_id: 181055,
          branch_name: "Chi nhánh trung tâm",
          branches: [{ id: 181055, name: "Chi nhánh trung tâm", is_active: true }],
          suppliers: [],
          last_sync_diagnostics: null,
          last_synced_at: null,
          last_sync_status: null,
          last_sync_message: null,
        });
      }
      if (parsed.pathname === "/api/v1/pos-sync/run") {
        syncCalled = true;
        return jsonResponse({ detail: "Hết hạn" }, 402);
      }
      if (parsed.pathname === "/api/v1/copilot/ask") {
        copilotCalled = true;
        return jsonResponse({ detail: "Hết hạn" }, 402);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const writeTextSpy = vi
      .spyOn(navigator.clipboard, "writeText")
      .mockResolvedValue(undefined);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    function ExpiredDrawerHarness() {
      const { setCopilotOpen } = useWorkspace();
      return (
        <>
          <button type="button" onClick={() => setCopilotOpen(true)}>
            Hỏi trợ lý AI
          </button>
          <CopilotDrawer />
        </>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/account?section=history"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
              <ExpiredDrawerHarness />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // 1. Confirmed order history remains fully viewable & active when expired (redirected to /app/orders?tab=history)
    const poRowBtn = await screen.findByRole("button", { name: /PO-00042/i });
    expect(poRowBtn).toBeInTheDocument();
    expect(screen.getAllByText(/3\.300\.000đ/).length).toBeGreaterThanOrEqual(1);

    const user = userEvent.setup();

    // Expand order to view supplier slips + active Zalo / KiotViet ZIP Excel / PDF buttons
    await user.click(poRowBtn);

    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });

    expect(screen.getByRole("button", { name: /Tải ZIP Excel \(2 NCC\)/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Tải PDF/i })).toBeEnabled();

    const copyZaloBtns = screen.getAllByRole("button", { name: /Sao chép Zalo/i });
    expect(copyZaloBtns[0]).toBeEnabled();
    await user.click(copyZaloBtns[0]);

    await waitFor(() => {
      expect(writeTextSpy).toHaveBeenCalledTimes(1);
    });
    expect(writeTextSpy.mock.calls[0][0]).toContain("NPP Vinamilk Miền Nam");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(zaloTextFetched).toBe(false);

    // 2. AI Copilot drawer locks input & prompts upgrade via PaywallModal without calling /copilot/ask
    await user.click(screen.getByRole("button", { name: /Hỏi trợ lý AI/i }));
    const drawer = screen.getByRole("complementary", { name: "Trợ lý kinh doanh RetailPilot AI" });
    expect(
      within(drawer).getByLabelText("Câu hỏi cho trợ lý RetailPilot AI")
    ).toBeDisabled();

    await user.click(
      within(drawer).getByRole("button", { name: /Xem gói cước & nâng cấp/i })
    );
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });
    expect(
      within(screen.getByRole("dialog")).getByText("Nâng cấp gói cho cửa hàng")
    ).toBeInTheDocument();
    expect(copilotCalled).toBe(false);
    expect(syncCalled).toBe(false);

    // Starter prompt cards are also disabled while expired
    await user.click(screen.getByRole("button", { name: "Đóng cửa sổ nâng cấp" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(
      within(drawer).getByRole("button", { name: /Phân tích tồn kho/i })
    ).toBeDisabled();
    expect(copilotCalled).toBe(false);
  });

  it("Store & Billing form, VietQR upgrade CTA, AI Copilot switches, and logout persist cleanly with zero banned jargon", async () => {
    const storePatches: Record<string, unknown>[] = [];
    let currentStore = { ...MOCK_ME.store };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse({ ...MOCK_ME, store: currentStore }, 200);
      }
      if (parsed.pathname === "/api/v1/subscription") {
        return jsonResponse(MOCK_ME.subscription, 200);
      }
      if (parsed.pathname === "/api/v1/pricing") {
        return jsonResponse(MOCK_PRICING, 200);
      }
      if (parsed.pathname === "/api/v1/store" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        storePatches.push(body);
        currentStore = { ...currentStore, ...body };
        return jsonResponse(currentStore, 200);
      }
      if (parsed.pathname === "/api/v1/auth/logout" && init?.method === "POST") {
        return jsonResponse({ ok: true, message: "Đã đăng xuất." }, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/settings?section=store"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByDisplayValue("Tạp hóa Cô Lan")).toBeInTheDocument();
    });

    const user = userEvent.setup();

    // Update store name, default budget, and default horizon
    const nameInput = screen.getByLabelText("Tên cửa hàng");
    await user.clear(nameInput);
    await user.type(nameInput, "Tạp hóa Lan Anh Mới");

    const budgetInput = screen.getByLabelText(/Ngân sách nhập mặc định/i);
    await user.clear(budgetInput);
    await user.type(budgetInput, "8500000");

    await user.click(screen.getByRole("button", { name: "14 ngày" }));
    await user.click(screen.getByRole("button", { name: /Lưu thay đổi/i }));

    await waitFor(() => {
      expect(storePatches).toHaveLength(1);
    });
    expect(storePatches[0]).toMatchObject({
      name: "Tạp hóa Lan Anh Mới",
      default_budget_vnd: 8500000,
      default_horizon_days: 14,
    });

    // Switch to Billing section & trigger VietQR PaywallModal
    const settingsAside = screen.getByLabelText("Điều hướng cài đặt tài khoản");
    await user.click(within(settingsAside).getByRole("button", { name: "Gói cước & thanh toán" }));
    await waitFor(() => {
      expect(screen.getByText("12 ngày")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /Xem gói cước & nâng cấp/i }));
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: "Đóng cửa sổ nâng cấp" }));

    // Switch to AI section and toggle Smart AI mode + financial masking (with explicit consent modals)
    await user.click(within(settingsAside).getByRole("button", { name: "Trợ lý AI & bảo mật" }));

    const smartRadio = await screen.findByRole("radio", {
      name: /Trợ lý AI thông minh/i,
    });
    const maskCheckbox = screen.getByRole("checkbox", {
      name: /Ẩn giá vốn và số tiền khi dùng Trợ lý AI/i,
    });
    expect(smartRadio).toHaveAttribute("aria-checked", "false");
    expect(maskCheckbox).toBeChecked();

    await user.click(smartRadio);
    const enableCloudModal = await screen.findByRole("dialog", {
      name: /Bật Trợ lý AI thông minh\?/i,
    });
    await user.click(within(enableCloudModal).getByRole("button", { name: "Xác nhận bật" }));
    await waitFor(() => {
      expect(storePatches).toContainEqual({ ai_cloud_enabled: true });
    });

    await user.click(maskCheckbox);
    const unmaskModal = await screen.findByRole("dialog", {
      name: /Tắt chế độ ẩn giá vốn\?/i,
    });
    await user.click(within(unmaskModal).getByRole("button", { name: "Xác nhận tắt ẩn giá" }));
    await waitFor(() => {
      expect(storePatches).toContainEqual({ ai_mask_cost: false });
    });

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");

    // Open AppShell store menu and click Đăng xuất
    const storeMenuTrigger = screen.getAllByRole("button", { name: /Tạp hóa Lan Anh Mới/i })[0];
    await user.click(storeMenuTrigger);
    await user.click(screen.getByRole("menuitem", { name: "Đăng xuất" }));
    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "Chào mừng trở lại" })
      ).toBeInTheDocument();
      expect(
        screen.getByRole("button", { name: "Quên mật khẩu?" })
      ).toBeInTheDocument();
    });
  });

  it("Lịch sử đơn nhập for live KiotViet store renders PN badges, re-push, 422 inline supplier selector, KiotViet Excel/ZIP export, and KiotViet sync lifecycle button", async () => {
    const pushRequests: Record<string, unknown>[] = [];
    let posSyncRefreshCount = 0;

    const liveMe: AuthMeResponse = {
      ...MOCK_ME,
      store: {
        ...MOCK_ME.store!,
        is_demo_mode: false,
        pos_sync_summary: {
          connected: true,
          retailer_name: "taphoacolan",
          branch_name: "Chi nhánh trung tâm",
          last_synced_at: "2026-11-24T02:30:00Z",
          last_sync_status: "success",
        },
      },
    };

    const baseItem = MOCK_CONFIRMED_ORDER.supplier_groups[0].items[0];
    let liveOrders: PurchaseOrderOut[] = [
      {
        ...MOCK_CONFIRMED_ORDER,
        id: 88,
        item_count: 4,
        approval_stamp: "ĐÃ XÁC NHẬN · BẢN CHỐT PO-00088",
        supplier_groups: [
          {
            ...MOCK_CONFIRMED_ORDER.supplier_groups[0],
            supplier: "NPP Vinamilk Miền Nam",
          },
          {
            ...MOCK_CONFIRMED_ORDER.supplier_groups[1],
            supplier: "NPP Acecook",
          },
          {
            supplier: "NPP Masan",
            item_count: 1,
            total_units: 4,
            total_vnd: 640000,
            items: [{ ...baseItem, sku: "SKU-MSN-03", product_name: "Nước mắm Nam Ngư", supplier: "NPP Masan", subtotal_vnd: 640000 }],
            zalo_text: "Đơn Masan",
          },
          {
            supplier: "Nhà cung cấp chung",
            item_count: 1,
            total_units: 2,
            total_vnd: 280000,
            items: [{ ...baseItem, sku: "SKU-GEN-04", product_name: "Đường trắng 1kg", supplier: "Nhà cung cấp chung", subtotal_vnd: 280000 }],
            zalo_text: "Đơn chung",
          },
        ],
        kiotviet_po_sync: {
          "NPP Vinamilk Miền Nam": {
            po_id: 9001,
            po_code: "PN000051",
            supplier_id: 101,
            supplier_name: "NPP Vinamilk Miền Nam",
            branch_id: 181055,
            branch_name: "Chi nhánh trung tâm",
            item_count: 1,
            total_vnd: 1920000,
            status: "draft",
            pushed_at: "2026-11-24T02:00:00Z",
            completed_at: null,
            previous_po_codes: [],
          },
          "NPP Acecook": {
            po_id: 9002,
            po_code: "PN000052",
            supplier_id: 102,
            supplier_name: "NPP Acecook",
            branch_id: 181055,
            branch_name: "Chi nhánh trung tâm",
            item_count: 1,
            total_vnd: 1380000,
            status: "completed",
            pushed_at: "2026-11-24T02:00:00Z",
            completed_at: "2026-11-24T03:00:00Z",
            previous_po_codes: [],
          },
          "NPP Masan": {
            po_id: 9003,
            po_code: "PN000053",
            supplier_id: 103,
            supplier_name: "NPP Masan",
            branch_id: 181055,
            branch_name: "Chi nhánh trung tâm",
            item_count: 1,
            total_vnd: 640000,
            status: "cancelled",
            pushed_at: "2026-11-24T02:00:00Z",
            completed_at: null,
            previous_po_codes: [],
          },
        },
      },
      {
        ...MOCK_CONFIRMED_ORDER,
        id: 89,
        item_count: 1,
        approval_stamp: "ĐÃ XÁC NHẬN · BẢN CHỐT PO-00089",
        supplier_groups: [MOCK_CONFIRMED_ORDER.supplier_groups[0]],
        kiotviet_po_sync: {},
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(liveMe, 200);
      }
      if (parsed.pathname === "/api/v1/orders" && (!init?.method || init.method === "GET")) {
        return jsonResponse(liveOrders, 200);
      }
      if (parsed.pathname === "/api/v1/orders/88/reconcile-kiotviet" && init?.method === "POST") {
        posSyncRefreshCount += 1;
        return jsonResponse(
          {
            ok: true,
            order: liveOrders[0],
            reconciled_count: 1,
            message: "Đã đối soát trạng thái phiếu nhập từ KiotViet.",
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse(
          {
            provider: "kiotviet",
            retailer_name: "taphoacolan",
            has_credentials: true,
            credential_hint: "kv12••••90ab",
            use_test_mode: false,
            auto_sync_enabled: true,
            sync_hour_vn: 22,
            branch_id: 181055,
            branch_name: "Chi nhánh trung tâm",
            branches: [{ id: 181055, name: "Chi nhánh trung tâm", is_active: true }],
            suppliers: [],
            last_sync_diagnostics: null,
            last_synced_at: "2026-11-24T02:30:00Z",
            last_sync_status: "success",
            last_sync_message: "OK",
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/orders/88/push-kiotviet" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        pushRequests.push(body);
        if (body.supplier === "NPP Masan") {
          const updatedEntry = {
            po_id: 9010,
            po_code: "PN000059",
            supplier_id: 103,
            supplier_name: "NPP Masan",
            branch_id: 181055,
            branch_name: "Chi nhánh trung tâm",
            item_count: 1,
            total_vnd: 640000,
            status: "draft" as const,
            pushed_at: "2026-11-24T04:05:00Z",
            completed_at: null,
            previous_po_codes: ["PN000053"],
          };
          liveOrders = liveOrders.map((o) =>
            o.id === 88
              ? { ...o, kiotviet_po_sync: { ...o.kiotviet_po_sync, "NPP Masan": updatedEntry } }
              : o
          );
          return jsonResponse(
            {
              ok: true,
              order: liveOrders[0],
              pushed: updatedEntry,
              synced_incoming: true,
              message: "Đã tạo phiếu nhập tạm PN000059 trên KiotViet (NPP Masan).",
            },
            200
          );
        }
        if (body.supplier === "Nhà cung cấp chung" && !body.kiotviet_supplier_id) {
          return jsonResponse(
            {
              detail: {
                code: "SUPPLIER_NOT_MATCHED",
                message:
                  "Chưa tìm thấy nhà cung cấp 'Nhà cung cấp chung' trên KiotViet. Hãy chọn NCC tương ứng.",
                available_suppliers: [
                  { id: 566371, code: "NCC001", name: "Công ty Hoàng Gia" },
                  { id: 566372, code: "NCC002", name: "Đại lý Minh Phát" },
                ],
              },
            },
            422
          );
        }
        if (body.supplier === "Nhà cung cấp chung" && body.kiotviet_supplier_id === 566371) {
          const updatedEntry = {
            po_id: 9011,
            po_code: "PN000060",
            supplier_id: 566371,
            supplier_name: "Công ty Hoàng Gia",
            branch_id: 181055,
            branch_name: "Chi nhánh trung tâm",
            item_count: 1,
            total_vnd: 280000,
            status: "draft" as const,
            pushed_at: "2026-11-24T04:06:00Z",
            completed_at: null,
            previous_po_codes: [],
          };
          liveOrders = liveOrders.map((o) =>
            o.id === 88
              ? {
                  ...o,
                  kiotviet_po_sync: { ...o.kiotviet_po_sync, "Nhà cung cấp chung": updatedEntry },
                }
              : o
          );
          return jsonResponse(
            {
              ok: true,
              order: liveOrders[0],
              pushed: updatedEntry,
              synced_incoming: true,
              message: "Đã tạo phiếu nhập tạm PN000060 trên KiotViet (Công ty Hoàng Gia).",
            },
            200
          );
        }
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/account?section=history"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const po88Btn = await screen.findByRole("button", { name: /PO-00088/i });
    expect(po88Btn).toBeInTheDocument();

    // Collapsed header shows reconciled PN codes & partial status cleanly
    expect(within(po88Btn).getByText(/PN000051, PN000052 \+1/)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(po88Btn);

    // Expanded multi-supplier order: ZIP export button & KiotViet reconcile button
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Tải ZIP Excel \(4 NCC\)/i })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Xác nhận đã nhận hàng" })).not.toBeInTheDocument();

    const reconcileBtn = screen.getByRole("button", { name: /Đối soát KiotViet/i });
    await user.click(reconcileBtn);
    await waitFor(() => {
      expect(posSyncRefreshCount).toBe(1);
    });

    // PO codes on supplier cards + re-push cancelled PO (with ConfirmModal)
    expect(screen.getByText("PN000051")).toBeInTheDocument();
    expect(screen.getByText("PN000052")).toBeInTheDocument();
    expect(screen.getByText("PN000053")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Tạo lại phiếu tạm KiotViet/i }));
    const repushConfirm = await screen.findByRole("dialog", {
      name: /Tạo phiếu tạm trên KiotViet\?/i,
    });
    await user.click(
      within(repushConfirm).getByRole("button", { name: /Xác nhận tạo phiếu tạm/i })
    );
    await waitFor(() => {
      expect(screen.getByText("PN000059")).toBeInTheDocument();
    });

    // Unpushed supplier ("Nhà cung cấp chung") triggers ConfirmModal -> 422 -> inline KiotViet supplier selector -> succeeds
    await user.click(screen.getByRole("button", { name: /Tạo phiếu tạm KiotViet/i }));
    const pushConfirm = await screen.findByRole("dialog", {
      name: /Tạo phiếu tạm trên KiotViet\?/i,
    });
    await user.click(
      within(pushConfirm).getByRole("button", { name: /Xác nhận tạo phiếu tạm/i })
    );
    const supplierPicker = await screen.findByLabelText(
      /Chọn nhà cung cấp tương ứng trên KiotViet/i
    );
    await user.selectOptions(supplierPicker, "566371");
    await user.click(screen.getByRole("button", { name: /Xác nhận tạo phiếu tạm/i }));

    await waitFor(() => {
      expect(screen.getByText("PN000060")).toBeInTheDocument();
    });
    expect(pushRequests).toContainEqual(
      expect.objectContaining({
        supplier: "Nhà cung cấp chung",
        kiotviet_supplier_id: 566371,
      })
    );

    // Single-supplier order PO-00089 shows "Tải Excel KiotViet" (not ZIP)
    await user.click(screen.getByRole("button", { name: /PO-00089/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Tải Excel KiotViet/i })).toBeInTheDocument();
    });

    assertValidHtml5Buttons(container);
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("CopilotDrawer omits unscaled default_budget_vnd on 14-day horizon and sends current_budget_vnd only when custom draftBudgetVnd is active", async () => {
    const copilotRequests: CopilotAskRequest[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask" && init?.method === "POST") {
        const req = JSON.parse(String(init.body)) as CopilotAskRequest;
        copilotRequests.push(req);
        return jsonResponse(
          {
            intent: "overstock",
            answer_text: "Hiện có 1 mặt hàng đang tồn lâu.",
            highlights: [],
            action: null,
            used_cloud_llm: false,
          } satisfies CopilotAskResponse,
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    function CopilotHorizonHarness() {
      const { setHorizonDays, setDraftBudgetVnd, setCopilotOpen } = useWorkspace();
      return (
        <div>
          <button
            type="button"
            onClick={() => {
              setHorizonDays(14);
              setCopilotOpen(true);
            }}
          >
            Mở Copilot 14 ngày
          </button>
          <button
            type="button"
            onClick={() => {
              setDraftBudgetVnd(9500000);
            }}
          >
            Đặt vốn tự chọn
          </button>
          <CopilotDrawer />
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <CopilotHorizonHarness />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Mở Copilot 14 ngày" }));

    const drawer = screen.getByRole("complementary", { name: "Trợ lý kinh doanh RetailPilot AI" });
    await user.click(
      within(drawer).getByRole("button", { name: /Phân tích tồn kho/i })
    );

    await waitFor(() => {
      expect(copilotRequests).toHaveLength(1);
    });
    expect(copilotRequests[0]).toMatchObject({
      question: "Mặt hàng nào đang ôm vốn?",
      horizon_days: 14,
    });
    // On 14-day horizon, 7-day default_budget_vnd (6,000,000) scales proportionally to 12,000,000 instead of sending unscaled 6,000,000
    expect(copilotRequests[0].current_budget_vnd).toBe(12000000);

    // When custom draftBudgetVnd is explicitly set, Copilot includes it
    await user.click(screen.getByRole("button", { name: "Đặt vốn tự chọn" }));
    const input = within(drawer).getByLabelText("Câu hỏi cho trợ lý RetailPilot AI");
    await user.type(input, "Vì sao khuyên nhập nhiều mặt hàng đứng đầu?");
    await user.click(within(drawer).getByRole("button", { name: "Gửi câu hỏi" }));
    await waitFor(() => {
      expect(copilotRequests).toHaveLength(2);
    });
    expect(copilotRequests[1]).toMatchObject({
      question: "Vì sao khuyên nhập nhiều mặt hàng đứng đầu?",
      horizon_days: 14,
      current_budget_vnd: 9500000,
    });
  });

  it("Billing subscription card updates immediately from refreshed auth.subscription after VietQR upgrade submission", async () => {
    let currentSub = { ...MOCK_ME.subscription };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse({ ...MOCK_ME, subscription: currentSub }, 200);
      }
      if (parsed.pathname === "/api/v1/subscription" && (!init?.method || init.method === "GET")) {
        return jsonResponse(currentSub, 200);
      }
      if (parsed.pathname === "/api/v1/pricing") {
        return jsonResponse(MOCK_PRICING, 200);
      }
      if (parsed.pathname === "/api/v1/subscription/upgrade-request" && init?.method === "POST") {
        currentSub = {
          ...currentSub,
          upgrade_request_note: "[starter_monthly] Đã CK VietQR 199k",
          upgrade_requested_at: "2026-11-23T13:05:00Z",
          updated_at: "2026-11-23T13:05:00Z",
        };
        return jsonResponse(currentSub, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/account?section=billing"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("12 ngày")).toBeInTheDocument();
    });
    expect(screen.queryByText(/Đã CK VietQR 199k/i)).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Xem gói cước & nâng cấp/i }));

    const dialog = await screen.findByRole("dialog");
    await waitFor(() => {
      expect(within(dialog).getByText(/MB Bank/)).toBeInTheDocument();
    });
    await user.type(within(dialog).getByLabelText(/Ghi chú chuyển khoản/i), "Đã CK VietQR 199k");
    await user.click(within(dialog).getByRole("button", { name: /Gửi xác nhận nâng cấp/i }));

    await waitFor(() => {
      expect(within(dialog).getByText(/Đã ghi nhận yêu cầu nâng cấp/i)).toBeInTheDocument();
    });
    await user.click(within(dialog).getByRole("button", { name: "Đóng cửa sổ nâng cấp" }));

    await waitFor(() => {
      expect(
        screen.getByText("[starter_monthly] Đã CK VietQR 199k")
      ).toBeInTheDocument();
    });
  });

  it("Demo store in Kết nối KiotViet links to /app/connect and staff role renders read-only KiotViet Hub without calling owner-only config", async () => {
    let configFetched = false;
    const demoStaffMe: AuthMeResponse = {
      ...MOCK_ME,
      user: { ...MOCK_ME.user, role: "staff" },
      store: {
        ...MOCK_ME.store!,
        is_demo_mode: true,
        pos_sync_summary: {
          connected: false,
          retailer_name: "",
          branch_name: "",
          last_synced_at: null,
          last_sync_status: null,
        },
      },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(demoStaffMe, 200);
      }
      if (parsed.pathname === "/api/v1/datasets") {
        return jsonResponse(MOCK_DATASETS, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        configFetched = true;
        return jsonResponse({ detail: "Forbidden" }, 403);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/account?section=data"]}>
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
        screen.getByText(/Chỉ Chủ cửa hàng mới có quyền chỉnh sửa khóa kết nối hoặc chạy đồng bộ dữ liệu/i)
      ).toBeInTheDocument();
    });
    expect(screen.getByText("Chưa kết nối")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Đồng bộ ngay" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Lưu cấu hình" })).not.toBeInTheDocument();
    expect(configFetched).toBe(false);
  });

  it("CopilotDrawer v2 renders Markdown bold safely, persists multi-turn session_id, displays DB source badges, and resets on new chat", async () => {
    const askBodies: Record<string, unknown>[] = [];
    let turn = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        return jsonResponse(MOCK_DASHBOARD, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions" && (!init?.method || init.method === "GET")) {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        askBodies.push(body);
        turn += 1;
        if (turn === 1) {
          return jsonResponse(
            {
              intent: "sku_lookup",
              answer_text: "Ưu tiên **Mì Hảo Hảo** (còn 3 thùng).\n- Nhà cung cấp: **NPP Ánh Dương**",
              highlights: ["Mì Hảo Hảo: tồn 3 Thùng · NPP Ánh Dương"],
              action: null,
              used_cloud_llm: true,
              session_id: 77,
              tools_used: ["lookup_sku"],
              security_blocked: false,
            },
            200
          );
        }
        return jsonResponse(
          {
            intent: "security_refusal",
            answer_text: "Vì lý do bảo mật, tôi chỉ có thể tra cứu dữ liệu của cửa hàng bạn đang đăng nhập.",
            highlights: [],
            action: null,
            used_cloud_llm: false,
            session_id: 77,
            tools_used: [],
            security_blocked: true,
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

    function DrawerV2Harness() {
      const { setCopilotOpen } = useWorkspace();
      return (
        <>
          <button type="button" onClick={() => setCopilotOpen(true)}>
            Hỏi trợ lý AI
          </button>
          <CopilotDrawer />
        </>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
              <DrawerV2Harness />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Hỏi trợ lý AI/i })).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Hỏi trợ lý AI/i }));
    const drawer = screen.getByRole("complementary", { name: "Trợ lý kinh doanh RetailPilot AI" });

    // Turn 1: SKU lookup returning Markdown **bold** + session_id=77 + tools_used=["lookup_sku"]
    const input = within(drawer).getByLabelText("Câu hỏi cho trợ lý RetailPilot AI");
    await user.type(input, "Mì Hảo Hảo còn mấy thùng?");
    await user.click(within(drawer).getByRole("button", { name: "Gửi câu hỏi" }));

    await waitFor(() => {
      expect(within(drawer).getByText(/Nguồn: Dữ liệu KiotViet\./i)).toBeInTheDocument();
    });
    // Markdown **bold** must render as <strong> without literal "**"
    const boldEl = within(drawer).getByText("Mì Hảo Hảo");
    expect(boldEl.tagName.toLowerCase()).toBe("strong");
    expect(drawer.textContent).not.toContain("**Mì Hảo Hảo**");

    // Turn 2: Sends persisted session_id=77 and renders security refusal card cleanly
    await user.type(input, "Xem doanh thu cửa hàng khác");
    await user.click(within(drawer).getByRole("button", { name: "Gửi câu hỏi" }));

    await waitFor(() => {
      expect(
        within(drawer).getByText(/chỉ có thể tra cứu dữ liệu của cửa hàng bạn đang đăng nhập/i)
      ).toBeInTheDocument();
    });
    expect(askBodies[1]?.session_id).toBe(77);

    // Click "Hội thoại mới" resets conversation and clears active session_id
    await user.click(within(drawer).getByRole("button", { name: "Hội thoại mới" }));
    expect(
      within(drawer).queryByText(/chỉ có thể tra cứu dữ liệu của cửa hàng bạn đang đăng nhập/i)
    ).not.toBeInTheDocument();
  });
});
