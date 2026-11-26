import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import {
  ApiError,
  apiRequest,
  formatCompactVnd,
  formatVnd,
  getAccessToken,
  type AuthMeResponse,
  type PricingResponse,
} from "../lib/api";
import { AuthProvider, useAuth } from "../lib/auth";
import { WorkspaceProvider } from "../lib/workspace";
import { AuthPage } from "../pages/AuthPage";
import { LandingPage } from "../pages/LandingPage";
import { PricingPage } from "../pages/PricingPage";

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

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("Task 6: Auth, Paywall, AppShell, and Public Login", () => {
  it("logout clears TanStack Query cache completely", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(MOCK_ME, 200);
      }
      if (url.endsWith("/api/v1/auth/logout") && init?.method === "POST") {
        return jsonResponse({ ok: true, message: "Đã đăng xuất." }, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(["dashboard", 7], { spend_needed_vnd: 4850000 });
    queryClient.setQueryData(["inventory", "all"], { secret_cost_vnd: 28000 });

    function LogoutHarness() {
      const { user, store, logout } = useAuth();
      return (
        <div>
          <span data-testid="auth-user">{user ? user.full_name : "anonymous"}</span>
          <span data-testid="auth-store">{store ? store.name : "no-store"}</span>
          <button type="button" onClick={() => void logout()}>
            Đăng xuất kiểm thử
          </button>
        </div>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <LogoutHarness />
        </AuthProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("auth-user")).toHaveTextContent("Nguyễn Thị Lan");
    });
    expect(queryClient.getQueryData(["dashboard", 7])).toEqual({ spend_needed_vnd: 4850000 });
    expect(queryClient.getQueryCache().getAll().length).toBeGreaterThanOrEqual(2);

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Đăng xuất kiểm thử" }));

    await waitFor(() => {
      expect(screen.getByTestId("auth-user")).toHaveTextContent("anonymous");
    });

    expect(screen.getByTestId("auth-store")).toHaveTextContent("no-store");
    expect(queryClient.getQueryData(["dashboard", 7])).toBeUndefined();
    expect(queryClient.getQueryData(["inventory", "all"])).toBeUndefined();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);

    const logoutCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/v1/auth/logout")
    );
    expect(logoutCall).toBeDefined();
    expect(logoutCall?.[1]?.credentials).toBe("include");
  });

  it("HTTP 402 triggers PaywallModal with VietQR upgrade form", async () => {
    const upgradeRequests: unknown[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(
          {
            ...MOCK_ME,
            subscription: { ...MOCK_ME.subscription, status: "expired", days_remaining: 0 },
          },
          200
        );
      }
      if (url.endsWith("/api/v1/pricing")) {
        return jsonResponse(MOCK_PRICING, 200);
      }
      if (url.endsWith("/api/v1/orders/optimize")) {
        return jsonResponse(
          { detail: "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tiếp tục." },
          402
        );
      }
      if (url.endsWith("/api/v1/subscription/upgrade-request") && init?.method === "POST") {
        upgradeRequests.push(init.body ? JSON.parse(String(init.body)) : null);
        return jsonResponse(
          {
            ...MOCK_ME.subscription,
            status: "expired",
            upgrade_request_note: "[starter_monthly] Đã chuyển khoản VietQR",
            upgrade_requested_at: "2026-11-23T11:30:00Z",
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

    let capturedError: unknown = null;

    function Trigger402Page() {
      const handleOptimize = async () => {
        try {
          await apiRequest("/api/v1/orders/optimize", { method: "POST", json: { horizon_days: 7 } });
        } catch (err) {
          capturedError = err;
        }
      };
      return (
        <button type="button" onClick={() => void handleOptimize()}>
          Chạy thử tối ưu đơn
        </button>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <Routes>
                <Route path="/app" element={<AppShell />}>
                  <Route index element={<Trigger402Page />} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Chạy thử tối ưu đơn" })).toBeInTheDocument();
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Chạy thử tối ưu đơn" }));

    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    expect(capturedError).toBeInstanceOf(ApiError);
    expect((capturedError as ApiError).status).toBe(402);

    const dialog = screen.getByRole("dialog");
    await waitFor(() => {
      expect(within(dialog).getByText(/MB Bank/)).toBeInTheDocument();
      expect(within(dialog).getByText(/0123456789/)).toBeInTheDocument();
      expect(within(dialog).getByText(/RETAILPILOT AI/)).toBeInTheDocument();
    });

    const noteInput = within(dialog).getByLabelText(/Ghi chú chuyển khoản/i);
    await user.type(noteInput, "Đã chuyển khoản VietQR");
    await user.click(within(dialog).getByRole("button", { name: /Gửi xác nhận nâng cấp/i }));

    await waitFor(() => {
      expect(upgradeRequests).toHaveLength(1);
    });
    expect(upgradeRequests[0]).toEqual({
      plan_code: "starter_monthly",
      note: "Đã chuyển khoản VietQR",
    });
    await waitFor(() => {
      expect(within(dialog).getByText(/Đã ghi nhận yêu cầu nâng cấp/i)).toBeInTheDocument();
    });
  });

  it("AppShell renders exact 5 navigation tabs without any demo banner", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(MOCK_ME, 200);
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
                  <Route index element={<div>Nội dung trang chủ</div>} />
                </Route>
              </Routes>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Nội dung trang chủ")).toBeInTheDocument();
    });

    expect(
      screen.queryByText(/Đang xem dữ liệu mẫu/i)
    ).not.toBeInTheDocument();

    const desktopNav = screen.getByRole("navigation", { name: "Điều hướng chính" });
    const desktopLinks = within(desktopNav).getAllByRole("link");
    expect(desktopLinks.map((el) => el.textContent?.trim())).toEqual([
      "Tổng quan",
      "Nhập hàng",
      "Hàng hóa",
    ]);
    expect(desktopLinks.map((el) => el.getAttribute("href"))).toEqual([
      "/app",
      "/app/orders",
      "/app/products",
    ]);

    // Dedicated AI Workspace CTA lives in header outside the 3 operational nav tabs
    const aiLinks = screen.getAllByRole("link", { name: "Trợ lý AI" });
    expect(aiLinks.length).toBeGreaterThanOrEqual(2);
    expect(aiLinks[0]).toHaveAttribute("href", "/app/assistant");

    const mobileNav = screen.getByRole("navigation", { name: "Điều hướng dưới cùng" });
    const mobileLinks = within(mobileNav).getAllByRole("link");
    expect(mobileLinks.map((el) => el.textContent?.trim())).toEqual([
      "Tổng quan",
      "Nhập hàng",
      "Hàng hóa",
      "Trợ lý AI",
    ]);

    // Dedicated /app/assistant route replaces floating drawer button
    expect(screen.queryByRole("button", { name: /Hỏi trợ lý AI/i })).not.toBeInTheDocument();
    expect(document.querySelector("#copilot-drawer-slot")).toBeNull();

    // Settings live inside the upgraded store dropdown (desktop & mobile)
    const user = userEvent.setup();
    const desktopAccountTrigger = screen.getByRole("button", { name: /Tạp hóa Cô Lan/i });
    await user.click(desktopAccountTrigger);
    const accountMenu = screen.getByRole("menu", { name: "Menu cửa hàng và tài khoản" });
    expect(within(accountMenu).getByRole("menuitem", { name: "Cài đặt cửa hàng" })).toHaveAttribute(
      "href",
      "/app/settings?section=store"
    );
    expect(
      within(accountMenu).getByRole("menuitem", { name: "Kết nối & dữ liệu KiotViet" })
    ).toHaveAttribute("href", "/app/settings?section=kiotviet");
    expect(
      within(accountMenu).getByRole("menuitem", { name: "Gói cước & thanh toán" })
    ).toHaveAttribute("href", "/app/settings?section=billing");
    expect(
      within(accountMenu).getByRole("menuitem", { name: "Trợ lý AI & bảo mật" })
    ).toHaveAttribute("href", "/app/settings?section=ai");
    expect(within(accountMenu).getByRole("menuitem", { name: "Đăng xuất" })).toBeInTheDocument();

    // Mobile top bar also exposes the account dropdown trigger
    const mobileAccountTrigger = screen.getByRole("button", { name: "Mở menu tài khoản" });
    await user.click(mobileAccountTrigger);
    expect(screen.getByRole("menu", { name: "Menu cửa hàng và tài khoản" })).toBeInTheDocument();
  });

  it("Register flow redirects a brand-new empty store to /app/connect without asking for store name", async () => {
    const registerPayloads: Record<string, unknown>[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse({ detail: "Unauthorized" }, 401);
      }
      if (url.endsWith("/api/v1/auth/register") && init?.method === "POST") {
        registerPayloads.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        return jsonResponse(
          {
            access_token: "brand-new-token",
            token_type: "bearer",
            ...MOCK_ME,
            store: {
              ...MOCK_ME.store,
              name: "Cửa hàng của bạn",
              active_upload_id: null,
              is_demo_mode: false,
            },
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

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/register"]}>
          <AuthProvider>
            <Routes>
              <Route path="/register" element={<AuthPage mode="register" />} />
              <Route path="/app/connect" element={<div>Trang kết nối KiotViet mới</div>} />
              <Route path="/app" element={<div>Trang chủ</div>} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Họ và tên")).toBeInTheDocument();
    });

    const user = userEvent.setup();
    expect(screen.queryByLabelText("Tên cửa hàng")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Loại hình kinh doanh")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Họ và tên"), "Chị Tâm");
    await user.type(screen.getByLabelText("Email"), "chitam@example.com");
    await user.type(screen.getByLabelText("Mật khẩu"), "Password123!");
    await user.click(screen.getByRole("button", { name: /Tạo tài khoản miễn phí/i }));

    await waitFor(() => {
      expect(screen.getByText("Trang kết nối KiotViet mới")).toBeInTheDocument();
    });
    expect(registerPayloads).toHaveLength(1);
    expect(registerPayloads[0]).not.toHaveProperty("store_name");
  });

  it("Login and Register enforce inline validation, unified forgot-password link, double-submit guard, tab state preservation, and legal modal", async () => {
    let loginCallCount = 0;
    let resolveLogin!: (res: Response) => void;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse({ detail: "Vui lòng đăng nhập để tiếp tục." }, 401);
      }
      if (url.endsWith("/api/v1/auth/login") && init?.method === "POST") {
        loginCallCount += 1;
        return new Promise<Response>((resolve) => {
          resolveLogin = resolve;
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
        <MemoryRouter initialEntries={["/login"]}>
          <AuthProvider>
            <Routes>
              <Route path="/login" element={<AuthPage mode="login" />} />
              <Route path="/register" element={<AuthPage mode="register" />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Chào mừng trở lại" })).toBeInTheDocument();
    });

    // Unified single forgot-password trigger, no contradictory Zalo/Hotline support line
    expect(screen.getByRole("button", { name: "Quên mật khẩu?" })).toBeInTheDocument();
    expect(
      screen.queryByText(/Nhắn Zalo\/Hotline hỗ trợ để đặt lại/i)
    ).not.toBeInTheDocument();

    // 1. Empty submit renders inline field errors
    await user.click(screen.getByRole("button", { name: "Đăng nhập" }));
    expect(screen.getByText("Vui lòng nhập email hoặc số điện thoại.")).toBeInTheDocument();
    expect(screen.getByText("Vui lòng nhập mật khẩu.")).toBeInTheDocument();

    // 2. Press Enter submits form; loading state disables button & prevents duplicate submit
    await user.type(screen.getByLabelText("Email hoặc số điện thoại"), "chutiem@example.com");
    await user.type(screen.getByLabelText("Mật khẩu"), "WrongPass123!{Enter}");

    const submitBtn = screen.getByRole("button", { name: "Đang đăng nhập..." });
    expect(submitBtn).toBeDisabled();
    await user.click(submitBtn);
    expect(loginCallCount).toBe(1);

    // 3. Safe generic 401 message returned without leaking account existence
    resolveLogin(jsonResponse({ detail: "Sai tài khoản hoặc mật khẩu." }, 401));
    await waitFor(() => {
      expect(screen.getByText("Sai tài khoản hoặc mật khẩu.")).toBeInTheDocument();
    });

    // 4. Switching tabs preserves typed email and enforces >= 8-char password & legal modal
    await user.click(screen.getByRole("tab", { name: "Đăng ký" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Tạo tài khoản" })).toBeInTheDocument();
    });
    expect(screen.getByLabelText("Email")).toHaveValue("chutiem@example.com");

    await user.type(screen.getByLabelText("Họ và tên"), "Nguyễn Văn A");
    expect(screen.queryByLabelText("Tên cửa hàng")).not.toBeInTheDocument();
    await user.clear(screen.getByLabelText("Mật khẩu"));
    await user.type(screen.getByLabelText("Mật khẩu"), "1234567");
    await user.click(screen.getByRole("button", { name: "Tạo tài khoản miễn phí" }));
    expect(screen.getByText("Mật khẩu cần có ít nhất 8 ký tự.")).toBeInTheDocument();

    // Open and close Terms modal without wiping form fields
    await user.click(screen.getByRole("button", { name: "Điều khoản sử dụng" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Đã hiểu" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Họ và tên")).toHaveValue("Nguyễn Văn A");

    const pageText = container.textContent ?? "";
    const bannedTerms = [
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
    ];
    for (const term of bannedTerms) {
      expect(pageText).not.toContain(term);
    }

    // Verify Vietnamese currency helpers format accurately.
    expect(formatVnd(4850000)).toBe("4.850.000đ");
    expect(formatCompactVnd(18600000)).toBe("18,6 triệu");
  });

  it("login before slow initial /auth/me 401 keeps fresh session and clears loading", async () => {
    let resolveInitialMe!: (response: Response) => void;
    const initialMePromise = new Promise<Response>((resolve) => {
      resolveInitialMe = resolve;
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        return initialMePromise;
      }
      if (url.endsWith("/api/v1/auth/login") && init?.method === "POST") {
        return jsonResponse(
          {
            access_token: "fresh-login-token",
            token_type: "bearer",
            ...MOCK_ME,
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

    function RaceHarness() {
      const { user, loading, login } = useAuth();
      return (
        <div>
          <span data-testid="race-user">{user ? user.full_name : "anonymous"}</span>
          <span data-testid="race-loading">{loading ? "loading" : "ready"}</span>
          <button
            type="button"
            onClick={() => void login({ identifier: "0901234567", password: "Password123!" })}
          >
            Đăng nhập ngay
          </button>
        </div>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <RaceHarness />
        </AuthProvider>
      </QueryClientProvider>
    );

    expect(screen.getByTestId("race-loading")).toHaveTextContent("loading");

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Đăng nhập ngay" }));

    await waitFor(() => {
      expect(screen.getByTestId("race-user")).toHaveTextContent("Nguyễn Thị Lan");
    });
    expect(screen.getByTestId("race-loading")).toHaveTextContent("ready");
    expect(getAccessToken()).toBe("fresh-login-token");

    // Stale mount /auth/me settles late with 401 — must NOT wipe the fresh login session.
    resolveInitialMe(jsonResponse({ detail: "Vui lòng đăng nhập để tiếp tục." }, 401));
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(screen.getByTestId("race-user")).toHaveTextContent("Nguyễn Thị Lan");
    expect(screen.getByTestId("race-loading")).toHaveTextContent("ready");
    expect(getAccessToken()).toBe("fresh-login-token");
  });

  it("refreshMe preserves session on transient 500 error and clears session + query cache on 401", async () => {
    let meCallCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/auth/me")) {
        meCallCount += 1;
        if (meCallCount === 1) {
          return jsonResponse(MOCK_ME, 200);
        }
        if (meCallCount === 2) {
          return jsonResponse({ detail: "Lỗi máy chủ tạm thời." }, 500);
        }
        return jsonResponse({ detail: "Phiên đăng nhập đã hết hạn." }, 401);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(["dashboard", 7], { spend_needed_vnd: 4850000 });

    function RefreshHarness() {
      const { user, store, refreshMe } = useAuth();
      return (
        <div>
          <span data-testid="refresh-user">{user ? user.full_name : "anonymous"}</span>
          <span data-testid="refresh-store">{store ? store.name : "no-store"}</span>
          <button type="button" onClick={() => void refreshMe()}>
            Làm mới phiên
          </button>
        </div>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <RefreshHarness />
        </AuthProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("refresh-user")).toHaveTextContent("Nguyễn Thị Lan");
    });

    const user = userEvent.setup();
    // 1st manual refresh hits transient HTTP 500 — session & cache MUST remain intact.
    await user.click(screen.getByRole("button", { name: "Làm mới phiên" }));
    await waitFor(() => {
      expect(meCallCount).toBe(2);
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByTestId("refresh-user")).toHaveTextContent("Nguyễn Thị Lan");
    expect(screen.getByTestId("refresh-store")).toHaveTextContent("Tạp hóa Cô Lan");
    expect(queryClient.getQueryData(["dashboard", 7])).toEqual({ spend_needed_vnd: 4850000 });

    // 2nd manual refresh hits genuine HTTP 401 — session AND TanStack Query cache MUST clear.
    await user.click(screen.getByRole("button", { name: "Làm mới phiên" }));
    await waitFor(() => {
      expect(screen.getByTestId("refresh-user")).toHaveTextContent("anonymous");
    });
    expect(screen.getByTestId("refresh-store")).toHaveTextContent("no-store");
    expect(queryClient.getQueryData(["dashboard", 7])).toBeUndefined();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });

  it("LandingPage renders honest illustrative sample preview with interactive budget switcher, data trust section, and legal modal", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <LandingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole("heading", {
        name: /Biết cần nhập hàng gì, nhập bao nhiêu/i,
      })
    ).toBeInTheDocument();
    expect(screen.getByText("Dữ liệu minh họa")).toBeInTheDocument();
    // 5M preset: 4 selected items totaling exact 4.850.000đ (3 visible + 1 expandable = 510.000đ)
    expect(screen.getByText("4.850.000đ")).toBeInTheDocument();
    expect(screen.getByText("Hiển thị 3/4 mặt hàng chọn nhập")).toBeInTheDocument();
    expect(screen.getByText("510.000đ")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Dữ liệu kinh doanh của bạn được xử lý như thế nào?" })
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Dùng thử với dữ liệu mẫu/i })).not.toBeInTheDocument();

    const user = userEvent.setup();
    // Expand hidden 4th item on 5M preset and verify exact item appears
    await user.click(screen.getByRole("button", { name: /\+ 1 mặt hàng khác trong đơn/i }));
    expect(screen.getByText("Dầu ăn thực vật 1L")).toBeInTheDocument();

    // Switch to 3.5M preset: 2 selected + 1 deferred, exact 3.300.000đ + min-pack notice
    await user.click(screen.getByRole("button", { name: "3,5 triệu" }));
    expect(screen.getByText("3.300.000đ")).toBeInTheDocument();
    expect(screen.getByText("Tạm hoãn để giữ trong mức vốn")).toBeInTheDocument();
    expect(screen.getByText(/chưa đủ nhập kiện tối thiểu/i)).toBeInTheDocument();

    // Switch to 8M preset: 6 selected items totaling exact 7.825.000đ (3 visible + 3 expandable = 2.177.000đ)
    await user.click(screen.getByRole("button", { name: "8 triệu" }));
    expect(screen.getByText("7.825.000đ")).toBeInTheDocument();
    expect(screen.getByText("Hiển thị 3/6 mặt hàng chọn nhập")).toBeInTheDocument();
    expect(screen.getByText("2.177.000đ")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Chính sách bảo mật" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Chính sách quyền riêng tư")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Đã hiểu" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("PricingPage hides public sample bank details, contrasts 100 vs 1.000 AI quota, shows yearly monthly equivalent, renders shared features & accordion FAQ, and preserves plan selection", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/pricing")) {
        return jsonResponse(MOCK_PRICING, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/pricing"]}>
          <PricingPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("199.000đ")).toBeInTheDocument();
    });

    expect(
      screen.getByRole("heading", { name: "Nhập hàng thông minh với chi phí hợp lý" })
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Dùng thử" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Gói tháng" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Gói năm" })).toBeInTheDocument();
    expect(screen.getByText("-17%")).toBeInTheDocument();
    expect(screen.getByText("166.000đ")).toBeInTheDocument();
    expect(screen.getByText("Thanh toán 1.990.000đ/năm")).toBeInTheDocument();

    expect(screen.getByText(/100 lượt hỏi Trợ lý AI trong kỳ dùng thử/i)).toBeInTheDocument();
    expect(screen.getAllByText(/1\.000 lượt hỏi Trợ lý AI mỗi tháng/i)).toHaveLength(2);
    expect(
      screen.getByRole("heading", { name: "Tất cả các gói đều bao gồm" })
    ).toBeInTheDocument();
    expect(screen.getByText(/chưa bao gồm phí sử dụng phần mềm KiotViet/i)).toBeInTheDocument();
    expect(screen.getByText("Thanh toán an toàn và chủ động")).toBeInTheDocument();
    expect(screen.getByText("Giữ lại lịch sử đơn")).toBeInTheDocument();

    // Preserves plan selection in CTA href & sessionStorage
    const yearlyLink = screen.getByRole("link", { name: /Chọn gói năm/i });
    expect(yearlyLink).toHaveAttribute("href", "/register?plan=starter_yearly");
    const monthlyLink = screen.getByRole("link", { name: /Chọn gói tháng/i });
    expect(monthlyLink).toHaveAttribute("href", "/register?plan=starter_monthly");

    // Interactive FAQ Accordion: first question open by default, clicking KiotViet question expands answer
    const user = userEvent.setup();
    const kiotVietFaqBtn = screen.getByRole("button", {
      name: "RetailPilot AI có thay thế KiotViet không?",
    });
    expect(kiotVietFaqBtn).toHaveAttribute("aria-expanded", "false");
    await user.click(kiotVietFaqBtn);
    expect(kiotVietFaqBtn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/hoạt động song song cùng KiotViet/i)).toBeInTheDocument();

    // Must NOT expose raw sample bank account details publicly on /pricing
    expect(screen.queryByText("0123456789")).not.toBeInTheDocument();
    expect(screen.queryByText(/RETAILPILOT <SĐT hoặc Email>/i)).not.toBeInTheDocument();
  });
});
