import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { OrdersPage, type OrderOptimizeResponse, type PurchaseOrderOut } from "../pages/OrdersPage";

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
    default_budget_vnd: 10_456_000,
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

const SAMPLE_ITEM = {
  sku: "SP001",
  product_name: "Xịt môi trường Vime Frondog",
  unit: "Cái",
  supplier: "Cửa hàng Đại Việt",
  reason: "Sắp hết hàng",
  inventory_status: "low" as const,
  opening_stock: 24,
  incoming_stock: 0,
  days_of_cover: 2.1,
  demand: 83,
  unmet_need: 59,
  recommended_qty: 59,
  order_qty: 59,
  over_order_qty: 0,
  purchase_unit_cost: 50_000,
  ref_price: 75_000,
  subtotal_vnd: 2_950_000,
  projected_gross_profit_vnd: 1_475_000,
  pack_size: 1,
  minimum_order_qty: 1,
  is_negative_margin: false,
  pack_violation: false,
};

const SAMPLE_PLAN: OrderOptimizeResponse = {
  horizon_days: 7,
  preset_mode: "balanced",
  effective_budget_vnd: 10_456_000,
  recommended_full_spend_vnd: 10_426_500,
  total_cost_vnd: 10_426_500,
  remaining_budget_vnd: 29_500,
  projected_revenue_vnd: 16_956_500,
  projected_gross_profit_vnd: 6_530_000,
  new_purchase_gross_profit_vnd: 3_100_000,
  opening_stock_gross_profit_vnd: 3_430_000,
  item_count: 1,
  total_units: 59,
  presets: {
    saving: { budget_vnd: 6_000_000, label: "Tiết kiệm", description: "Nhập hàng cấp bách" },
    balanced: { budget_vnd: 10_456_000, label: "Cân bằng", description: "Tối ưu dòng tiền" },
    strong: { budget_vnd: 14_000_000, label: "Mở rộng", description: "Đủ hàng dài ngày" },
  },
  items: [SAMPLE_ITEM],
  supplier_groups: [
    {
      supplier: "Cửa hàng Đại Việt",
      item_count: 1,
      total_units: 59,
      total_vnd: 2_950_000,
      zalo_text: "Đặt hàng Cửa hàng Đại Việt",
      items: [SAMPLE_ITEM],
    },
  ],
  warnings: [],
};

function makeOrder(id: number, pushed = false): PurchaseOrderOut {
  return {
    id,
    store_id: 10,
    upload_id: 44,
    status: "confirmed",
    horizon_days: 7,
    budget_vnd: 10_456_000,
    total_cost_vnd: 10_426_500,
    item_count: 1,
    approval_stamp: "Đã xác nhận bởi Chủ cửa hàng",
    supplier_groups: SAMPLE_PLAN.supplier_groups,
    items: SAMPLE_PLAN.items,
    warnings: [],
    kiotviet_po_sync: pushed
      ? {
          "Cửa hàng Đại Việt": {
            po_id: 9001,
            po_code: "PN000091",
            supplier_id: 501,
            supplier_name: "Cửa hàng Đại Việt",
            branch_id: 1,
            branch_name: "Chi nhánh trung tâm",
            item_count: 1,
            total_vnd: 2_950_000,
            status: "draft",
            pushed_at: "2026-11-25T03:10:00Z",
            completed_at: null,
            previous_po_codes: [],
          },
        }
      : {},
    created_at: "2026-11-25T03:08:53Z",
  };
}

function renderOrders(initialEntry = "/app/orders") {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <NotificationProvider>
        <AuthProvider>
          <WorkspaceProvider>
            <MemoryRouter initialEntries={[initialEntry]}>
              <Routes>
                <Route path="/app/orders" element={<OrdersPage />} />
              </Routes>
            </MemoryRouter>
          </WorkspaceProvider>
        </AuthProvider>
      </NotificationProvider>
    </QueryClientProvider>
  );
}

describe("OrdersPage & OrderHistoryPanel unpushed PO UX improvements", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("shows unpushed PO reminder banner, opens exact PO in history, allows deleting unpushed duplicate, and hides delete on pushed PO", async () => {
    window.localStorage.setItem("retailpilot_access_token", "tok-test");
    let ordersList: PurchaseOrderOut[] = [
      makeOrder(4, false),
      makeOrder(3, false),
      makeOrder(2, true),
    ];
    const deletedIds: number[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method || "GET").toUpperCase();
      if (url.includes("/api/v1/auth/me")) {
        return jsonResponse(OWNER_ME);
      }
      if (url.includes("/api/v1/pos-sync/config")) {
        return jsonResponse({ connected: true, suppliers: [{ id: 501, name: "Cửa hàng Đại Việt" }] });
      }
      if (url.includes("/api/v1/orders/optimize")) {
        return jsonResponse(SAMPLE_PLAN);
      }
      if (/\/api\/v1\/orders\/(\d+)$/.test(url) && method === "DELETE") {
        const id = Number(url.match(/\/api\/v1\/orders\/(\d+)$/)?.[1]);
        deletedIds.push(id);
        ordersList = ordersList.filter((o) => o.id !== id);
        return jsonResponse({ ok: true, deleted_id: id, order_code: `PO-0000${id}` });
      }
      if (url.endsWith("/api/v1/orders") && method === "GET") {
        return jsonResponse(ordersList);
      }
      return jsonResponse({});
    });

    const user = userEvent.setup();
    renderOrders("/app/orders");

    // 1. Unpushed saved PO reminder banner appears on Lập đơn mới
    const banner = await screen.findByRole("status", {
      name: /Đơn nhập đã lưu chưa tạo phiếu KiotViet/i,
    });
    expect(within(banner).getByText(/Bạn đang có đơn PO-00004/i)).toBeInTheDocument();
    expect(within(banner).getByText(/\+1 đơn khác chưa tạo phiếu/i)).toBeInTheDocument();

    // 2. Clicking "Mở PO-00004 để tạo phiếu" switches to Lịch sử đơn nhập with PO-00004 expanded
    await user.click(within(banner).getByRole("button", { name: /Mở PO-00004 để tạo phiếu/i }));
    expect(await screen.findByText(/Đơn này mới lưu trên RetailPilot/i)).toBeInTheDocument();
    const deleteBtn = screen.getByRole("button", { name: /Xóa đơn/i });
    expect(deleteBtn).toBeInTheDocument();

    // 3. Delete PO-00004 via ConfirmModal
    await user.click(deleteBtn);
    expect(await screen.findByText(/Xóa đơn PO-00004\?/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Xóa đơn này/i }));
    expect(deletedIds).toEqual([4]);

    // 4. Expand already-pushed PO-00002 -> must NOT show "Xóa đơn"
    const po2RowBtn = await screen.findByRole("button", { name: /PO-00002/i });
    await user.click(po2RowBtn);
    expect(screen.queryByRole("button", { name: /Xóa đơn/i })).not.toBeInTheDocument();
  });

  it("shows explicit next-step KiotViet guidance right after confirming an order on Step 2", async () => {
    window.localStorage.setItem("retailpilot_access_token", "tok-test");
    const ordersList: PurchaseOrderOut[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method || "GET").toUpperCase();
      if (url.includes("/api/v1/auth/me")) {
        return jsonResponse(OWNER_ME);
      }
      if (url.includes("/api/v1/pos-sync/config")) {
        return jsonResponse({ connected: true, suppliers: [{ id: 501, name: "Cửa hàng Đại Việt" }] });
      }
      if (url.includes("/api/v1/orders/optimize")) {
        return jsonResponse(SAMPLE_PLAN);
      }
      if (url.endsWith("/api/v1/orders") && method === "POST") {
        const created = makeOrder(5, false);
        ordersList.unshift(created);
        return jsonResponse(created, 201);
      }
      if (url.endsWith("/api/v1/orders") && method === "GET") {
        return jsonResponse(ordersList);
      }
      return jsonResponse({});
    });

    const user = userEvent.setup();
    renderOrders("/app/orders");

    // Go to Step 2 and click Chốt & lưu đơn nhập
    const step2Btn = await screen.findByRole("button", { name: /2\. Chốt đơn & tạo phiếu/i });
    await user.click(step2Btn);
    const confirmBtn = await screen.findByRole("button", { name: /Chốt & lưu đơn nhập/i });
    await user.click(confirmBtn);

    expect(await screen.findByText(/Đã chốt đơn · PO-00005/i)).toBeInTheDocument();
    expect(screen.getByText(/Bước tiếp theo:/i)).toBeInTheDocument();
    expect(screen.getByText(/chưa gửi sang KiotViet/i)).toBeInTheDocument();
  });
});
