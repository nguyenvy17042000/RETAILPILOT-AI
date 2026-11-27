import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../App";
import { ContextBar } from "../components/copilot/ContextBar";
import type {
  PersistedChatMessageOut,
  PersistedChatSessionOut,
  StoreMemoryOut,
} from "../components/copilot/types";
import type { AuthMeResponse } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import { WorkspaceProvider } from "../lib/workspace";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeAuthMe(options?: {
  role?: "owner" | "staff";
  aiCloudEnabled?: boolean;
  aiMaskCost?: boolean;
}): AuthMeResponse {
  const role = options?.role ?? "owner";
  return {
    user: {
      id: role === "owner" ? 1 : 2,
      identifier: role === "owner" ? "owner@example.com" : "staff@example.com",
      full_name: role === "owner" ? "Chủ Tiệm Lan" : "Nhân Viên Kho",
      role,
      created_at: "2026-11-20T08:00:00Z",
    },
    store: {
      id: 10,
      owner_id: 1,
      name: "Tạp hóa Cô Lan",
      business_type: "grocery",
      pos_source: "kiotviet",
      default_budget_vnd: 6_000_000,
      default_horizon_days: 7,
      column_mappings_json: {},
      ai_cloud_enabled: options?.aiCloudEnabled ?? true,
      ai_mask_cost: options?.aiMaskCost ?? false,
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
}

function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Copilot v3 Task 9 — Dual UI Surface (ContextBar, CopilotDrawer & CopilotPage)", () => {
  it("ContextBar shows Owner-only legacy AI opt-in privacy disclosure popover before confirming; hidden for Staff", async () => {
    const user = userEvent.setup();
    const onEnableFullAi = vi.fn().mockResolvedValue(undefined);

    const { rerender } = render(
      <MemoryRouter>
        <ContextBar
          branchName="Chi nhánh Trung tâm"
          lastSyncedAt="2026-11-24T08:00:00Z"
          horizonDays={7}
          effectiveBudgetVnd={6_000_000}
          aiCloudEnabled={false}
          aiMaskCost={true}
          isOwner={true}
          memoryCount={2}
          onEnableFullAi={onEnableFullAi}
        />
      </MemoryRouter>
    );

    expect(screen.getByText("Chế độ cơ bản")).toBeInTheDocument();
    expect(screen.getByText("2 quy tắc")).toBeInTheDocument();

    const optInBtn = screen.getByRole("button", { name: /Bật Trợ lý AI thông minh/i });
    await user.click(optInBtn);

    const dialog = screen.getByRole("dialog", { name: /Xác nhận bật Trợ lý AI thông minh/i });
    expect(dialog).toHaveTextContent(
      /Cho phép Trợ lý AI đọc số liệu bán hàng và giá nhập để phân tích chi tiết/i
    );
    expect(dialog).toHaveTextContent(/Ẩn giá vốn/i);
    expect(onEnableFullAi).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("button", { name: /Xác nhận bật/i }));
    await waitFor(() => expect(onEnableFullAi).toHaveBeenCalledTimes(1));

    // Staff must NOT see the opt-in chip or memory count pill
    rerender(
      <MemoryRouter>
        <ContextBar
          branchName="Chi nhánh Trung tâm"
          lastSyncedAt="2026-11-24T08:00:00Z"
          horizonDays={7}
          effectiveBudgetVnd={6_000_000}
          aiCloudEnabled={false}
          aiMaskCost={true}
          isOwner={false}
          memoryCount={2}
          onEnableFullAi={onEnableFullAi}
        />
      </MemoryRouter>
    );
    expect(screen.queryByRole("button", { name: /Bật Trợ lý AI thông minh/i })).not.toBeInTheDocument();
    expect(screen.queryByText("2 quy tắc")).not.toBeInTheDocument();
  });

  it("Main navigation opens dedicated /app/copilot directly without a floating drawer, enables Smart AI via PATCH /api/v1/store, and switches sessions in sidebar", async () => {
    const user = userEvent.setup();
    let storeCloudEnabled = false;
    let storeMaskCost = true;
    const patchCalls: Array<Record<string, unknown>> = [];

    const sessions: PersistedChatSessionOut[] = [
      {
        id: 101,
        store_id: 10,
        title: "Phân tích tồn kho tuần này",
        summary_text: null,
        is_pinned: true,
        created_at: "2026-11-24T07:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
      {
        id: 102,
        store_id: 10,
        title: "So sánh sữa tươi và mì gói",
        summary_text: null,
        is_pinned: false,
        created_at: "2026-11-23T07:00:00Z",
        updated_at: "2026-11-23T08:00:00Z",
      },
    ];

    const messagesBySession: Record<number, PersistedChatMessageOut[]> = {
      101: [
        {
          id: 1,
          session_id: 101,
          role: "user",
          content: "Hôm nay ưu tiên nhập gì?",
          intent: "summary",
          tools_used: [],
          highlights: [],
          action: null,
          used_cloud_llm: false,
          security_blocked: false,
          created_at: "2026-11-24T08:00:00Z",
        },
        {
          id: 2,
          session_id: 101,
          role: "assistant",
          content: "Nên ưu tiên Mì Hảo Hảo trước vì sắp hết hàng.",
          intent: "summary",
          tools_used: ["get_inventory_summary"],
          highlights: [],
          action: null,
          used_cloud_llm: false,
          security_blocked: false,
          created_at: "2026-11-24T08:00:05Z",
        },
      ],
      102: [
        {
          id: 3,
          session_id: 102,
          role: "user",
          content: "So sánh sữa và mì gói",
          intent: "summary",
          tools_used: [],
          highlights: [],
          action: null,
          used_cloud_llm: false,
          security_blocked: false,
          created_at: "2026-11-23T08:00:00Z",
        },
        {
          id: 4,
          session_id: 102,
          role: "assistant",
          content: "Mì gói quay vòng nhanh hơn sữa tươi 2 lần.",
          intent: "summary",
          tools_used: ["compare_skus"],
          highlights: [],
          action: null,
          used_cloud_llm: true,
          security_blocked: false,
          created_at: "2026-11-23T08:00:05Z",
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method || "GET").toUpperCase();

      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(
          makeAuthMe({
            role: "owner",
            aiCloudEnabled: storeCloudEnabled,
            aiMaskCost: storeMaskCost,
          })
        );
      }
      if (url.endsWith("/api/v1/store") && method === "PATCH") {
        const body = JSON.parse(String(init?.body || "{}"));
        patchCalls.push(body);
        storeCloudEnabled = Boolean(body.ai_cloud_enabled);
        storeMaskCost = Boolean(body.ai_mask_cost);
        return jsonResponse(
          makeAuthMe({
            role: "owner",
            aiCloudEnabled: storeCloudEnabled,
            aiMaskCost: storeMaskCost,
          }).store
        );
      }
      if (url.endsWith("/api/v1/copilot/sessions") && method === "GET") {
        return jsonResponse(sessions);
      }
      if (url.includes("/api/v1/copilot/sessions/101/messages")) {
        return jsonResponse(messagesBySession[101]);
      }
      if (url.includes("/api/v1/copilot/sessions/102/messages")) {
        return jsonResponse(messagesBySession[102]);
      }
      if (url.endsWith("/api/v1/copilot/memories") && method === "GET") {
        return jsonResponse([]);
      }
      if (url.includes("/api/v1/pos-sync/config")) {
        return jsonResponse({ connected: false });
      }
      if (url.includes("/api/v1/dashboard/summary")) {
        return jsonResponse({
          horizon_days: 7,
          has_data: false,
          kpis: {
            total_skus: 0,
            low_stock_count: 0,
            overstock_count: 0,
            estimated_revenue_vnd: 0,
            suggested_order_cost_vnd: 0,
            expected_gross_profit_vnd: 0,
          },
          urgent_items: [],
          overstock_items: [],
          supplier_groups: [],
          warnings: [],
        });
      }
      return jsonResponse({});
    });

    const qc = makeQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Floating contextual AI button opens CopilotDrawer, which expands to full-screen /app/assistant
    const aiTrigger = await screen.findByRole("button", { name: /Hỏi trợ lý AI/i });
    expect(document.querySelector("#copilot-drawer-slot")).toBeNull();
    await user.click(aiTrigger);

    const drawer = await screen.findByRole("complementary", { name: "Trợ lý AI" });
    await user.click(within(drawer).getByRole("button", { name: "Mở toàn màn hình" }));

    const copilotWorkspace = await screen.findByLabelText(
      /Không gian Trợ lý RetailPilot AI toàn màn hình/i
    );
    expect(
      await within(copilotWorkspace).findByText(/Nên ưu tiên Mì Hảo Hảo trước vì sắp hết hàng/i)
    ).toBeInTheDocument();

    // Verify Owner opt-in popover sends PATCH /api/v1/store { ai_cloud_enabled: true, ai_mask_cost: false }
    await user.click(
      within(copilotWorkspace).getByRole("button", { name: /Bật Trợ lý AI thông minh/i })
    );
    const optInDialog = within(copilotWorkspace).getByRole("dialog", {
      name: /Xác nhận bật Trợ lý AI thông minh/i,
    });
    await user.click(within(optInDialog).getByRole("button", { name: /Xác nhận bật/i }));
    await waitFor(() =>
      expect(patchCalls).toContainEqual({ ai_cloud_enabled: true, ai_mask_cost: false })
    );

    // Switch to session 102 directly from the CopilotPage left sidebar
    const sidebar = within(copilotWorkspace).getByLabelText(/Thanh bên hội thoại và quy tắc cửa hàng/i);
    await user.click(within(sidebar).getByText("So sánh sữa tươi và mì gói"));
    expect(
      await within(copilotWorkspace).findByText(/Mì gói quay vòng nhanh hơn sữa tươi 2 lần/i)
    ).toBeInTheDocument();
    expect(document.querySelector("#copilot-drawer-slot")).toBeNull();
    expect(screen.queryByRole("button", { name: /Hỏi trợ lý AI/i })).not.toBeInTheDocument();
  });

  it("CopilotPage allows Owner to rename/pin/delete sessions and CRUD Store Memories", async () => {
    const user = userEvent.setup();
    let sessionsState: PersistedChatSessionOut[] = [
      {
        id: 201,
        store_id: 10,
        title: "Đơn nhập đầu tuần",
        summary_text: null,
        is_pinned: false,
        created_at: "2026-11-24T07:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    let memoriesState: StoreMemoryOut[] = [
      {
        id: 301,
        store_id: 10,
        category: "purchasing_rule",
        content: "Không nhập thêm hàng tồn quá 45 ngày",
        source: "user",
        is_active: true,
        created_at: "2026-11-24T07:00:00Z",
        updated_at: "2026-11-24T07:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method || "GET").toUpperCase();

      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(makeAuthMe({ role: "owner" }));
      }
      if (url.endsWith("/api/v1/copilot/sessions") && method === "GET") {
        return jsonResponse(sessionsState);
      }
      if (url.endsWith("/api/v1/copilot/sessions/201/messages") && method === "GET") {
        return jsonResponse([]);
      }
      if (url.endsWith("/api/v1/copilot/sessions/201") && method === "PATCH") {
        const body = JSON.parse(String(init?.body || "{}"));
        sessionsState = sessionsState.map((s) =>
          s.id === 201
            ? {
                ...s,
                ...(body.title !== undefined ? { title: body.title } : {}),
                ...(body.is_pinned !== undefined ? { is_pinned: body.is_pinned } : {}),
              }
            : s
        );
        return jsonResponse(sessionsState[0]);
      }
      if (url.endsWith("/api/v1/copilot/memories") && method === "GET") {
        return jsonResponse(memoriesState);
      }
      if (url.endsWith("/api/v1/copilot/memories") && method === "POST") {
        const body = JSON.parse(String(init?.body || "{}"));
        const created: StoreMemoryOut = {
          id: 302,
          store_id: 10,
          category: body.category,
          content: body.content,
          source: "user",
          is_active: true,
          created_at: "2026-11-24T09:00:00Z",
          updated_at: "2026-11-24T09:00:00Z",
        };
        memoriesState = [created, ...memoriesState];
        return jsonResponse(created, 201);
      }
      if (url.endsWith("/api/v1/copilot/memories/301") && method === "PATCH") {
        const body = JSON.parse(String(init?.body || "{}"));
        memoriesState = memoriesState.map((m) =>
          m.id === 301 ? { ...m, ...body } : m
        );
        return jsonResponse(memoriesState.find((m) => m.id === 301));
      }
      if (url.endsWith("/api/v1/copilot/memories/302") && method === "DELETE") {
        memoriesState = memoriesState.filter((m) => m.id !== 302);
        return jsonResponse({ ok: true, deleted_memory_id: 302 });
      }
      if (url.includes("/api/v1/pos-sync/config")) {
        return jsonResponse({ connected: false });
      }
      if (url.endsWith("/api/v1/copilot/usage")) {
        return jsonResponse({
          month: "2026-11",
          used_this_month: 10,
          monthly_limit: 100,
          remaining: 90,
          is_unlimited: false,
          internal_calls: 4,
          cloud_llm_calls: 6,
          blocked_count: 0,
          estimated_tokens: 1200,
          plan_code: "trial",
          period_end: "2026-12-01T00:00:00Z",
          quota_rule_note: "100 lượt/tháng",
          llm_configured: true,
          llm_model_label: "Cloudflare Workers AI",
        });
      }
      if (url.endsWith("/api/v1/copilot/audit-logs")) {
        return jsonResponse([]);
      }
      return jsonResponse({});
    });

    const qc = makeQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/copilot"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const sidebar = await screen.findByRole("complementary", {
      name: /Thanh bên hội thoại và quy tắc cửa hàng/i,
    });
    expect(await within(sidebar).findByText("Đơn nhập đầu tuần")).toBeInTheDocument();

    // Open session '...' menu -> Pin session -> moves to "Đã ghim" section
    await user.click(within(sidebar).getByRole("button", { name: /Tùy chọn hội thoại Đơn nhập đầu tuần/i }));
    const sessionMenu = within(sidebar).getByRole("menu", { name: /Hành động hội thoại/i });
    await user.click(within(sessionMenu).getByRole("menuitem", { name: /Ghim hội thoại/i }));
    expect(await within(sidebar).findByText("Đã ghim")).toBeInTheDocument();

    // Open '...' menu again -> Inline rename session
    await user.click(within(sidebar).getByRole("button", { name: /Tùy chọn hội thoại Đơn nhập đầu tuần/i }));
    const renameMenu = within(sidebar).getByRole("menu", { name: /Hành động hội thoại/i });
    await user.click(within(renameMenu).getByRole("menuitem", { name: /Đổi tên/i }));
    const renameInput = within(sidebar).getByLabelText(/Đổi tên hội thoại/i);
    await user.clear(renameInput);
    await user.type(renameInput, "Kế hoạch nhập tháng 12{enter}");
    expect(await within(sidebar).findByText("Kế hoạch nhập tháng 12")).toBeInTheDocument();

    // Collapse & expand desktop sidebar cleanly
    await user.click(within(sidebar).getByRole("button", { name: /Thu gọn thanh bên/i }));
    expect(
      screen.queryByRole("complementary", { name: /Thanh bên hội thoại và quy tắc cửa hàng/i })
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Mở thanh bên hội thoại/i }));
    const reopenedSidebar = await screen.findByRole("complementary", {
      name: /Thanh bên hội thoại và quy tắc cửa hàng/i,
    });

    // Owner-only "Quy tắc cửa hàng" link in sidebar navigates into unified /app/settings?section=ai
    const rulesLink = within(reopenedSidebar).getByRole("link", { name: /Quy tắc cửa hàng/i });
    expect(rulesLink).toHaveAttribute("href", "/app/settings?section=ai#store-rules");
    await user.click(rulesLink);

    const rulesSection = await screen.findByRole("region", { name: /Quy tắc cửa hàng/i });
    expect(within(rulesSection).getByText(/Nguyên tắc bảo vệ tự động/i)).toBeInTheDocument();
    expect(within(rulesSection).getByText(/Tạo phiếu KiotViet cần xác nhận/i)).toBeInTheDocument();
    expect(
      await within(rulesSection).findByText("Không nhập thêm hàng tồn quá 45 ngày")
    ).toBeInTheDocument();

    // Create a new StoreMemory inside unified Settings -> AI
    await user.selectOptions(
      within(rulesSection).getByLabelText(/Nhóm quy tắc cửa hàng/i),
      "supplier_pref"
    );
    await user.type(
      within(rulesSection).getByLabelText(/Nội dung quy tắc cửa hàng/i),
      "Ưu tiên NCC Minh Phát giao sáng"
    );
    await user.click(within(rulesSection).getByRole("button", { name: /Lưu quy tắc/i }));
    expect(
      await within(rulesSection).findByText("Ưu tiên NCC Minh Phát giao sáng")
    ).toBeInTheDocument();

    // Toggle existing rule off
    const toggleBtns = within(rulesSection).getAllByRole("button", { name: /Tạm tắt quy tắc/i });
    await user.click(toggleBtns[1]);
    await waitFor(() => expect(within(rulesSection).getByText("Đã tắt")).toBeInTheDocument());

    // Delete newly created rule
    const deleteBtns = within(rulesSection).getAllByRole("button", { name: /Xóa quy tắc/i });
    await user.click(deleteBtns[0]);
    await waitFor(() =>
      expect(within(rulesSection).queryByText("Ưu tiên NCC Minh Phát giao sáng")).not.toBeInTheDocument()
    );

    // Core desktop navigation remains strictly 3 operational tabs
    const mainNav = screen.getByRole("navigation", { name: /Điều hướng chính/i });
    expect(within(mainNav).getAllByRole("link")).toHaveLength(3);
  });

  it("CopilotPage hides Quy tắc cửa hàng link for Staff and makes zero /memories requests", async () => {
    const requestedUrls: string[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      requestedUrls.push(url);
      if (url.endsWith("/api/v1/auth/me")) {
        return jsonResponse(makeAuthMe({ role: "staff" }));
      }
      if (url.endsWith("/api/v1/copilot/sessions")) {
        return jsonResponse([]);
      }
      return jsonResponse({});
    });

    const qc = makeQueryClient();
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/assistant"]}>
          <AuthProvider>
            <WorkspaceProvider>
              <AppRoutes />
            </WorkspaceProvider>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );

    const sidebar = await screen.findByRole("complementary", {
      name: /Thanh bên hội thoại và quy tắc cửa hàng/i,
    });
    expect(within(sidebar).getByRole("button", { name: /Hội thoại mới/i })).toBeInTheDocument();
    expect(
      within(sidebar).queryByRole("link", { name: /Quy tắc cửa hàng/i })
    ).not.toBeInTheDocument();
    expect(requestedUrls.some((u) => u.includes("/api/v1/copilot/memories"))).toBe(false);
  });

  it("ContextBar displays conversation-specific budget & horizon without mutating global store defaults", () => {
    render(
      <MemoryRouter>
        <ContextBar
          branchName="Chi nhánh trung tâm"
          lastSyncedAt="2026-11-24T12:00:00Z"
          horizonDays={7}
          effectiveBudgetVnd={6_000_000}
          conversationBudgetVnd={4_000_000}
          conversationHorizonDays={14}
          aiCloudEnabled={true}
          aiMaskCost={false}
          isOwner={true}
          analyzedSkus={18}
          totalCatalogSkus={38}
          missingCostCount={20}
        />
      </MemoryRouter>
    );

    expect(screen.getByText("4.000.000đ")).toBeInTheDocument();
    expect(screen.getByText("14 ngày")).toBeInTheDocument();
    expect(screen.queryByText("6.000.000đ")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Phân tích 18\/38 mã/i })).toHaveAttribute(
      "href",
      "/app/settings?section=quality"
    );
  });
});
