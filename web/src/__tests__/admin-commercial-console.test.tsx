import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { AiUsageAndAuditPanel } from "../components/AiUsageAndAuditPanel";
import { AppShell } from "../components/AppShell";
import { PaywallModal } from "../components/PaywallModal";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { NotificationProvider } from "../lib/notifications";
import { WorkspaceProvider } from "../lib/workspace";
import { AccountPage } from "../pages/AccountPage";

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

describe("Commercial Admin Console & Customer VIP Experience", () => {
  it("Customer UI renders Gói VIP badge in AppShell, Vĩnh viễn in AccountPage, and Không giới hạn in AiUsageAndAuditPanel", async () => {
    const vipMe: AuthMeResponse = {
      user: {
        id: 7,
        identifier: "vip@example.com",
        full_name: "Chị Hoa VIP",
        role: "owner",
        created_at: "2026-11-20T08:00:00Z",
      },
      store: {
        id: 12,
        owner_id: 7,
        name: "Tạp hóa Hoa VIP",
        business_type: "grocery",
        pos_source: "kiotviet",
        default_budget_vnd: 6000000,
        default_horizon_days: 7,
        column_mappings_json: {},
        ai_cloud_enabled: true,
        ai_mask_cost: false,
        active_upload_id: 50,
        is_demo_mode: false,
        created_at: "2026-11-20T08:00:00Z",
        pos_sync_summary: {
          connected: true,
          retailer_name: "taphoahoavip",
          branch_name: "Chi nhánh trung tâm",
          last_synced_at: null,
          last_sync_status: null,
        },
      },
      subscription: {
        id: 12,
        store_id: 12,
        plan_code: "vip",
        status: "active",
        is_lifetime: true,
        custom_ai_quota_monthly: null,
        admin_note: "Đối tác VIP",
        trial_ends_at: null,
        current_period_end: null,
        upgrade_request_note: null,
        upgrade_requested_at: null,
        updated_at: "2026-11-25T01:00:00Z",
        days_remaining: 0,
      },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        if (parsed.pathname === "/api/v1/auth/me") {
          return jsonResponse(vipMe, 200);
        }
        if (parsed.pathname === "/api/v1/subscription") {
          return jsonResponse(vipMe.subscription, 200);
        }
        if (parsed.pathname === "/api/v1/subscription/payments") {
          return jsonResponse([], 200);
        }
        if (parsed.pathname === "/api/v1/pos-sync/config") {
          return jsonResponse(
            {
              provider: "kiotviet",
              retailer_name: "taphoahoavip",
              has_credentials: true,
              credential_hint: "cid•••",
              use_test_mode: false,
              auto_sync_enabled: true,
              sync_hour_vn: 22,
              branch_id: 1,
              branch_name: "Chi nhánh trung tâm",
              branches: [],
              suppliers: [],
              last_sync_diagnostics: null,
              last_synced_at: null,
              last_sync_status: null,
              last_sync_message: null,
            },
            200
          );
        }
        if (parsed.pathname === "/api/v1/copilot/usage") {
          return jsonResponse(
            {
              month: "2026-11",
              used_this_month: 42,
              monthly_limit: 0,
              remaining: 0,
              is_unlimited: true,
              internal_calls: 10,
              cloud_llm_calls: 32,
              blocked_count: 0,
              estimated_tokens: 12000,
              plan_code: "vip",
              period_end: "2026-12-01T00:00:00Z",
              quota_rule_note: "Không giới hạn lượt hỏi Trợ lý AI.",
              llm_configured: true,
              llm_model_label: "Cloudflare Workers AI",
            },
            200
          );
        }
        if (parsed.pathname === "/api/v1/copilot/audit-logs") {
          return jsonResponse([], 200);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/account?section=billing"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app" element={<AppShell />}>
                    <Route path="account" element={<AccountPage />} />
                  </Route>
                </Routes>
                <AiUsageAndAuditPanel />
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getAllByText("Gói VIP").length).toBeGreaterThanOrEqual(2);
    });
    expect(screen.getAllByText(/Vĩnh viễn/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Không giới hạn/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByRole("button", { name: /Xem gói cước & nâng cấp/i })).not.toBeInTheDocument();
  });

  it("AdminPage provides full commercial 4-tab workflow: VIP/plan/quota/revoke/delete, Users CRUD, Transactions, and Ops/Audit Log", async () => {
    const ADMIN_ME: AuthMeResponse = {
      user: {
        id: 99,
        identifier: "admin@retailpilot.vn",
        full_name: "Quản trị hệ thống",
        role: "admin",
        created_at: "2026-11-20T08:00:00Z",
      },
      store: null,
      subscription: null,
    };

    const storesState = [
      {
        store_id: 10,
        store_name: "Tạp hóa Cô Lan",
        owner_id: 1,
        owner_name: "Nguyễn Thị Lan",
        owner_identifier: "colan@example.com",
        owner_is_active: true,
        pos_source: "kiotviet",
        plan_code: "trial",
        subscription_status: "trialing",
        is_lifetime: false,
        days_remaining: 10,
        custom_ai_quota_monthly: null as number | null,
        effective_ai_quota: 100,
        admin_note: null as string | null,
        upgrade_request_note: "Đã chuyển 199k MB Bank",
        upgrade_requested_at: "2026-11-24T10:00:00Z",
        orders_count: 3,
        ai_calls_this_month: 15,
        created_at: "2026-11-20T08:00:00Z",
      },
      {
        store_id: 11,
        store_name: "Siêu thị Mini Hùng",
        owner_id: 2,
        owner_name: "Anh Hùng",
        owner_identifier: "hung@example.com",
        owner_is_active: true,
        pos_source: "kiotviet",
        plan_code: "starter_yearly",
        subscription_status: "active",
        is_lifetime: false,
        days_remaining: 320,
        custom_ai_quota_monthly: null as number | null,
        effective_ai_quota: 1000,
        admin_note: null as string | null,
        upgrade_request_note: null,
        upgrade_requested_at: null,
        orders_count: 12,
        ai_calls_this_month: 88,
        created_at: "2026-11-10T08:00:00Z",
      },
    ];

    const usersState = [
      {
        id: 99,
        identifier: "admin@retailpilot.vn",
        full_name: "Quản trị hệ thống",
        role: "admin",
        is_active: true,
        store_id: null as number | null,
        store_name: null as string | null,
        plan_code: null as string | null,
        subscription_status: null as string | null,
        is_lifetime: false,
        created_at: "2026-11-01T08:00:00Z",
      },
      {
        id: 1,
        identifier: "colan@example.com",
        full_name: "Nguyễn Thị Lan",
        role: "owner",
        is_active: true,
        store_id: 10,
        store_name: "Tạp hóa Cô Lan",
        plan_code: "trial",
        subscription_status: "trialing",
        is_lifetime: false,
        created_at: "2026-11-20T08:00:00Z",
      },
    ];

    const auditLogs = [
      {
        id: 1,
        actor_user_id: 99,
        actor_identifier: "admin@retailpilot.vn",
        action: "subscription.vip_grant",
        target_type: "store",
        target_id: 10,
        target_label: "#10 · Tạp hóa Cô Lan",
        details_json: { plan_code: "vip", is_lifetime: true },
        created_at: "2026-11-25T01:00:00Z",
      },
    ];

    const activateBodies: unknown[] = [];
    const revokeBodies: unknown[] = [];
    const createdUserBodies: unknown[] = [];
    let cloudflareChecked = false;
    let scheduledPosTriggered = false;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        if (parsed.pathname === "/api/v1/auth/me") {
          return jsonResponse(ADMIN_ME, 200);
        }
        if (parsed.pathname === "/api/v1/admin/overview") {
          return jsonResponse({
            total_stores: storesState.length,
            trialing_stores: storesState.filter((s) => s.subscription_status === "trialing").length,
            active_paid_stores: storesState.filter((s) => s.subscription_status === "active").length,
            vip_stores: storesState.filter((s) => s.plan_code === "vip" && s.subscription_status === "active").length,
            expired_stores: storesState.filter((s) => s.subscription_status === "expired").length,
            pending_upgrade_requests: storesState.filter((s) => Boolean(s.upgrade_request_note)).length,
            total_users: usersState.length,
            total_revenue_vnd: 1990000,
            revenue_this_month_vnd: 1990000,
            total_ai_calls_this_month: 103,
            blocked_ai_calls_this_month: 2,
            services: {
              database: "SQLite (Chế độ cục bộ)",
              storage: "Ổ đĩa cục bộ (Chế độ test)",
              email: "Console nội bộ (Chế độ test)",
              payment_webhook: "SEPAY (Chế độ test nội bộ)",
              llm: "Cloudflare Workers AI",
              pos_scheduler: "Đang bật tự động mỗi đêm",
              cloudflare_edge: "Workers + KV",
              public_tunnel: "https://retailpilot.vn",
            },
            stores: storesState,
            recent_transactions: [],
          });
        }
        if (parsed.pathname === "/api/v1/admin/subscriptions/10/activate" && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          activateBodies.push(body);
          storesState[0].plan_code = String(body.plan_code || "vip");
          storesState[0].subscription_status = "active";
          storesState[0].is_lifetime = Boolean(body.is_lifetime ?? body.plan_code === "vip");
          storesState[0].effective_ai_quota = storesState[0].plan_code === "vip" ? 0 : 1000;
          storesState[0].upgrade_request_note = null;
          return jsonResponse({
            id: 10,
            store_id: 10,
            plan_code: storesState[0].plan_code,
            status: "active",
            is_lifetime: storesState[0].is_lifetime,
            days_remaining: 0,
            trial_ends_at: null,
            current_period_end: null,
            upgrade_request_note: null,
            upgrade_requested_at: null,
            updated_at: "2026-11-25T01:05:00Z",
          });
        }
        if (parsed.pathname === "/api/v1/admin/subscriptions/10/revoke" && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          revokeBodies.push(body);
          storesState[0].plan_code = "trial";
          storesState[0].subscription_status = body.target === "trial" ? "trialing" : "expired";
          storesState[0].is_lifetime = false;
          storesState[0].effective_ai_quota = 100;
          return jsonResponse({
            id: 10,
            store_id: 10,
            plan_code: "trial",
            status: storesState[0].subscription_status,
            is_lifetime: false,
            days_remaining: 0,
            trial_ends_at: null,
            current_period_end: null,
            upgrade_request_note: null,
            upgrade_requested_at: null,
            updated_at: "2026-11-25T01:06:00Z",
          });
        }
        if (parsed.pathname === "/api/v1/admin/users" && (!init?.method || init.method === "GET")) {
          return jsonResponse({ total: usersState.length, users: usersState });
        }
        if (parsed.pathname === "/api/v1/admin/users" && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          createdUserBodies.push(body);
          const created = {
            id: 200,
            identifier: String(body.identifier),
            full_name: String(body.full_name),
            role: String(body.role || "owner"),
            is_active: true,
            store_id: 30,
            store_name: String(body.store_name || "Cửa hàng của bạn"),
            plan_code: String(body.initial_plan_code || "trial"),
            subscription_status: body.initial_plan_code === "vip" ? "active" : "trialing",
            is_lifetime: body.initial_plan_code === "vip",
            created_at: "2026-11-25T01:10:00Z",
          };
          usersState.push(created);
          return jsonResponse(created, 201);
        }
        if (parsed.pathname === "/api/v1/admin/transactions") {
          return jsonResponse({
            total: 1,
            total_revenue_vnd: 1990000,
            revenue_this_month_vnd: 1990000,
            transactions: [
              {
                id: 501,
                store_id: 11,
                store_name: "Siêu thị Mini Hùng",
                provider: "sepay",
                external_tx_id: "TX-998877",
                amount_vnd: 1990000,
                transfer_content: "RETAILPILOT hung@example.com",
                plan_code: "starter_yearly",
                status: "applied",
                created_at: "2026-11-22T09:00:00Z",
              },
            ],
          });
        }
        if (parsed.pathname === "/api/v1/admin/audit-logs") {
          return jsonResponse({ total: auditLogs.length, logs: auditLogs });
        }
        if (parsed.pathname === "/api/v1/admin/cloudflare/health") {
          cloudflareChecked = true;
          return jsonResponse({
            configured: true,
            ok: true,
            edge_url: "https://edge.retailpilot.vn",
            services: { r2: "ok", kv: "ok" },
          });
        }
        if (parsed.pathname === "/api/v1/admin/pos-sync/run-scheduled" && init?.method === "POST") {
          scheduledPosTriggered = true;
          return jsonResponse({ checked: 2, synced: 1, failed: 0 });
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/admin"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText(/Tạp hóa Cô Lan/)).toBeInTheDocument();
      expect(screen.getByText(/Siêu thị Mini Hùng/)).toBeInTheDocument();
    });

    // Search filters store list cleanly
    const searchInput = screen.getByPlaceholderText(/Tìm theo tên cửa hàng, email/i);
    await user.type(searchInput, "Cô Lan");
    expect(screen.getByText(/Tạp hóa Cô Lan/)).toBeInTheDocument();
    expect(screen.queryByText(/Siêu thị Mini Hùng/)).not.toBeInTheDocument();
    await user.clear(searchInput);

    // Quick-grant VIP on store #10 via Plan/VIP management modal
    const lanCard = screen.getByText(/#10 · Tạp hóa Cô Lan/).closest("article")!;
    await user.click(within(lanCard).getByRole("button", { name: /Bật VIP/i }));
    await waitFor(() => {
      expect(activateBodies).toHaveLength(1);
    });
    expect(activateBodies[0]).toMatchObject({ plan_code: "vip", is_lifetime: true });

    // Open "Quản lý gói & AI" modal and revoke to expired
    await user.click(within(lanCard).getByRole("button", { name: /Gói & AI/i }));
    const planDialog = await screen.findByRole("dialog", { name: /Quản lý gói & hạn mức AI/i });
    await user.click(within(planDialog).getByRole("button", { name: /Thu hồi gói/i }));
    await waitFor(() => {
      expect(revokeBodies).toHaveLength(1);
    });

    // Switch to Users tab -> create new VIP owner
    await user.click(screen.getByRole("tab", { name: /Người dùng/i }));
    await waitFor(() => {
      expect(screen.getByText("colan@example.com")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /Tạo tài khoản/i }));
    const createDialog = await screen.findByRole("dialog", { name: /Tạo tài khoản mới/i });
    await user.type(within(createDialog).getByLabelText(/Họ và tên/i), "Chị Phương");
    await user.type(within(createDialog).getByLabelText(/Email đăng nhập/i), "phuong@example.com");
    await user.type(within(createDialog).getByLabelText(/Mật khẩu/i), "Password123!");
    await user.selectOptions(within(createDialog).getByLabelText(/Gói khởi tạo/i), "vip");
    await user.click(within(createDialog).getByRole("button", { name: /Tạo ngay/i }));
    await waitFor(() => {
      expect(createdUserBodies).toHaveLength(1);
    });
    expect(createdUserBodies[0]).toMatchObject({
      identifier: "phuong@example.com",
      initial_plan_code: "vip",
    });

    // Switch to Transactions tab
    await user.click(screen.getByRole("tab", { name: /Giao dịch/i }));
    await waitFor(() => {
      expect(screen.getByText("TX-998877")).toBeInTheDocument();
    });

    // Switch to Ops & Audit Log tab -> trigger Cloudflare Health & Scheduled POS Sync
    await user.click(screen.getByRole("tab", { name: /Vận hành & Nhật ký/i }));
    await waitFor(() => {
      expect(screen.getByText("subscription.vip_grant")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /Kiểm tra Cloudflare Edge/i }));
    await waitFor(() => {
      expect(cloudflareChecked).toBe(true);
    });
    await user.click(screen.getByRole("button", { name: /Chạy đồng bộ POS ngay/i }));
    await waitFor(() => {
      expect(scheduledPosTriggered).toBe(true);
    });
  });

  it("PaywallModal renders offline EMVCo VietQR SVG image and refreshes QR when switching plan", async () => {
    const monthlySvg = "data:image/svg+xml;base64,PHN2Zz5NT05USExZPC9zdmc+";
    const yearlySvg = "data:image/svg+xml;base64,PHN2Zz5ZRUFSDFk8L3N2Zz4=";
    const requestedPlans: string[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        if (parsed.pathname === "/api/v1/auth/me") {
          return jsonResponse({
            user: {
              id: 15,
              identifier: "khach@example.com",
              full_name: "Chị Minh",
              role: "owner",
              created_at: "2026-11-20T08:00:00Z",
            },
            store: {
              id: 22,
              owner_id: 15,
              name: "Tạp hóa Minh",
              business_type: "grocery",
              pos_source: "kiotviet",
              default_budget_vnd: 5000000,
              default_horizon_days: 7,
              column_mappings_json: {},
              ai_cloud_enabled: false,
              ai_mask_cost: true,
              active_upload_id: null,
              is_demo_mode: false,
              created_at: "2026-11-20T08:00:00Z",
            },
            subscription: {
              id: 22,
              store_id: 22,
              plan_code: "trial",
              status: "trialing",
              days_remaining: 10,
              trial_ends_at: "2026-12-05T00:00:00Z",
              current_period_end: null,
              upgrade_request_note: null,
              upgrade_requested_at: null,
              updated_at: "2026-11-20T08:00:00Z",
            },
          });
        }
        if (parsed.pathname === "/api/v1/pricing") {
          return jsonResponse({
            currency: "VND",
            trial_days: 14,
            plans: [
              {
                plan_code: "starter_monthly",
                name: "Gói Tháng",
                price_vnd: 199000,
                billing_cycle: "monthly",
                savings_pct: 0,
                features: ["1.000 lượt AI"],
              },
              {
                plan_code: "starter_yearly",
                name: "Gói Năm",
                price_vnd: 1990000,
                billing_cycle: "yearly",
                savings_pct: 17,
                features: ["Tiết kiệm 17%"],
              },
            ],
            vietqr: {
              bank_name: "MB Bank",
              account_no: "0399998888",
              account_name: "RETAILPILOT AI",
              transfer_syntax: "RETAILPILOT <SĐT hoặc Email>",
            },
          });
        }
        if (parsed.pathname === "/api/v1/subscription/vietqr") {
          const planCode = parsed.searchParams.get("plan_code") || "starter_monthly";
          requestedPlans.push(planCode);
          const isYearly = planCode === "starter_yearly";
          return jsonResponse({
            plan_code: planCode,
            plan_name: isYearly ? "Gói Năm" : "Gói Tháng",
            amount_vnd: isYearly ? 1990000 : 199000,
            bank_name: "MB Bank",
            bank_bin: "970422",
            account_no: "0399998888",
            account_name: "RETAILPILOT AI",
            transfer_content: "RETAILPILOT khach@example.com",
            emv_payload: "000201010212...6304ABCD",
            qr_svg_data_uri: isYearly ? yearlySvg : monthlySvg,
          });
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AuthProvider>
            <PaywallModal open={true} onClose={() => {}} />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const qrImg = await screen.findByRole("img", { name: /Mã QR chuyển khoản VietQR/i });
    expect(qrImg).toHaveAttribute("src", monthlySvg);
    expect(requestedPlans).toContain("starter_monthly");

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Gói Năm/i }));
    await waitFor(() => {
      expect(screen.getByRole("img", { name: /Mã QR chuyển khoản VietQR/i })).toHaveAttribute(
        "src",
        yearlySvg
      );
    });
    expect(requestedPlans).toContain("starter_yearly");
  });

  it("AccountPage billing section shows rejection notice with retry button when upgrade request was rejected", async () => {
    const rejectedMe: AuthMeResponse = {
      user: {
        id: 18,
        identifier: "rejected@example.com",
        full_name: "Anh Nam",
        role: "owner",
        created_at: "2026-11-20T08:00:00Z",
      },
      store: {
        id: 25,
        owner_id: 18,
        name: "Tạp hóa Nam",
        business_type: "grocery",
        pos_source: "kiotviet",
        default_budget_vnd: 5000000,
        default_horizon_days: 7,
        column_mappings_json: {},
        ai_cloud_enabled: false,
        ai_mask_cost: true,
        active_upload_id: null,
        is_demo_mode: false,
        created_at: "2026-11-20T08:00:00Z",
      },
      subscription: {
        id: 25,
        store_id: 25,
        plan_code: "trial",
        status: "trialing",
        trial_ends_at: "2026-12-05T00:00:00Z",
        current_period_end: null,
        upgrade_request_note: null,
        upgrade_requested_at: null,
        upgrade_rejected_reason: "Chưa nhận được tiền chuyển khoản",
        upgrade_rejected_at: "2026-11-25T01:30:00Z",
        updated_at: "2026-11-25T01:30:00Z",
        days_remaining: 10,
      },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        if (parsed.pathname === "/api/v1/auth/me") {
          return jsonResponse(rejectedMe, 200);
        }
        if (parsed.pathname === "/api/v1/subscription") {
          return jsonResponse(rejectedMe.subscription, 200);
        }
        if (parsed.pathname === "/api/v1/subscription/payments") {
          return jsonResponse([], 200);
        }
        if (parsed.pathname === "/api/v1/pos-sync/config") {
          return jsonResponse({ detail: "Not found" }, 404);
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/app/account?section=billing"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <NotificationProvider>
                <Routes>
                  <Route path="/app" element={<AppShell />}>
                    <Route path="account" element={<AccountPage />} />
                  </Route>
                </Routes>
              </NotificationProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Chưa nhận được tiền chuyển khoản/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Gửi lại yêu cầu nâng cấp/i })).toBeInTheDocument();
  });

  it("AdminStoresTab supports rejecting a pending upgrade request and configuring payment recording in Plan/AI modal", async () => {
    const ADMIN_ME: AuthMeResponse = {
      user: {
        id: 99,
        identifier: "admin@retailpilot.vn",
        full_name: "Quản trị hệ thống",
        role: "admin",
        created_at: "2026-11-20T08:00:00Z",
      },
      store: null,
      subscription: null,
    };

    const storesState = [
      {
        store_id: 10,
        store_name: "Tạp hóa Cô Lan",
        owner_id: 1,
        owner_name: "Nguyễn Thị Lan",
        owner_identifier: "colan@example.com",
        owner_is_active: true,
        pos_source: "kiotviet",
        plan_code: "trial",
        subscription_status: "trialing",
        is_lifetime: false,
        days_remaining: 10,
        custom_ai_quota_monthly: null as number | null,
        effective_ai_quota: 100,
        admin_note: null as string | null,
        upgrade_request_note: "[starter_monthly] Đã chuyển 199k MB Bank" as string | null,
        upgrade_requested_at: "2026-11-24T10:00:00Z" as string | null,
        orders_count: 3,
        ai_calls_this_month: 15,
        created_at: "2026-11-20T08:00:00Z",
      },
    ];

    const rejectBodies: unknown[] = [];
    const activateBodies: unknown[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
        if (parsed.pathname === "/api/v1/auth/me") {
          return jsonResponse(ADMIN_ME, 200);
        }
        if (parsed.pathname === "/api/v1/admin/overview") {
          return jsonResponse({
            total_stores: storesState.length,
            trialing_stores: 1,
            active_paid_stores: 0,
            vip_stores: 0,
            expired_stores: 0,
            pending_upgrade_requests: storesState.filter((s) => Boolean(s.upgrade_request_note)).length,
            total_users: 2,
            total_revenue_vnd: 0,
            revenue_this_month_vnd: 0,
            total_ai_calls_this_month: 15,
            blocked_ai_calls_this_month: 0,
            services: {
              database: "SQLite (Chế độ cục bộ)",
              storage: "Ổ đĩa cục bộ (Chế độ test)",
              email: "Console nội bộ (Chế độ test)",
              payment_webhook: "SEPAY (Chế độ test nội bộ)",
              llm: "Cloudflare Workers AI",
              pos_scheduler: "Đang bật tự động mỗi đêm",
            },
            stores: storesState,
            recent_transactions: [],
          });
        }
        if (parsed.pathname === "/api/v1/admin/subscriptions/10/reject-upgrade" && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          rejectBodies.push(body);
          storesState[0].upgrade_request_note = null;
          return jsonResponse({
            id: 10,
            store_id: 10,
            plan_code: "trial",
            status: "trialing",
            days_remaining: 10,
            trial_ends_at: "2026-12-05T00:00:00Z",
            current_period_end: null,
            upgrade_request_note: null,
            upgrade_requested_at: null,
            upgrade_rejected_reason: String(body.reason),
            upgrade_rejected_at: "2026-11-25T02:00:00Z",
            updated_at: "2026-11-25T02:00:00Z",
          });
        }
        if (parsed.pathname === "/api/v1/admin/subscriptions/10/activate" && init?.method === "POST") {
          const body = JSON.parse(String(init.body)) as Record<string, unknown>;
          activateBodies.push(body);
          return jsonResponse({
            id: 10,
            store_id: 10,
            plan_code: String(body.plan_code),
            status: "active",
            days_remaining: 30,
            trial_ends_at: null,
            current_period_end: "2026-12-25T00:00:00Z",
            upgrade_request_note: null,
            upgrade_requested_at: null,
            upgrade_rejected_reason: null,
            upgrade_rejected_at: null,
            updated_at: "2026-11-25T02:05:00Z",
          });
        }
        return jsonResponse({ detail: "Not found" }, 404);
      })
    );

    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/admin"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const user = userEvent.setup();
    await waitFor(() => {
      expect(screen.getByText(/Tạp hóa Cô Lan/)).toBeInTheDocument();
    });

    const lanCard = screen.getByText(/#10 · Tạp hóa Cô Lan/).closest("article")!;
    await user.click(within(lanCard).getByRole("button", { name: /Từ chối YC/i }));

    const rejectDialog = await screen.findByRole("dialog", { name: /Từ chối yêu cầu nâng cấp/i });
    await user.click(within(rejectDialog).getByRole("button", { name: /Chưa nhận được tiền chuyển khoản/i }));
    await user.click(within(rejectDialog).getByRole("button", { name: /Xác nhận từ chối/i }));

    await waitFor(() => {
      expect(rejectBodies).toHaveLength(1);
    });
    expect(rejectBodies[0]).toMatchObject({ reason: "Chưa nhận được tiền chuyển khoản" });

    // Open Plan/AI modal -> verify revenue checkbox & custom amount
    await user.click(within(lanCard).getByRole("button", { name: /Gói & AI/i }));
    const planDialog = await screen.findByRole("dialog", { name: /Quản lý gói & hạn mức AI/i });
    const recordCheckbox = within(planDialog).getByLabelText(/Ghi nhận vào doanh thu/i) as HTMLInputElement;
    expect(recordCheckbox.checked).toBe(true);

    const amountInput = within(planDialog).getByLabelText(/Số tiền thu/i) as HTMLInputElement;
    await user.clear(amountInput);
    await user.type(amountInput, "150000");

    // Switching to VIP defaults revenue checkbox to unchecked, switching back to starter_monthly re-checks it
    await user.selectOptions(within(planDialog).getByLabelText(/Chọn gói áp dụng/i), "vip");
    expect(recordCheckbox.checked).toBe(false);
    await user.selectOptions(within(planDialog).getByLabelText(/Chọn gói áp dụng/i), "starter_monthly");
    expect(recordCheckbox.checked).toBe(true);

    await user.clear(within(planDialog).getByLabelText(/Số tiền thu/i));
    await user.type(within(planDialog).getByLabelText(/Số tiền thu/i), "150000");
    await user.click(within(planDialog).getByRole("button", { name: /Áp dụng gói/i }));

    await waitFor(() => {
      expect(activateBodies).toHaveLength(1);
    });
    expect(activateBodies[0]).toMatchObject({
      plan_code: "starter_monthly",
      record_payment: true,
      payment_amount_vnd: 150000,
    });
  });
});
