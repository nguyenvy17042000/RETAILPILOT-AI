import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { AppShell } from "../components/AppShell";
import { SupplierSlipCard } from "../components/SupplierSlipCard";
import type {
  AuthMeResponse,
  KiotVietPoSyncEntryOut,
  PosSyncConfigOut,
  PricingResponse,
} from "../lib/api";
import { AuthProvider, useAuth } from "../lib/auth";
import { useWorkspace, WorkspaceProvider } from "../lib/workspace";
import {
  OrdersPage,
  type OrderOptimizeRequest,
  type OrderOptimizeResponse,
  type PurchaseOrderOut,
} from "../pages/OrdersPage";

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

function buildOptimizeResponse(req: OrderOptimizeRequest): OrderOptimizeResponse {
  const presets = {
    saving: { budget_vnd: 4200000, label: "Tiết kiệm" },
    balanced: { budget_vnd: 6000000, label: "Cân bằng" },
    strong: { budget_vnd: 7800000, label: "Nhập mạnh" },
  };

  const effectiveBudget =
    req.preset_mode === "custom" && req.budget_vnd
      ? req.budget_vnd
      : presets[req.preset_mode === "custom" ? "balanced" : req.preset_mode].budget_vnd;

  const baseMilkQty =
    req.preset_mode === "saving"
      ? 4
      : req.preset_mode === "strong"
        ? 8
        : req.preset_mode === "custom"
          ? 6
          : 6;
  const baseNoodleQty =
    req.preset_mode === "saving"
      ? 5
      : req.preset_mode === "strong"
        ? 15
        : req.preset_mode === "custom"
          ? 10
          : 10;

  const milkQty = req.manual_overrides?.["SKU-MILK-01"] ?? baseMilkQty;
  const noodleQty = req.manual_overrides?.["SKU-NOODLE-02"] ?? baseNoodleQty;
  const oilQty = req.manual_overrides?.["SKU-OIL-09"] ?? 0;

  const milkSupplier = req.supplier_overrides?.["SKU-MILK-01"] ?? "NPP Vinamilk Miền Nam";
  const noodleSupplier = req.supplier_overrides?.["SKU-NOODLE-02"] ?? "Nhà cung cấp chung";
  const oilSupplier = req.supplier_overrides?.["SKU-OIL-09"] ?? "NPP Tường An";

  const allItems = [
    {
      sku: "SKU-MILK-01",
      product_name: "Sữa tươi tiệt trùng thùng 48 hộp",
      unit: "thùng",
      supplier: milkSupplier,
      reason: "Còn đủ bán khoảng 2 ngày",
      opening_stock: 4,
      incoming_stock: 0,
      days_of_cover: 2,
      demand: 10,
      unmet_need: 6,
      recommended_qty: baseMilkQty,
      order_qty: milkQty,
      over_order_qty: Math.max(0, milkQty - 6),
      purchase_unit_cost: 320000,
      ref_price: 380000,
      subtotal_vnd: milkQty * 320000,
      projected_gross_profit_vnd: milkQty * 60000,
      pack_size: 2,
      minimum_order_qty: 2,
      is_negative_margin: false,
      pack_violation: false,
    },
    {
      sku: "SKU-NOODLE-02",
      product_name: "Mì tôm chua cay thùng 30 gói",
      unit: "thùng",
      supplier: noodleSupplier,
      reason: "Bán đều cuối tuần, cần bổ sung sớm",
      opening_stock: 8,
      incoming_stock: 0,
      days_of_cover: 6,
      demand: 18,
      unmet_need: 10,
      recommended_qty: baseNoodleQty,
      order_qty: noodleQty,
      over_order_qty: Math.max(0, noodleQty - 10),
      purchase_unit_cost: 138000,
      ref_price: 165000,
      subtotal_vnd: noodleQty * 138000,
      projected_gross_profit_vnd: noodleQty * 27000,
      pack_size: 5,
      minimum_order_qty: 5,
      is_negative_margin: false,
      pack_violation: false,
    },
    {
      sku: "SKU-OIL-09",
      product_name: "Dầu ăn thực vật can 5L",
      unit: "can",
      supplier: oilSupplier,
      reason: "Tồn kho nhiều, bán chậm gần đây",
      opening_stock: 28,
      incoming_stock: 0,
      days_of_cover: 62,
      demand: 2,
      unmet_need: 0,
      recommended_qty: 0,
      order_qty: oilQty,
      over_order_qty: oilQty,
      purchase_unit_cost: 100000,
      ref_price: 125000,
      subtotal_vnd: oilQty * 100000,
      projected_gross_profit_vnd: oilQty * 25000,
      pack_size: 6,
      minimum_order_qty: 6,
      is_negative_margin: false,
      pack_violation: false,
    },
  ];

  const scopedItems =
    req.include_skus && req.include_skus.length > 0
      ? allItems.filter((it) => req.include_skus!.includes(it.sku))
      : allItems;

  const groupedMap = new Map<string, typeof scopedItems>();
  for (const item of scopedItems) {
    if (item.order_qty <= 0) continue;
    const list = groupedMap.get(item.supplier) ?? [];
    list.push(item);
    groupedMap.set(item.supplier, list);
  }

  const supplierGroups = Array.from(groupedMap.entries()).map(([supplier, items]) => {
    const totalVnd = items.reduce((sum, it) => sum + it.subtotal_vnd, 0);
    const totalUnits = items.reduce((sum, it) => sum + it.order_qty, 0);
    const lines = [
      `ĐƠN NHẬP HÀNG — Tạp hóa Cô Lan (23/11/2026, dự kiến ${req.horizon_days} ngày)`,
      `Nhà cung cấp: ${supplier}`,
      ...items.map((it) => `- ${it.product_name}: ${it.order_qty} ${it.unit}`),
      `Tổng tạm tính: ${totalVnd}đ`,
    ];
    return {
      supplier,
      item_count: items.length,
      total_units: totalUnits,
      total_vnd: totalVnd,
      items,
      zalo_text: lines.join("\n"),
    };
  });

  const totalCost = scopedItems.reduce((sum, it) => sum + it.subtotal_vnd, 0);
  const warnings: string[] = [];
  if (totalCost > effectiveBudget) {
    warnings.push("Tổng tiền nhập đang vượt mức vốn dự kiến.");
  }
  if (oilQty > 0) {
    warnings.push(
      "Mặt hàng Dầu ăn thực vật can 5L gần đây bán rất ít — bạn nhớ kiểm tra lại số lượng."
    );
  }
  if (milkQty > 6) {
    warnings.push(
      `Mặt hàng Sữa tươi tiệt trùng thùng 48 hộp đang đặt vượt nhu cầu dự kiến ${milkQty - 6} thùng — bạn nhớ kiểm tra lại số lượng.`
    );
  }

  return {
    horizon_days: req.horizon_days,
    preset_mode: req.preset_mode,
    effective_budget_vnd: effectiveBudget,
    presets,
    total_cost_vnd: totalCost,
    remaining_budget_vnd: effectiveBudget - totalCost,
    item_count: scopedItems.filter((it) => it.order_qty > 0).length,
    total_units: scopedItems.reduce((sum, it) => sum + it.order_qty, 0),
    projected_revenue_vnd: scopedItems.reduce((sum, it) => sum + it.order_qty * it.ref_price, 0),
    projected_gross_profit_vnd: scopedItems.reduce(
      (sum, it) => sum + it.projected_gross_profit_vnd,
      0
    ),
    items: scopedItems,
    supplier_groups: supplierGroups,
    warnings,
  };
}

function buildConfirmedOrder(req: OrderOptimizeRequest, orderId = 42): PurchaseOrderOut {
  const opt = buildOptimizeResponse(req);
  return {
    id: orderId,
    store_id: 10,
    upload_id: 101,
    status: "confirmed",
    horizon_days: opt.horizon_days,
    budget_vnd: Math.round(opt.effective_budget_vnd),
    total_cost_vnd: Math.round(opt.total_cost_vnd),
    item_count: opt.item_count,
    approval_stamp: "ĐÃ XÁC NHẬN · BẢN CHỐT PO-00042 · Tồn kho đã đối chiếu",
    supplier_groups: opt.supplier_groups,
    items: opt.items,
    warnings: opt.warnings,
    created_at: "2026-11-23T12:15:00Z",
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Task 8: Tab 2 — 2-Step Order Builder & Zalo / Excel / PDF Export", () => {
  it("Step 1 switches presets (saving/balanced/strong) and steps item qty by pack_size", async () => {
    const optimizeRequests: OrderOptimizeRequest[] = [];
    const storePatches: unknown[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        optimizeRequests.push(body);
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/store" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        storePatches.push(body);
        return jsonResponse({ ...MOCK_ME.store, ...body }, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    // Hero step pills and preset buttons with VND budgets
    expect(screen.getByRole("button", { name: /1\. Chọn vốn & rà hàng/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /2\. Chốt đơn & tạo phiếu/i })).toBeInTheDocument();

    const budgetGroup = screen.getByRole("group", { name: "Chọn mức ngân sách nhập hàng" });
    const savingBtn = within(budgetGroup).getByRole("button", { name: /Tiết kiệm/i });
    const balancedBtn = within(budgetGroup).getByRole("button", { name: /Cân bằng/i });
    const strongBtn = within(budgetGroup).getByRole("button", { name: /Mở rộng/i });
    expect(savingBtn).toHaveTextContent("4.200.000đ");
    expect(balancedBtn).toHaveTextContent("6.000.000đ");
    expect(strongBtn).toHaveTextContent("7.800.000đ");

    // Dedicated /app/assistant route replaces floating drawer trigger so sticky bar on /app/orders is never overlapped
    expect(screen.queryByRole("button", { name: /Hỏi trợ lý AI/i })).not.toBeInTheDocument();

    // Valid HTML5 semantics: no block elements inside any <button>
    const allButtons = screen.getAllByRole("button");
    for (const btn of allButtons) {
      expect(btn.querySelector("h1, h2, h3, h4, div, p, article, section")).toBeNull();
    }

    const user = userEvent.setup();

    // Switch preset: balanced -> saving
    await user.click(savingBtn);
    await waitFor(() => {
      expect(optimizeRequests.some((r) => r.preset_mode === "saving")).toBe(true);
    });

    // Switch preset: saving -> strong
    await user.click(strongBtn);
    await waitFor(() => {
      expect(optimizeRequests.some((r) => r.preset_mode === "strong")).toBe(true);
    });

    // Back to Cân bằng (balanced -> Milk qty = 6, pack_size = 2)
    await user.click(balancedBtn);
    await waitFor(() => {
      const milkInputs = screen.getAllByLabelText(
        "Số lượng nhập Sữa tươi tiệt trùng thùng 48 hộp"
      ) as HTMLInputElement[];
      expect(milkInputs[0].value).toBe("6");
    });

    // Step Milk qty UP by pack_size (6 -> 8) -> triggers soft over-order amber warning
    const plusMilk = screen.getAllByRole("button", {
      name: /Tăng số lượng Sữa tươi tiệt trùng thùng 48 hộp/i,
    })[0];
    await user.click(plusMilk);

    await waitFor(() => {
      expect(
        optimizeRequests.some((r) => r.manual_overrides?.["SKU-MILK-01"] === 8)
      ).toBe(true);
    });
    await waitFor(() => {
      const milkInputs = screen.getAllByLabelText(
        "Số lượng nhập Sữa tươi tiệt trùng thùng 48 hộp"
      ) as HTMLInputElement[];
      expect(milkInputs[0].value).toBe("8");
      expect(screen.getByText(/đang đặt vượt nhu cầu dự kiến 2 thùng/i)).toBeInTheDocument();
    });

    // Step Milk qty DOWN by pack_size (8 -> 6 restores recommendation -> 4 -> 2 -> 0 to exclude)
    const getMinusMilk = () =>
      screen.getAllByRole("button", {
        name: /Giảm số lượng Sữa tươi tiệt trùng thùng 48 hộp/i,
      })[0];
    await user.click(getMinusMilk());

    await waitFor(() => {
      const milkInputs = screen.getAllByLabelText(
        "Số lượng nhập Sữa tươi tiệt trùng thùng 48 hộp"
      ) as HTMLInputElement[];
      expect(milkInputs[0].value).toBe("6");
    });

    await user.click(getMinusMilk());
    await user.click(getMinusMilk());
    await user.click(getMinusMilk());
    await waitFor(() => {
      expect(
        optimizeRequests.some((r) => r.manual_overrides?.["SKU-MILK-01"] === 0)
      ).toBe(true);
    });

    // Sticky summary bar never truncates VND and updates to 1.380.000đ after excluding Milk
    const stickySummary = screen.getByRole("region", { name: "Tổng kết phương án nhập hàng" });
    const summaryUsedVnd = within(stickySummary).getByText("1.380.000đ");
    expect(summaryUsedVnd.className).toContain("whitespace-nowrap");
    expect(summaryUsedVnd.className).not.toContain("truncate");
    expect(
      within(stickySummary).getByRole("button", { name: /Xem đơn theo nhà cung cấp/i })
    ).toBeInTheDocument();

    // Option A de-duplication: redundant Hero money box is removed & custom input starts collapsed
    expect(screen.queryByText("Mức vốn dự kiến")).not.toBeInTheDocument();
    expect(screen.queryByText("Tổng tiền đơn này")).not.toBeInTheDocument();
    expect(
      screen.queryByLabelText(/Nhập ngân sách cửa hàng muốn chi đợt này/i)
    ).not.toBeInTheDocument();

    // Expand on-demand custom budget box via "Tùy chỉnh" card + optional save-as-default checkbox
    await user.click(within(budgetGroup).getByRole("button", { name: /Tùy chỉnh/i }));
    const budgetInput = screen.getByLabelText(/Nhập ngân sách cửa hàng muốn chi đợt này/i);
    await user.clear(budgetInput);
    await user.type(budgetInput, "5200000");
    await user.click(screen.getByLabelText(/Đặt làm ngân sách mặc định của cửa hàng/i));
    await user.click(screen.getByRole("button", { name: "Áp dụng vốn này" }));

    // Confirm overwriting manual edit modal
    const recalcDialog = await screen.findByRole("dialog", {
      name: /Tính lại đơn và ghi đè chỉnh sửa thủ công\?/i,
    });
    await user.click(within(recalcDialog).getByRole("button", { name: "Tính lại phương án mới" }));

    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (r) => r.preset_mode === "custom" && r.budget_vnd === 5200000
        )
      ).toBe(true);
    });
    await waitFor(() => {
      expect(storePatches).toContainEqual({ default_budget_vnd: 5200000 });
    });

    // Collapsible "Tùy chọn nâng cao" for risk_level
    const advancedToggle = screen.getByRole("button", { name: /Tùy chọn nâng cao/i });
    expect(advancedToggle).toHaveAttribute("aria-expanded", "false");
    await user.click(advancedToggle);
    expect(advancedToggle).toHaveAttribute("aria-expanded", "true");

    const riskGroup = screen.getByRole("group", { name: "Chọn mức dự phòng sức bán" });
    await user.click(within(riskGroup).getByRole("button", { name: /An toàn/i }));
    await waitFor(() => {
      expect(optimizeRequests.some((r) => r.risk_level === "conservative")).toBe(true);
    });

    // Filter by supplier combobox -> shows only NPP Vinamilk Miền Nam item
    const supplierCombo = screen.getByRole("combobox", { name: "Lọc theo nhà cung cấp" });
    await user.click(supplierCombo);
    const supplierListbox = screen.getByRole("listbox", { name: "Lọc theo nhà cung cấp" });
    await user.click(within(supplierListbox).getByRole("button", { name: "NPP Vinamilk Miền Nam" }));
    expect(
      screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
    ).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("Mì tôm chua cay thùng 30 gói")).not.toBeInTheDocument();

    // Reset supplier filter to all
    await user.click(supplierCombo);
    const resetListbox = screen.getByRole("listbox", { name: "Lọc theo nhà cung cấp" });
    await user.click(within(resetListbox).getByRole("button", { name: "Tất cả nhà cung cấp" }));
    expect(
      screen.getAllByText("Mì tôm chua cay thùng 30 gói").length
    ).toBeGreaterThanOrEqual(1);

    assertNoBannedJargon(container.textContent ?? "");
  });

  it("Step 2 groups by supplier, copies formatted Zalo message, and confirms order with Excel/PDF links", async () => {
    const skuOverridePatches: unknown[] = [];
    const confirmPayloads: OrderOptimizeRequest[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/store/sku-overrides" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        skuOverridePatches.push(body);
        return jsonResponse(
          [
            {
              id: 1,
              store_id: 10,
              sku: "SKU-NOODLE-02",
              supplier_name: "NPP Minh Phát",
              purchase_unit_cost: null,
              pack_size: null,
              minimum_order_qty: null,
              updated_at: "2026-11-23T12:12:00Z",
            },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        confirmPayloads.push(body);
        return jsonResponse(buildConfirmedOrder(body, 42), 201);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    const user = userEvent.setup();
    const writeTextSpy = vi
      .spyOn(navigator.clipboard, "writeText")
      .mockResolvedValue(undefined);

    // Advance to Step 2 via sticky summary primary CTA
    await user.click(
      screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i })
    );

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /Quay lại chỉnh số lượng/i })
      ).toBeInTheDocument();
    });

    // Both supplier slips rendered with table rows
    expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    expect(screen.getByText("Nhà cung cấp chung")).toBeInTheDocument();
    expect(screen.getByText("Sữa tươi tiệt trùng thùng 48 hộp")).toBeInTheDocument();
    expect(screen.getByText("6 thùng")).toBeInTheDocument();
    expect(screen.getByText("Mì tôm chua cay thùng 30 gói")).toBeInTheDocument();
    expect(screen.getByText("10 thùng")).toBeInTheDocument();

    // Rename "Nhà cung cấp chung" -> "NPP Minh Phát" via PATCH /api/v1/store/sku-overrides
    await user.click(
      screen.getByRole("button", { name: /Đổi nhà cung cấp Nhà cung cấp chung/i })
    );
    const supplierInput = screen.getByLabelText(/Chọn hoặc nhập nhà cung cấp mới/i);
    await user.clear(supplierInput);
    await user.type(supplierInput, "NPP Minh Phát");
    await user.click(screen.getByRole("button", { name: "Lưu" }));

    await waitFor(() => {
      expect(skuOverridePatches).toHaveLength(1);
    });
    expect(skuOverridePatches[0]).toEqual({
      overrides: [{ sku: "SKU-NOODLE-02", supplier_name: "NPP Minh Phát" }],
    });
    await waitFor(() => {
      expect(screen.getByText("NPP Minh Phát")).toBeInTheDocument();
    });

    // Copy Zalo message for NPP Vinamilk Miền Nam
    const copyButtons = screen.getAllByRole("button", { name: /Sao chép Zalo/i });
    await user.click(copyButtons[0]);

    await waitFor(() => {
      expect(writeTextSpy).toHaveBeenCalledTimes(1);
    });
    expect(writeTextSpy.mock.calls[0][0]).toContain("NPP Vinamilk Miền Nam");
    expect(writeTextSpy.mock.calls[0][0]).toContain(
      "- Sữa tươi tiệt trùng thùng 48 hộp: 6 thùng"
    );
    expect(
      screen.getByText("Đã chép gửi NPP Vinamilk Miền Nam")
    ).toBeInTheDocument();
    expect(
      screen.getByText("Đã chép tin nhắn gửi NPP Vinamilk Miền Nam")
    ).toBeInTheDocument();

    // Confirm & save order -> POST /api/v1/orders -> shows approval_stamp & official Excel/PDF buttons
    await user.click(screen.getByRole("button", { name: /Chốt & lưu đơn nhập/i }));

    await waitFor(() => {
      expect(confirmPayloads).toHaveLength(1);
    });
    await waitFor(() => {
      expect(
        screen.getByText(/ĐÃ XÁC NHẬN · BẢN CHỐT PO-00042/i)
      ).toBeInTheDocument();
    });

    expect(
      screen.getByRole("button", { name: /Tải ZIP Excel KiotViet \(2 NCC\)/i })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Tải PDF phiếu nhập/i })
    ).toBeInTheDocument();

    assertNoBannedJargon(container.textContent ?? "");
  });

  it("Expired trial blocks Step 2 Zalo copy and triggers PaywallModal instead of copying", async () => {
    const confirmCalls: unknown[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_EXPIRED_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pricing") {
        return jsonResponse(MOCK_PRICING, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        confirmCalls.push(init.body);
        return jsonResponse({ detail: "Gói dùng thử đã hết hạn." }, 402);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    const user = userEvent.setup();
    const writeTextSpy = vi
      .spyOn(navigator.clipboard, "writeText")
      .mockResolvedValue(undefined);

    // Advance to Step 2
    await user.click(
      screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i })
    );

    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });

    // Click "Sao chép Zalo" when trial is expired -> must open PaywallModal & NOT copy
    const copyButtons = screen.getAllByRole("button", { name: /Sao chép Zalo/i });
    await user.click(copyButtons[0]);

    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });
    expect(
      within(screen.getByRole("dialog")).getByText("Nâng cấp gói cho cửa hàng")
    ).toBeInTheDocument();
    expect(writeTextSpy).not.toHaveBeenCalled();
    expect(screen.queryByText(/Đã chép/i)).not.toBeInTheDocument();

    // Close modal and verify "Chốt & lưu đơn nhập" also triggers PaywallModal without POST /orders
    await user.click(screen.getByRole("button", { name: "Đóng cửa sổ nâng cấp" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Chốt & lưu đơn nhập/i }));
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });
    expect(confirmCalls).toHaveLength(0);
  });

  it("Applies draftBudgetVnd handed over from CopilotDrawer automatically on mount", async () => {
    const optimizeRequests: OrderOptimizeRequest[] = [];
    const storePatches: unknown[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        optimizeRequests.push(body);
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/store" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        storePatches.push(body);
        return jsonResponse({ ...MOCK_ME.store, ...body }, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    function CopilotHandoffTrigger() {
      const { loading, store } = useAuth();
      const { setDraftBudgetVnd } = useWorkspace();
      const navigate = useNavigate();

      return (
        <button
          type="button"
          disabled={loading || !store}
          onClick={() => {
            setDraftBudgetVnd(4500000);
            navigate("/app/orders");
          }}
        >
          Áp dụng vốn từ Trợ lý AI
        </button>
      );
    }

    function WorkspaceBudgetSpy() {
      const { draftBudgetVnd } = useWorkspace();
      return (
        <span data-testid="remaining-draft-budget">
          {draftBudgetVnd === null ? "cleared" : String(draftBudgetVnd)}
        </span>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/handoff"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <WorkspaceBudgetSpy />
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route path="handoff" element={<CopilotHandoffTrigger />} />
                  <Route path="orders" element={<OrdersPage />} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const handoffBtn = screen.getByRole("button", { name: "Áp dụng vốn từ Trợ lý AI" });
    await waitFor(() => {
      expect(handoffBtn).toBeEnabled();
    });

    const user = userEvent.setup();
    await user.click(handoffBtn);

    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (r) => r.preset_mode === "custom" && r.budget_vnd === 4500000
        )
      ).toBe(true);
    });

    // Must clear draftBudgetVnd after consuming it on mount
    await waitFor(() => {
      expect(screen.getByTestId("remaining-draft-budget")).toHaveTextContent("cleared");
    });

    // Custom budget input reflects the applied budget
    const budgetInput = screen.getByLabelText(
      /Nhập ngân sách cửa hàng muốn chi đợt này/i
    ) as HTMLInputElement;
    expect(budgetInput.value.replace(/\D/g, "")).toBe("4500000");
  });

  it("Downloads draft Excel without silent confirmation, confirms explicitly, and consumes Tab 1/Tab 3 handoffs", async () => {
    const optimizeRequests: OrderOptimizeRequest[] = [];
    const confirmPayloads: OrderOptimizeRequest[] = [];
    const previewExportUrls: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        optimizeRequests.push(body);
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        confirmPayloads.push(body);
        return jsonResponse(buildConfirmedOrder(body, 77), 201);
      }
      if (parsed.pathname === "/api/v1/orders/preview-export/kiotviet-excel") {
        previewExportUrls.push(`${parsed.pathname}${parsed.search}`);
        return new Response("PK-draft-xlsx-bytes", {
          status: 200,
          headers: {
            "Content-Type":
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition": 'attachment; filename="ban_nhap_kiotviet.xlsx"',
          },
        });
      }
      if (parsed.pathname === "/api/v1/orders/77/export/kiotviet-excel") {
        return new Response("PK-xlsx-bytes", {
          status: 200,
          headers: {
            "Content-Type":
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition": 'attachment; filename="nhap_hang_kiotviet_PO-00077_npp_tuong_an.xlsx"',
          },
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    function InventoryHandoffTrigger() {
      const { loading, store } = useAuth();
      const { setPreselectedSkus, setDraftOverrides } = useWorkspace();
      const navigate = useNavigate();

      return (
        <button
          type="button"
          disabled={loading || !store}
          onClick={() => {
            setPreselectedSkus(["SKU-OIL-09"]);
            setDraftOverrides({ "SKU-OIL-09": 6 });
            navigate("/app/orders");
          }}
        >
          Mở đơn từ Tồn kho
        </button>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/inv-handoff"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route path="inv-handoff" element={<InventoryHandoffTrigger />} />
                  <Route path="orders" element={<OrdersPage />} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const invHandoffBtn = screen.getByRole("button", { name: "Mở đơn từ Tồn kho" });
    await waitFor(() => {
      expect(invHandoffBtn).toBeEnabled();
    });

    const user = userEvent.setup();
    await user.click(invHandoffBtn);

    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (r) =>
            r.include_skus?.includes("SKU-OIL-09") &&
            r.manual_overrides?.["SKU-OIL-09"] === 6
        )
      ).toBe(true);
    });
    await waitFor(() => {
      expect(
        screen.getAllByText("Dầu ăn thực vật can 5L").length
      ).toBeGreaterThanOrEqual(1);
    });

    await user.click(
      screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i })
    );

    await waitFor(() => {
      expect(screen.getByText("NPP Tường An")).toBeInTheDocument();
    });

    // Clicking draft Excel before confirming downloads preview WITHOUT silently calling POST /api/v1/orders
    await user.click(screen.getByRole("button", { name: /^Tải nháp Excel$/i }));
    await waitFor(() => {
      expect(previewExportUrls).toHaveLength(1);
    });
    expect(confirmPayloads).toHaveLength(0);

    // Explicit confirm persists PO-00077 and exposes official export buttons
    await user.click(screen.getByRole("button", { name: /Chốt & lưu đơn nhập/i }));
    await waitFor(() => {
      expect(confirmPayloads).toHaveLength(1);
    });
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /Tải Excel nhập KiotViet$/i })
      ).toBeInTheDocument();
    });
    expect(
      screen.getByRole("button", { name: /Tải PDF phiếu nhập/i })
    ).toBeInTheDocument();
  });
});

const MOCK_KIOTVIET_ME: AuthMeResponse = {
  ...MOCK_ME,
  user: {
    ...MOCK_ME.user,
    role: "owner",
  },
  store: {
    ...MOCK_ME.store!,
    pos_source: "kiotviet",
    is_demo_mode: false,
    pos_sync_summary: {
      connected: true,
      retailer_name: "taphoanguyennguyen",
      branch_name: "Chi nhánh trung tâm",
      last_synced_at: "2026-11-24T02:42:00Z",
      last_sync_status: "success",
    },
  },
};

const MOCK_POS_SYNC_CONFIG: PosSyncConfigOut = {
  provider: "kiotviet",
  retailer_name: "taphoanguyennguyen",
  has_credentials: true,
  credential_hint: "354e...a1b2",
  use_test_mode: false,
  auto_sync_enabled: true,
  sync_hour_vn: 22,
  branch_id: 181055,
  branch_name: "Chi nhánh trung tâm",
  branches: [{ id: 181055, name: "Chi nhánh trung tâm", is_active: true }],
  suppliers: [
    { id: 566370, code: "NCC0001", name: "NPP Vinamilk Miền Nam" },
    { id: 566371, code: "NCC0002", name: "Công ty Hoàng Gia" },
    { id: 566372, code: "NCC0003", name: "Đại lý Tân Hiệp Phát" },
  ],
  last_sync_diagnostics: null,
  last_synced_at: "2026-11-24T02:42:00Z",
  last_sync_status: "success",
  last_sync_message: "Đồng bộ thành công",
};

describe("Task 6: Step 1 Polish & Step 2 KiotViet Dual Output", () => {
  it("Step 1 renders 'Lãi gộp dự kiến khoảng' without '~' and merges cached KiotViet suppliers into dropdown", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_KIOTVIET_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse(MOCK_POS_SYNC_CONFIG, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    // Step 1 sticky summary shows Lãi gộp dự kiến without "~"
    const stickySummary = screen.getByRole("region", { name: "Tổng kết phương án nhập hàng" });
    expect(stickySummary.textContent).toContain("Lãi gộp dự kiến (7 ngày)");
    expect(container.textContent).not.toContain("~");

    // Step 1's independent supplier filter combobox lists suppliers from the current plan
    const user = userEvent.setup();
    const supplierCombo = screen.getByRole("combobox", { name: "Lọc theo nhà cung cấp" });
    await user.click(supplierCombo);
    const supplierListbox = await screen.findByRole("listbox", { name: "Lọc theo nhà cung cấp" });
    expect(
      within(supplierListbox).getByRole("button", { name: "NPP Vinamilk Miền Nam" })
    ).toBeInTheDocument();
    expect(
      within(supplierListbox).getByRole("button", { name: "Nhà cung cấp chung" })
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");

    // Advance to Step 2 and confirm zero "~" in Step 2 copy as well
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));
    await waitFor(() => {
      expect(screen.getByText(/Lãi gộp dự kiến \(7 ngày\)/i)).toBeInTheDocument();
    });
    expect(container.textContent).not.toContain("~");
    assertNoBannedJargon(container.textContent ?? "");
  });

  it("Step 2 renders KiotViet Draft PO push, Excel nhập KiotViet, Copy gửi Zalo per card, and ZIP export for >= 2 suppliers", async () => {
    const excelExportUrls: string[] = [];
    const confirmPayloads: OrderOptimizeRequest[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_KIOTVIET_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse(MOCK_POS_SYNC_CONFIG, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        confirmPayloads.push(body);
        return jsonResponse(buildConfirmedOrder(body, 55), 201);
      }
      if (parsed.pathname === "/api/v1/orders/55/export/kiotviet-excel") {
        excelExportUrls.push(`${parsed.pathname}${parsed.search}`);
        return new Response("PK-xlsx-bytes", {
          status: 200,
          headers: {
            "Content-Type":
              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition":
              'attachment; filename="nhap_hang_kiotviet_PO-00055_npp_vinamilk.xlsx"',
          },
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    const { container } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));

    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });

    // Each of the 2 supplier cards has all 3 actions
    expect(screen.getAllByRole("button", { name: /Tạo phiếu tạm KiotViet/i })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /Tải Excel nhập KiotViet cho/i })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /Sao chép Zalo/i })).toHaveLength(2);

    // Top bar shows draft multi-supplier Excel download before confirmation
    expect(
      screen.getByRole("button", { name: /Tải nháp Excel \(2 NCC\)/i })
    ).toBeInTheDocument();

    // Valid HTML5 semantics: no block elements inside any <button> in Step 2
    for (const btn of screen.getAllByRole("button")) {
      expect(btn.querySelector("h1, h2, h3, h4, div, p, article, section")).toBeNull();
    }

    // Confirm order first, then clicking per-supplier Excel downloads official ?supplier=... file
    await user.click(screen.getByRole("button", { name: /Chốt & lưu đơn nhập/i }));
    await waitFor(() => {
      expect(confirmPayloads).toHaveLength(1);
    });
    expect(
      screen.getByRole("button", { name: /Tải ZIP Excel KiotViet \(2 NCC\)/i })
    ).toBeInTheDocument();

    const excelCardButtons = screen.getAllByRole("button", { name: /Tải Excel nhập KiotViet cho/i });
    await user.click(excelCardButtons[0]);

    await waitFor(() => {
      expect(excelExportUrls).toEqual([
        `/api/v1/orders/55/export/kiotviet-excel?supplier=${encodeURIComponent(
          "NPP Vinamilk Miền Nam"
        )}`,
      ]);
    });

    assertNoBannedJargon(container.textContent ?? "");
  });

  it("Clicking 'Đẩy Phiếu tạm KiotViet' on unconfirmed order auto-confirms, pushes draft PO, and shows PN000051 badge", async () => {
    const confirmPayloads: OrderOptimizeRequest[] = [];
    const pushRequests: Array<{ url: string; body: Record<string, unknown> }> = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_KIOTVIET_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse(MOCK_POS_SYNC_CONFIG, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        confirmPayloads.push(body);
        return jsonResponse(buildConfirmedOrder(body, 88), 201);
      }
      if (parsed.pathname === "/api/v1/orders/88/push-kiotviet" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        pushRequests.push({ url: parsed.pathname, body });
        const pushedEntry: KiotVietPoSyncEntryOut = {
          po_id: 13047099,
          po_code: "PN000051",
          supplier_id: 566370,
          supplier_name: "NPP Vinamilk Miền Nam",
          branch_id: 181055,
          branch_name: "Chi nhánh trung tâm",
          item_count: 1,
          total_vnd: 1920000,
          status: "draft",
          pushed_at: "2026-11-24T04:00:00Z",
          completed_at: null,
          previous_po_codes: [],
        };
        const updatedOrder = buildConfirmedOrder(confirmPayloads[0], 88);
        updatedOrder.kiotviet_po_sync = {
          "NPP Vinamilk Miền Nam": pushedEntry,
        };
        return jsonResponse(
          {
            ok: true,
            order: updatedOrder,
            pushed: pushedEntry,
            synced_incoming: true,
            message: "Đã tạo phiếu nhập tạm PN000051 trên KiotViet (NPP Vinamilk Miền Nam).",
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
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));

    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });

    // Click push on the first card (NPP Vinamilk Miền Nam — matches cached KiotViet supplier)
    const vinamilkCard = screen.getByText("NPP Vinamilk Miền Nam").closest("article")!;
    await user.click(within(vinamilkCard).getByRole("button", { name: /Tạo phiếu tạm KiotViet/i }));

    const confirmDialog = screen.getByRole("dialog", { name: /Tạo phiếu tạm trên KiotViet\?/i });
    await user.click(within(confirmDialog).getByRole("button", { name: /Chốt đơn & tạo phiếu tạm/i }));

    await waitFor(() => {
      expect(confirmPayloads).toHaveLength(1);
    });
    await waitFor(() => {
      expect(pushRequests).toHaveLength(1);
    });
    expect(pushRequests[0]).toEqual({
      url: "/api/v1/orders/88/push-kiotviet",
      body: {
        supplier: "NPP Vinamilk Miền Nam",
        trigger_sync_after: true,
      },
    });

    // Lifecycle card & badge replace push button immediately (prevents double-push)
    await waitFor(() => {
      expect(within(vinamilkCard).getByText("PN000051")).toBeInTheDocument();
    });
    expect(within(vinamilkCard).getByText("Đã tạo phiếu tạm")).toBeInTheDocument();
    expect(
      within(vinamilkCard).queryByRole("button", { name: /Tạo phiếu tạm KiotViet/i })
    ).not.toBeInTheDocument();

    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["inventory"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["dashboard-summary"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["orders-list"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["orders-optimize"] });
  });

  it("Clicking 'Đẩy Phiếu tạm KiotViet' on 'Nhà cung cấp chung' opens inline KiotViet supplier dropdown and submits kiotviet_supplier_id", async () => {
    const confirmPayloads: OrderOptimizeRequest[] = [];
    const pushRequests: Array<{ url: string; body: Record<string, unknown> }> = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_KIOTVIET_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse(MOCK_POS_SYNC_CONFIG, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        confirmPayloads.push(body);
        return jsonResponse(buildConfirmedOrder(body, 91), 201);
      }
      if (parsed.pathname === "/api/v1/orders/91/push-kiotviet" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        pushRequests.push({ url: parsed.pathname, body });
        const pushedEntry: KiotVietPoSyncEntryOut = {
          po_id: 13047100,
          po_code: "PN000052",
          supplier_id: 566371,
          supplier_name: "Công ty Hoàng Gia",
          branch_id: 181055,
          branch_name: "Chi nhánh trung tâm",
          item_count: 1,
          total_vnd: 1380000,
          status: "draft",
          pushed_at: "2026-11-24T04:05:00Z",
          completed_at: null,
          previous_po_codes: [],
        };
        const updatedOrder = buildConfirmedOrder(confirmPayloads[0], 91);
        updatedOrder.kiotviet_po_sync = {
          "Nhà cung cấp chung": pushedEntry,
        };
        return jsonResponse(
          {
            ok: true,
            order: updatedOrder,
            pushed: pushedEntry,
            synced_incoming: true,
            message: "Đã tạo phiếu nhập tạm PN000052 trên KiotViet (Công ty Hoàng Gia).",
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
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));

    await waitFor(() => {
      expect(screen.getByText("Nhà cung cấp chung")).toBeInTheDocument();
    });

    const genericCard = screen.getByText("Nhà cung cấp chung").closest("article")!;
    await user.click(within(genericCard).getByRole("button", { name: /Tạo phiếu tạm KiotViet/i }));

    // Inline KiotViet supplier selector bar opens inside card without calling POST /orders yet
    const kiotvietSelect = await within(genericCard).findByLabelText(
      /Chọn nhà cung cấp tương ứng trên KiotViet/i
    );
    expect(confirmPayloads).toHaveLength(0);
    expect(pushRequests).toHaveLength(0);

    // Choose "Công ty Hoàng Gia" (id = 566371) and confirm push
    await user.selectOptions(kiotvietSelect, "566371");
    await user.click(
      within(genericCard).getByRole("button", { name: /Xác nhận tạo phiếu tạm/i })
    );

    await waitFor(() => {
      expect(confirmPayloads).toHaveLength(1);
    });
    await waitFor(() => {
      expect(pushRequests).toHaveLength(1);
    });
    expect(pushRequests[0]).toEqual({
      url: "/api/v1/orders/91/push-kiotviet",
      body: {
        supplier: "Nhà cung cấp chung",
        kiotviet_supplier_id: 566371,
        trigger_sync_after: true,
      },
    });

    await waitFor(() => {
      expect(within(genericCard).getByText("PN000052")).toBeInTheDocument();
    });
    expect(within(genericCard).getByText("Đã tạo phiếu tạm")).toBeInTheDocument();
  });

  it("Handles demo disabled button, staff RBAC hiding push button, and 422 unmatched supplier picker fallback", async () => {
    // 1. Demo / unconnected store shows disabled button with helpful tooltip
    const demoFetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_ME, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", demoFetchMock);

    const { unmount } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));
    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });

    const disabledPushButtons = screen.getAllByRole("button", {
      name: /Tạo phiếu tạm KiotViet/i,
    });
    expect(disabledPushButtons).toHaveLength(2);
    for (const btn of disabledPushButtons) {
      expect(btn).toBeDisabled();
      expect(btn).toHaveAttribute(
        "title",
        "Kết nối KiotViet để tạo phiếu tạm trực tiếp"
      );
    }
    unmount();

    // 2. Staff user does NOT see KiotViet Draft PO push button, still sees Excel & Sao chép Zalo
    const staffMe: AuthMeResponse = {
      ...MOCK_KIOTVIET_ME,
      user: { ...MOCK_KIOTVIET_ME.user, role: "staff" },
    };
    const staffFetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(staffMe, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", staffFetchMock);

    const { unmount: unmountStaff } = render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));
    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });
    expect(
      screen.queryByRole("button", { name: /Tạo phiếu tạm KiotViet/i })
    ).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Tải Excel nhập KiotViet cho/i })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /Sao chép Zalo/i })).toHaveLength(2);
    unmountStaff();

    // 3. Backend 422 with available_suppliers opens inline picker with those suppliers
    const fallbackFetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_KIOTVIET_ME, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config") {
        return jsonResponse({ ...MOCK_POS_SYNC_CONFIG, suppliers: [] }, 200);
      }
      if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildOptimizeResponse(body), 200);
      }
      if (parsed.pathname === "/api/v1/orders" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
        return jsonResponse(buildConfirmedOrder(body, 95), 201);
      }
      if (parsed.pathname === "/api/v1/orders/95/push-kiotviet" && init?.method === "POST") {
        return jsonResponse(
          {
            detail: "Vui lòng chọn nhà cung cấp KiotViet tương ứng trước khi đẩy phiếu tạm.",
            available_suppliers: [
              { id: 9001, code: "NCC99", name: "Công ty Phân Phối Bách Hóa" },
            ],
          },
          422
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fallbackFetchMock);

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/orders"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(
      () => {
        expect(
          screen.getAllByText("Sữa tươi tiệt trùng thùng 48 hộp").length
        ).toBeGreaterThanOrEqual(1);
      },
      { timeout: 5000 }
    );
    await user.click(screen.getByRole("button", { name: /Xem đơn theo nhà cung cấp/i }));
    await waitFor(() => {
      expect(screen.getByText("NPP Vinamilk Miền Nam")).toBeInTheDocument();
    });

    const card = screen.getByText("NPP Vinamilk Miền Nam").closest("article")!;
    await user.click(within(card).getByRole("button", { name: /Tạo phiếu tạm KiotViet/i }));
    const confirmDialog = screen.getByRole("dialog", { name: /Tạo phiếu tạm trên KiotViet\?/i });
    await user.click(within(confirmDialog).getByRole("button", { name: /Chốt đơn & tạo phiếu tạm/i }));

    const fallbackSelect = await within(card).findByLabelText(
      /Chọn nhà cung cấp tương ứng trên KiotViet/i
    );
    expect(
      within(fallbackSelect).getByRole("option", { name: /Công ty Phân Phối Bách Hóa/i })
    ).toBeInTheDocument();
    expect(
      within(card).getByText(
        "Vui lòng chọn nhà cung cấp KiotViet tương ứng trước khi đẩy phiếu tạm."
      )
    ).toBeInTheDocument();
  });

  it("SupplierSlipCard renders completed badge and cancelled badge with re-push CTA", async () => {
    const sampleGroup = buildOptimizeResponse({
      horizon_days: 7,
      preset_mode: "balanced",
      risk_level: "expected",
    }).supplier_groups[0];

    const onPushKiotViet = vi.fn();
    const { rerender } = render(
      <SupplierSlipCard
        group={sampleGroup}
        onRenameSupplier={vi.fn(() => true)}
        onCopyZalo={vi.fn(() => true)}
        kiotVietConnected
        kiotVietSuppliers={MOCK_POS_SYNC_CONFIG.suppliers}
        poSyncEntry={{
          po_id: 7001,
          po_code: "PN000060",
          supplier_id: 566370,
          supplier_name: "NPP Vinamilk Miền Nam",
          branch_id: 181055,
          branch_name: "Chi nhánh trung tâm",
          item_count: 1,
          total_vnd: 1920000,
          status: "completed",
          pushed_at: "2026-11-24T04:00:00Z",
          completed_at: "2026-11-24T05:00:00Z",
          previous_po_codes: [],
        }}
        onPushKiotViet={onPushKiotViet}
        onExportKiotVietExcel={vi.fn()}
      />
    );

    expect(screen.getByText("Đã nhập kho")).toBeInTheDocument();
    expect(screen.getByText("PN000060")).toBeInTheDocument();
    expect(screen.getByText("Đã hoàn tất nhập kho trên KiotViet")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Tạo phiếu tạm KiotViet/i })
    ).not.toBeInTheDocument();

    rerender(
      <SupplierSlipCard
        group={sampleGroup}
        onRenameSupplier={vi.fn(() => true)}
        onCopyZalo={vi.fn(() => true)}
        kiotVietConnected
        kiotVietSuppliers={MOCK_POS_SYNC_CONFIG.suppliers}
        poSyncEntry={{
          po_id: 7002,
          po_code: "PN000059",
          supplier_id: 566370,
          supplier_name: "NPP Vinamilk Miền Nam",
          branch_id: 181055,
          branch_name: "Chi nhánh trung tâm",
          item_count: 1,
          total_vnd: 1920000,
          status: "cancelled",
          pushed_at: "2026-11-24T04:00:00Z",
          completed_at: null,
          previous_po_codes: [],
        }}
        onPushKiotViet={onPushKiotViet}
        onExportKiotVietExcel={vi.fn()}
      />
    );

    expect(screen.getByText("Phiếu đã hủy")).toBeInTheDocument();
    expect(screen.getByText("PN000059")).toBeInTheDocument();
    const repushBtn = screen.getByRole("button", { name: /Tạo lại phiếu tạm KiotViet/i });
    const user = userEvent.setup();
    await user.click(repushBtn);
    expect(onPushKiotViet).toHaveBeenCalledWith("NPP Vinamilk Miền Nam");
  });
});
