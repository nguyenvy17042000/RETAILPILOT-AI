import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthMeResponse } from "../lib/api";
import { AuthProvider, useAuth } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import {
  useWorkspace,
  WorkspaceProvider,
  type DraftPlanHandoff,
} from "../lib/workspace";
import {
  OrdersPage,
  type OrderOptimizeRequest,
  type OrderOptimizeResponse,
} from "../pages/OrdersPage";

const SHOCK_NOTE =
  "Số lượng lấy từ kịch bản giả định (Giá nhập +5%), tính lại theo giá KiotViet hiện tại.";

const MOCK_ME: AuthMeResponse = {
  user: {
    id: 1,
    identifier: "0901234567",
    full_name: "Nguyễn Thị Lan",
    role: "owner",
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
    ai_cloud_enabled: true,
    ai_mask_cost: false,
    active_upload_id: 101,
    is_demo_mode: false,
    created_at: "2026-11-20T08:00:00Z",
    pos_sync_summary: {
      connected: false,
      retailer_name: "",
      branch_name: "",
      last_synced_at: null,
      last_sync_status: null,
    },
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

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function buildOptimizeResponse(req: OrderOptimizeRequest): OrderOptimizeResponse {
  const presets = {
    saving: { budget_vnd: 4200000, label: "Tiết kiệm" },
    balanced: { budget_vnd: 6000000, label: "Cân bằng" },
    strong: { budget_vnd: 7800000, label: "Mở rộng" },
  };

  const effectiveBudget =
    req.preset_mode === "custom" && req.budget_vnd
      ? req.budget_vnd
      : presets[req.preset_mode === "custom" ? "balanced" : req.preset_mode].budget_vnd;

  const baseSku1Qty = req.horizon_days === 14 ? 8 : req.horizon_days === 30 ? 16 : 6;
  const baseSku2Qty = req.horizon_days === 14 ? 10 : req.horizon_days === 30 ? 20 : 5;

  const sku1Qty = req.manual_overrides?.["SKU1"] ?? baseSku1Qty;
  const sku2Qty = req.manual_overrides?.["SKU2"] ?? baseSku2Qty;

  const items = [
    {
      sku: "SKU1",
      product_name: "Mì Hảo Hảo tôm chua cay thùng 30 gói",
      unit: "thùng",
      supplier: "NPP Ánh Dương",
      reason: "Còn đủ bán khoảng 3 ngày",
      opening_stock: 4,
      incoming_stock: 0,
      days_of_cover: 3,
      demand: req.horizon_days === 14 ? 14 : 10,
      unmet_need: req.horizon_days === 14 ? 10 : 6,
      recommended_qty: baseSku1Qty,
      order_qty: sku1Qty,
      over_order_qty: Math.max(0, sku1Qty - baseSku1Qty),
      purchase_unit_cost: 120000,
      ref_price: 150000,
      subtotal_vnd: sku1Qty * 120000,
      projected_gross_profit_vnd: sku1Qty * 30000,
      pack_size: 1,
      minimum_order_qty: 1,
      is_negative_margin: false,
      pack_violation: false,
    },
    {
      sku: "SKU2",
      product_name: "Sữa tươi Vinamilk thùng 48 hộp",
      unit: "thùng",
      supplier: "NPP Vinamilk Miền Nam",
      reason: "Bán đều cuối tuần",
      opening_stock: 6,
      incoming_stock: 0,
      days_of_cover: 5,
      demand: req.horizon_days === 14 ? 16 : 11,
      unmet_need: req.horizon_days === 14 ? 10 : 5,
      recommended_qty: baseSku2Qty,
      order_qty: sku2Qty,
      over_order_qty: Math.max(0, sku2Qty - baseSku2Qty),
      purchase_unit_cost: 320000,
      ref_price: 380000,
      subtotal_vnd: sku2Qty * 320000,
      projected_gross_profit_vnd: sku2Qty * 60000,
      pack_size: 1,
      minimum_order_qty: 1,
      is_negative_margin: false,
      pack_violation: false,
    },
  ];

  const totalCost = items.reduce((sum, it) => sum + it.subtotal_vnd, 0);

  return {
    horizon_days: req.horizon_days,
    preset_mode: req.preset_mode,
    effective_budget_vnd: effectiveBudget,
    presets,
    total_cost_vnd: totalCost,
    remaining_budget_vnd: effectiveBudget - totalCost,
    item_count: items.filter((it) => it.order_qty > 0).length,
    total_units: items.reduce((sum, it) => sum + it.order_qty, 0),
    projected_revenue_vnd: items.reduce((sum, it) => sum + it.order_qty * it.ref_price, 0),
    projected_gross_profit_vnd: items.reduce((sum, it) => sum + it.projected_gross_profit_vnd, 0),
    items,
    supplier_groups: [],
    warnings: [],
  };
}

function createFetchMock(
  optimizeRequests: OrderOptimizeRequest[],
  meResolver: () => AuthMeResponse = () => MOCK_ME
) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const rawUrl = typeof input === "string" ? input : input.toString();
    const parsed = new URL(rawUrl, "http://localhost");
    if (parsed.pathname === "/api/v1/auth/me") {
      return jsonResponse(meResolver(), 200);
    }
    if (parsed.pathname === "/api/v1/orders" && (!init?.method || init.method === "GET")) {
      return jsonResponse([], 200);
    }
    if (parsed.pathname === "/api/v1/orders/optimize" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as OrderOptimizeRequest;
      optimizeRequests.push(body);
      return jsonResponse(buildOptimizeResponse(body), 200);
    }
    return jsonResponse({ detail: "Not found" }, 404);
  });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Task 7A: Workspace DraftPlanHandoff & OrdersPage Atomic Handoff", () => {
  it("consumes shocked 14-day draftPlanHandoff on mount (including under StrictMode) without wiping SKU1 override and shows amber disclaimer", async () => {
    const optimizeRequests: OrderOptimizeRequest[] = [];
    vi.stubGlobal("fetch", createFetchMock(optimizeRequests));

    const shockedHandoff: DraftPlanHandoff = {
      budgetVnd: 5_000_000,
      horizonDays: 14,
      itemOverrides: { SKU1: 12 },
      sourceNote: SHOCK_NOTE,
      nonce: "h1",
    };

    function CopilotHandoffOrigin() {
      const { loading, store } = useAuth();
      const { setDraftPlanHandoff } = useWorkspace();
      const navigate = useNavigate();

      return (
        <button
          type="button"
          disabled={loading || !store}
          onClick={() => {
            setDraftPlanHandoff(shockedHandoff);
            navigate("/app/orders");
          }}
        >
          Áp dụng số lượng sang bản nháp
        </button>
      );
    }

    function WorkspaceSpy() {
      const { horizonDays, draftPlanHandoff } = useWorkspace();
      return (
        <div>
          <span data-testid="spy-horizon">{horizonDays}</span>
          <span data-testid="spy-handoff">
            {draftPlanHandoff === null ? "cleared" : draftPlanHandoff.nonce}
          </span>
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/app/copilot"]}>
            <AuthProvider>
              <WorkspaceProvider>
                <NotificationProvider>
                  <WorkspaceSpy />
                  <Routes>
                    <Route path="/app/copilot" element={<CopilotHandoffOrigin />} />
                    <Route path="/app/orders" element={<OrdersPage />} />
                  </Routes>
                </NotificationProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </MemoryRouter>
        </QueryClientProvider>
      </StrictMode>
    );

    const applyBtn = screen.getByRole("button", { name: "Áp dụng số lượng sang bản nháp" });
    await waitFor(() => {
      expect(applyBtn).toBeEnabled();
    });

    // Starts at store default 7 days
    expect(screen.getByTestId("spy-horizon")).toHaveTextContent("7");

    const user = userEvent.setup();
    await user.click(applyBtn);

    // Wait for optimize call with atomic 14-day + 5,000,000 budget + SKU1=12 override
    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (req) =>
            req.horizon_days === 14 &&
            req.preset_mode === "custom" &&
            req.budget_vnd === 5_000_000 &&
            req.manual_overrides?.["SKU1"] === 12
        )
      ).toBe(true);
    });

    // Must NOT have wiped manual_overrides on any 14-day request
    const fourteenDayRequests = optimizeRequests.filter((r) => r.horizon_days === 14);
    expect(fourteenDayRequests.length).toBeGreaterThan(0);
    for (const req of fourteenDayRequests) {
      expect(req.manual_overrides?.["SKU1"]).toBe(12);
    }

    // Horizon switched to 14 days and draftPlanHandoff cleared in context
    expect(screen.getByTestId("spy-horizon")).toHaveTextContent("14");
    expect(screen.getByTestId("spy-handoff")).toHaveTextContent("cleared");
    expect(screen.getByRole("button", { name: "14 ngày" })).toHaveAttribute("aria-pressed", "true");

    // Budget 5.000.000đ applied in custom budget input & banner
    const customInput = screen.getByLabelText(
      /Nhập ngân sách cửa hàng muốn chi đợt này/i
    ) as HTMLInputElement;
    expect(customInput.value.replace(/\D/g, "")).toBe("5000000");

    // SKU1 rendered quantity inputs preserve 12
    const sku1Inputs = (await screen.findAllByLabelText(
      "Số lượng nhập Mì Hảo Hảo tôm chua cay thùng 30 gói"
    )) as HTMLInputElement[];
    expect(sku1Inputs.length).toBeGreaterThan(0);
    for (const input of sku1Inputs) {
      expect(input.value).toBe("12");
    }

    // Amber disclaimer banner rendered cleanly with exact RetailPilot tokens
    const banner = screen.getByText(SHOCK_NOTE).closest('[role="note"]') as HTMLElement;
    expect(banner).toBeInTheDocument();
    expect(banner.className).toContain("bg-[#FFFBF2]");
    expect(banner.className).toContain("border-[#EFE0C4]");
    expect(banner.className).toContain("text-[#9A4A0B]");

    // Dismissing the banner hides it cleanly
    const dismissBtn = within(banner).getByRole("button");
    await user.click(dismissBtn);
    expect(screen.queryByText(SHOCK_NOTE)).not.toBeInTheDocument();
  });

  it("consumes live draftPlanHandoff while already on /app/orders (7d default -> 14d shocked) and clears sourceNote on restore / preset / horizon switch", async () => {
    const optimizeRequests: OrderOptimizeRequest[] = [];
    vi.stubGlobal("fetch", createFetchMock(optimizeRequests));

    function LiveHandoffControls() {
      const { setDraftPlanHandoff } = useWorkspace();
      return (
        <div>
          <button
            type="button"
            onClick={() =>
              setDraftPlanHandoff({
                budgetVnd: 5_000_000,
                horizonDays: 14,
                itemOverrides: { SKU1: 12 },
                sourceNote: SHOCK_NOTE,
                nonce: "live-h1",
              })
            }
          >
            Trigger Shocked Handoff 1
          </button>
          <button
            type="button"
            onClick={() =>
              setDraftPlanHandoff({
                budgetVnd: 5_200_000,
                horizonDays: 14,
                itemOverrides: { SKU1: 14 },
                sourceNote: "Ghi chú kịch bản thử nghiệm #2",
                nonce: "live-h2",
              })
            }
          >
            Trigger Shocked Handoff 2
          </button>
          <button
            type="button"
            onClick={() =>
              setDraftPlanHandoff({
                budgetVnd: 4_800_000,
                horizonDays: 14,
                itemOverrides: { SKU1: 11 },
                sourceNote: "Ghi chú kịch bản thử nghiệm #3",
                nonce: "live-h3",
              })
            }
          >
            Trigger Shocked Handoff 3
          </button>
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/app/orders"]}>
            <AuthProvider>
              <WorkspaceProvider>
                <NotificationProvider>
                  <LiveHandoffControls />
                  <Routes>
                    <Route path="/app/orders" element={<OrdersPage />} />
                  </Routes>
                </NotificationProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </MemoryRouter>
        </QueryClientProvider>
      </StrictMode>
    );

    // Wait for initial 7-day balanced plan
    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (req) => req.horizon_days === 7 && req.preset_mode === "balanced"
        )
      ).toBe(true);
    });
    expect(screen.getByRole("button", { name: "7 ngày" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByText(SHOCK_NOTE)).not.toBeInTheDocument();

    const user = userEvent.setup();

    // 1. Apply live shocked 14-day handoff while already on /app/orders
    await user.click(screen.getByRole("button", { name: "Trigger Shocked Handoff 1" }));

    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (req) =>
            req.horizon_days === 14 &&
            req.preset_mode === "custom" &&
            req.budget_vnd === 5_000_000 &&
            req.manual_overrides?.["SKU1"] === 12
        )
      ).toBe(true);
    });
    expect(screen.getByRole("button", { name: "14 ngày" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(SHOCK_NOTE)).toBeInTheDocument();

    const sku1Inputs = screen.getAllByLabelText(
      "Số lượng nhập Mì Hảo Hảo tôm chua cay thùng 30 gói"
    ) as HTMLInputElement[];
    for (const input of sku1Inputs) {
      expect(input.value).toBe("12");
    }

    // 2. Clicking "Khôi phục gợi ý ban đầu" clears overrides AND handoffSourceNote
    await user.click(screen.getByRole("button", { name: /Khôi phục gợi ý ban đầu/i }));
    await waitFor(() => {
      expect(screen.queryByText(SHOCK_NOTE)).not.toBeInTheDocument();
    });
    await waitFor(() => {
      const updatedInputs = screen.getAllByLabelText(
        "Số lượng nhập Mì Hảo Hảo tôm chua cay thùng 30 gói"
      ) as HTMLInputElement[];
      expect(updatedInputs[0].value).toBe("8");
    });

    // 3. Apply handoff #2 -> switch preset manually -> clears handoffSourceNote
    await user.click(screen.getByRole("button", { name: "Trigger Shocked Handoff 2" }));
    await waitFor(() => {
      expect(screen.getByText("Ghi chú kịch bản thử nghiệm #2")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Tiết kiệm/i }));
    const confirmPresetBtn = await screen.findByRole("button", { name: "Tính lại phương án mới" });
    await user.click(confirmPresetBtn);
    await waitFor(() => {
      expect(screen.queryByText("Ghi chú kịch bản thử nghiệm #2")).not.toBeInTheDocument();
    });

    // 4. Apply handoff #3 -> switch horizon manually to 30 ngày -> clears handoffSourceNote
    await user.click(screen.getByRole("button", { name: "Trigger Shocked Handoff 3" }));
    await waitFor(() => {
      expect(screen.getByText("Ghi chú kịch bản thử nghiệm #3")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "30 ngày" }));
    const confirmHorizonBtn = await screen.findByRole("button", {
      name: "Tính lại phương án mới",
    });
    await user.click(confirmHorizonBtn);
    await waitFor(() => {
      expect(screen.queryByText("Ghi chú kịch bản thử nghiệm #3")).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: "30 ngày" })).toHaveAttribute("aria-pressed", "true");
  });

  it("resets draftPlanHandoff to null when active store changes in WorkspaceProvider", async () => {
    let currentMe: AuthMeResponse = MOCK_ME;
    const optimizeRequests: OrderOptimizeRequest[] = [];
    vi.stubGlobal(
      "fetch",
      createFetchMock(optimizeRequests, () => currentMe)
    );

    function StoreSwitchHarness() {
      const { loading, store, refreshMe } = useAuth();
      const { draftPlanHandoff, setDraftPlanHandoff } = useWorkspace();

      return (
        <div>
          <span data-testid="store-id">{store?.id ?? "none"}</span>
          <span data-testid="handoff-state">{draftPlanHandoff?.nonce ?? "null"}</span>
          <button
            type="button"
            disabled={loading || !store}
            onClick={() =>
              setDraftPlanHandoff({
                budgetVnd: 5_000_000,
                horizonDays: 14,
                itemOverrides: { SKU1: 12 },
                sourceNote: SHOCK_NOTE,
                nonce: "store-reset-1",
              })
            }
          >
            Set Handoff
          </button>
          <button
            type="button"
            onClick={() => {
              currentMe = {
                ...MOCK_ME,
                store: { ...MOCK_ME.store!, id: 99, name: "Cửa hàng B" },
              };
              void refreshMe();
            }}
          >
            Switch Store
          </button>
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AuthProvider>
            <WorkspaceProvider>
              <StoreSwitchHarness />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const setBtn = screen.getByRole("button", { name: "Set Handoff" });
    await waitFor(() => {
      expect(setBtn).toBeEnabled();
    });

    const user = userEvent.setup();
    await user.click(setBtn);
    expect(screen.getByTestId("handoff-state")).toHaveTextContent("store-reset-1");

    await user.click(screen.getByRole("button", { name: "Switch Store" }));
    await waitFor(() => {
      expect(screen.getByTestId("store-id")).toHaveTextContent("99");
    });
    expect(screen.getByTestId("handoff-state")).toHaveTextContent("null");
  });

  it("applies handoff without sourceNote cleanly without showing amber disclaimer and preserves legacy draftBudgetVnd handoff", async () => {
    const optimizeRequests: OrderOptimizeRequest[] = [];
    vi.stubGlobal("fetch", createFetchMock(optimizeRequests));

    function MixedHandoffControls() {
      const { setDraftPlanHandoff, setDraftBudgetVnd } = useWorkspace();
      return (
        <div>
          <button
            type="button"
            onClick={() =>
              setDraftPlanHandoff({
                budgetVnd: 4_600_000,
                horizonDays: 14,
                itemOverrides: { SKU1: 9 },
                sourceNote: null,
                nonce: "no-note-1",
              })
            }
          >
            Apply Standard Draft Handoff
          </button>
          <button
            type="button"
            onClick={() => setDraftBudgetVnd(4_300_000)}
          >
            Apply Legacy Budget Handoff
          </button>
        </div>
      );
    }

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/app/orders?tab=history"]}>
            <AuthProvider>
              <WorkspaceProvider>
                <NotificationProvider>
                  <MixedHandoffControls />
                  <Routes>
                    <Route path="/app/orders" element={<OrdersPage />} />
                  </Routes>
                </NotificationProvider>
              </WorkspaceProvider>
            </AuthProvider>
          </MemoryRouter>
        </QueryClientProvider>
      </StrictMode>
    );

    // Starts on History tab
    await waitFor(() => {
      expect(screen.getByRole("tab", { name: /Lịch sử đơn nhập/i })).toHaveAttribute(
        "aria-selected",
        "true"
      );
    });

    const user = userEvent.setup();

    // Handoff without sourceNote switches back to "Lập đơn mới", sets 14d, 4.600.000đ, SKU1=9, and hides amber banner
    await user.click(screen.getByRole("button", { name: "Apply Standard Draft Handoff" }));

    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (req) =>
            req.horizon_days === 14 &&
            req.preset_mode === "custom" &&
            req.budget_vnd === 4_600_000 &&
            req.manual_overrides?.["SKU1"] === 9
        )
      ).toBe(true);
    });
    expect(screen.getByRole("tab", { name: "Lập đơn mới" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(
      screen.queryByRole("note", { name: "Lưu ý nguồn số lượng bản nháp" })
    ).not.toBeInTheDocument();

    // Legacy draftBudgetVnd handoff still works identically
    await user.click(screen.getByRole("button", { name: "Apply Legacy Budget Handoff" }));
    await waitFor(() => {
      expect(
        optimizeRequests.some(
          (req) => req.preset_mode === "custom" && req.budget_vnd === 4_300_000
        )
      ).toBe(true);
    });
  });
});
