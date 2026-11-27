import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Expand,
  History,
  Lock,
  Maximize2,
  Minimize2,
  Pin,
  Search,
  Sparkles,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import {
  ApiError,
  apiRequest,
  triggerPaywall,
  type PosSyncConfigOut,
  type StoreOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { CopilotProvider, useCopilot, useOptionalCopilot } from "../lib/copilot";
import { computeDataFreshness } from "../lib/dataFreshness";
import { useNotify } from "../lib/notifications";
import { useWorkspace, type HorizonDays } from "../lib/workspace";
import { ContextBar } from "./copilot/ContextBar";
import { CopilotComposer } from "./copilot/CopilotComposer";
import { MessageList } from "./copilot/MessageList";
import type {
  CopilotActionOut,
  CopilotAskRequest,
  CopilotAskResponse,
  CopilotCtaOut,
  CopilotIntent,
} from "./copilot/types";

export type { CopilotActionOut, CopilotAskRequest, CopilotAskResponse, CopilotIntent };

export const COPILOT_STARTER_PROMPTS = [
  "Nếu tuần này chỉ có 4 triệu thì nhập gì?",
  "Món nào đang ôm vốn nhiều nhất?",
  "Vì sao khuyên nhập nhiều mặt hàng đứng đầu?",
  "Doanh thu các tháng gần đây thế nào?",
  "Đơn nhập gần nhất gồm những gì?",
] as const;

function toValidHorizon(value: number | null | undefined, fallback: HorizonDays): HorizonDays {
  if (value === 7 || value === 14 || value === 30) {
    return value;
  }
  return fallback;
}

function cleanSessionTitle(rawTitle: string | null | undefined, fallback = "Cuộc trò chuyện mới"): string {
  const trimmed = (rawTitle || "").trim();
  if (!trimmed) {
    return fallback;
  }
  const stripped = trimmed.replace(/^PO-\d{1,8}\s*(?:[·:\-–—]\s*)?/i, "").trim();
  return stripped || "Đơn nhập hàng";
}

function resolveCurrentPageKey(pathname: string): string {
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
  if (pathname.startsWith("/app/assistant") || pathname.startsWith("/app/copilot")) {
    return "copilot";
  }
  return "home";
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

function CopilotDrawerInner() {
  const { store, isExpired, refreshMe } = useAuth();
  const {
    horizonDays,
    setHorizonDays,
    setDraftBudgetVnd,
    selectedProduct,
    setSelectedProduct,
    copilotOpen,
    setCopilotOpen,
    copilotExpanded,
    setCopilotExpanded,
  } = useWorkspace();
  const {
    sessions,
    sessionsLoading,
    activeSessionId,
    messages,
    isStreaming,
    isOwner,
    isStaff,
    effectiveBudgetVnd,
    sendQuestion,
    stopStreaming,
    startNewConversation,
    selectSession,
    deleteSession,
    refreshSessions,
  } = useCopilot();

  const notify = useNotify();
  const navigate = useNavigate();
  const location = useLocation();

  const isCopilotRoute =
    location.pathname.startsWith("/app/assistant") || location.pathname.startsWith("/app/copilot");
  const currentPage = resolveCurrentPageKey(location.pathname);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [historySearch, setHistorySearch] = useState("");
  const [maskingBusy, setMaskingBusy] = useState(false);
  const historyRef = useRef<HTMLDivElement | null>(null);

  const posConfigQuery = useQuery<PosSyncConfigOut>({
    queryKey: ["pos-sync-config"],
    queryFn: () => apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", { method: "GET" }),
    enabled: copilotOpen && !isCopilotRoute && !isStaff,
    staleTime: 60_000,
    retry: false,
  });

  // Close history popover on outside click
  useEffect(() => {
    if (!historyOpen) {
      return;
    }
    const handleOutsideClick = (event: MouseEvent) => {
      if (historyRef.current && !historyRef.current.contains(event.target as Node)) {
        setHistoryOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, [historyOpen]);

  // Close popover or drawer on Escape
  useEffect(() => {
    if (!copilotOpen || isCopilotRoute) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (historyOpen) {
          setHistoryOpen(false);
        } else {
          setCopilotOpen(false);
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [copilotOpen, isCopilotRoute, historyOpen, setCopilotOpen]);

  const filteredSessions = useMemo(() => {
    const q = historySearch.trim().toLowerCase();
    if (!q) {
      return sessions;
    }
    return sessions.filter((s) => cleanSessionTitle(s.title).toLowerCase().includes(q));
  }, [sessions, historySearch]);

  // Auto-hide drawer while on full-screen /app/assistant route or when closed
  if (!copilotOpen || isCopilotRoute) {
    return null;
  }

  const handleToggleHistory = () => {
    setHistoryOpen((prev) => {
      const next = !prev;
      if (next) {
        void refreshSessions();
      }
      return next;
    });
  };

  const handleSelectSession = async (sessionId: number) => {
    setHistoryOpen(false);
    await selectSession(sessionId);
  };

  const handleDeleteSession = async (sessionId: number) => {
    try {
      await deleteSession(sessionId);
      notify.info("Đã xóa hội thoại", "Cuộc trò chuyện đã được xóa khỏi lịch sử.", {
        dedupeKey: `del-session-${sessionId}`,
      });
    } catch {
      notify.error("Chưa xóa được hội thoại", "Vui lòng thử lại sau ít giây.");
    }
  };

  const handleNewConversation = () => {
    setHistoryOpen(false);
    startNewConversation();
  };

  const handleOpenFullScreen = () => {
    setHistoryOpen(false);
    setCopilotOpen(false);
    navigate("/app/assistant");
  };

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
        "Chưa đặt hàng. Bạn vẫn có thể kiểm tra và chỉnh sửa số lượng trước khi xác nhận.",
        { dedupeKey: "copilot-draft-handoff" }
      );
      if (window.innerWidth < 1024) {
        setCopilotOpen(false);
      }
      navigate(cta.path || "/app/orders");
      return;
    }
    if (cta.horizon_days) {
      setHorizonDays(toValidHorizon(cta.horizon_days, horizonDays));
    }
    if (window.innerWidth < 1024) {
      setCopilotOpen(false);
    }
    navigate(cta.path || "/app/orders");
  };

  const posConfig = posConfigQuery.data;
  const freshness = computeDataFreshness(store);
  const dataSourceLabel = store?.is_demo_mode
    ? "Cửa hàng mẫu"
    : freshness.sourceLabel || "Dữ liệu cửa hàng";
  const branchName =
    posConfig?.branch_name ||
    store?.pos_sync_summary?.branch_name ||
    "Chi nhánh trung tâm";
  const lastSyncedAt = posConfig?.last_synced_at || store?.pos_sync_summary?.last_synced_at;
  const lastSyncFooter = formatFooterTimestamp(lastSyncedAt);
  const diag = posConfig?.last_sync_diagnostics;
  const quickProductChips = selectedProduct
    ? selectedProduct.status === "overstock"
      ? [
          {
            label: "Tại sao mặt hàng này bán chậm?",
            question: `Tại sao ${selectedProduct.productName} đang bán chậm và tồn nhiều?`,
          },
          {
            label: "Giảm giá bao nhiêu thì không bị lỗ?",
            question: `Nếu xả hàng ${selectedProduct.productName} thì giảm giá tối đa bao nhiêu để không bị lỗ?`,
          },
        ]
      : [
          {
            label: "Tại sao cần nhập mặt hàng này?",
            question: `Tại sao cần nhập thêm ${selectedProduct.productName}?`,
          },
          {
            label: "Nên nhập bao nhiêu cho kỳ tới?",
            question: `Với ${selectedProduct.productName}, tôi nên nhập bao nhiêu để đủ bán trong ${horizonDays} ngày tới?`,
          },
        ]
    : [];

  const desktopWidthClass = copilotExpanded
    ? "lg:w-[540px] xl:w-[600px]"
    : "lg:w-[460px]";

  return (
    <aside
      id="copilot-drawer-slot"
      aria-label="Trợ lý AI"
      className={`fixed z-50 lg:z-30 inset-0 lg:inset-auto lg:right-0 lg:top-14 lg:bottom-0 ${desktopWidthClass} bg-[#FFFFFF] lg:border-l border-[#E3E7E4] shadow-[-8px_0_28px_rgba(17,28,22,0.08)] flex flex-col overflow-hidden transition-[width] duration-200`}
    >
      {/* Sticky Header (60px) */}
      <div className="h-[60px] bg-[#FFFFFF] border-b border-[#E3E7E4] px-4 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="w-8 h-8 rounded-[9px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
            <Sparkles className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 className="text-[14.5px] font-semibold leading-tight text-[#111C16] truncate">
              Trợ lý RetailPilot
            </h2>
            <p className="text-xs text-[#6E7B73] truncate">
              {store?.name || "Hỗ trợ dự báo và nhập hàng"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          {/* Session History Popover */}
          <div ref={historyRef} className="relative">
            <button
              type="button"
              onClick={handleToggleHistory}
              aria-label="Lịch sử hội thoại"
              aria-expanded={historyOpen}
              aria-haspopup="dialog"
              title="Lịch sử hội thoại"
              className={`h-8 px-2 rounded-[8px] inline-flex items-center justify-center gap-1 text-xs font-medium transition-colors cursor-pointer ${
                historyOpen
                  ? "bg-[#EBF4EF] text-[#0F7B4F]"
                  : "text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16]"
              }`}
            >
              <History className="w-4 h-4 shrink-0" strokeWidth={1.65} aria-hidden="true" />
              <span className="hidden sm:inline">Lịch sử</span>
            </button>

            {historyOpen && (
              <div
                role="dialog"
                aria-label="Danh sách lịch sử hội thoại"
                className="absolute right-0 mt-2 w-[300px] sm:w-[320px] max-h-[380px] rounded-[12px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_14px_34px_rgba(17,28,22,0.14)] flex flex-col overflow-hidden z-50"
              >
                <div className="p-2.5 border-b border-[#E3E7E4] space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#111C16]">
                      Lịch sử hội thoại
                    </span>
                    <button
                      type="button"
                      onClick={handleNewConversation}
                      className="text-[11.5px] font-semibold text-[#0F7B4F] hover:underline cursor-pointer"
                    >
                      + Hội thoại mới
                    </button>
                  </div>
                  <div className="relative">
                    <Search
                      className="w-3.5 h-3.5 text-[#6E7B73] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
                      strokeWidth={1.7}
                      aria-hidden="true"
                    />
                    <input
                      type="text"
                      value={historySearch}
                      onChange={(event) => setHistorySearch(event.target.value)}
                      placeholder="Tìm hội thoại..."
                      aria-label="Tìm hội thoại trong lịch sử"
                      className="w-full h-8 pl-8 pr-2.5 rounded-[7px] border border-[#DCE2DE] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-xs text-[#111C16] placeholder:text-[#6E7B73]"
                    />
                  </div>
                </div>

                <div className="flex-1 overflow-y-auto p-1.5 space-y-0.5">
                  {sessionsLoading && sessions.length === 0 ? (
                    <p className="px-2.5 py-4 text-center text-xs text-[#6E7B73]">
                      Đang tải lịch sử...
                    </p>
                  ) : filteredSessions.length === 0 ? (
                    <p className="px-2.5 py-4 text-center text-xs text-[#6E7B73]">
                      {historySearch.trim()
                        ? "Không tìm thấy hội thoại phù hợp."
                        : "Chưa có hội thoại nào được lưu."}
                    </p>
                  ) : (
                    filteredSessions.map((session) => {
                      const active = session.id === activeSessionId;
                      return (
                        <div
                          key={session.id}
                          className={`group flex items-center justify-between gap-1.5 rounded-[8px] px-2.5 py-2 transition-colors ${
                            active
                              ? "bg-[#EBF4EF] text-[#0F7B4F]"
                              : "hover:bg-[#F6F7F6] text-[#111C16]"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => void handleSelectSession(session.id)}
                            className="flex-1 min-w-0 text-left flex items-center gap-1.5 cursor-pointer"
                          >
                            {session.is_pinned && (
                              <Pin
                                className="w-3 h-3 text-[#0F7B4F] shrink-0"
                                strokeWidth={1.9}
                                aria-hidden="true"
                              />
                            )}
                            <span className="text-xs font-medium truncate">
                              {cleanSessionTitle(session.title)}
                            </span>
                          </button>
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation();
                              void handleDeleteSession(session.id);
                            }}
                            aria-label={`Xóa hội thoại ${cleanSessionTitle(session.title, String(session.id))}`}
                            title="Xóa hội thoại"
                            className="w-6 h-6 rounded-[6px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#C0362C] hover:bg-[#FEF2F2] shrink-0 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={handleNewConversation}
            aria-label="Hội thoại mới"
            title="Hội thoại mới"
            className="h-8 px-2 rounded-[8px] inline-flex items-center justify-center gap-1 text-xs font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors cursor-pointer"
          >
            <SquarePen className="w-4 h-4 shrink-0" strokeWidth={1.65} aria-hidden="true" />
            <span className="hidden sm:inline">Mới</span>
          </button>

          <button
            type="button"
            onClick={handleOpenFullScreen}
            aria-label="Mở toàn màn hình"
            title="Mở toàn màn hình"
            className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors cursor-pointer"
          >
            <Expand className="w-4 h-4" strokeWidth={1.65} aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={() => setCopilotExpanded((prev) => !prev)}
            aria-label={copilotExpanded ? "Thu gọn khung trợ lý" : "Mở rộng khung trợ lý"}
            title={copilotExpanded ? "Thu gọn (460px)" : "Mở rộng (600px)"}
            className="hidden lg:inline-flex w-8 h-8 rounded-[8px] items-center justify-center text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors cursor-pointer"
          >
            {copilotExpanded ? (
              <Minimize2 className="w-4 h-4" strokeWidth={1.65} aria-hidden="true" />
            ) : (
              <Maximize2 className="w-4 h-4" strokeWidth={1.65} aria-hidden="true" />
            )}
          </button>

          <button
            type="button"
            onClick={() => setCopilotOpen(false)}
            aria-label="Đóng trợ lý AI"
            title="Đóng trợ lý AI"
            className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Transparent Context & AI Mode Bar */}
      <ContextBar
        branchName={branchName}
        lastSyncedAt={lastSyncedAt}
        horizonDays={horizonDays}
        effectiveBudgetVnd={effectiveBudgetVnd}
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

      {/* Quick Product Context Prompts when Continuing an Existing Chat */}
      {selectedProduct && messages.length > 0 && !isExpired && (
        <div className="bg-[#F5FAF7] border-b border-[#DCECE3] px-3.5 py-2 flex flex-wrap items-center gap-1.5 shrink-0">
          {quickProductChips.map((chip) => (
            <button
              key={chip.label}
              type="button"
              disabled={isStreaming}
              onClick={() => void sendQuestion(chip.question, { currentPage })}
              className="px-2.5 py-1 rounded-full border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] disabled:opacity-50 text-[11.5px] font-medium text-[#0F7B4F] transition-colors cursor-pointer"
            >
              {chip.label}
            </button>
          ))}
        </div>
      )}

      {/* Scrollable Conversation Area */}
      <div className="flex-1 min-h-0 min-w-0 max-w-full overflow-y-auto overflow-x-hidden px-4 py-4 space-y-5 bg-[#FAFBF9]">
        {isExpired && (
          <div className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-3">
            <div className="flex items-start gap-2">
              <Lock className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5" strokeWidth={1.7} aria-hidden="true" />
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
              className="w-full min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
            >
              <span>Xem gói cước &amp; nâng cấp</span>
              <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            </button>
          </div>
        )}

        <MessageList
          currentPage={currentPage}
          missingCostCount={diag?.skipped_missing_cost_count ?? 0}
          selectedProduct={selectedProduct}
          branchName={branchName}
          dataSourceLabel={dataSourceLabel}
          isExpired={isExpired}
          lastSyncFooter={lastSyncFooter}
          wideLayout={false}
          onTriggerCta={handleTriggerCta}
        />
      </div>

      {/* Auto-Growing Textarea Composer with @mentions & Streaming Stop */}
      <div className="border-t border-[#E3E7E4] bg-[#FFFFFF] px-3.5 pt-3 pb-2.5 shrink-0">
        <CopilotComposer
          disabled={isExpired}
          isStreaming={isStreaming}
          placeholder={
            isExpired
              ? "Nâng cấp gói để hỏi Trợ lý AI..."
              : "Hỏi về cửa hàng của bạn... (gõ @ để chọn sản phẩm)"
          }
          onSend={(text) => void sendQuestion(text, { currentPage })}
          onStop={stopStreaming}
        />
      </div>
    </aside>
  );
}

export function CopilotDrawer() {
  const existingCopilot = useOptionalCopilot();
  if (!existingCopilot) {
    return (
      <CopilotProvider>
        <CopilotDrawerInner />
      </CopilotProvider>
    );
  }
  return <CopilotDrawerInner />;
}
