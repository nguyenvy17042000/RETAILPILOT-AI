import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useLocation, useNavigate } from "react-router-dom";

import type {
  ActionProposalData,
  ActionProposalStatus,
  CopilotActionConfirmResponse,
  CopilotAskRequest,
  CopilotAskResponse,
  CopilotCard,
  CopilotChatMessage,
  CopilotDraftPlanHandoffOut,
  CopilotFeedbackValue,
  CopilotStreamMetaData,
  CopilotToolStepOut,
  LiveToolStep,
  PersistedChatMessageOut,
  PersistedChatSessionOut,
  StoreMemoryCategory,
  StoreMemoryOut,
} from "../components/copilot/types";
import {
  ApiError,
  apiRequest,
  friendlyHttpStatusMessage,
  getAccessToken,
  triggerPaywall,
} from "./api";
import { useAuth } from "./auth";
import { useWorkspace, type DraftPlanHandoff, type HorizonDays } from "./workspace";

const PROPOSAL_INVALIDATION_KEYS: ReadonlyArray<readonly string[]> = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["pos-sync-config"],
];

const VALID_PROPOSAL_STATUSES = new Set<ActionProposalStatus>([
  "pending",
  "processing",
  "confirmed",
  "cancelled",
  "expired",
  "failed",
]);

export interface SendQuestionOptions {
  regenerateFromMessageId?: number | null;
  currentPage?: string;
  skipOptimisticUserMessage?: boolean;
  mentionedSkus?: string[];
}

export interface ConfirmProposalResult {
  ok: boolean;
  conflict?: boolean;
  status: ActionProposalStatus;
  message: string;
  proposal?: ActionProposalData;
  draft_plan_handoff?: CopilotDraftPlanHandoffOut | null;
}

export interface StoreMemoryPatch {
  category?: StoreMemoryCategory;
  content?: string;
  is_active?: boolean;
}

export interface CopilotContextValue {
  sessions: PersistedChatSessionOut[];
  sessionsLoading: boolean;
  activeSessionId: number | null;
  messages: CopilotChatMessage[];
  messagesLoading: boolean;
  memories: StoreMemoryOut[];
  memoriesLoading: boolean;
  isStreaming: boolean;
  liveToolSteps: LiveToolStep[];
  streamingText: string;
  liveCards: CopilotCard[];
  isOwner: boolean;
  isStaff: boolean;
  effectiveBudgetVnd: number;
  refreshSessions: () => Promise<PersistedChatSessionOut[]>;
  refreshMemories: () => Promise<StoreMemoryOut[]>;
  selectSession: (sessionId: number) => Promise<void>;
  startNewConversation: () => void;
  sendQuestion: (rawQuestion: string, opts?: SendQuestionOptions) => Promise<void>;
  stopStreaming: () => void;
  renameSession: (sessionId: number, title: string) => Promise<PersistedChatSessionOut>;
  togglePinSession: (sessionId: number, isPinned: boolean) => Promise<PersistedChatSessionOut>;
  deleteSession: (sessionId: number) => Promise<void>;
  confirmProposal: (proposalUid: string) => Promise<ConfirmProposalResult>;
  cancelProposal: (proposalUid: string) => Promise<ActionProposalData | null>;
  submitFeedback: (
    messageId: number,
    feedback: CopilotFeedbackValue,
    note?: string | null
  ) => Promise<void>;
  editAndResend: (messageLocalId: string, newText: string) => Promise<void>;
  regenerateLast: () => Promise<void>;
  createMemory: (category: StoreMemoryCategory, content: string) => Promise<StoreMemoryOut>;
  updateMemory: (id: number, patch: StoreMemoryPatch) => Promise<StoreMemoryOut>;
  deleteMemory: (id: number) => Promise<void>;
  applyDraftHandoff: (handoff: Omit<DraftPlanHandoff, "nonce">, targetPath?: string) => void;
}

const CopilotContext = createContext<CopilotContextValue | null>(null);

function toValidHorizon(value: number | null | undefined, fallback: HorizonDays): HorizonDays {
  if (value === 7 || value === 14 || value === 30) {
    return value;
  }
  return fallback;
}

function resolveCurrentPageKey(pathname: string): string {
  if (pathname.startsWith("/app/assistant") || pathname.startsWith("/app/copilot")) {
    return "copilot";
  }
  if (pathname.startsWith("/app/orders")) {
    return "orders";
  }
  if (pathname.startsWith("/app/products") || pathname.startsWith("/app/inventory")) {
    return "inventory";
  }
  if (pathname.startsWith("/app/forecast")) {
    return "forecast";
  }
  if (pathname.startsWith("/app/settings") || pathname.startsWith("/app/account")) {
    return "account";
  }
  if (pathname.startsWith("/app/connect")) {
    return "connect";
  }
  return "home";
}

function scaleDefaultBudget(
  defaultBudgetVnd: number | undefined,
  horizonDays: HorizonDays
): number {
  const base = Math.max(100_000, Math.round(defaultBudgetVnd || 6_000_000));
  if (horizonDays === 7) {
    return base;
  }
  return Math.max(100_000, Math.round((base * (horizonDays / 7)) / 1000) * 1000);
}

function sortSessions(list: PersistedChatSessionOut[]): PersistedChatSessionOut[] {
  return [...list].sort((a, b) => {
    const pinDiff = Number(Boolean(b.is_pinned)) - Number(Boolean(a.is_pinned));
    if (pinDiff !== 0) {
      return pinDiff;
    }
    const timeDiff = Date.parse(b.updated_at || "") - Date.parse(a.updated_at || "");
    if (Number.isFinite(timeDiff) && timeDiff !== 0) {
      return timeDiff;
    }
    return b.id - a.id;
  });
}

function isActionProposalStatus(value: unknown): value is ActionProposalStatus {
  return typeof value === "string" && VALID_PROPOSAL_STATUSES.has(value as ActionProposalStatus);
}

function isAbortError(err: unknown): boolean {
  if (err instanceof DOMException && err.name === "AbortError") {
    return true;
  }
  if (err instanceof Error && err.name === "AbortError") {
    return true;
  }
  return false;
}

function extractHttpErrorDetail(rawText: string, status: number): string {
  if (rawText) {
    try {
      const parsed = JSON.parse(rawText) as Record<string, unknown>;
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const d = parsed.detail;
        if (typeof d === "string" && d.trim()) {
          return d.trim();
        }
        if (d && typeof d === "object" && !Array.isArray(d)) {
          const obj = d as Record<string, unknown>;
          if (typeof obj.message === "string" && obj.message.trim()) {
            return obj.message.trim();
          }
          if (typeof obj.detail === "string" && obj.detail.trim()) {
            return obj.detail.trim();
          }
        }
        if (Array.isArray(d)) {
          const joined = d
            .map((item) =>
              item && typeof item === "object" && "msg" in item
                ? String((item as { msg: unknown }).msg)
                : ""
            )
            .filter(Boolean)
            .join(" ");
          if (joined) {
            return joined;
          }
        }
      }
    } catch {
      const trimmed = rawText.trim();
      if (trimmed && !trimmed.startsWith("<")) {
        return trimmed;
      }
    }
  }
  return friendlyHttpStatusMessage(status);
}

function mapPersistedMessage(row: PersistedChatMessageOut): CopilotChatMessage {
  return {
    id: `db-${row.id}`,
    messageId: row.id,
    role: row.role,
    text: row.content,
    intent: row.intent ?? null,
    highlights: row.highlights,
    action: row.action,
    usedCloudLlm: row.used_cloud_llm,
    toolsUsed: row.tools_used,
    securityBlocked: row.security_blocked,
    responseType: row.response_type || "text",
    mode: row.mode,
    maskedFinancials: row.masked_financials,
    context: row.context,
    data: row.data,
    cards: Array.isArray(row.cards) ? row.cards : [],
    actions: row.actions,
    followUps: row.follow_ups,
    toolSteps: row.tool_steps,
    dataScopeNote: row.data_scope_note,
    feedback: row.feedback ?? null,
    feedbackNote: row.feedback_note ?? null,
    createdAt: row.created_at,
  };
}

function mapAskResponseToMessage(response: CopilotAskResponse): CopilotChatMessage {
  return {
    id:
      typeof response.message_id === "number" && response.message_id > 0
        ? `db-${response.message_id}`
        : `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    messageId: response.message_id ?? null,
    role: "assistant",
    text: response.answer_text,
    intent: response.intent,
    highlights: response.highlights,
    action: response.action,
    usedCloudLlm: response.used_cloud_llm,
    toolsUsed: response.tools_used ?? [],
    securityBlocked: Boolean(response.security_blocked),
    responseType: response.response_type || "text",
    mode: response.mode,
    maskedFinancials: response.masked_financials,
    context: response.context,
    data: response.data,
    cards: Array.isArray(response.cards) ? response.cards : [],
    actions: response.actions,
    followUps: response.follow_ups,
    toolSteps: response.tool_steps,
    dataScopeNote: response.data_scope_note,
    feedback: response.feedback ?? null,
    feedbackNote: response.feedback_note ?? null,
    createdAt: new Date().toISOString(),
  };
}

interface ParsedSseFrame {
  event: string;
  data: Record<string, unknown>;
}

function parseSseFrameBlock(rawBlock: string): ParsedSseFrame | null {
  const lines = rawBlock.split("\n");
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    if (line.startsWith("event:")) {
      const value = line.slice(6).trim();
      if (value) {
        eventName = value;
      }
      continue;
    }
    if (line.startsWith("data:")) {
      const value = line.startsWith("data: ") ? line.slice(6) : line.slice(5);
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  const joined = dataLines.join("\n").trim();
  if (!joined || joined === "[DONE]") {
    return null;
  }

  try {
    const parsed = JSON.parse(joined);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return { event: eventName, data: parsed as Record<string, unknown> };
    }
    return { event: eventName, data: { value: parsed } };
  } catch {
    return null;
  }
}

function toPersistedToolSteps(
  metaSteps: CopilotToolStepOut[] | undefined,
  liveSteps: LiveToolStep[]
): CopilotToolStepOut[] {
  if (Array.isArray(metaSteps) && metaSteps.length > 0) {
    return metaSteps;
  }
  return liveSteps.map((step) => ({
    label: step.label,
    status: step.status === "failed" ? "failed" : "done",
  }));
}

export function CopilotProvider({ children }: { children: ReactNode }) {
  const { user, store, isExpired } = useAuth();
  const {
    horizonDays,
    draftBudgetVnd,
    activeBudgetVnd,
    selectedProduct,
    setDraftPlanHandoff,
  } = useWorkspace();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();

  const normalizedRole = (user?.role || "owner").toLowerCase();
  const isEmailVerified = Boolean(user) && user?.email_verified !== false;
  const isOwner = Boolean(user) && normalizedRole === "owner";
  const isStaff = Boolean(user) && normalizedRole === "staff";
  const isPublicSandbox = Boolean(user) && normalizedRole === "demo_guest";

  const [sessions, setSessions] = useState<PersistedChatSessionOut[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [activeSessionId, setActiveSessionId] = useState<number | null>(null);
  const [messages, setMessages] = useState<CopilotChatMessage[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [memories, setMemories] = useState<StoreMemoryOut[]>([]);
  const [memoriesLoading, setMemoriesLoading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const [liveToolSteps, setLiveToolSteps] = useState<LiveToolStep[]>([]);
  const [streamingText, setStreamingText] = useState("");
  const [liveCards, setLiveCards] = useState<CopilotCard[]>([]);

  const activeSessionIdRef = useRef<number | null>(null);
  const sessionsRef = useRef<PersistedChatSessionOut[]>([]);
  const messagesRef = useRef<CopilotChatMessage[]>([]);
  const isStreamingRef = useRef(false);
  const abortControllerRef = useRef<AbortController | null>(null);
  const abortReasonsRef = useRef<WeakMap<AbortController, "user_stop" | "reset">>(
    new WeakMap()
  );
  const inFlightProposalsRef = useRef<Set<string>>(new Set());
  const userInteractedRef = useRef(false);
  const sessionLoadGenRef = useRef(0);
  const tenantGenRef = useRef(0);
  const lastTenantKeyRef = useRef<string | null>(null);
  const hydratedTenantKeyRef = useRef<string | null>(null);

  useEffect(() => {
    activeSessionIdRef.current = activeSessionId;
  }, [activeSessionId]);

  useEffect(() => {
    sessionsRef.current = sessions;
  }, [sessions]);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  const effectiveBudgetVnd = useMemo(() => {
    if (activeBudgetVnd !== null && activeBudgetVnd > 0) {
      return Math.round(activeBudgetVnd);
    }
    if (draftBudgetVnd !== null && draftBudgetVnd > 0) {
      return Math.round(draftBudgetVnd);
    }
    return scaleDefaultBudget(store?.default_budget_vnd, horizonDays);
  }, [activeBudgetVnd, draftBudgetVnd, store?.default_budget_vnd, horizonDays]);

  const abortActiveStream = useCallback((reason: "user_stop" | "reset") => {
    const controller = abortControllerRef.current;
    if (controller) {
      abortReasonsRef.current.set(controller, reason);
      controller.abort();
    }
    if (reason === "reset") {
      abortControllerRef.current = null;
      isStreamingRef.current = false;
      setIsStreaming(false);
    }
  }, []);

  const refreshSessions = useCallback(async (): Promise<PersistedChatSessionOut[]> => {
    const gen = tenantGenRef.current;
    if (!store?.id || !user?.id || !isEmailVerified || isPublicSandbox) {
      setSessions([]);
      sessionsRef.current = [];
      return [];
    }
    setSessionsLoading(true);
    try {
      const list = await apiRequest<PersistedChatSessionOut[]>("/api/v1/copilot/sessions", {
        method: "GET",
      });
      if (gen !== tenantGenRef.current) {
        return [];
      }
      const normalized = Array.isArray(list) ? sortSessions(list) : [];
      setSessions(normalized);
      sessionsRef.current = normalized;
      return normalized;
    } catch {
      return [];
    } finally {
      if (gen === tenantGenRef.current) {
        setSessionsLoading(false);
      }
    }
  }, [store?.id, user?.id, isEmailVerified, isPublicSandbox]);

  const refreshMemories = useCallback(async (): Promise<StoreMemoryOut[]> => {
    const gen = tenantGenRef.current;
    if (!store?.id || !isOwner || !isEmailVerified) {
      setMemories([]);
      return [];
    }
    setMemoriesLoading(true);
    try {
      const list = await apiRequest<StoreMemoryOut[]>("/api/v1/copilot/memories", {
        method: "GET",
      });
      if (gen !== tenantGenRef.current) {
        return [];
      }
      const normalized = Array.isArray(list) ? list : [];
      setMemories(normalized);
      return normalized;
    } catch {
      return [];
    } finally {
      if (gen === tenantGenRef.current) {
        setMemoriesLoading(false);
      }
    }
  }, [store?.id, isOwner, isEmailVerified]);

  const selectSession = useCallback(
    async (sessionId: number): Promise<void> => {
      abortActiveStream("reset");
      userInteractedRef.current = true;
      const loadGen = ++sessionLoadGenRef.current;
      const tenantGen = tenantGenRef.current;

      setActiveSessionId(sessionId);
      activeSessionIdRef.current = sessionId;
      setLiveToolSteps([]);
      setStreamingText("");
      setLiveCards([]);
      setMessagesLoading(true);

      try {
        const persisted = await apiRequest<PersistedChatMessageOut[]>(
          `/api/v1/copilot/sessions/${sessionId}/messages`,
          { method: "GET" }
        );
        if (loadGen !== sessionLoadGenRef.current || tenantGen !== tenantGenRef.current) {
          return;
        }
        const mapped = Array.isArray(persisted) ? persisted.map(mapPersistedMessage) : [];
        setMessages(mapped);
        messagesRef.current = mapped;
      } catch {
        if (loadGen === sessionLoadGenRef.current && tenantGen === tenantGenRef.current) {
          setMessages([]);
          messagesRef.current = [];
        }
      } finally {
        if (loadGen === sessionLoadGenRef.current && tenantGen === tenantGenRef.current) {
          setMessagesLoading(false);
        }
      }
    },
    [abortActiveStream]
  );

  const startNewConversation = useCallback(() => {
    abortActiveStream("reset");
    sessionLoadGenRef.current += 1;
    userInteractedRef.current = true;
    setActiveSessionId(null);
    activeSessionIdRef.current = null;
    setMessages([]);
    messagesRef.current = [];
    setMessagesLoading(false);
    setLiveToolSteps([]);
    setStreamingText("");
    setLiveCards([]);
  }, [abortActiveStream]);

  // Reset state strictly on tenant/user switch (and never hydrate unverified users) — NEVER on route navigation.
  const tenantKey = store?.id && user?.id && isEmailVerified ? `${store.id}:${user.id}` : null;

  useEffect(() => {
    const prevKey = lastTenantKeyRef.current;
    if (prevKey === tenantKey) {
      return;
    }
    tenantGenRef.current += 1;
    lastTenantKeyRef.current = tenantKey;
    if (prevKey === null) {
      return;
    }
    hydratedTenantKeyRef.current = null;
    userInteractedRef.current = false;
    sessionLoadGenRef.current += 1;
    inFlightProposalsRef.current.clear();
    abortActiveStream("reset");
    setSessions([]);
    sessionsRef.current = [];
    setSessionsLoading(false);
    setActiveSessionId(null);
    activeSessionIdRef.current = null;
    setMessages([]);
    messagesRef.current = [];
    setMessagesLoading(false);
    setMemories([]);
    setMemoriesLoading(false);
    setLiveToolSteps([]);
    setStreamingText("");
    setLiveCards([]);
  }, [tenantKey, abortActiveStream]);

  // Hydrate sessions (and latest session messages if none loaded yet) + Owner memories once per tenant/user
  useEffect(() => {
    if (!tenantKey || hydratedTenantKeyRef.current === tenantKey) {
      return;
    }
    hydratedTenantKeyRef.current = tenantKey;
    const gen = tenantGenRef.current;
    let cancelled = false;
    let completed = false;

    void (async () => {
      try {
        const list = await refreshSessions();
        if (cancelled || gen !== tenantGenRef.current) {
          return;
        }
        if (
          !userInteractedRef.current &&
          list.length > 0 &&
          activeSessionIdRef.current === null &&
          messagesRef.current.length === 0
        ) {
          const latest = list[0];
          const loadGen = ++sessionLoadGenRef.current;
          setMessagesLoading(true);
          try {
            const persisted = await apiRequest<PersistedChatMessageOut[]>(
              `/api/v1/copilot/sessions/${latest.id}/messages`,
              { method: "GET" }
            );
            if (
              cancelled ||
              gen !== tenantGenRef.current ||
              userInteractedRef.current ||
              loadGen !== sessionLoadGenRef.current
            ) {
              return;
            }
            if (Array.isArray(persisted) && persisted.length > 0) {
              setActiveSessionId(latest.id);
              activeSessionIdRef.current = latest.id;
              const mapped = persisted.map(mapPersistedMessage);
              setMessages(mapped);
              messagesRef.current = mapped;
            }
          } catch {
            // Ignore if messages cannot be fetched during initial hydration.
          } finally {
            if (
              !cancelled &&
              gen === tenantGenRef.current &&
              loadGen === sessionLoadGenRef.current
            ) {
              setMessagesLoading(false);
            }
          }
        }
        if (!cancelled && gen === tenantGenRef.current) {
          completed = true;
        }
      } catch {
        // Ignore hydration errors.
      }
    })();

    if (isOwner && isEmailVerified) {
      void refreshMemories();
    }

    return () => {
      cancelled = true;
      if (!completed && hydratedTenantKeyRef.current === tenantKey) {
        hydratedTenantKeyRef.current = null;
      }
    };
  }, [tenantKey, isOwner, isEmailVerified, refreshSessions, refreshMemories]);

  // Cleanup any open stream on unmount
  useEffect(() => {
    return () => {
      abortActiveStream("reset");
    };
  }, [abortActiveStream]);

  const updateProposalCardInState = useCallback(
    (
      proposalUid: string,
      updater: (current: ActionProposalData) => ActionProposalData
    ) => {
      const patchCards = (cards: CopilotCard[] | undefined): CopilotCard[] | undefined => {
        if (!cards || cards.length === 0) {
          return cards;
        }
        let changed = false;
        const next = cards.map((card) => {
          if (card.card_type !== "action_proposal") {
            return card;
          }
          const raw = card.data as unknown as ActionProposalData;
          if (raw?.proposal_uid !== proposalUid) {
            return card;
          }
          changed = true;
          return {
            ...card,
            data: updater(raw) as unknown as Record<string, unknown>,
          };
        });
        return changed ? next : cards;
      };

      setMessages((prev) => {
        const next = prev.map((msg) => {
          const patched = patchCards(msg.cards);
          return patched === msg.cards ? msg : { ...msg, cards: patched };
        });
        messagesRef.current = next;
        return next;
      });

      setLiveCards((prev) => patchCards(prev) ?? prev);
    },
    []
  );

  const applyDraftHandoff = useCallback(
    (handoff: Omit<DraftPlanHandoff, "nonce">, targetPath = "/app/orders") => {
      const nonce = `handoff-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setDraftPlanHandoff({
        budgetVnd: Math.round(handoff.budgetVnd),
        horizonDays: toValidHorizon(handoff.horizonDays, horizonDays),
        itemOverrides: { ...handoff.itemOverrides },
        sourceNote: handoff.sourceNote ?? null,
        nonce,
      });
      navigate(targetPath);
    },
    [horizonDays, navigate, setDraftPlanHandoff]
  );

  const stopStreaming = useCallback(() => {
    abortActiveStream("user_stop");
  }, [abortActiveStream]);

  const sendQuestion = useCallback(
    async (rawQuestion: string, opts?: SendQuestionOptions): Promise<void> => {
      const trimmed = rawQuestion.trim();
      if (!trimmed || isStreamingRef.current) {
        return;
      }

      if (isExpired) {
        triggerPaywall(
          "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để hỏi Trợ lý AI."
        );
        return;
      }

      userInteractedRef.current = true;
      const skipUserBubble =
        opts?.skipOptimisticUserMessage ?? Boolean(opts?.regenerateFromMessageId);

      if (!skipUserBubble) {
        const userMsg: CopilotChatMessage = {
          id: `user-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          role: "user",
          text: trimmed,
          createdAt: new Date().toISOString(),
        };
        setMessages((prev) => {
          const next = [...prev, userMsg];
          messagesRef.current = next;
          return next;
        });
      }

      if (isPublicSandbox) {
        isStreamingRef.current = true;
        setIsStreaming(true);
        try {
          const sandboxRes = await apiRequest<{
            answer: string;
            mode: string;
            suggested_questions?: string[];
          }>("/api/v1/copilot/public-demo-ask", {
            method: "POST",
            json: {
              question: trimmed,
              horizon_days: horizonDays,
              current_budget_vnd: effectiveBudgetVnd,
              current_page: opts?.currentPage ?? resolveCurrentPageKey(location.pathname),
            },
          });
          const assistantMsg: CopilotChatMessage = {
            id: `sandbox-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            role: "assistant",
            text: sandboxRes.answer,
            mode: "internal",
            followUps: Array.isArray(sandboxRes.suggested_questions)
              ? sandboxRes.suggested_questions
              : [],
            dataScopeNote: "Chế độ xem thử cửa hàng mẫu (7,5 tháng · không tốn lượt AI).",
            createdAt: new Date().toISOString(),
          };
          setMessages((prev) => {
            const next = [...prev, assistantMsg];
            messagesRef.current = next;
            return next;
          });
        } catch (err) {
          const detail =
            err instanceof ApiError
              ? err.detail
              : "Không thể trả lời lúc này. Vui lòng thử lại sau ít giây.";
          const errMsg: CopilotChatMessage = {
            id: `sandbox-err-${Date.now()}`,
            role: "assistant",
            text: detail,
            isError: true,
            createdAt: new Date().toISOString(),
          };
          setMessages((prev) => {
            const next = [...prev, errMsg];
            messagesRef.current = next;
            return next;
          });
        } finally {
          isStreamingRef.current = false;
          setIsStreaming(false);
        }
        return;
      }

      const currentSessionId = activeSessionIdRef.current;
      const payload: CopilotAskRequest = {
        question: trimmed,
        horizon_days: horizonDays,
        current_budget_vnd: effectiveBudgetVnd,
        current_page: opts?.currentPage ?? resolveCurrentPageKey(location.pathname),
        ...(selectedProduct ? { selected_sku: selectedProduct.sku } : {}),
        ...(opts?.mentionedSkus && opts.mentionedSkus.length > 0
          ? { mentioned_skus: opts.mentionedSkus }
          : {}),
        ...(store?.active_upload_id ? { active_upload_id: store.active_upload_id } : {}),
        ...(currentSessionId !== null && currentSessionId > 0
          ? { session_id: currentSessionId }
          : {}),
        ...(opts?.regenerateFromMessageId
          ? { regenerate_from_message_id: opts.regenerateFromMessageId }
          : {}),
      };

      const controller = new AbortController();
      abortControllerRef.current = controller;
      isStreamingRef.current = true;
      setIsStreaming(true);
      setLiveToolSteps([]);
      setStreamingText("");
      setLiveCards([]);

      let accText = "";
      const accCards: CopilotCard[] = [];
      const accToolSteps: LiveToolStep[] = [];
      let accMeta: CopilotStreamMetaData = {};
      let committed = false;

      const appendMessage = (msg: CopilotChatMessage) => {
        setMessages((prev) => {
          const next = [...prev, msg];
          messagesRef.current = next;
          return next;
        });
      };

      const commitFinalAssistantMessage = () => {
        if (committed) {
          return;
        }
        committed = true;
        const usedCloud =
          typeof accMeta.used_cloud_llm === "boolean"
            ? accMeta.used_cloud_llm
            : accMeta.mode === "cloud_full" || accMeta.mode === "cloud_masked";
        const finalized: CopilotChatMessage = {
          id:
            typeof accMeta.message_id === "number" && accMeta.message_id > 0
              ? `db-${accMeta.message_id}`
              : `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          messageId: typeof accMeta.message_id === "number" ? accMeta.message_id : null,
          role: "assistant",
          text: accText,
          intent: accMeta.intent ?? null,
          highlights: accMeta.highlights,
          action: accMeta.action ?? null,
          usedCloudLlm: usedCloud,
          toolsUsed: Array.isArray(accMeta.tools_used)
            ? accMeta.tools_used
            : accToolSteps.map((s) => s.tool_name).filter(Boolean),
          securityBlocked: Boolean(accMeta.security_blocked),
          responseType: accMeta.response_type ?? "text",
          mode: accMeta.mode,
          maskedFinancials: accMeta.masked_financials,
          context: accMeta.context,
          data: accMeta.data ?? null,
          cards: [...accCards],
          actions: Array.isArray(accMeta.actions) ? accMeta.actions : [],
          followUps: Array.isArray(accMeta.follow_ups) ? accMeta.follow_ups : [],
          toolSteps: toPersistedToolSteps(accMeta.tool_steps, accToolSteps),
          dataScopeNote: accMeta.data_scope_note ?? null,
          feedback: null,
          feedbackNote: null,
          createdAt: new Date().toISOString(),
        };
        appendMessage(finalized);
        setLiveToolSteps([]);
        setStreamingText("");
        setLiveCards([]);
        void refreshSessions();
      };

      const handleSseEvent = (frame: ParsedSseFrame) => {
        if (controller.signal.aborted) {
          return;
        }
        const { event, data } = frame;
        if (event === "session") {
          const sid = Number(data.session_id);
          if (Number.isFinite(sid) && sid > 0) {
            setActiveSessionId(sid);
            activeSessionIdRef.current = sid;
            if (!sessionsRef.current.some((s) => s.id === sid)) {
              void refreshSessions();
            }
          }
          return;
        }

        if (event === "tool_start") {
          const toolId = String(data.tool_id || `tool-${accToolSteps.length + 1}`);
          const nextStep: LiveToolStep = {
            tool_id: toolId,
            tool_name: String(data.tool_name || ""),
            label: String(data.label || "Đang phân tích dữ liệu..."),
            status: "running",
          };
          const existingIdx = accToolSteps.findIndex((s) => s.tool_id === toolId);
          if (existingIdx >= 0) {
            accToolSteps[existingIdx] = nextStep;
          } else {
            accToolSteps.push(nextStep);
          }
          setLiveToolSteps([...accToolSteps]);
          return;
        }

        if (event === "tool_done") {
          const toolId = String(data.tool_id || "");
          const toolName = String(data.tool_name || "");
          const statusVal: "done" | "failed" = data.status === "failed" ? "failed" : "done";
          let idx = accToolSteps.findIndex((s) => toolId && s.tool_id === toolId);
          if (idx < 0 && toolName) {
            for (let i = accToolSteps.length - 1; i >= 0; i -= 1) {
              if (accToolSteps[i].tool_name === toolName && accToolSteps[i].status === "running") {
                idx = i;
                break;
              }
            }
          }
          if (idx >= 0) {
            accToolSteps[idx] = {
              ...accToolSteps[idx],
              label:
                typeof data.label === "string" && data.label.trim()
                  ? data.label
                  : accToolSteps[idx].label,
              status: statusVal,
            };
          } else {
            accToolSteps.push({
              tool_id: toolId || `tool-${accToolSteps.length + 1}`,
              tool_name: toolName,
              label: String(data.label || "Đã hoàn tất phân tích"),
              status: statusVal,
            });
          }
          setLiveToolSteps([...accToolSteps]);
          return;
        }

        if (event === "card") {
          const cardType = typeof data.card_type === "string" ? data.card_type : "";
          if (cardType) {
            const cardData =
              data.data && typeof data.data === "object" && !Array.isArray(data.data)
                ? (data.data as Record<string, unknown>)
                : {};
            accCards.push({ card_type: cardType, data: cardData });
            setLiveCards([...accCards]);
          }
          return;
        }

        if (event === "text_delta") {
          const delta = typeof data.delta === "string" ? data.delta : "";
          if (delta) {
            accText += delta;
            setStreamingText(accText);
          }
          return;
        }

        if (event === "meta") {
          accMeta = {
            ...accMeta,
            ...(data as unknown as CopilotStreamMetaData),
          };
          return;
        }

        if (event === "done") {
          commitFinalAssistantMessage();
          return;
        }

        if (event === "error") {
          committed = true;
          const detail =
            typeof data.detail === "string" && data.detail.trim()
              ? data.detail.trim()
              : "Không thể hoàn tất câu trả lời. Bạn vui lòng thử lại sau ít giây.";
          appendMessage({
            id: `error-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            role: "assistant",
            text: detail,
            isError: true,
            retryQuestion: data.retryable === false ? undefined : trimmed,
            createdAt: new Date().toISOString(),
          });
          setLiveToolSteps([]);
          setStreamingText("");
          setLiveCards([]);
        }
      };

      const runJsonFallback = async () => {
        const resp = await apiRequest<CopilotAskResponse>("/api/v1/copilot/ask", {
          method: "POST",
          json: payload,
          signal: controller.signal,
        });
        if (controller.signal.aborted) {
          throw new DOMException("Aborted", "AbortError");
        }
        if (typeof resp.session_id === "number" && resp.session_id > 0) {
          setActiveSessionId(resp.session_id);
          activeSessionIdRef.current = resp.session_id;
          void refreshSessions();
        }
        committed = true;
        appendMessage(mapAskResponseToMessage(resp));
      };

      try {
        const headers = new Headers({
          Accept: "text/event-stream",
          "Content-Type": "application/json",
        });
        const token = getAccessToken();
        if (token) {
          headers.set("Authorization", `Bearer ${token}`);
        }

        const response = await fetch("/api/v1/copilot/ask/stream", {
          method: "POST",
          headers,
          body: JSON.stringify(payload),
          credentials: "include",
          signal: controller.signal,
        });
        if (controller.signal.aborted) {
          throw new DOMException("Aborted", "AbortError");
        }

        if (response.status === 402) {
          const rawText = await response.text();
          if (controller.signal.aborted) {
            throw new DOMException("Aborted", "AbortError");
          }
          triggerPaywall(extractHttpErrorDetail(rawText, 402));
          committed = true;
          return;
        }

        const contentType = (response.headers.get("content-type") || "").toLowerCase();
        const shouldFallbackToAsk =
          response.status === 404 ||
          response.status === 405 ||
          (response.ok && !contentType.includes("text/event-stream"));

        if (shouldFallbackToAsk) {
          await runJsonFallback();
          return;
        }

        if (!response.ok) {
          const rawText = await response.text();
          if (controller.signal.aborted) {
            throw new DOMException("Aborted", "AbortError");
          }
          const detail = extractHttpErrorDetail(rawText, response.status);
          committed = true;
          appendMessage({
            id: `error-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            role: "assistant",
            text: detail,
            isError: true,
            retryQuestion: trimmed,
            createdAt: new Date().toISOString(),
          });
          return;
        }

        if (!response.body) {
          await runJsonFallback();
          return;
        }

        const reader = response.body.getReader();
        if (controller.signal.aborted) {
          void reader.cancel().catch(() => undefined);
          try {
            reader.releaseLock();
          } catch {
            // Ignore reader release error on pre-aborted stream.
          }
          throw new DOMException("Aborted", "AbortError");
        }

        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        const onSignalAbort = () => {
          void reader.cancel().catch(() => undefined);
        };
        controller.signal.addEventListener("abort", onSignalAbort, { once: true });

        try {
          while (true) {
            const { done, value } = await reader.read();
            if (controller.signal.aborted) {
              throw new DOMException("Aborted", "AbortError");
            }
            if (done) {
              break;
            }
            if (value && value.byteLength > 0) {
              const decoded = decoder.decode(value, { stream: true });
              buffer = (buffer + decoded).replace(/\r\n/g, "\n");
              let boundary = buffer.indexOf("\n\n");
              while (boundary !== -1) {
                const rawBlock = buffer.slice(0, boundary);
                buffer = buffer.slice(boundary + 2);
                const parsed = parseSseFrameBlock(rawBlock);
                if (parsed) {
                  handleSseEvent(parsed);
                }
                boundary = buffer.indexOf("\n\n");
              }
            }
          }

          // Flush decoder tail & any final frame without trailing blank line
          const tail = decoder.decode();
          if (tail) {
            buffer = (buffer + tail).replace(/\r\n/g, "\n");
          }
          if (buffer.trim()) {
            const blocks = buffer.split("\n\n");
            for (const block of blocks) {
              const parsed = parseSseFrameBlock(block);
              if (parsed) {
                handleSseEvent(parsed);
              }
            }
          }

          if (!committed && !controller.signal.aborted) {
            if (accText.length > 0 || accCards.length > 0) {
              commitFinalAssistantMessage();
            } else {
              committed = true;
              appendMessage({
                id: `error-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
                role: "assistant",
                text: "Kết nối phản hồi kết thúc sớm trước khi nhận được câu trả lời. Bạn vui lòng thử lại.",
                isError: true,
                retryQuestion: trimmed,
                createdAt: new Date().toISOString(),
              });
            }
          }
        } finally {
          controller.signal.removeEventListener("abort", onSignalAbort);
          try {
            reader.releaseLock();
          } catch {
            // Reader may already be cancelled/released.
          }
        }
      } catch (err) {
        if (isAbortError(err)) {
          const abortReason = abortReasonsRef.current.get(controller) ?? null;
          if (abortReason === "user_stop" && !committed) {
            committed = true;
            const hasPartial = accText.trim().length > 0 || accCards.length > 0;
            if (hasPartial) {
              const stoppedText = accText.trim()
                ? `${accText.trimEnd()}\n\n*(Đã dừng phản hồi theo yêu cầu của bạn.)*`
                : "Đã dừng phản hồi theo yêu cầu của bạn.";
              appendMessage({
                id: `stopped-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
                role: "assistant",
                text: stoppedText,
                cards: [...accCards],
                toolSteps: toPersistedToolSteps(accMeta.tool_steps, accToolSteps),
                retryQuestion: trimmed,
                createdAt: new Date().toISOString(),
              });
            } else {
              appendMessage({
                id: `aborted-${Date.now()}`,
                role: "assistant",
                text: "Đã dừng phản hồi theo yêu cầu của bạn.",
                isError: true,
                retryQuestion: trimmed,
                createdAt: new Date().toISOString(),
              });
            }
          }
          return;
        }

        if (err instanceof ApiError && err.status === 402) {
          return;
        }

        const detail =
          err instanceof ApiError
            ? err.detail
            : "Hiện chưa kết nối được với Trợ lý AI. Bạn vui lòng thử lại sau ít giây.";
        if (!committed) {
          appendMessage({
            id: `error-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            role: "assistant",
            text: detail,
            isError: true,
            retryQuestion: trimmed,
            createdAt: new Date().toISOString(),
          });
        }
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
          isStreamingRef.current = false;
          setIsStreaming(false);
          setLiveToolSteps([]);
          setStreamingText("");
          setLiveCards([]);
        }
      }
    },
    [
      isExpired,
      isPublicSandbox,
      horizonDays,
      effectiveBudgetVnd,
      location.pathname,
      selectedProduct,
      store?.active_upload_id,
      refreshSessions,
    ]
  );

  const renameSession = useCallback(
    async (sessionId: number, title: string): Promise<PersistedChatSessionOut> => {
      const updated = await apiRequest<PersistedChatSessionOut>(
        `/api/v1/copilot/sessions/${sessionId}`,
        {
          method: "PATCH",
          json: { title: title.trim() },
        }
      );
      setSessions((prev) => {
        const next = sortSessions(
          prev.map((s) => (s.id === sessionId ? { ...s, ...updated } : s))
        );
        sessionsRef.current = next;
        return next;
      });
      return updated;
    },
    []
  );

  const togglePinSession = useCallback(
    async (sessionId: number, isPinned: boolean): Promise<PersistedChatSessionOut> => {
      const updated = await apiRequest<PersistedChatSessionOut>(
        `/api/v1/copilot/sessions/${sessionId}`,
        {
          method: "PATCH",
          json: { is_pinned: isPinned },
        }
      );
      setSessions((prev) => {
        const next = sortSessions(
          prev.map((s) => (s.id === sessionId ? { ...s, ...updated } : s))
        );
        sessionsRef.current = next;
        return next;
      });
      return updated;
    },
    []
  );

  const deleteSession = useCallback(
    async (sessionId: number): Promise<void> => {
      await apiRequest<{ ok: boolean; deleted_session_id: number }>(
        `/api/v1/copilot/sessions/${sessionId}`,
        { method: "DELETE" }
      );
      setSessions((prev) => {
        const next = prev.filter((s) => s.id !== sessionId);
        sessionsRef.current = next;
        return next;
      });
      if (activeSessionIdRef.current === sessionId) {
        startNewConversation();
      }
    },
    [startNewConversation]
  );

  const confirmProposal = useCallback(
    async (proposalUid: string): Promise<ConfirmProposalResult> => {
      if (inFlightProposalsRef.current.has(proposalUid)) {
        return {
          ok: false,
          status: "processing",
          message: "Hành động này đang được xử lý, vui lòng chờ trong giây lát.",
        };
      }
      inFlightProposalsRef.current.add(proposalUid);

      try {
        const resp = await apiRequest<CopilotActionConfirmResponse>(
          `/api/v1/copilot/actions/${encodeURIComponent(proposalUid)}/confirm`,
          { method: "POST" }
        );

        const nextProposal: ActionProposalData = {
          ...resp.proposal,
          status: resp.proposal?.status || "confirmed",
          result: resp.proposal?.result ?? resp.result ?? null,
        };

        updateProposalCardInState(proposalUid, (current) => ({
          ...current,
          ...nextProposal,
          result: nextProposal.result ?? current.result ?? null,
        }));

        await Promise.all(
          PROPOSAL_INVALIDATION_KEYS.map((queryKey) =>
            queryClient.invalidateQueries({ queryKey })
          )
        );

        if (
          isOwner &&
          (nextProposal.action_type === "save_store_memory" ||
            nextProposal.action_type === "delete_store_memory")
        ) {
          void refreshMemories();
        }

        if (resp.draft_plan_handoff) {
          const rawHandoff = resp.draft_plan_handoff;
          applyDraftHandoff({
            budgetVnd: Number(rawHandoff.budget_vnd),
            horizonDays: toValidHorizon(rawHandoff.horizon_days, horizonDays),
            itemOverrides: rawHandoff.item_overrides ?? {},
            sourceNote: rawHandoff.source_note ?? null,
          });
        }

        return {
          ok: Boolean(resp.ok),
          status: nextProposal.status,
          message: resp.message,
          proposal: nextProposal,
          draft_plan_handoff: resp.draft_plan_handoff ?? null,
        };
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          const payloadObj = err.payload;
          const nestedProposal =
            payloadObj?.proposal && typeof payloadObj.proposal === "object"
              ? (payloadObj.proposal as Partial<ActionProposalData>)
              : undefined;
          const rawStatus = payloadObj?.status ?? nestedProposal?.status;
          const explicitServerStatus: ActionProposalStatus | null =
            isActionProposalStatus(rawStatus) ? rawStatus : null;

          let existingStatus: ActionProposalStatus | null = null;
          for (const msg of messagesRef.current) {
            for (const card of msg.cards ?? []) {
              if (card.card_type === "action_proposal") {
                const raw = card.data as unknown as ActionProposalData;
                if (raw?.proposal_uid === proposalUid && isActionProposalStatus(raw.status)) {
                  existingStatus = raw.status;
                  break;
                }
              }
            }
            if (existingStatus) {
              break;
            }
          }

          const conflictStatus: ActionProposalStatus =
            explicitServerStatus ??
            (existingStatus === "confirmed" || existingStatus === "cancelled"
              ? existingStatus
              : "expired");

          updateProposalCardInState(proposalUid, (current) => {
            const nextStatus: ActionProposalStatus =
              explicitServerStatus ??
              (current.status === "confirmed" || current.status === "cancelled"
                ? current.status
                : "expired");
            return {
              ...current,
              ...(nestedProposal ?? {}),
              status: nextStatus,
            };
          });

          return {
            ok: false,
            conflict: true,
            status: conflictStatus,
            message: err.detail,
            proposal: nestedProposal as ActionProposalData | undefined,
          };
        }
        throw err;
      } finally {
        inFlightProposalsRef.current.delete(proposalUid);
      }
    },
    [
      updateProposalCardInState,
      queryClient,
      isOwner,
      refreshMemories,
      applyDraftHandoff,
      horizonDays,
    ]
  );

  const cancelProposal = useCallback(
    async (proposalUid: string): Promise<ActionProposalData | null> => {
      if (inFlightProposalsRef.current.has(proposalUid)) {
        return null;
      }
      inFlightProposalsRef.current.add(proposalUid);
      try {
        const resp = await apiRequest<ActionProposalData>(
          `/api/v1/copilot/actions/${encodeURIComponent(proposalUid)}/cancel`,
          { method: "POST" }
        );
        const nextStatus: ActionProposalStatus = isActionProposalStatus(resp?.status)
          ? resp.status
          : "cancelled";
        updateProposalCardInState(proposalUid, (current) => ({
          ...current,
          ...(resp ?? {}),
          status: nextStatus,
        }));
        return resp ? { ...resp, status: nextStatus } : null;
      } finally {
        inFlightProposalsRef.current.delete(proposalUid);
      }
    },
    [updateProposalCardInState]
  );

  const submitFeedback = useCallback(
    async (
      messageId: number,
      feedback: CopilotFeedbackValue,
      note?: string | null
    ): Promise<void> => {
      const updated = await apiRequest<PersistedChatMessageOut>(
        `/api/v1/copilot/messages/${messageId}/feedback`,
        {
          method: "POST",
          json: {
            feedback,
            note: note ?? null,
          },
        }
      );

      setMessages((prev) => {
        const next = prev.map((msg) => {
          if (msg.messageId !== messageId && msg.id !== `db-${messageId}`) {
            return msg;
          }
          return {
            ...msg,
            feedback: updated.feedback ?? feedback,
            feedbackNote:
              updated.feedback_note !== undefined
                ? updated.feedback_note
                : feedback !== null
                  ? (note ?? null)
                  : null,
          };
        });
        messagesRef.current = next;
        return next;
      });
    },
    []
  );

  const editAndResend = useCallback(
    async (messageLocalId: string, newText: string): Promise<void> => {
      const trimmed = newText.trim();
      if (!trimmed || isStreamingRef.current) {
        return;
      }
      if (isExpired) {
        triggerPaywall(
          "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để hỏi Trợ lý AI."
        );
        return;
      }
      const current = messagesRef.current;
      const idx = current.findIndex((m) => m.id === messageLocalId && m.role === "user");
      if (idx < 0) {
        await sendQuestion(trimmed);
        return;
      }

      const targetUserMsg = current[idx];
      const nextAssistantMsg = current.slice(idx + 1).find((m) => m.role === "assistant");
      const regenerateId = targetUserMsg.messageId ?? nextAssistantMsg?.messageId ?? null;

      const updatedUserMsg: CopilotChatMessage = {
        ...targetUserMsg,
        messageId: null,
        text: trimmed,
        createdAt: new Date().toISOString(),
      };
      const sliced = [...current.slice(0, idx), updatedUserMsg];
      setMessages(sliced);
      messagesRef.current = sliced;

      await sendQuestion(trimmed, {
        regenerateFromMessageId: regenerateId,
        skipOptimisticUserMessage: true,
      });
    },
    [isExpired, sendQuestion]
  );

  const regenerateLast = useCallback(async (): Promise<void> => {
    if (isStreamingRef.current) {
      return;
    }
    if (isExpired) {
      triggerPaywall(
        "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để hỏi Trợ lý AI."
      );
      return;
    }
    const current = messagesRef.current;
    let lastUserIdx = -1;
    for (let i = current.length - 1; i >= 0; i -= 1) {
      if (current[i].role === "user") {
        lastUserIdx = i;
        break;
      }
    }
    if (lastUserIdx < 0) {
      return;
    }

    const lastUserMsg = current[lastUserIdx];
    const trailingAssistant = current
      .slice(lastUserIdx + 1)
      .reverse()
      .find((m) => m.role === "assistant");
    const regenerateId = trailingAssistant?.messageId ?? lastUserMsg.messageId ?? null;

    const sliced = current.slice(0, lastUserIdx + 1);
    setMessages(sliced);
    messagesRef.current = sliced;

    await sendQuestion(lastUserMsg.text, {
      regenerateFromMessageId: regenerateId,
      skipOptimisticUserMessage: true,
    });
  }, [isExpired, sendQuestion]);

  const createMemory = useCallback(
    async (category: StoreMemoryCategory, content: string): Promise<StoreMemoryOut> => {
      if (!isOwner) {
        throw new ApiError(403, "Chỉ chủ cửa hàng mới có quyền quản lý Quy tắc cửa hàng.");
      }
      const created = await apiRequest<StoreMemoryOut>("/api/v1/copilot/memories", {
        method: "POST",
        json: {
          category,
          content: content.trim(),
          source: "user",
        },
      });
      setMemories((prev) => [created, ...prev]);
      return created;
    },
    [isOwner]
  );

  const updateMemory = useCallback(
    async (id: number, patch: StoreMemoryPatch): Promise<StoreMemoryOut> => {
      if (!isOwner) {
        throw new ApiError(403, "Chỉ chủ cửa hàng mới có quyền quản lý Quy tắc cửa hàng.");
      }
      const updated = await apiRequest<StoreMemoryOut>(`/api/v1/copilot/memories/${id}`, {
        method: "PATCH",
        json: patch,
      });
      setMemories((prev) => prev.map((item) => (item.id === id ? updated : item)));
      return updated;
    },
    [isOwner]
  );

  const deleteMemory = useCallback(
    async (id: number): Promise<void> => {
      if (!isOwner) {
        throw new ApiError(403, "Chỉ chủ cửa hàng mới có quyền quản lý Quy tắc cửa hàng.");
      }
      await apiRequest<{ ok: boolean; deleted_memory_id: number }>(
        `/api/v1/copilot/memories/${id}`,
        { method: "DELETE" }
      );
      setMemories((prev) => prev.filter((item) => item.id !== id));
    },
    [isOwner]
  );

  const value = useMemo<CopilotContextValue>(
    () => ({
      sessions,
      sessionsLoading,
      activeSessionId,
      messages,
      messagesLoading,
      memories,
      memoriesLoading,
      isStreaming,
      liveToolSteps,
      streamingText,
      liveCards,
      isOwner,
      isStaff,
      effectiveBudgetVnd,
      refreshSessions,
      refreshMemories,
      selectSession,
      startNewConversation,
      sendQuestion,
      stopStreaming,
      renameSession,
      togglePinSession,
      deleteSession,
      confirmProposal,
      cancelProposal,
      submitFeedback,
      editAndResend,
      regenerateLast,
      createMemory,
      updateMemory,
      deleteMemory,
      applyDraftHandoff,
    }),
    [
      sessions,
      sessionsLoading,
      activeSessionId,
      messages,
      messagesLoading,
      memories,
      memoriesLoading,
      isStreaming,
      liveToolSteps,
      streamingText,
      liveCards,
      isOwner,
      isStaff,
      effectiveBudgetVnd,
      refreshSessions,
      refreshMemories,
      selectSession,
      startNewConversation,
      sendQuestion,
      stopStreaming,
      renameSession,
      togglePinSession,
      deleteSession,
      confirmProposal,
      cancelProposal,
      submitFeedback,
      editAndResend,
      regenerateLast,
      createMemory,
      updateMemory,
      deleteMemory,
      applyDraftHandoff,
    ]
  );

  return <CopilotContext.Provider value={value}>{children}</CopilotContext.Provider>;
}

export function useOptionalCopilot(): CopilotContextValue | null {
  return useContext(CopilotContext);
}

export function useCopilot(): CopilotContextValue {
  const ctx = useContext(CopilotContext);
  if (!ctx) {
    throw new Error("useCopilot must be used within a CopilotProvider.");
  }
  return ctx;
}
