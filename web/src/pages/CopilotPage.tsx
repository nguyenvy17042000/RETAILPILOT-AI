import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  Lock,
  MoreHorizontal,
  PanelLeft,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Search,
  Settings,
  Sparkles,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { ContextBar } from "../components/copilot/ContextBar";
import { CopilotComposer } from "../components/copilot/CopilotComposer";
import { MessageList } from "../components/copilot/MessageList";
import type {
  CopilotChatMessage,
  CopilotCtaOut,
  PersistedChatSessionOut,
} from "../components/copilot/types";
import {
  ApiError,
  apiRequest,
  triggerPaywall,
  type PosSyncConfigOut,
  type StoreOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useCopilot } from "../lib/copilot";
import { computeDataFreshness } from "../lib/dataFreshness";
import { useNotify } from "../lib/notifications";
import { useWorkspace, type HorizonDays, type SelectedProductContext } from "../lib/workspace";

function cleanSessionTitle(rawTitle: string | null | undefined, fallback = "Cuộc trò chuyện mới"): string {
  const trimmed = (rawTitle || "").trim();
  if (!trimmed) {
    return fallback;
  }
  const stripped = trimmed.replace(/^PO-\d{1,8}\s*(?:[·:\-–—]\s*)?/i, "").trim();
  return stripped || "Đơn nhập hàng";
}

function toValidHorizon(value: number | null | undefined, fallback: HorizonDays): HorizonDays {
  if (value === 7 || value === 14 || value === 30) {
    return value;
  }
  return fallback;
}

function formatFooterTimestamp(iso: string | null | undefined): string | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  try {
    const day = new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
    const time = new Intl.DateTimeFormat("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
    return `${day} · ${time}`;
  } catch {
    return null;
  }
}

function getVnDayKey(date: Date): string {
  try {
    return new Intl.DateTimeFormat("en-CA", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
  } catch {
    return date.toISOString().slice(0, 10);
  }
}

function classifySessionBucket(iso: string | null | undefined): "today" | "week" | "older" {
  if (!iso) {
    return "today";
  }
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return "today";
  }
  const now = new Date();
  if (getVnDayKey(parsed) === getVnDayKey(now)) {
    return "today";
  }
  const diffDays = (now.getTime() - parsed.getTime()) / (1000 * 60 * 60 * 24);
  if (diffDays <= 7) {
    return "week";
  }
  return "older";
}

function extractConversationContext(messages: CopilotChatMessage[]): {
  budgetVnd: number | null;
  horizonDays: HorizonDays | null;
} {
  let budgetVnd: number | null = null;
  let horizonDays: HorizonDays | null = null;

  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const msg = messages[i];
    if (msg.role !== "assistant" || msg.isError || msg.securityBlocked) {
      continue;
    }

    if (budgetVnd === null && msg.context?.conversation_budget_vnd && msg.context.conversation_budget_vnd > 0) {
      budgetVnd = Math.round(msg.context.conversation_budget_vnd);
    }
    if (horizonDays === null && msg.context?.conversation_horizon_days) {
      const h = msg.context.conversation_horizon_days;
      if (h === 7 || h === 14 || h === 30) {
        horizonDays = h;
      }
    }

    if (Array.isArray(msg.cards)) {
      for (let ci = msg.cards.length - 1; ci >= 0; ci -= 1) {
        const card = msg.cards[ci];
        if (card.card_type === "budget_simulation" && card.data) {
          const b = Number(card.data.budget_vnd);
          const h = Number(card.data.horizon_days);
          if (budgetVnd === null && Number.isFinite(b) && b > 0) {
            budgetVnd = Math.round(b);
          }
          if (horizonDays === null && (h === 7 || h === 14 || h === 30)) {
            horizonDays = h;
          }
        }
      }
    }

    if (budgetVnd === null && msg.responseType === "budget_simulation" && msg.data) {
      const b = Number(msg.data.budget_vnd);
      const h = Number(msg.data.horizon_days);
      if (Number.isFinite(b) && b > 0) {
        budgetVnd = Math.round(b);
      }
      if (horizonDays === null && (h === 7 || h === 14 || h === 30)) {
        horizonDays = h;
      }
    }

    if (budgetVnd === null && msg.action?.type === "apply_budget" && msg.action.budget_vnd > 0) {
      budgetVnd = Math.round(msg.action.budget_vnd);
      if (
        horizonDays === null &&
        (msg.action.horizon_days === 7 ||
          msg.action.horizon_days === 14 ||
          msg.action.horizon_days === 30)
      ) {
        horizonDays = msg.action.horizon_days;
      }
    }

    if (budgetVnd !== null && horizonDays !== null) {
      break;
    }
  }

  return { budgetVnd, horizonDays };
}

export function CopilotPage() {
  const { store, isExpired, refreshMe } = useAuth();
  const {
    horizonDays,
    setHorizonDays,
    setDraftBudgetVnd,
    selectedProduct,
    setSelectedProduct,
    setCopilotOpen,
  } = useWorkspace();
  const {
    sessions,
    sessionsLoading,
    activeSessionId,
    messages,
    memories,
    isStreaming,
    isOwner,
    isStaff,
    effectiveBudgetVnd,
    sendQuestion,
    stopStreaming,
    startNewConversation,
    selectSession,
    renameSession,
    togglePinSession,
    deleteSession,
  } = useCopilot();

  const notify = useNotify();
  const navigate = useNavigate();
  const location = useLocation();

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [sessionSearch, setSessionSearch] = useState("");
  const [openMenuSessionId, setOpenMenuSessionId] = useState<number | null>(null);
  const [headerMenuOpen, setHeaderMenuOpen] = useState(false);
  const [renamingSessionId, setRenamingSessionId] = useState<number | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [maskingBusy, setMaskingBusy] = useState(false);
  const [prefillPrompt, setPrefillPrompt] = useState<string | undefined>(undefined);

  const headerMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setCopilotOpen(false);
  }, [setCopilotOpen]);

  useEffect(() => {
    const state = location.state as {
      product?: SelectedProductContext;
      askProductPrompt?: string;
    } | null;
    if (!state) {
      return;
    }
    if (state.product) {
      setSelectedProduct(state.product);
    }
    if (state.askProductPrompt) {
      setPrefillPrompt(state.askProductPrompt);
    }
    navigate(location.pathname + location.search, { replace: true, state: null });
  }, [location.state, location.pathname, location.search, navigate, setSelectedProduct]);

  useEffect(() => {
    if (openMenuSessionId === null && !headerMenuOpen) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && target.closest("[data-session-menu-root='true']")) {
        return;
      }
      if (headerMenuRef.current && target && headerMenuRef.current.contains(target)) {
        return;
      }
      setOpenMenuSessionId(null);
      setHeaderMenuOpen(false);
    };
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenMenuSessionId(null);
        setHeaderMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleEsc);
    };
  }, [openMenuSessionId, headerMenuOpen]);

  const posConfigQuery = useQuery<PosSyncConfigOut>({
    queryKey: ["pos-sync-config"],
    queryFn: () => apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", { method: "GET" }),
    enabled: !isStaff,
    staleTime: 60_000,
    retry: false,
  });

  const filteredSessions = useMemo(() => {
    const q = sessionSearch.trim().toLowerCase();
    if (!q) {
      return sessions;
    }
    return sessions.filter((s) => cleanSessionTitle(s.title).toLowerCase().includes(q));
  }, [sessions, sessionSearch]);

  const groupedSessions = useMemo(() => {
    const pinned: PersistedChatSessionOut[] = [];
    const today: PersistedChatSessionOut[] = [];
    const week: PersistedChatSessionOut[] = [];
    const older: PersistedChatSessionOut[] = [];

    for (const s of filteredSessions) {
      if (s.is_pinned) {
        pinned.push(s);
        continue;
      }
      const bucket = classifySessionBucket(s.updated_at || s.created_at);
      if (bucket === "today") {
        today.push(s);
      } else if (bucket === "week") {
        week.push(s);
      } else {
        older.push(s);
      }
    }

    return [
      { key: "pinned", label: "Đã ghim", items: pinned },
      { key: "today", label: "Hôm nay", items: today },
      { key: "week", label: "7 ngày trước", items: week },
      { key: "older", label: "Trước đó", items: older },
    ].filter((g) => g.items.length > 0);
  }, [filteredSessions]);

  const activeMemoryCount = useMemo(
    () => (isOwner ? memories.filter((m) => m.is_active).length : 0),
    [isOwner, memories]
  );

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? null,
    [sessions, activeSessionId]
  );

  const activeSessionTitle = cleanSessionTitle(activeSession?.title, "Cuộc trò chuyện mới");

  // Separate Conversation Context from Global Store Defaults
  const conversationCtx = useMemo(() => extractConversationContext(messages), [messages]);

  const handleToggleMaskCost = async () => {
    if (maskingBusy || !isOwner) {
      return;
    }
    const nextMask = !(store ? Boolean(store.ai_mask_cost) : true);
    setMaskingBusy(true);
    try {
      await apiRequest<StoreOut>("/api/v1/store", {
        method: "PATCH",
        json: { ai_mask_cost: nextMask },
      });
      await refreshMe();
      notify.success(
        nextMask ? "Đã bật chế độ ẩn giá vốn" : "Đã tắt chế độ ẩn giá vốn",
        nextMask
          ? "Giá nhập, giá bán và số tiền được ẩn tự động khi hỏi Trợ lý AI."
          : "Trợ lý AI có thể đọc giá vốn và doanh thu để phân tích chi tiết hơn.",
        { dedupeKey: "copilot-mask-cost" }
      );
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể cập nhật cài đặt Trợ lý AI lúc này. Vui lòng thử lại.";
      notify.error("Chưa lưu được cài đặt", detail);
    } finally {
      setMaskingBusy(false);
    }
  };

  const handleTriggerCta = (cta: CopilotCtaOut) => {
    if (cta.type === "apply_budget" && cta.budget_vnd && cta.budget_vnd > 0) {
      setHorizonDays(toValidHorizon(cta.horizon_days, horizonDays));
      setDraftBudgetVnd(Math.round(cta.budget_vnd));
      notify.success(
        "Đã đưa mức vốn vào bản nháp đơn nhập",
        "Bạn có thể rà soát lại số lượng trước khi chốt đơn hoặc tạo phiếu tạm KiotViet.",
        { dedupeKey: "copilot-draft-handoff" }
      );
      navigate(cta.path || "/app/orders");
      return;
    }
    if (cta.horizon_days) {
      setHorizonDays(toValidHorizon(cta.horizon_days, horizonDays));
    }
    navigate(cta.path || "/app/orders");
  };

  const handleStartRename = (session: PersistedChatSessionOut) => {
    setOpenMenuSessionId(null);
    setHeaderMenuOpen(false);
    setRenamingSessionId(session.id);
    setRenameDraft(session.title || "");
  };

  const handleCommitRename = async (sessionId: number) => {
    const trimmed = renameDraft.trim();
    if (!trimmed) {
      setRenamingSessionId(null);
      return;
    }
    try {
      await renameSession(sessionId, trimmed);
      setRenamingSessionId(null);
      notify.success("Đã đổi tên hội thoại", undefined, { dedupeKey: `rename-${sessionId}` });
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : "Chưa thể đổi tên cuộc trò chuyện.";
      notify.error("Chưa đổi tên được", detail);
    }
  };

  const handleTogglePin = async (session: PersistedChatSessionOut) => {
    setOpenMenuSessionId(null);
    setHeaderMenuOpen(false);
    try {
      await togglePinSession(session.id, !session.is_pinned);
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : "Chưa thể cập nhật trạng thái ghim.";
      notify.error("Chưa cập nhật được", detail);
    }
  };

  const handleDeleteSession = async (session: PersistedChatSessionOut) => {
    setOpenMenuSessionId(null);
    setHeaderMenuOpen(false);
    try {
      await deleteSession(session.id);
      notify.info("Đã xóa cuộc trò chuyện", undefined, { dedupeKey: `del-sess-${session.id}` });
    } catch (err) {
      const detail = err instanceof ApiError ? err.detail : "Chưa thể xóa cuộc trò chuyện này.";
      notify.error("Chưa xóa được", detail);
    }
  };

  const posSummary = store?.pos_sync_summary ?? null;
  const diag = posConfigQuery.data?.last_sync_diagnostics ?? null;
  const branchName =
    posConfigQuery.data?.branch_name || posSummary?.branch_name || "Chi nhánh trung tâm";
  const lastSyncedAt = posConfigQuery.data?.last_synced_at || posSummary?.last_synced_at || null;
  const lastSyncFooter = formatFooterTimestamp(lastSyncedAt);

  const composerModeLabel = store?.ai_mask_cost ? "Đang ẩn giá vốn" : undefined;

  const renderSessionRow = (session: PersistedChatSessionOut) => {
    const isActive = session.id === activeSessionId;
    const isRenaming = renamingSessionId === session.id;
    const isMenuOpen = openMenuSessionId === session.id;
    const displayTitle = cleanSessionTitle(session.title, "Cuộc trò chuyện");

    return (
      <div
        key={session.id}
        data-session-menu-root="true"
        className={`relative group rounded-[10px] transition-colors ${
          isActive
            ? "bg-[#EBF4EF] text-[#0F7B4F]"
            : "hover:bg-[#EAEFEA]/80 text-[#111C16]"
        }`}
      >
        {isRenaming ? (
          <div className="p-1.5 flex items-center gap-1">
            <input
              type="text"
              autoFocus
              value={renameDraft}
              onChange={(e) => setRenameDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void handleCommitRename(session.id);
                } else if (e.key === "Escape") {
                  e.preventDefault();
                  setRenamingSessionId(null);
                }
              }}
              aria-label="Đổi tên hội thoại"
              className="flex-1 min-w-0 h-7 px-2 rounded-[7px] border border-[#0F7B4F] bg-[#FFFFFF] text-xs text-[#111C16] focus:outline-none"
            />
            <button
              type="button"
              onClick={() => void handleCommitRename(session.id)}
              aria-label="Lưu tên hội thoại"
              className="w-7 h-7 rounded-[7px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0 cursor-pointer"
            >
              <Check className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => setRenamingSessionId(null)}
              aria-label="Hủy đổi tên"
              className="w-7 h-7 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] text-[#526058] inline-flex items-center justify-center shrink-0 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-1 px-2.5 py-2">
            <button
              type="button"
              onClick={() => {
                void selectSession(session.id);
                setMobileSidebarOpen(false);
                setOpenMenuSessionId(null);
              }}
              title={displayTitle}
              className="flex-1 min-w-0 text-left flex items-center gap-1.5 cursor-pointer"
            >
              {session.is_pinned && (
                <Pin className="w-3 h-3 text-[#0F7B4F] shrink-0" strokeWidth={2} aria-hidden="true" />
              )}
              <span
                className={`block text-[13.5px] leading-snug truncate ${
                  isActive ? "font-semibold text-[#0F7B4F]" : "font-medium text-[#111C16]"
                }`}
              >
                {displayTitle}
              </span>
            </button>

            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={isMenuOpen}
              aria-label={`Tùy chọn hội thoại ${displayTitle}`.trim()}
              title="Tùy chọn"
              onClick={(e) => {
                e.stopPropagation();
                setOpenMenuSessionId((prev) => (prev === session.id ? null : session.id));
              }}
              className={`w-6 h-6 rounded-[6px] inline-flex items-center justify-center shrink-0 transition-opacity cursor-pointer ${
                isMenuOpen || isActive
                  ? "opacity-100 text-[#0F7B4F] hover:bg-[#DCEEE4]"
                  : "opacity-0 group-hover:opacity-100 focus:opacity-100 text-[#526058] hover:bg-[#DDE4DF]"
              }`}
            >
              <MoreHorizontal className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
            </button>
          </div>
        )}

        {isMenuOpen && !isRenaming && (
          <div
            role="menu"
            aria-label="Hành động hội thoại"
            className="absolute right-2 top-full mt-1 w-[170px] rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] shadow-[0_10px_28px_rgba(17,28,22,0.14)] p-1 z-40 space-y-0.5"
          >
            <button
              type="button"
              role="menuitem"
              onClick={() => void handleTogglePin(session)}
              className="w-full h-8 px-2.5 rounded-[7px] hover:bg-[#F6F7F6] text-xs font-medium text-[#111C16] flex items-center gap-2 cursor-pointer"
            >
              {session.is_pinned ? (
                <>
                  <PinOff className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                  <span>Bỏ ghim</span>
                </>
              ) : (
                <>
                  <Pin className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                  <span>Ghim hội thoại</span>
                </>
              )}
            </button>
            <button
              type="button"
              role="menuitem"
              onClick={() => handleStartRename(session)}
              className="w-full h-8 px-2.5 rounded-[7px] hover:bg-[#F6F7F6] text-xs font-medium text-[#111C16] flex items-center gap-2 cursor-pointer"
            >
              <Pencil className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
              <span>Đổi tên</span>
            </button>
            <div className="my-0.5 border-t border-[#ECEFED]" role="separator" />
            <button
              type="button"
              role="menuitem"
              onClick={() => void handleDeleteSession(session)}
              className="w-full h-8 px-2.5 rounded-[7px] hover:bg-[#FEF2F2] text-xs font-medium text-[#C0362C] flex items-center gap-2 cursor-pointer"
            >
              <Trash2 className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
              <span>Xóa hội thoại</span>
            </button>
          </div>
        )}
      </div>
    );
  };

  const renderSidebarContent = (isMobileDrawer: boolean) => (
    <div className="h-full flex flex-col bg-[#F5F7F5]">
      {/* Sidebar Header: Brand + Collapse / Mobile Close */}
      <div className="px-3.5 py-3 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <span className="w-7 h-7 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
            <Sparkles className="w-3.5 h-3.5" strokeWidth={1.9} aria-hidden="true" />
          </span>
          <span className="text-[14.5px] font-semibold text-[#111C16] truncate">
            Trợ lý AI
          </span>
        </div>

        <button
          type="button"
          onClick={() => setSidebarCollapsed(true)}
          aria-label="Thu gọn thanh bên"
          title="Thu gọn thanh bên"
          className="hidden lg:inline-flex w-7 h-7 rounded-[7px] text-[#526058] hover:bg-[#E7ECE8] hover:text-[#111C16] items-center justify-center cursor-pointer"
        >
          <PanelLeftClose className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={() => setMobileSidebarOpen(false)}
          aria-label="Đóng thanh bên hội thoại"
          className="lg:hidden w-7 h-7 rounded-[7px] text-[#526058] hover:bg-[#E7ECE8] inline-flex items-center justify-center cursor-pointer"
        >
          <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
        </button>
      </div>

      {/* Primary Action + Search */}
      <div className="px-3 pb-3 space-y-2 shrink-0">
        <button
          type="button"
          onClick={() => {
            startNewConversation();
            setMobileSidebarOpen(false);
          }}
          className="w-full h-9 px-3 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-[13px] font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
        >
          <SquarePen className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
          <span>Hội thoại mới</span>
        </button>

        <div className="relative">
          <Search
            className="w-3.5 h-3.5 text-[#6E7B73] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="text"
            value={sessionSearch}
            onChange={(e) => setSessionSearch(e.target.value)}
            aria-label="Tìm hội thoại"
            placeholder="Tìm hội thoại..."
            className="w-full h-8 pl-8 pr-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-xs text-[#111C16] placeholder:text-[#7D8A82]"
          />
        </div>
      </div>

      {/* Time-Grouped Session History */}
      <div className="flex-1 overflow-y-auto px-2.5 pb-3 space-y-4">
        {sessionsLoading && sessions.length === 0 ? (
          <p className="text-xs text-[#6E7B73] text-center py-6">Đang tải lịch sử hội thoại...</p>
        ) : groupedSessions.length === 0 ? (
          <p className="text-xs text-[#6E7B73] text-center py-6 px-3 leading-relaxed">
            {sessionSearch.trim()
              ? "Không tìm thấy cuộc trò chuyện phù hợp."
              : "Chưa có hội thoại nào. Hãy bắt đầu câu hỏi đầu tiên của bạn."}
          </p>
        ) : (
          groupedSessions.map((group) => (
            <div key={group.key} className="space-y-1">
              <p className="px-2.5 text-[11px] font-semibold text-[#6E7B73]">{group.label}</p>
              <div className="space-y-0.5">{group.items.map(renderSessionRow)}</div>
            </div>
          ))
        )}
      </div>

      {/* Desktop Bottom Utility Footer (omitted on mobile drawer to avoid duplicate navigation links) */}
      {!isMobileDrawer && (
        <div className="p-2.5 border-t border-[#E3E7E4] space-y-0.5 shrink-0 bg-[#F5F7F5]">
          {isOwner && (
            <Link
              to="/app/settings?section=ai#store-rules"
              onClick={() => setMobileSidebarOpen(false)}
              className="w-full h-9 px-2.5 rounded-[8px] hover:bg-[#EAEFEA] text-[13px] font-medium text-[#111C16] flex items-center justify-between gap-2 transition-colors"
            >
              <span className="inline-flex items-center gap-2 min-w-0">
                <BookOpen className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span className="truncate">Quy tắc cửa hàng</span>
              </span>
              {activeMemoryCount > 0 && (
                <span className="px-1.5 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold tnum shrink-0">
                  {activeMemoryCount}
                </span>
              )}
            </Link>
          )}

          {isOwner && (
            <Link
              to="/app/settings?section=ai"
              onClick={() => setMobileSidebarOpen(false)}
              className="w-full h-9 px-2.5 rounded-[8px] hover:bg-[#EAEFEA] text-[13px] font-medium text-[#111C16] flex items-center gap-2 transition-colors"
            >
              <Settings className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span className="truncate">Cài đặt Trợ lý AI</span>
            </Link>
          )}

          <Link
            to="/app"
            onClick={() => setMobileSidebarOpen(false)}
            className="w-full h-9 px-2.5 rounded-[8px] hover:bg-[#EAEFEA] text-[13px] font-medium text-[#526058] hover:text-[#111C16] flex items-center gap-2 transition-colors"
          >
            <ArrowLeft className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            <span className="truncate">Về Dự báo</span>
          </Link>
        </div>
      )}
    </div>
  );

  return (
    <div
      aria-label="Không gian Trợ lý AI"
      className="flex flex-1 h-[calc(100vh-11.5rem)] supports-[height:100dvh]:h-[calc(100dvh-11.5rem)] lg:h-[calc(100vh-7rem)] lg:supports-[height:100dvh]:h-[calc(100dvh-7rem)] min-h-[440px] w-full max-w-full min-w-0 overflow-hidden bg-[#FFFFFF]"
    >
      {/* Desktop Collapsible Left Sidebar (272px) */}
      {!sidebarCollapsed && (
        <aside
          aria-label="Thanh bên hội thoại và quy tắc cửa hàng"
          className="hidden lg:flex w-[272px] shrink-0 border-r border-[#E3E7E4] flex-col overflow-hidden"
        >
          {renderSidebarContent(false)}
        </aside>
      )}

      {/* Mobile Collapsible Sidebar Drawer */}
      {mobileSidebarOpen && (
        <div className="lg:hidden fixed inset-0 z-50 flex">
          <div
            className="fixed inset-0 bg-[#111C16]/35"
            onClick={() => setMobileSidebarOpen(false)}
            aria-hidden="true"
          />
          <aside
            aria-label="Thanh bên hội thoại di động"
            className="relative z-10 w-[280px] max-w-[85vw] h-full border-r border-[#E3E7E4] shadow-xl"
          >
            {renderSidebarContent(true)}
          </aside>
        </div>
      )}

      {/* Main Conversation Stage (#FFFFFF clean canvas) */}
      <section className="flex-1 flex flex-col min-w-0 max-w-full min-h-0 overflow-hidden bg-[#FFFFFF]">
        {/* Row 1: Compact Conversation Title Header */}
        <div className="h-12 bg-[#FFFFFF] border-b border-[#ECEFED] px-4 lg:px-6 flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              aria-label="Mở danh sách hội thoại"
              className="lg:hidden w-8 h-8 rounded-[8px] border border-[#E3E7E4] text-[#526058] hover:bg-[#F6F7F6] inline-flex items-center justify-center shrink-0 cursor-pointer"
            >
              <PanelLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            </button>

            {sidebarCollapsed && (
              <button
                type="button"
                onClick={() => setSidebarCollapsed(false)}
                aria-label="Mở thanh bên hội thoại"
                title="Mở thanh bên hội thoại"
                className="hidden lg:inline-flex w-8 h-8 rounded-[8px] border border-[#E3E7E4] text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] items-center justify-center shrink-0 cursor-pointer"
              >
                <PanelLeftOpen className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              </button>
            )}

            <h1 className="text-[15px] font-semibold text-[#111C16] truncate">
              {activeSessionTitle}
            </h1>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={startNewConversation}
              className="lg:hidden h-8 px-2.5 rounded-[8px] border border-[#D4E6DC] bg-[#EBF4EF] text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1 shrink-0 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
              <span>Mới</span>
            </button>

            {activeSession && (
              <div ref={headerMenuRef} className="relative">
                <button
                  type="button"
                  aria-haspopup="menu"
                  aria-expanded={headerMenuOpen}
                  aria-label="Tùy chọn hội thoại hiện tại"
                  onClick={() => setHeaderMenuOpen((prev) => !prev)}
                  className="w-8 h-8 rounded-[8px] text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] inline-flex items-center justify-center cursor-pointer"
                >
                  <MoreHorizontal className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                </button>

                {headerMenuOpen && (
                  <div
                    role="menu"
                    aria-label="Tùy chọn cuộc trò chuyện đang mở"
                    className="absolute right-0 mt-1.5 w-[176px] rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] shadow-[0_10px_28px_rgba(17,28,22,0.14)] p-1 z-40 space-y-0.5"
                  >
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => void handleTogglePin(activeSession)}
                      className="w-full h-8 px-2.5 rounded-[7px] hover:bg-[#F6F7F6] text-xs font-medium text-[#111C16] flex items-center gap-2 cursor-pointer"
                    >
                      {activeSession.is_pinned ? (
                        <>
                          <PinOff className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                          <span>Bỏ ghim</span>
                        </>
                      ) : (
                        <>
                          <Pin className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                          <span>Ghim hội thoại</span>
                        </>
                      )}
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setSidebarCollapsed(false);
                        handleStartRename(activeSession);
                      }}
                      className="w-full h-8 px-2.5 rounded-[7px] hover:bg-[#F6F7F6] text-xs font-medium text-[#111C16] flex items-center gap-2 cursor-pointer"
                    >
                      <Pencil className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                      <span>Đổi tên</span>
                    </button>
                    <div className="my-0.5 border-t border-[#ECEFED]" role="separator" />
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => void handleDeleteSession(activeSession)}
                      className="w-full h-8 px-2.5 rounded-[7px] hover:bg-[#FEF2F2] text-xs font-medium text-[#C0362C] flex items-center gap-2 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      <span>Xóa hội thoại</span>
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Row 2: Context Strip (Store · Horizon · Budget · Ẩn giá vốn) */}
        <ContextBar
          branchName={branchName}
          lastSyncedAt={lastSyncedAt}
          horizonDays={horizonDays}
          effectiveBudgetVnd={effectiveBudgetVnd}
          conversationBudgetVnd={conversationCtx.budgetVnd}
          conversationHorizonDays={conversationCtx.horizonDays}
          aiCloudEnabled={Boolean(store?.ai_cloud_enabled)}
          aiMaskCost={store ? Boolean(store.ai_mask_cost) : true}
          isOwner={isOwner}
          onToggleMaskCost={isOwner ? handleToggleMaskCost : undefined}
          maskingBusy={maskingBusy}
          analyzedSkus={diag?.synced_skus}
          totalCatalogSkus={diag?.total_catalog_skus}
          missingCostCount={diag?.skipped_missing_cost_count ?? 0}
          selectedProduct={selectedProduct}
          onClearSelectedProduct={() => setSelectedProduct(null)}
        />

        {/* Scrollable Centered Conversation Stream */}
        <div className="flex-1 min-h-0 min-w-0 max-w-full overflow-y-auto overflow-x-hidden px-3.5 sm:px-4 lg:px-8 py-5 sm:py-6 space-y-6 bg-[#FFFFFF]">
          {isExpired && (
            <div className="mx-auto w-full max-w-[840px] min-w-0 rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-3">
              <div className="flex items-start gap-2">
                <Lock
                  className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <div className="space-y-0.5 text-sm">
                  <p className="font-semibold text-[#111C16]">Gói dùng thử đã hết hạn</p>
                  <p className="text-xs text-[#526058] leading-relaxed">
                    Nâng cấp gói để tiếp tục hỏi Trợ lý AI và mô phỏng mức vốn nhập hàng.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() =>
                  triggerPaywall(
                    "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để sử dụng Trợ lý AI."
                  )
                }
                className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
              >
                <span>Xem gói cước &amp; nâng cấp</span>
                <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              </button>
            </div>
          )}

          <MessageList
            currentPage="copilot"
            missingCostCount={diag?.skipped_missing_cost_count ?? 0}
            selectedProduct={selectedProduct}
            branchName={branchName}
            dataSourceLabel={
              store?.is_demo_mode
                ? "Cửa hàng mẫu"
                : computeDataFreshness(store).sourceLabel || "Dữ liệu cửa hàng"
            }
            isExpired={isExpired}
            lastSyncFooter={lastSyncFooter}
            wideLayout={true}
            onTriggerCta={handleTriggerCta}
          />
        </div>

        {/* Sticky Centered ChatGPT-Style Composer Footer */}
        <div className="w-full max-w-full min-w-0 bg-[#FFFFFF] px-3.5 sm:px-4 lg:px-8 pt-2 pb-3 shrink-0">
          <div className="mx-auto w-full max-w-[840px] min-w-0">
            <CopilotComposer
              disabled={isExpired}
              isStreaming={isStreaming}
              modeLabel={composerModeLabel}
              initialValue={prefillPrompt}
              placeholder={
                isExpired ? "Nâng cấp gói để hỏi Trợ lý AI..." : "Hỏi về cửa hàng của bạn..."
              }
              onSend={(text) => {
                setPrefillPrompt(undefined);
                void sendQuestion(text, { currentPage: "copilot" });
              }}
              onSendWithContext={(text, meta) => {
                setPrefillPrompt(undefined);
                void sendQuestion(text, {
                  currentPage: "copilot",
                  mentionedSkus: meta.mentionedSkus,
                });
              }}
              onStop={stopStreaming}
            />
          </div>
        </div>
      </section>
    </div>
  );
}
