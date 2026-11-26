import "@testing-library/jest-dom/vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { StrictMode, useEffect } from "react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  clearAccessToken,
  onPaywallRequired,
  setAccessToken,
  type AuthMeResponse,
} from "../lib/api";
import { AuthProvider, useAuth } from "../lib/auth";
import { CopilotProvider, useCopilot, type CopilotContextValue } from "../lib/copilot";
import { useWorkspace, WorkspaceProvider, type DraftPlanHandoff } from "../lib/workspace";
import type {
  ActionProposalData,
  CopilotAskResponse,
  PersistedChatMessageOut,
  PersistedChatSessionOut,
  StoreMemoryOut,
} from "../components/copilot/types";

const MOCK_OWNER_ME: AuthMeResponse = {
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
    default_budget_vnd: 6_000_000,
    default_horizon_days: 7,
    column_mappings_json: {},
    ai_cloud_enabled: true,
    ai_mask_cost: false,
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

const MOCK_STAFF_ME: AuthMeResponse = {
  ...MOCK_OWNER_ME,
  user: {
    ...MOCK_OWNER_ME.user,
    id: 2,
    identifier: "0909998888",
    full_name: "Trần Nhân Viên",
    role: "staff",
  },
};

const MOCK_EXPIRED_ME: AuthMeResponse = {
  ...MOCK_OWNER_ME,
  subscription: {
    ...MOCK_OWNER_ME.subscription!,
    status: "expired",
    days_remaining: 0,
  },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeControlledSseResponse() {
  const encoder = new TextEncoder();
  let controllerRef!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controllerRef = controller;
    },
  });
  const response = new Response(stream, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache",
    },
  });
  return {
    response,
    pushText(chunk: string) {
      controllerRef.enqueue(encoder.encode(chunk));
    },
    pushBytes(bytes: Uint8Array) {
      controllerRef.enqueue(bytes);
    },
    close() {
      controllerRef.close();
    },
  };
}

interface HarnessSnapshot {
  copilot: CopilotContextValue;
  pathname: string;
  draftPlanHandoff: DraftPlanHandoff | null;
  navigate: ReturnType<typeof useNavigate>;
  refreshMe: () => Promise<AuthMeResponse | null>;
}

function renderCopilotHarness(
  queryClient: QueryClient,
  initialPath = "/app",
  options?: { strictMode?: boolean }
) {
  const latest: { current: HarnessSnapshot | null } = { current: null };

  function Probe() {
    const copilot = useCopilot();
    const { refreshMe } = useAuth();
    const { draftPlanHandoff } = useWorkspace();
    const location = useLocation();
    const navigate = useNavigate();

    useEffect(() => {
      latest.current = {
        copilot,
        pathname: location.pathname,
        draftPlanHandoff,
        navigate,
        refreshMe,
      };
    });

    return (
      <div>
        <div data-testid="pathname">{location.pathname}</div>
        <div data-testid="streaming">{String(copilot.isStreaming)}</div>
        <div data-testid="streaming-text">{copilot.streamingText}</div>
        <div data-testid="live-steps-count">{copilot.liveToolSteps.length}</div>
        <div data-testid="live-cards-count">{copilot.liveCards.length}</div>
        <div data-testid="messages-count">{copilot.messages.length}</div>
        <div data-testid="active-session">{String(copilot.activeSessionId ?? "none")}</div>
        <div data-testid="sessions-count">{copilot.sessions.length}</div>
        <div data-testid="memories-count">{copilot.memories.length}</div>
        <div data-testid="handoff-budget">
          {String(draftPlanHandoff?.budgetVnd ?? "none")}
        </div>
      </div>
    );
  }

  function StrictCopilotGate({ children }: { children: React.ReactNode }) {
    const { store } = useAuth();
    if (!store) {
      return null;
    }
    return <StrictMode>{children}</StrictMode>;
  }

  const copilotTree = (
    <CopilotProvider>
      <Routes>
        <Route path="*" element={<Probe />} />
      </Routes>
    </CopilotProvider>
  );

  const result = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AuthProvider>
          <WorkspaceProvider>
            {options?.strictMode ? (
              <StrictCopilotGate>{copilotTree}</StrictCopilotGate>
            ) : (
              copilotTree
            )}
          </WorkspaceProvider>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );

  return {
    ...result,
    get current(): HarnessSnapshot {
      if (!latest.current) {
        throw new Error("Harness not mounted yet");
      }
      return latest.current;
    },
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  clearAccessToken();
  window.sessionStorage.clear();
});

describe("CopilotProvider SSE client, fallback, proposals, feedback, sessions & memories", () => {
  it("streams live SSE events across split multi-byte UTF-8 chunks and commits finalized assistant message", async () => {
    setAccessToken("tok-secret-123");
    const sse = makeControlledSseResponse();
    let capturedAuthHeader: string | null = null;
    let capturedAcceptHeader: string | null = null;
    let sessionsFetchCount = 0;

    const sessionList: PersistedChatSessionOut[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions" && (!init?.method || init.method === "GET")) {
        sessionsFetchCount += 1;
        return jsonResponse([...sessionList], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories" && (!init?.method || init.method === "GET")) {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        const headers = new Headers(init.headers);
        capturedAuthHeader = headers.get("Authorization");
        capturedAcceptHeader = headers.get("Accept");
        sessionList.splice(0, sessionList.length, {
          id: 77,
          store_id: 10,
          title: "So sánh sữa và mì",
          is_pinned: false,
          summary_text: null,
          created_at: "2026-11-24T09:00:00Z",
          updated_at: "2026-11-24T09:00:00Z",
        });
        return sse.response;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient, "/app/inventory");

    await waitFor(() => {
      expect(sessionsFetchCount).toBeGreaterThanOrEqual(1);
    });

    let sendPromise!: Promise<void>;
    await act(async () => {
      sendPromise = harness.current.copilot.sendQuestion("So sánh Sữa tươi và Mì Hảo Hảo");
    });

    await waitFor(() => {
      expect(screen.getByTestId("streaming")).toHaveTextContent("true");
    });
    expect(capturedAuthHeader).toBe("Bearer tok-secret-123");
    expect(capturedAcceptHeader).toContain("text/event-stream");

    // Optimistic user message already added
    expect(harness.current.copilot.messages).toHaveLength(1);
    expect(harness.current.copilot.messages[0].role).toBe("user");

    // Push session + tool_start split across two chunks
    await act(async () => {
      sse.pushText('event: session\ndata: {"session_id":77,"title":"So sánh sữa và mì"}\n\n');
      sse.pushText('event: tool_start\ndata: {"tool_id":"t1","tool_name":"compare_skus",');
    });
    await act(async () => {
      sse.pushText('"label":"Đang so sánh 2 mặt hàng..."}\n\n');
    });

    await waitFor(() => {
      expect(harness.current.copilot.activeSessionId).toBe(77);
      expect(harness.current.copilot.liveToolSteps).toEqual([
        {
          tool_id: "t1",
          tool_name: "compare_skus",
          label: "Đang so sánh 2 mặt hàng...",
          status: "running",
        },
      ]);
    });

    // Push tool_done + card + split multi-byte UTF-8 text_delta
    const utf8Frame = new TextEncoder().encode(
      'event: text_delta\ndata: {"delta":"Sữa tươi có biên lãi cao hơn "}\n\n'
    );
    // Split right inside the multi-byte Vietnamese character "ữ"
    const splitPoint = 31;
    await act(async () => {
      sse.pushText(
        'event: tool_done\ndata: {"tool_id":"t1","tool_name":"compare_skus","label":"Đã so sánh 2 mặt hàng","status":"done"}\n\n'
      );
      sse.pushText(
        'event: card\ndata: {"card_type":"comparison_table","data":{"title":"So sánh 2 sản phẩm","horizon_days":7,"products":[],"rows":[]}}\n\n'
      );
      sse.pushBytes(utf8Frame.slice(0, splitPoint));
    });
    await act(async () => {
      sse.pushBytes(utf8Frame.slice(splitPoint));
      sse.pushText('event: text_delta\ndata: {"delta":"Mì Hảo Hảo."}\n\n');
    });

    await waitFor(() => {
      expect(harness.current.copilot.liveToolSteps[0].status).toBe("done");
      expect(harness.current.copilot.liveCards).toHaveLength(1);
      expect(harness.current.copilot.liveCards[0].card_type).toBe("comparison_table");
      expect(harness.current.copilot.streamingText).toBe("Sữa tươi có biên lãi cao hơn Mì Hảo Hảo.");
    });

    // Push meta + done
    await act(async () => {
      sse.pushText(
        'event: meta\ndata: {"message_id":501,"mode":"cloud_full","masked_financials":false,"actions":[{"type":"navigate","label":"Xem tồn kho","path":"/app/inventory"}],"follow_ups":["Nhập thêm sữa tươi?"],"data_scope_note":"Đủ dữ liệu 38 mã.","tools_used":["compare_skus"],"tool_steps":[{"label":"Đã so sánh 2 mặt hàng","status":"done"}]}\n\n'
      );
      sse.pushText('event: done\ndata: {"ok":true}\n\n');
      sse.close();
      await sendPromise;
    });

    expect(harness.current.copilot.isStreaming).toBe(false);
    expect(harness.current.copilot.streamingText).toBe("");
    expect(harness.current.copilot.liveToolSteps).toEqual([]);
    expect(harness.current.copilot.liveCards).toEqual([]);
    expect(harness.current.copilot.messages).toHaveLength(2);

    const assistantMsg = harness.current.copilot.messages[1];
    expect(assistantMsg.role).toBe("assistant");
    expect(assistantMsg.messageId).toBe(501);
    expect(assistantMsg.text).toBe("Sữa tươi có biên lãi cao hơn Mì Hảo Hảo.");
    expect(assistantMsg.cards).toHaveLength(1);
    expect(assistantMsg.cards?.[0].card_type).toBe("comparison_table");
    expect(assistantMsg.mode).toBe("cloud_full");
    expect(assistantMsg.usedCloudLlm).toBe(true);
    expect(assistantMsg.maskedFinancials).toBe(false);
    expect(assistantMsg.followUps).toEqual(["Nhập thêm sữa tươi?"]);
    expect(assistantMsg.actions).toHaveLength(1);
    expect(assistantMsg.toolSteps).toEqual([{ label: "Đã so sánh 2 mặt hàng", status: "done" }]);
    expect(assistantMsg.dataScopeNote).toBe("Đủ dữ liệu 38 mã.");

    // Route navigation MUST NOT reset conversation state
    await act(async () => {
      harness.current.navigate("/app/orders");
    });
    expect(screen.getByTestId("pathname")).toHaveTextContent("/app/orders");
    expect(harness.current.copilot.messages).toHaveLength(2);
    expect(harness.current.copilot.activeSessionId).toBe(77);
  });

  it("falls back cleanly to POST /api/v1/copilot/ask when /ask/stream returns 404 or non-SSE content-type", async () => {
    let streamCalls = 0;
    let askCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        streamCalls += 1;
        if (streamCalls === 1) {
          return jsonResponse({ detail: "Not found" }, 404);
        }
        // Second call simulates proxy stripping SSE -> returns 200 JSON instead of text/event-stream
        return jsonResponse({ proxied: true }, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask" && init?.method === "POST") {
        askCalls += 1;
        const resp: CopilotAskResponse = {
          intent: "summary",
          answer_text: `Trả lời fallback lần ${askCalls}`,
          highlights: [],
          action: null,
          used_cloud_llm: false,
          session_id: 88,
          message_id: 900 + askCalls,
          cards: [
            {
              card_type: "product_ranking",
              data: { title: "Top tồn kho", ranking_kind: "overstock", rows: [] },
            },
          ],
          follow_ups: ["Hỏi tiếp"],
        };
        return jsonResponse(resp, 200);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalled();
    });

    // Fallback case 1: 404 on /ask/stream
    await act(async () => {
      await harness.current.copilot.sendQuestion("Tồn kho sao rồi?");
    });
    expect(streamCalls).toBe(1);
    expect(askCalls).toBe(1);
    expect(harness.current.copilot.activeSessionId).toBe(88);
    expect(harness.current.copilot.messages.at(-1)?.text).toBe("Trả lời fallback lần 1");
    expect(harness.current.copilot.messages.at(-1)?.messageId).toBe(901);
    expect(harness.current.copilot.messages.at(-1)?.cards).toHaveLength(1);

    // Fallback case 2: 200 non-SSE on /ask/stream
    await act(async () => {
      await harness.current.copilot.sendQuestion("Câu hỏi thứ hai");
    });
    expect(streamCalls).toBe(2);
    expect(askCalls).toBe(2);
    expect(harness.current.copilot.messages.at(-1)?.text).toBe("Trả lời fallback lần 2");
    expect(harness.current.copilot.messages.at(-1)?.messageId).toBe(902);
  });

  it("preserves partial streamed text when stopStreaming is invoked mid-stream", async () => {
    const sse = makeControlledSseResponse();
    let abortedSignal = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        init.signal?.addEventListener("abort", () => {
          abortedSignal = true;
        });
        return sse.response;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());

    let sendPromise!: Promise<void>;
    await act(async () => {
      sendPromise = harness.current.copilot.sendQuestion("Phân tích toàn bộ cửa hàng");
    });
    await waitFor(() => expect(harness.current.copilot.isStreaming).toBe(true));

    await act(async () => {
      sse.pushText('event: text_delta\ndata: {"delta":"Phần mở đầu đang phân tích..."}\n\n');
    });
    await waitFor(() =>
      expect(harness.current.copilot.streamingText).toBe("Phần mở đầu đang phân tích...")
    );

    await act(async () => {
      harness.current.copilot.stopStreaming();
      await sendPromise;
    });

    expect(abortedSignal).toBe(true);
    expect(harness.current.copilot.isStreaming).toBe(false);
    const lastMsg = harness.current.copilot.messages.at(-1);
    expect(lastMsg?.role).toBe("assistant");
    expect(lastMsg?.text).toContain("Phần mở đầu đang phân tích...");
    expect(lastMsg?.text).toMatch(/dừng/i);
  });

  it("confirmProposal updates card, invalidates React Query caches, handles apply_order_draft handoff & 409 conflict, and cancelProposal marks cancelled", async () => {
    const poProposal: ActionProposalData = {
      proposal_uid: "prop-po-1",
      action_type: "confirm_purchase_order",
      title: "Chốt đơn nhập hàng",
      summary: "Chốt 2 mặt hàng tổng 3.300.000đ",
      status: "pending",
      preview: { total_cost_vnd: 3_300_000 },
    };
    const draftProposal: ActionProposalData = {
      proposal_uid: "prop-draft-2",
      action_type: "apply_order_draft",
      title: "Áp dụng phương án nhập",
      summary: "Vốn 5 triệu · 14 ngày",
      status: "pending",
      preview: { budget_vnd: 5_000_000 },
    };
    const staleProposal: ActionProposalData = {
      proposal_uid: "prop-stale-3",
      action_type: "confirm_purchase_order",
      title: "Chốt đơn cũ",
      summary: "Đơn đã cũ giá",
      status: "pending",
      preview: {},
    };
    const cancelableProposal: ActionProposalData = {
      proposal_uid: "prop-cancel-4",
      action_type: "trigger_pos_sync",
      title: "Đồng bộ KiotViet",
      summary: "Đồng bộ nhanh",
      status: "pending",
      preview: {},
    };

    const initialSessions: PersistedChatSessionOut[] = [
      {
        id: 11,
        store_id: 10,
        title: "Phiên chốt đơn",
        is_pinned: false,
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    const initialMessages: PersistedChatMessageOut[] = [
      {
        id: 201,
        session_id: 11,
        role: "assistant",
        content: "Mình đã chuẩn bị các đề xuất hành động:",
        cards: [
          { card_type: "action_proposal", data: poProposal as unknown as Record<string, unknown> },
          { card_type: "action_proposal", data: draftProposal as unknown as Record<string, unknown> },
          { card_type: "action_proposal", data: staleProposal as unknown as Record<string, unknown> },
          { card_type: "action_proposal", data: cancelableProposal as unknown as Record<string, unknown> },
        ],
        created_at: "2026-11-24T08:01:00Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse(initialSessions, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/11/messages") {
        return jsonResponse(initialMessages, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/actions/prop-po-1/confirm" && init?.method === "POST") {
        return jsonResponse(
          {
            ok: true,
            proposal: {
              ...poProposal,
              status: "confirmed",
              result: { order_id: 12, order_code: "PO-00012" },
            },
            message: "Đã chốt đơn PO-00012 thành công.",
            draft_plan_handoff: null,
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/actions/prop-draft-2/confirm" && init?.method === "POST") {
        return jsonResponse(
          {
            ok: true,
            proposal: {
              ...draftProposal,
              status: "confirmed",
              result: { applied: true },
            },
            message: "Đã chuyển phương án sang trang Nhập hàng.",
            draft_plan_handoff: {
              budget_vnd: 5_000_000,
              horizon_days: 14,
              item_overrides: { MI01: 12 },
              source_note: "Phương án tùy chỉnh từ Trợ lý AI",
            },
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/actions/prop-stale-3/confirm" && init?.method === "POST") {
        return jsonResponse(
          {
            detail: "Giá nhập vừa thay đổi trên KiotViet. Vui lòng tạo lại bản xem trước.",
            status: "expired",
          },
          409
        );
      }
      if (parsed.pathname === "/api/v1/copilot/actions/prop-cancel-4/cancel" && init?.method === "POST") {
        return jsonResponse(
          {
            ...cancelableProposal,
            status: "cancelled",
          },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
    const harness = renderCopilotHarness(queryClient, "/app/inventory");

    await waitFor(() => {
      expect(harness.current.copilot.messages).toHaveLength(1);
    });

    // 1. Confirm PO proposal -> updates card status & result + invalidates all 6 caches
    let poOutcome: Awaited<ReturnType<CopilotContextValue["confirmProposal"]>> | undefined;
    await act(async () => {
      poOutcome = await harness.current.copilot.confirmProposal("prop-po-1");
    });
    expect(poOutcome?.ok).toBe(true);
    expect(poOutcome?.status).toBe("confirmed");

    const updatedPoCard = harness.current.copilot.messages[0].cards?.[0].data as unknown as ActionProposalData;
    expect(updatedPoCard.status).toBe("confirmed");
    expect(updatedPoCard.result).toEqual({ order_id: 12, order_code: "PO-00012" });

    const invalidatedKeys = invalidateSpy.mock.calls.map((call) => call[0]?.queryKey);
    expect(invalidatedKeys).toEqual(
      expect.arrayContaining([
        ["dashboard-summary"],
        ["inventory"],
        ["forecast"],
        ["orders-optimize"],
        ["orders-list"],
        ["pos-sync-config"],
      ])
    );

    // 2. Confirm 409 Conflict -> marks card expired and returns structured conflict info
    let conflictOutcome: Awaited<ReturnType<CopilotContextValue["confirmProposal"]>> | undefined;
    await act(async () => {
      conflictOutcome = await harness.current.copilot.confirmProposal("prop-stale-3");
    });
    expect(conflictOutcome?.ok).toBe(false);
    expect(conflictOutcome?.conflict).toBe(true);
    expect(conflictOutcome?.status).toBe("expired");
    expect(conflictOutcome?.message).toContain("Giá nhập vừa thay đổi");

    const updatedStaleCard = harness.current.copilot.messages[0].cards?.[2].data as unknown as ActionProposalData;
    expect(updatedStaleCard.status).toBe("expired");

    // 3. Cancel proposal -> marks card cancelled
    await act(async () => {
      await harness.current.copilot.cancelProposal("prop-cancel-4");
    });
    const updatedCancelCard = harness.current.copilot.messages[0].cards?.[3].data as unknown as ActionProposalData;
    expect(updatedCancelCard.status).toBe("cancelled");

    // 4. Confirm apply_order_draft -> sets draftPlanHandoff and navigates to /app/orders
    await act(async () => {
      await harness.current.copilot.confirmProposal("prop-draft-2");
    });
    expect(screen.getByTestId("pathname")).toHaveTextContent("/app/orders");
    expect(harness.current.draftPlanHandoff).toMatchObject({
      budgetVnd: 5_000_000,
      horizonDays: 14,
      itemOverrides: { MI01: 12 },
      sourceNote: "Phương án tùy chỉnh từ Trợ lý AI",
    });
    expect(harness.current.draftPlanHandoff?.nonce).toBeTruthy();
  });

  it("submitFeedback persists via POST /messages/{id}/feedback and updates message state", async () => {
    const feedbackCalls: Array<{ url: string; body: unknown }> = [];
    const sessions: PersistedChatSessionOut[] = [
      {
        id: 21,
        store_id: 10,
        title: "Phiên đánh giá",
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    const msgs: PersistedChatMessageOut[] = [
      {
        id: 301,
        session_id: 21,
        role: "user",
        content: "Gợi ý nhập hàng",
        created_at: "2026-11-24T08:00:00Z",
      },
      {
        id: 302,
        session_id: 21,
        role: "assistant",
        content: "Bạn nên nhập thêm Sữa tươi.",
        created_at: "2026-11-24T08:00:05Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input.toString();
      const parsed = new URL(rawUrl, "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(MOCK_OWNER_ME, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse(sessions, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/21/messages") {
        return jsonResponse(msgs, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/messages/302/feedback" && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        feedbackCalls.push({ url: parsed.pathname, body });
        return jsonResponse(
          {
            ...msgs[1],
            feedback: body.feedback,
            feedback_note: body.note ?? null,
          },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => expect(harness.current.copilot.messages).toHaveLength(2));

    await act(async () => {
      await harness.current.copilot.submitFeedback(302, "down", "Thiếu số lượng cụ thể");
    });

    expect(feedbackCalls).toEqual([
      {
        url: "/api/v1/copilot/messages/302/feedback",
        body: { feedback: "down", note: "Thiếu số lượng cụ thể" },
      },
    ]);
    expect(harness.current.copilot.messages[1].feedback).toBe("down");
    expect(harness.current.copilot.messages[1].feedbackNote).toBe("Thiếu số lượng cụ thể");
  });

  it("manages sessions (rename/pin/delete), Owner memories CRUD, skips memories for Staff, and enforces paywall when expired", async () => {
    // Part A: Staff MUST NOT call /api/v1/copilot/memories
    let staffMemoryCalls = 0;
    const staffFetch = vi.fn(async (input: RequestInfo | URL) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_STAFF_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") return jsonResponse([], 200);
      if (parsed.pathname === "/api/v1/copilot/memories") {
        staffMemoryCalls += 1;
        return jsonResponse({ detail: "Forbidden" }, 403);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", staffFetch);

    const qcStaff = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    renderCopilotHarness(qcStaff);
    await waitFor(() => expect(staffFetch).toHaveBeenCalledWith("/api/v1/copilot/sessions", expect.anything()));
    expect(staffMemoryCalls).toBe(0);
    cleanup();

    // Part B: Owner session rename/pin/delete + memories CRUD + regenerateLast
    const memoriesDb: StoreMemoryOut[] = [
      {
        id: 1,
        store_id: 10,
        category: "purchasing_rule",
        content: "Không nhập quá 3 thùng mì/tuần",
        source: "user",
        is_active: true,
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    const sessionsDb: PersistedChatSessionOut[] = [
      {
        id: 31,
        store_id: 10,
        title: "Phiên 1",
        is_pinned: false,
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T09:00:00Z",
      },
      {
        id: 32,
        store_id: 10,
        title: "Phiên 2",
        is_pinned: false,
        created_at: "2026-11-24T07:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];
    const lastAskPayloads: Record<string, unknown>[] = [];

    const ownerFetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_OWNER_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions" && (!init?.method || init.method === "GET")) {
        return jsonResponse(sessionsDb, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/31/messages") {
        return jsonResponse(
          [
            { id: 401, session_id: 31, role: "user", content: "Hỏi tồn kho", created_at: "2026-11-24T09:00:00Z" },
            { id: 402, session_id: 31, role: "assistant", content: "Trả lời cũ", created_at: "2026-11-24T09:00:02Z" },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/32" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        const updated = { ...sessionsDb[1], ...body };
        sessionsDb[1] = updated;
        return jsonResponse(updated, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/31" && init?.method === "DELETE") {
        return jsonResponse({ ok: true, deleted_session_id: 31 }, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories" && (!init?.method || init.method === "GET")) {
        return jsonResponse(memoriesDb, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories" && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        const created: StoreMemoryOut = {
          id: 2,
          store_id: 10,
          category: body.category,
          content: body.content,
          source: "user",
          is_active: true,
          created_at: "2026-11-24T09:10:00Z",
          updated_at: "2026-11-24T09:10:00Z",
        };
        return jsonResponse(created, 201);
      }
      if (parsed.pathname === "/api/v1/copilot/memories/2" && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        return jsonResponse(
          {
            id: 2,
            store_id: 10,
            category: "supplier_pref",
            content: "Ưu tiên NCC giao trong ngày",
            source: "user",
            is_active: body.is_active ?? false,
            created_at: "2026-11-24T09:10:00Z",
            updated_at: "2026-11-24T09:11:00Z",
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/memories/2" && init?.method === "DELETE") {
        return jsonResponse({ ok: true, deleted_memory_id: 2 }, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        return jsonResponse({ detail: "Not found" }, 404);
      }
      if (parsed.pathname === "/api/v1/copilot/ask" && init?.method === "POST") {
        lastAskPayloads.push(JSON.parse(String(init.body)));
        return jsonResponse(
          {
            intent: "summary",
            answer_text: "Trả lời tạo lại mới",
            highlights: [],
            action: null,
            used_cloud_llm: false,
            session_id: 31,
            message_id: 403,
            cards: [],
          },
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", ownerFetch);

    const qcOwner = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(qcOwner);

    await waitFor(() => {
      expect(harness.current.copilot.sessions).toHaveLength(2);
      expect(harness.current.copilot.memories).toHaveLength(1);
      expect(harness.current.copilot.messages).toHaveLength(2);
    });

    // Pin & rename session 32 -> sorts to top
    await act(async () => {
      await harness.current.copilot.renameSession(32, "Phiên quan trọng");
      await harness.current.copilot.togglePinSession(32, true);
    });
    expect(harness.current.copilot.sessions[0].id).toBe(32);
    expect(harness.current.copilot.sessions[0].title).toBe("Phiên quan trọng");
    expect(harness.current.copilot.sessions[0].is_pinned).toBe(true);

    // Regenerate last assistant response -> sends regenerate_from_message_id without duplicating user bubble
    await act(async () => {
      await harness.current.copilot.regenerateLast();
    });
    expect(lastAskPayloads).toHaveLength(1);
    expect(lastAskPayloads[0].regenerate_from_message_id).toBe(402);
    expect(harness.current.copilot.messages).toHaveLength(2);
    expect(harness.current.copilot.messages[1].text).toBe("Trả lời tạo lại mới");

    // Delete active session 31 -> switches to empty state
    await act(async () => {
      await harness.current.copilot.deleteSession(31);
    });
    expect(harness.current.copilot.activeSessionId).toBeNull();
    expect(harness.current.copilot.messages).toHaveLength(0);

    // Memories CRUD
    await act(async () => {
      await harness.current.copilot.createMemory("supplier_pref", "Ưu tiên NCC giao trong ngày");
    });
    expect(harness.current.copilot.memories).toHaveLength(2);

    await act(async () => {
      await harness.current.copilot.updateMemory(2, { is_active: false });
    });
    expect(harness.current.copilot.memories.find((m) => m.id === 2)?.is_active).toBe(false);

    await act(async () => {
      await harness.current.copilot.deleteMemory(2);
    });
    expect(harness.current.copilot.memories).toHaveLength(1);
    cleanup();

    // Part C: Expired subscription triggers paywall and skips fetch
    let paywallTriggered = false;
    const unsub = onPaywallRequired(() => {
      paywallTriggered = true;
    });
    let askAttemptedWhenExpired = false;
    const expiredFetch = vi.fn(async (input: RequestInfo | URL) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_EXPIRED_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") return jsonResponse([], 200);
      if (parsed.pathname === "/api/v1/copilot/memories") return jsonResponse([], 200);
      if (parsed.pathname.startsWith("/api/v1/copilot/ask")) {
        askAttemptedWhenExpired = true;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", expiredFetch);

    const qcExp = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const expHarness = renderCopilotHarness(qcExp);
    await waitFor(() => expect(expiredFetch).toHaveBeenCalledWith("/api/v1/auth/me", expect.anything()));
    await waitFor(() => expect(expiredFetch).toHaveBeenCalledWith("/api/v1/copilot/sessions", expect.anything()));

    await act(async () => {
      await expHarness.current.copilot.sendQuestion("Hỏi khi hết hạn");
    });
    expect(paywallTriggered).toBe(true);
    expect(askAttemptedWhenExpired).toBe(false);
    unsub();
  });

  it("handles editAndResend, SSE error event, 402 paywall on /ask/stream, memory refresh on memory proposal confirm, and full state reset on store switch", async () => {
    let activeStoreId = 10;
    let memoriesRefreshCount = 0;
    const askPayloads: Record<string, unknown>[] = [];

    const memoryProposal: ActionProposalData = {
      proposal_uid: "prop-mem-9",
      action_type: "save_store_memory",
      title: "Lưu quy tắc cửa hàng",
      summary: "Không nhập sữa quá hạn ngắn",
      status: "pending",
      preview: { category: "purchasing_rule", content: "Không nhập sữa quá hạn ngắn" },
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(
          {
            ...MOCK_OWNER_ME,
            store: {
              ...MOCK_OWNER_ME.store!,
              id: activeStoreId,
              name: activeStoreId === 10 ? "Tạp hóa Cô Lan" : "Cửa hàng Số 2",
            },
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        if (activeStoreId === 10) {
          return jsonResponse(
            [
              {
                id: 51,
                store_id: 10,
                title: "Phiên tiệm 1",
                created_at: "2026-11-24T08:00:00Z",
                updated_at: "2026-11-24T08:00:00Z",
              },
            ],
            200
          );
        }
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/51/messages") {
        return jsonResponse(
          [
            { id: 601, session_id: 51, role: "user", content: "Câu hỏi ban đầu", created_at: "2026-11-24T08:00:00Z" },
            {
              id: 602,
              session_id: 51,
              role: "assistant",
              content: "Mình gợi ý lưu quy tắc này.",
              cards: [
                {
                  card_type: "action_proposal",
                  data: memoryProposal as unknown as Record<string, unknown>,
                },
              ],
              created_at: "2026-11-24T08:00:02Z",
            },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        memoriesRefreshCount += 1;
        return jsonResponse(
          memoriesRefreshCount >= 2
            ? [
                {
                  id: 99,
                  store_id: activeStoreId,
                  category: "purchasing_rule",
                  content: "Không nhập sữa quá hạn ngắn",
                  source: "copilot",
                  is_active: true,
                  created_at: "2026-11-24T08:05:00Z",
                  updated_at: "2026-11-24T08:05:00Z",
                },
              ]
            : [],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/actions/prop-mem-9/confirm" && init?.method === "POST") {
        return jsonResponse(
          {
            ok: true,
            proposal: { ...memoryProposal, status: "confirmed", result: { memory_id: 99 } },
            message: "Đã lưu quy tắc cửa hàng.",
            draft_plan_handoff: null,
          },
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        askPayloads.push(body);
        if (body.question === "Gây lỗi SSE") {
          const sse = makeControlledSseResponse();
          sse.pushText('event: error\ndata: {"detail":"Hệ thống AI đang quá tải.","retryable":true}\n\n');
          sse.close();
          return sse.response;
        }
        if (body.question === "Gây 402") {
          return jsonResponse({ detail: "Hết hạn gói dùng thử." }, 402);
        }
        const sse = makeControlledSseResponse();
        sse.pushText('event: text_delta\ndata: {"delta":"Đã trả lời câu hỏi đã chỉnh sửa."}\n\n');
        sse.pushText('event: meta\ndata: {"message_id":605,"mode":"internal"}\n\n');
        sse.pushText('event: done\ndata: {"ok":true}\n\n');
        sse.close();
        return sse.response;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => expect(harness.current.copilot.messages).toHaveLength(2));

    // 1. Confirm save_store_memory -> triggers refreshMemories()
    await act(async () => {
      await harness.current.copilot.confirmProposal("prop-mem-9");
    });
    await waitFor(() => expect(harness.current.copilot.memories).toHaveLength(1));

    // 2. editAndResend edits user turn "db-601", drops old reply, passes regenerate_from_message_id
    await act(async () => {
      await harness.current.copilot.editAndResend("db-601", "Câu hỏi đã chỉnh sửa");
    });
    expect(askPayloads[0].regenerate_from_message_id).toBe(601);
    expect(harness.current.copilot.messages).toHaveLength(2);
    expect(harness.current.copilot.messages[0].text).toBe("Câu hỏi đã chỉnh sửa");
    expect(harness.current.copilot.messages[1].text).toBe("Đã trả lời câu hỏi đã chỉnh sửa.");

    // 3. SSE error event appends error message with retryQuestion
    await act(async () => {
      await harness.current.copilot.sendQuestion("Gây lỗi SSE");
    });
    const errMsg = harness.current.copilot.messages.at(-1);
    expect(errMsg?.isError).toBe(true);
    expect(errMsg?.text).toBe("Hệ thống AI đang quá tải.");
    expect(errMsg?.retryQuestion).toBe("Gây lỗi SSE");

    // 4. 402 from /ask/stream triggers paywall cleanly
    let paywallDetail: string | undefined;
    const unsub = onPaywallRequired((d) => {
      paywallDetail = d;
    });
    await act(async () => {
      await harness.current.copilot.sendQuestion("Gây 402");
    });
    expect(paywallDetail).toBe("Hết hạn gói dùng thử.");
    unsub();

    // 5. Switching tenant store.id (10 -> 20) strictly resets sessions, activeSessionId, messages, memories
    activeStoreId = 20;
    await act(async () => {
      await harness.current.refreshMe();
    });
    await waitFor(() => {
      expect(harness.current.copilot.activeSessionId).toBeNull();
      expect(harness.current.copilot.messages).toHaveLength(0);
      expect(harness.current.copilot.sessions).toHaveLength(0);
    });
  });

  it("rejects Staff memory CRUD with 403 ApiError without ever calling /api/v1/copilot/memories", async () => {
    let memoryFetchCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_STAFF_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") return jsonResponse([], 200);
      if (parsed.pathname.startsWith("/api/v1/copilot/memories")) {
        memoryFetchCalls += 1;
        return jsonResponse({ detail: "Forbidden" }, 403);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => expect(harness.current.copilot.isStaff).toBe(true));

    await expect(
      harness.current.copilot.createMemory("purchasing_rule", "Nhân viên thử thêm")
    ).rejects.toMatchObject({ status: 403 });
    await expect(
      harness.current.copilot.updateMemory(1, { is_active: false })
    ).rejects.toBeInstanceOf(ApiError);
    await expect(harness.current.copilot.deleteMemory(1)).rejects.toMatchObject({
      status: 403,
    });

    expect(memoryFetchCalls).toBe(0);
  });

  it("ignores stale Owner refreshSessions and refreshMemories responses arriving after switching to Staff", async () => {
    let currentMe: AuthMeResponse = MOCK_OWNER_ME;
    let resolveOwnerSessions!: (res: Response) => void;
    let resolveOwnerMemories!: (res: Response) => void;
    let sessionsCallCount = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") {
        return jsonResponse(currentMe, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        sessionsCallCount += 1;
        if (sessionsCallCount === 1) {
          return new Promise<Response>((resolve) => {
            resolveOwnerSessions = resolve;
          });
        }
        return jsonResponse([], 200);
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return new Promise<Response>((resolve) => {
          resolveOwnerMemories = resolve;
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => {
      expect(typeof resolveOwnerSessions).toBe("function");
      expect(typeof resolveOwnerMemories).toBe("function");
    });

    // Switch tenant/user to Staff while Owner's requests are still pending
    currentMe = MOCK_STAFF_ME;
    await act(async () => {
      await harness.current.refreshMe();
    });
    await waitFor(() => expect(harness.current.copilot.isStaff).toBe(true));

    // Resolve stale Owner responses AFTER switch
    await act(async () => {
      resolveOwnerSessions(
        jsonResponse(
          [
            {
              id: 999,
              store_id: 10,
              title: "Phiên bí mật của Chủ cửa hàng",
              created_at: "2026-11-24T08:00:00Z",
              updated_at: "2026-11-24T08:00:00Z",
            },
          ],
          200
        )
      );
      resolveOwnerMemories(
        jsonResponse(
          [
            {
              id: 888,
              store_id: 10,
              category: "budget_pref",
              content: "Ngân sách bí mật 20 triệu",
              source: "user",
              is_active: true,
              created_at: "2026-11-24T08:00:00Z",
              updated_at: "2026-11-24T08:00:00Z",
            },
          ],
          200
        )
      );
      await Promise.resolve();
    });

    expect(harness.current.copilot.sessions).toHaveLength(0);
    expect(harness.current.copilot.memories).toHaveLength(0);
    expect(harness.current.copilot.sessionsLoading).toBe(false);
    expect(harness.current.copilot.memoriesLoading).toBe(false);
  });

  it("dedupes concurrent double-confirm and never downgrades an already confirmed card on sequential 409 without explicit status", async () => {
    const proposal: ActionProposalData = {
      proposal_uid: "prop-double-1",
      action_type: "confirm_purchase_order",
      title: "Chốt đơn chống đúp",
      summary: "Chốt 1 mặt hàng",
      status: "pending",
      preview: {},
    };
    let confirmCalls = 0;
    let resolveFirstConfirm!: (res: Response) => void;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_OWNER_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse(
          [
            {
              id: 61,
              store_id: 10,
              title: "Phiên chống đúp",
              created_at: "2026-11-24T08:00:00Z",
              updated_at: "2026-11-24T08:00:00Z",
            },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/61/messages") {
        return jsonResponse(
          [
            {
              id: 701,
              session_id: 61,
              role: "assistant",
              content: "Xem trước đơn:",
              cards: [
                {
                  card_type: "action_proposal",
                  data: proposal as unknown as Record<string, unknown>,
                },
              ],
              created_at: "2026-11-24T08:00:01Z",
            },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/memories") return jsonResponse([], 200);
      if (parsed.pathname === "/api/v1/copilot/actions/prop-double-1/confirm" && init?.method === "POST") {
        confirmCalls += 1;
        if (confirmCalls === 1) {
          return new Promise<Response>((resolve) => {
            resolveFirstConfirm = resolve;
          });
        }
        // Subsequent 409 without explicit status field
        return jsonResponse({ detail: "Đề xuất này đã được xác nhận trước đó." }, 409);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => expect(harness.current.copilot.messages).toHaveLength(1));

    // Fire 2 concurrent confirms while first is still in flight -> ONLY 1 HTTP POST
    let p1!: Promise<Awaited<ReturnType<CopilotContextValue["confirmProposal"]>>>;
    let p2!: Promise<Awaited<ReturnType<CopilotContextValue["confirmProposal"]>>>;
    await act(async () => {
      p1 = harness.current.copilot.confirmProposal("prop-double-1");
      p2 = harness.current.copilot.confirmProposal("prop-double-1");
    });

    expect(confirmCalls).toBe(1);
    const secondConcurrent = await p2;
    expect(secondConcurrent.ok).toBe(false);
    expect(secondConcurrent.status).toBe("processing");

    // Resolve first confirm -> card becomes confirmed
    await act(async () => {
      resolveFirstConfirm(
        jsonResponse(
          {
            ok: true,
            proposal: { ...proposal, status: "confirmed", result: { order_code: "PO-00077" } },
            message: "Đã chốt PO-00077",
            draft_plan_handoff: null,
          },
          200
        )
      );
      await p1;
    });
    const afterFirst = harness.current.copilot.messages[0].cards?.[0].data as unknown as ActionProposalData;
    expect(afterFirst.status).toBe("confirmed");

    // Sequential 2nd confirm gets 409 without explicit status -> MUST stay "confirmed", NOT downgrade to "expired"
    let secondSeqOutcome!: Awaited<ReturnType<CopilotContextValue["confirmProposal"]>>;
    await act(async () => {
      secondSeqOutcome = await harness.current.copilot.confirmProposal("prop-double-1");
    });
    expect(confirmCalls).toBe(2);
    expect(secondSeqOutcome.ok).toBe(false);
    expect(secondSeqOutcome.conflict).toBe(true);
    expect(secondSeqOutcome.status).toBe("confirmed");

    const afterSecond = harness.current.copilot.messages[0].cards?.[0].data as unknown as ActionProposalData;
    expect(afterSecond.status).toBe("confirmed");
  });

  it("hydrates sessions, latest messages, and Owner memories cleanly under React 19 StrictMode", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_OWNER_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        return jsonResponse(
          [
            {
              id: 71,
              store_id: 10,
              title: "Phiên StrictMode",
              created_at: "2026-11-24T08:00:00Z",
              updated_at: "2026-11-24T08:00:00Z",
            },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/71/messages") {
        return jsonResponse(
          [
            { id: 801, session_id: 71, role: "user", content: "Chào trợ lý", created_at: "2026-11-24T08:00:00Z" },
            { id: 802, session_id: 71, role: "assistant", content: "Xin chào chủ tiệm!", created_at: "2026-11-24T08:00:01Z" },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/memories") {
        return jsonResponse(
          [
            {
              id: 12,
              store_id: 10,
              category: "store_note",
              content: "Đóng cửa chủ nhật",
              source: "user",
              is_active: true,
              created_at: "2026-11-24T08:00:00Z",
              updated_at: "2026-11-24T08:00:00Z",
            },
          ],
          200
        );
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient, "/app", { strictMode: true });

    await waitFor(() => {
      expect(harness.current.copilot.sessions).toHaveLength(1);
      expect(harness.current.copilot.activeSessionId).toBe(71);
      expect(harness.current.copilot.messages).toHaveLength(2);
      expect(harness.current.copilot.memories).toHaveLength(1);
    });
    expect(harness.current.copilot.messages[1].text).toBe("Xin chào chủ tiệm!");
  });

  it("allows startNewConversation mid-stream immediately followed by sendQuestion, handles empty SSE EOF, skips redundant session refresh, and preserves messages when expired on edit/regenerate", async () => {
    const firstSse = makeControlledSseResponse();
    const secondSse = makeControlledSseResponse();
    let streamCount = 0;
    let sessionsGetCount = 0;

    const existingSessions: PersistedChatSessionOut[] = [
      {
        id: 81,
        store_id: 10,
        title: "Phiên đã có sẵn",
        created_at: "2026-11-24T08:00:00Z",
        updated_at: "2026-11-24T08:00:00Z",
      },
    ];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_OWNER_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") {
        sessionsGetCount += 1;
        return jsonResponse(existingSessions, 200);
      }
      if (parsed.pathname === "/api/v1/copilot/sessions/81/messages") {
        return jsonResponse(
          [
            { id: 851, session_id: 81, role: "user", content: "Câu cũ", created_at: "2026-11-24T08:00:00Z" },
            { id: 852, session_id: 81, role: "assistant", content: "Trả lời cũ", created_at: "2026-11-24T08:00:01Z" },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/memories") return jsonResponse([], 200);
      if (parsed.pathname === "/api/v1/copilot/ask/stream" && init?.method === "POST") {
        streamCount += 1;
        if (streamCount === 1) {
          return firstSse.response;
        }
        if (streamCount === 2) {
          return secondSse.response;
        }
        // 3rd call: 200 SSE that immediately reaches EOF with empty body
        const emptySse = makeControlledSseResponse();
        emptySse.close();
        return emptySse.response;
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const harness = renderCopilotHarness(queryClient);

    await waitFor(() => expect(harness.current.copilot.messages).toHaveLength(2));

    // 1. Start stream 1, then synchronously call startNewConversation() + sendQuestion("Câu mới ngay lập tức")
    let p1!: Promise<void>;
    let p2!: Promise<void>;
    await act(async () => {
      p1 = harness.current.copilot.sendQuestion("Câu cũ đang stream");
    });
    await waitFor(() => expect(harness.current.copilot.isStreaming).toBe(true));

    await act(async () => {
      harness.current.copilot.startNewConversation();
      p2 = harness.current.copilot.sendQuestion("Câu mới ngay lập tức");
    });

    await waitFor(() => expect(streamCount).toBe(2));
    const sessionsBeforeExistingEvent = sessionsGetCount;

    // Emit event: session for existing id=81 -> MUST NOT trigger redundant refreshSessions()
    await act(async () => {
      secondSse.pushText('event: session\ndata: {"session_id":81,"title":"Phiên đã có sẵn"}\n\n');
      secondSse.pushText('event: text_delta\ndata: {"delta":"Trả lời cho câu mới."}\n\n');
    });
    await waitFor(() =>
      expect(harness.current.copilot.streamingText).toBe("Trả lời cho câu mới.")
    );
    expect(sessionsGetCount).toBe(sessionsBeforeExistingEvent);

    await act(async () => {
      secondSse.pushText('event: meta\ndata: {"message_id":860,"mode":"internal"}\n\n');
      secondSse.pushText('event: done\ndata: {"ok":true}\n\n');
      secondSse.close();
      await Promise.all([p1, p2]);
    });

    // Thread contains ONLY the new conversation turn (old aborted turn did not leak)
    expect(harness.current.copilot.messages).toHaveLength(2);
    expect(harness.current.copilot.messages[0].text).toBe("Câu mới ngay lập tức");
    expect(harness.current.copilot.messages[1].text).toBe("Trả lời cho câu mới.");

    // 2. Empty 200 SSE EOF appends retryable error assistant message instead of silent exit
    await act(async () => {
      await harness.current.copilot.sendQuestion("Câu gây EOF rỗng");
    });
    const eofMsg = harness.current.copilot.messages.at(-1);
    expect(eofMsg?.role).toBe("assistant");
    expect(eofMsg?.isError).toBe(true);
    expect(eofMsg?.retryQuestion).toBe("Câu gây EOF rỗng");

    // 3. editAndResend clears messageId on edited optimistic user message (tested with active store)
    const editedUserId = harness.current.copilot.messages[0].id;
    // Give it a persisted messageId first by selecting session 81
    await act(async () => {
      await harness.current.copilot.selectSession(81);
    });
    expect(harness.current.copilot.messages[0].messageId).toBe(851);
    await act(async () => {
      await harness.current.copilot.editAndResend("db-851", "Câu đã sửa");
    });
    expect(harness.current.copilot.messages[0].messageId).toBeNull();
    expect(editedUserId).toBeTruthy();
    cleanup();

    // 4. When expired, editAndResend & regenerateLast trigger paywall and preserve messages untouched
    let paywallCalls = 0;
    const unsub = onPaywallRequired(() => {
      paywallCalls += 1;
    });
    const expFetch = vi.fn(async (input: RequestInfo | URL) => {
      const parsed = new URL(typeof input === "string" ? input : input.toString(), "http://localhost");
      if (parsed.pathname === "/api/v1/auth/me") return jsonResponse(MOCK_EXPIRED_ME, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions") return jsonResponse(existingSessions, 200);
      if (parsed.pathname === "/api/v1/copilot/sessions/81/messages") {
        return jsonResponse(
          [
            { id: 901, session_id: 81, role: "user", content: "Câu cũ hết hạn", created_at: "2026-11-24T08:00:00Z" },
            { id: 902, session_id: 81, role: "assistant", content: "Câu trả lời cần giữ nguyên", created_at: "2026-11-24T08:00:01Z" },
          ],
          200
        );
      }
      if (parsed.pathname === "/api/v1/copilot/memories") return jsonResponse([], 200);
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", expFetch);

    const qcExp = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const expHarness = renderCopilotHarness(qcExp);
    await waitFor(() => expect(expHarness.current.copilot.messages).toHaveLength(2));

    await act(async () => {
      await expHarness.current.copilot.editAndResend("db-901", "Sửa khi hết hạn");
      await expHarness.current.copilot.regenerateLast();
    });

    expect(paywallCalls).toBe(2);
    expect(expHarness.current.copilot.messages).toHaveLength(2);
    expect(expHarness.current.copilot.messages[0].text).toBe("Câu cũ hết hạn");
    expect(expHarness.current.copilot.messages[1].text).toBe("Câu trả lời cần giữ nguyên");
    unsub();
  });
});
