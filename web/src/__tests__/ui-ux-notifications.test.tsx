import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AlertBanner } from "../components/AlertBanner";
import { ConfirmModal } from "../components/ConfirmModal";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider, useNotify } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { ForecastPage } from "../pages/ForecastPage";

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

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function NotifyDemoHarness() {
  const notify = useNotify();
  return (
    <div>
      <button
        type="button"
        onClick={() =>
          notify.success("Đã lưu đơn nhập", "Phiếu đã sẵn sàng để gửi nhà cung cấp.", {
            dedupeKey: "save-order",
            action: { label: "Xem đơn nhập", to: "/app/orders" },
          })
        }
      >
        Trigger Success
      </button>
      <button
        type="button"
        onClick={() =>
          notify.error("Mất kết nối KiotViet", "Vui lòng kiểm tra lại mạng và thử lại.", {
            dedupeKey: "sync-err",
          })
        }
      >
        Trigger Error
      </button>
    </div>
  );
}

describe("Shared UI/UX Primitives: NotificationProvider, AlertBanner, ConfirmModal & Forecast polish", () => {
  it("NotificationProvider stacks floating notifications, deduplicates by key, dismisses, and navigates via action link", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/app"]}>
        <NotificationProvider>
          <Routes>
            <Route path="/app" element={<NotifyDemoHarness />} />
            <Route path="/app/orders" element={<div>Trang đơn nhập đích</div>} />
          </Routes>
        </NotificationProvider>
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: "Trigger Success" }));
    await user.click(screen.getByRole("button", { name: "Trigger Success" }));

    // Deduplicated to a single status toast
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.getByText("Đã lưu đơn nhập")).toBeInTheDocument();

    // Error toast uses assertive alert role
    await user.click(screen.getByRole("button", { name: "Trigger Error" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Mất kết nối KiotViet");

    // Clicking action link navigates cleanly and dismisses the success toast
    await user.click(screen.getByRole("link", { name: /Xem đơn nhập/i }));
    expect(screen.getByText("Trang đơn nhập đích")).toBeInTheDocument();
    expect(screen.queryByText("Đã lưu đơn nhập")).not.toBeInTheDocument();

    // Dismiss error toast manually
    await user.click(screen.getByRole("button", { name: "Đóng thông báo" }));
    expect(screen.queryByText("Mất kết nối KiotViet")).not.toBeInTheDocument();
  });

  it("AlertBanner renders semantic roles and supports closable dismissal", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(
      <div className="space-y-2">
        <AlertBanner
          tone="warning"
          title="Dữ liệu ngắn ngày"
          description="Cửa hàng mới có 2 tuần hóa đơn."
        />
        <AlertBanner
          tone="error"
          title="Không tải được dữ liệu"
          closable
          onClose={onClose}
        />
      </div>
    );

    expect(screen.getByRole("note")).toHaveTextContent("Dữ liệu ngắn ngày");
    expect(screen.getByRole("alert")).toHaveTextContent("Không tải được dữ liệu");

    await user.click(screen.getByRole("button", { name: "Đóng cảnh báo" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("ConfirmModal renders details, closes on Escape when idle, and blocks Escape while loading", async () => {
    const onConfirm = vi.fn();

    function ModalHarness({ loading }: { loading: boolean }) {
      const [open, setOpen] = useState(true);
      return (
        <ConfirmModal
          open={open}
          tone="primary"
          title="Đẩy Phiếu tạm lên KiotViet?"
          description="Kiểm tra nhanh trước khi gửi."
          details={[
            { label: "Nhà cung cấp", value: "NPP Vinamilk" },
            { label: "Tổng tiền dự chi", value: "2.400.000đ" },
          ]}
          note="Chưa cộng tồn kho cho tới khi bấm Hoàn thành trên KiotViet."
          confirmLabel="Xác nhận đẩy Phiếu tạm"
          loading={loading}
          loadingLabel="Đang đẩy phiếu tạm..."
          onConfirm={onConfirm}
          onCancel={() => setOpen(false)}
        />
      );
    }

    const user = userEvent.setup();
    const { rerender } = render(<ModalHarness loading={true} />);

    const dialog = screen.getByRole("dialog", { name: "Đẩy Phiếu tạm lên KiotViet?" });
    expect(within(dialog).getByText("NPP Vinamilk")).toBeInTheDocument();
    expect(within(dialog).getByText("2.400.000đ")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Đang đẩy phiếu tạm..." })).toBeDisabled();

    // Escape should NOT close while loading
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    // Once idle, confirm works and Escape closes
    rerender(<ModalHarness loading={false} />);
    await user.click(screen.getByRole("button", { name: "Xác nhận đẩy Phiếu tạm" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("ForecastPage shows KPI trend delta badge and queues fast-mover item with floating notification", async () => {
    const mockMe: AuthMeResponse = {
      user: {
        id: 1,
        identifier: "owner@test.vn",
        full_name: "Chủ Quán",
        role: "owner",
        created_at: "2026-11-01T00:00:00Z",
      },
      store: {
        id: 10,
        owner_id: 1,
        name: "Tạp hóa Nguyên Nguyên",
        business_type: "grocery",
        pos_source: "kiotviet",
        default_budget_vnd: 10_000_000,
        default_horizon_days: 7,
        column_mappings_json: {},
        ai_cloud_enabled: false,
        ai_mask_cost: true,
        active_upload_id: 8,
        is_demo_mode: false,
        pos_sync_summary: {
          connected: true,
          retailer_name: "taphoanguyennguyen",
          branch_name: "Chi nhánh trung tâm",
          last_synced_at: "2026-11-24T04:00:00Z",
          last_sync_status: "success",
        },
        created_at: "2026-11-01T00:00:00Z",
      },
      subscription: {
        id: 5,
        store_id: 10,
        plan_code: "trial",
        status: "trialing",
        trial_ends_at: "2026-12-10T00:00:00Z",
        current_period_end: null,
        upgrade_request_note: null,
        upgrade_requested_at: null,
        updated_at: "2026-11-24T00:00:00Z",
        days_remaining: 14,
      },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(mockMe, 200);
      }
      if (parsed.pathname === "/api/v1/forecast") {
        return jsonResponse(
          {
            horizon_days: 7,
            projected_revenue_vnd: 11_200_000,
            projected_units: 180,
            chart_points: [
              { label: "Kỳ trước", revenue_vnd: 10_000_000, kind: "actual" },
              { label: "7 ngày tới", revenue_vnd: 11_200_000, kind: "forecast" },
            ],
            fast_movers: [
              {
                sku: "RP-MI01",
                product_name: "Mì Hảo Hảo tôm chua cay thùng 30 gói",
                unit: "thùng",
                projected_qty: 12,
                projected_revenue_vnd: 1_560_000,
                reason: "Bán đều mỗi ngày",
              },
            ],
            demand_items: [
              {
                sku: "RP-MI01",
                product_name: "Mì Hảo Hảo tôm chua cay thùng 30 gói",
                unit: "thùng",
                supplier: "NPP Acecook",
                status: "low",
                projected_qty: 12,
                projected_revenue_vnd: 1_560_000,
                opening_stock: 2,
                incoming_stock: 0,
                days_of_cover: 1.5,
                shortage_without_incoming: 10,
                shortage_with_incoming: 10,
                is_negative_margin: false,
                suggested_order_qty: 10,
                pack_size: 1,
                minimum_order_qty: 1,
                reason: "Bán đều mỗi ngày",
              },
              {
                sku: "RP-OG01",
                product_name: "Dầu oliu nhập khẩu 500ml",
                unit: "chai",
                supplier: "NPP Nhập Khẩu",
                status: "overstock",
                projected_qty: 2,
                projected_revenue_vnd: 300_000,
                opening_stock: 20,
                incoming_stock: 0,
                days_of_cover: 85,
                shortage_without_incoming: 0,
                shortage_with_incoming: 0,
                is_negative_margin: false,
                suggested_order_qty: 0,
                pack_size: 1,
                minimum_order_qty: 1,
                reason: "Đang tồn nhiều",
              },
            ],
            slowing_items: [
              {
                sku: "RP-OG01",
                product_name: "Dầu oliu nhập khẩu 500ml",
                unit: "chai",
                opening_stock: 20,
                days_of_cover: 85,
                capital_vnd: 2_400_000,
              },
            ],
            reliability: {
              method_label: "Mô hình dự báo nhiều tháng",
              complete_months: 8,
              note: "Đủ dữ liệu 8 tháng hóa đơn.",
            },
          },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const user = userEvent.setup();

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/forecast"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app/forecast" element={<ForecastPage />} />
                  <Route path="/app/orders" element={<div>Trang đơn nhập</div>} />
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getAllByText("Mì Hảo Hảo tôm chua cay thùng 30 gói").length
      ).toBeGreaterThanOrEqual(1);
    });

    // Trend delta badge (Tăng khoảng 12,0% vs 10M actual)
    expect(screen.getAllByText(/Tăng khoảng 12,0%/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/so với kỳ trước/i).length).toBeGreaterThanOrEqual(1);
    // Overstock quick link (desktop + mobile markup)
    const overstockLinks = screen.getAllByRole("link", { name: /Xem tồn kho/i });
    expect(overstockLinks[0]).toHaveAttribute("href", "/app/inventory?status=overstock");

    // Quick add fast-mover to draft order triggers floating toast & toggles pill
    await user.click(screen.getAllByRole("button", { name: /\+ Thêm đơn/i })[0]);
    expect(screen.getByRole("status")).toHaveTextContent(
      /Đã thêm Mì Hảo Hảo tôm chua cay thùng 30 gói/i
    );
    expect(screen.getAllByRole("link", { name: /Đã thêm/i })[0]).toHaveAttribute(
      "href",
      "/app/orders"
    );
  });
});
