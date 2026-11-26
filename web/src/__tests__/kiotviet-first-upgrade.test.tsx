import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { AppShell } from "../components/AppShell";
import { PosSyncPanel } from "../components/PosSyncPanel";
import {
  ApiError,
  apiRequest,
  type AuthMeResponse,
  type PosSyncConfigOut,
  type PosSyncDiscoverResponse,
  type PosSyncRunResponse,
} from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { AuthPage } from "../pages/AuthPage";
import { ConnectKiotVietPage } from "../pages/ConnectKiotVietPage";
import type { DashboardSummaryOut } from "../pages/HomePage";

function makeSameDayVnIso(utcTime = "02:42:00Z"): string {
  const vnDate = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  return `${vnDate}T${utcTime}`;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeMe(overrides?: {
  role?: string;
  active_upload_id?: number | null;
  is_demo_mode?: boolean;
  pos_sync_summary?: AuthMeResponse["store"] extends infer S
    ? S extends { pos_sync_summary?: infer P }
      ? P
      : never
    : never;
}): AuthMeResponse {
  return {
    user: {
      id: 1,
      identifier: "chutiem@example.com",
      full_name: "Nguyễn Thị Lan",
      role: overrides?.role ?? "owner",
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
      active_upload_id: overrides?.active_upload_id !== undefined ? overrides.active_upload_id : null,
      is_demo_mode: overrides?.is_demo_mode ?? false,
      created_at: "2026-11-20T08:00:00Z",
      pos_sync_summary:
        overrides?.pos_sync_summary !== undefined
          ? overrides.pos_sync_summary
          : {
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
      days_remaining: 14,
    },
  };
}

function makeDashboardSummary(isDemoMode: boolean): DashboardSummaryOut {
  return {
    store_name: "Tạp hóa Cô Lan",
    owner_name: "Nguyễn Thị Lan",
    is_demo_mode: isDemoMode,
    horizon_days: 7,
    budget_vnd: 6000000,
    spend_needed_vnd: 4850000,
    recommended_full_spend_vnd: 5400000,
    low_stock_count: 3,
    overstock_count: 1,
    overstock_capital_vnd: 2100000,
    projected_revenue_vnd: 18600000,
    top_reorder_items: [
      {
        sku: "SP0001",
        product_name: "Sữa tươi Vinamilk thùng 48 hộp",
        unit: "thùng",
        supplier: "Công ty Hoàng Gia",
        reason: "Còn đủ bán khoảng 2 ngày",
        order_qty: 6,
        subtotal_vnd: 1920000,
        urgent: true,
        days_of_cover: 2,
        pack_size: 2,
      },
    ],
    overstock_items: [],
    warnings: [],
    short_history_fallback: false,
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Task 4: KiotViet-First API Types, 3-Step Onboarding, Quick Sync & Demo Banner", () => {
  it("ApiError extracts message and attaches structured payload from FastAPI detail objects", async () => {
    const structuredDetail = {
      message: "Chưa tìm thấy nhà cung cấp khớp trên KiotViet.",
      available_suppliers: [
        { id: 566371, code: "NCC0002", name: "Công ty Hoàng Gia" },
      ],
      missing_skus: ["SP9999"],
    };

    const fetchMock = vi.fn(async () =>
      jsonResponse({ detail: structuredDetail }, 422)
    );
    vi.stubGlobal("fetch", fetchMock);

    let caught: unknown = null;
    try {
      await apiRequest("/api/v1/orders/1/push-kiotviet", { method: "POST", json: {} });
    } catch (err) {
      caught = err;
    }

    expect(caught).toBeInstanceOf(ApiError);
    const apiErr = caught as ApiError;
    expect(apiErr.status).toBe(422);
    expect(apiErr.detail).toBe("Chưa tìm thấy nhà cung cấp khớp trên KiotViet.");
    expect(apiErr.payload).toEqual(structuredDetail);
    expect(apiErr.payload?.available_suppliers).toEqual(structuredDetail.available_suppliers);
    expect(apiErr.payload?.missing_skus).toEqual(["SP9999"]);
  });

  it("Register flow redirects to /app/connect and displays KiotViet-only supporting copy", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse({ detail: "Unauthorized" }, 401);
      }
      if (url.endsWith("/api/v1/auth/register") && init?.method === "POST") {
        return jsonResponse(
          {
            access_token: "new-owner-token",
            token_type: "bearer",
            ...makeMe({ active_upload_id: null, is_demo_mode: false }),
          },
          201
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
        <MemoryRouter initialEntries={["/register"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/register" element={<AuthPage mode="register" />} />
                <Route path="/app/connect" element={<div>Màn hình kết nối KiotViet</div>} />
                <Route path="/app" element={<div>Trang chủ ứng dụng</div>} />
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Họ và tên")).toBeInTheDocument();
    });

    const pageText = container.textContent ?? "";
    expect(pageText).toContain("KiotViet");
    expect(pageText).not.toContain("dữ liệu mẫu");
    expect(pageText).not.toMatch(/file Excel|Sapo|iPOS/i);

    const user = userEvent.setup();
    expect(screen.queryByLabelText("Tên cửa hàng")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Họ và tên"), "Chị Lan");
    await user.type(screen.getByLabelText("Email"), "chilan@example.com");
    await user.type(screen.getByLabelText("Mật khẩu"), "Password123!");
    await user.click(screen.getByRole("button", { name: /Tạo tài khoản miễn phí/i }));

    await waitFor(() => {
      expect(screen.getByText("Màn hình kết nối KiotViet")).toBeInTheDocument();
    });
  });

  it("ConnectKiotVietPage completes 3-step discover -> branch select -> 12-month sync -> /app", async () => {
    let meState = makeMe({ active_upload_id: null, is_demo_mode: false });
    const discoverBodies: unknown[] = [];
    const configBodies: unknown[] = [];
    const runUrls: string[] = [];

    const discoverResponse: PosSyncDiscoverResponse = {
      ok: true,
      retailer_name: "taphoanguyennguyen",
      product_count: 38,
      branches: [
        { id: 181055, name: "Chi nhánh trung tâm", is_active: true },
        { id: 181056, name: "Chi nhánh 2", is_active: true },
      ],
      suppliers: [
        { id: 566371, code: "NCC0002", name: "Công ty Hoàng Gia" },
      ],
      default_branch_id: 181055,
      message: "Kết nối thành công.",
    };

    const runResponse: PosSyncRunResponse = {
      ok: true,
      provider: "kiotviet",
      mode: "live",
      upload_id: 501,
      ready_skus_count: 18,
      synced_at: "2026-11-24T02:42:00Z",
      message: "Đã đồng bộ xong 18 mặt hàng từ KiotViet.",
      diagnostics: {
        sync_mode: "full_12m",
        branch_name: "Chi nhánh 2",
        total_catalog_skus: 38,
        synced_skus: 18,
        skipped_missing_cost_count: 12,
        skipped_unsold_count: 8,
        skipped_incomplete_invoice_lines: 0,
        cancelled_invoices_excluded: 2,
        complete_months_count: 8,
        ml_available: true,
        skipped_missing_cost_skus: [],
        skipped_unsold_skus: [],
      },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(meState, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/discover" && init?.method === "POST") {
        discoverBodies.push(init.body ? JSON.parse(String(init.body)) : null);
        return jsonResponse(discoverResponse, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/config" && init?.method === "PUT") {
        configBodies.push(init.body ? JSON.parse(String(init.body)) : null);
        return jsonResponse({ ok: true }, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/run" && init?.method === "POST") {
        runUrls.push(`${parsed.pathname}${parsed.search}`);
        meState = makeMe({
          active_upload_id: 501,
          is_demo_mode: false,
          pos_sync_summary: {
            connected: true,
            retailer_name: "taphoanguyennguyen",
            branch_name: "Chi nhánh 2",
            last_synced_at: "2026-11-24T02:42:00Z",
            last_sync_status: "success",
          },
        });
        return jsonResponse(runResponse, 200);
      }
      if (parsed.pathname === "/api/v1/dashboard/summary") {
        return jsonResponse(makeDashboardSummary(false), 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/connect"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Step 1 visible with simplified non-technical labels, security note & visual guide modal
    await waitFor(() => {
      expect(screen.getByLabelText("Tên gian hàng KiotViet")).toBeInTheDocument();
    });
    expect(screen.getByLabelText("Tên gian hàng KiotViet")).toHaveAttribute("autocomplete", "off");
    expect(screen.getByText(/\.kiotviet\.vn/i)).toBeInTheDocument();
    expect(screen.getByText("Kết nối gian hàng")).toBeInTheDocument();
    expect(screen.getByText(/Thông tin kết nối được mã hóa khi lưu/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Xem thử với dữ liệu mẫu trước/i })
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Xem hướng dẫn từng bước/i })
    ).toBeInTheDocument();

    const user = userEvent.setup();
    // Open & close the 4-step visual KiotViet API guide modal cleanly
    await user.click(screen.getByRole("button", { name: /Xem hướng dẫn bằng hình ảnh/i }));
    expect(
      screen.getByRole("dialog", { name: /Hướng dẫn lấy thông tin kết nối KiotViet/i })
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Đóng hướng dẫn kết nối KiotViet/i }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Tên gian hàng KiotViet"), "taphoanguyennguyen");
    await user.type(screen.getByLabelText("Client ID"), "client-id-123");
    await user.type(screen.getByLabelText("Mã bảo mật"), "secret-xyz-456");

    // Toggle secret visibility
    const secretInput = screen.getByLabelText("Mã bảo mật") as HTMLInputElement;
    expect(secretInput.type).toBe("password");
    await user.click(screen.getByRole("button", { name: /Hiện mã bảo mật/i }));
    expect(secretInput.type).toBe("text");

    await user.click(screen.getByRole("button", { name: /Kiểm tra kết nối/i }));

    // Step 2: verified store card (3 stats), branch dropdown, NO Demo banner on Step 2
    await waitFor(() => {
      expect(screen.getByLabelText(/Chi nhánh cần quản lý/i)).toBeInTheDocument();
    });
    expect(
      screen.queryByRole("button", { name: /Xem thử với dữ liệu mẫu trước/i })
    ).not.toBeInTheDocument();
    expect(discoverBodies).toEqual([
      {
        retailer_name: "taphoanguyennguyen",
        client_id: "client-id-123",
        client_secret: "secret-xyz-456",
      },
    ]);
    expect(screen.getByText("38")).toBeInTheDocument();
    expect(screen.getByText("Hàng hóa")).toBeInTheDocument();

    const branchSelect = screen.getByLabelText(/Chi nhánh cần quản lý/i) as HTMLSelectElement;
    expect(branchSelect.value).toBe("181055");
    await user.selectOptions(branchSelect, "181056");
    expect(branchSelect.value).toBe("181056");

    const autoSyncCheckbox = screen.getByRole("checkbox", {
      name: /Tự động đồng bộ mỗi ngày/i,
    }) as HTMLInputElement;
    expect(autoSyncCheckbox.checked).toBe(true);
    const syncHourSelect = screen.getByLabelText(
      /Khung giờ đồng bộ hằng đêm/i
    ) as HTMLSelectElement;
    expect(syncHourSelect.value).toBe("22");

    // Proceed to Step 3: save config + 12-month backfill sync -> First Value Moment summary -> /app
    await user.click(screen.getByRole("button", { name: /Bắt đầu đồng bộ dữ liệu/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Cửa hàng đã sẵn sàng" })).toBeInTheDocument();
    });
    expect(screen.getByText("18")).toBeInTheDocument();
    expect(screen.getByText("8 tháng")).toBeInTheDocument();
    expect(screen.getByText(/12 mặt hàng cần bổ sung giá vốn/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Xem kết quả phân tích/i }));

    await waitFor(
      () => {
        expect(screen.getByRole("heading", { name: "Tổng quan cửa hàng" })).toBeInTheDocument();
      },
      { timeout: 3000 }
    );

    expect(configBodies).toEqual([
      {
        provider: "kiotviet",
        retailer_name: "taphoanguyennguyen",
        client_id: "client-id-123",
        client_secret: "secret-xyz-456",
        use_test_mode: false,
        auto_sync_enabled: true,
        sync_hour_vn: 22,
        branch_id: 181056,
        branch_name: "Chi nhánh 2",
      },
    ]);
    expect(runUrls).toEqual(["/api/v1/pos-sync/run?full_backfill=true"]);
  });

  it("ConnectKiotVietPage hides demo mock mode and opens step-by-step KiotViet guide from Step 1 footer", async () => {
    const meState = makeMe({ active_upload_id: null, is_demo_mode: false });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(meState, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/connect"]}>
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
        screen.getByRole("button", { name: /Xem hướng dẫn từng bước/i })
      ).toBeInTheDocument();
    });
    expect(screen.queryByText(/dữ liệu mẫu/i)).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Xem hướng dẫn từng bước/i }));
    expect(
      screen.getByRole("dialog", { name: /Hướng dẫn lấy thông tin kết nối KiotViet/i })
    ).toBeInTheDocument();
  });

  it("AppShell renders Connect KiotViet pill in Demo mode and Quick Sync button when connected live", async () => {
    // 1. Demo / unconnected mode
    let meState = makeMe({
      active_upload_id: 777,
      is_demo_mode: true,
      pos_sync_summary: {
        connected: false,
        retailer_name: "",
        branch_name: "",
        last_synced_at: null,
        last_sync_status: null,
      },
    });
    let syncCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(meState, 200);
      }
      if (parsed.pathname === "/api/v1/pos-sync/run" && init?.method === "POST") {
        syncCalls += 1;
        meState = makeMe({
          active_upload_id: 801,
          is_demo_mode: false,
          pos_sync_summary: {
            connected: true,
            retailer_name: "taphoanguyennguyen",
            branch_name: "Chi nhánh trung tâm",
            last_synced_at: "2026-11-24T03:15:00Z",
            last_sync_status: "success",
          },
        });
        return jsonResponse(
          {
            ok: true,
            provider: "kiotviet",
            mode: "live",
            upload_id: 801,
            ready_skus_count: 20,
            synced_at: "2026-11-24T03:15:00Z",
            message: "Đã cập nhật tồn kho & hóa đơn mới nhất từ KiotViet.",
          },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient1 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = render(
      <QueryClientProvider client={queryClient1}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route index element={<div>Nội dung mẫu</div>} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Nội dung mẫu")).toBeInTheDocument();
    });
    const connectLink = screen.getByRole("link", { name: /^Kết nối KiotViet$/i });
    expect(connectLink).toHaveAttribute("href", "/app/connect");
    unmount();

    // 2. Live connected owner mode -> clickable [KiotViet · HH:MM] Quick Sync button
    meState = makeMe({
      active_upload_id: 800,
      is_demo_mode: false,
      pos_sync_summary: {
        connected: true,
        retailer_name: "taphoanguyennguyen",
        branch_name: "Chi nhánh trung tâm",
        last_synced_at: makeSameDayVnIso("02:42:00Z"),
        last_sync_status: "success",
      },
    });

    const queryClient2 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(queryClient2, "invalidateQueries");

    render(
      <QueryClientProvider client={queryClient2}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app" element={<AppShell />}>
                    <Route index element={<div>Nội dung thật</div>} />
                  </Route>
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /KiotViet · 09:42/i })
      ).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /KiotViet · 09:42/i }));

    await waitFor(() => {
      expect(syncCalls).toBe(1);
    });
    await waitFor(() => {
      expect(
        screen.getByText(/Đã cập nhật tồn kho & hóa đơn mới nhất từ KiotViet/i)
      ).toBeInTheDocument();
    });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["dashboard-summary"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["inventory"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["forecast"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["orders-optimize"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["orders-list"] });
    expect(invalidateSpy).toHaveBeenCalledWith({ queryKey: ["pos-sync-config"] });

    // Dismiss toast cleanly
    await user.click(screen.getByRole("button", { name: /Đóng thông báo/i }));
    expect(
      screen.queryByText(/Đã cập nhật tồn kho & hóa đơn mới nhất từ KiotViet/i)
    ).not.toBeInTheDocument();
  });

  it("AppShell renders read-only KiotViet status pill for staff users instead of clickable sync button", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(
          makeMe({
            role: "staff",
            active_upload_id: 800,
            is_demo_mode: false,
            pos_sync_summary: {
              connected: true,
              retailer_name: "taphoanguyennguyen",
              branch_name: "Chi nhánh trung tâm",
              last_synced_at: makeSameDayVnIso("02:42:00Z"),
              last_sync_status: "success",
            },
          }),
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route index element={<div>Màn hình nhân viên</div>} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Màn hình nhân viên")).toBeInTheDocument();
    });
    expect(screen.getByText(/KiotViet · 09:42/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /KiotViet · 09:42/i })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Đồng bộ nhanh KiotViet/i })
    ).not.toBeInTheDocument();
  });

  it("ConnectKiotVietPage allows returning from Step 2 to Step 1 preserving inputs and restricts staff users", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(makeMe({ active_upload_id: null, is_demo_mode: false }), 200);
      }
      if (url.endsWith("/api/v1/pos-sync/discover") && init?.method === "POST") {
        return jsonResponse(
          {
            ok: true,
            retailer_name: "taphoacolan",
            product_count: 12,
            branches: [{ id: 101, name: "Chi nhánh chính", is_active: true }],
            suppliers: [],
            default_branch_id: 101,
            message: "OK",
          } satisfies PosSyncDiscoverResponse,
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { unmount } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app/connect"]}>
          <AuthProvider>
            <ConnectKiotVietPage />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Tên gian hàng KiotViet")).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Tên gian hàng KiotViet"), "taphoacolan");
    await user.type(screen.getByLabelText("Client ID"), "cid-999");
    await user.type(screen.getByLabelText("Mã bảo mật"), "sec-999");
    await user.click(screen.getByRole("button", { name: /Kiểm tra kết nối/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Quay lại/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Quay lại/i }));
    await waitFor(() => {
      expect(screen.getByLabelText("Tên gian hàng KiotViet")).toHaveValue("taphoacolan");
    });
    expect(screen.getByLabelText("Client ID")).toHaveValue("cid-999");
    expect(screen.getByLabelText("Mã bảo mật")).toHaveValue("sec-999");
    unmount();

    // Staff user visiting /app/connect sees owner-only message
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/v1/auth/me")) {
          return jsonResponse(makeMe({ role: "staff" }), 200);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/connect"]}>
          <AuthProvider>
            <ConnectKiotVietPage />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByText(/Chỉ chủ cửa hàng mới thay đổi được nguồn dữ liệu/i)
      ).toBeInTheDocument();
    });
  });

  it("AppShell shows 'Đồng bộ KiotViet' when connected without last_synced_at and surfaces sync error toast", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(
          makeMe({
            active_upload_id: 800,
            is_demo_mode: false,
            pos_sync_summary: {
              connected: true,
              retailer_name: "taphoanguyennguyen",
              branch_name: "Chi nhánh trung tâm",
              last_synced_at: null,
              last_sync_status: null,
            },
          }),
          200
        );
      }
      if (url.endsWith("/api/v1/pos-sync/run") && init?.method === "POST") {
        return jsonResponse({ detail: "KiotViet tạm quá tải, vui lòng thử lại sau." }, 502);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app" element={<AppShell />}>
                    <Route index element={<div>Nội dung cửa hàng</div>} />
                  </Route>
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Đồng bộ KiotViet/i })).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Đồng bộ KiotViet/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "KiotViet tạm quá tải, vui lòng thử lại sau."
      );
    });
  });

  it("PosSyncPanel leaves retailer input empty when disconnected instead of prefilling Vietnamese store.name", async () => {
    const emptyConfig: PosSyncConfigOut = {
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

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url.endsWith("/api/v1/auth/me")) {
          return jsonResponse(makeMe(), 200);
        }
        if (url.endsWith("/api/v1/pos-sync/config")) {
          return jsonResponse(emptyConfig, 200);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AuthProvider>
            <NotificationProvider>
              <PosSyncPanel />
            </NotificationProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const retailerInput = await screen.findByLabelText("Tên gian hàng KiotViet");
    expect(retailerInput).toHaveValue("");
  });
});
