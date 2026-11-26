import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  Pencil,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Square,
  Store,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useCopilot, type ConfirmProposalResult } from "../../lib/copilot";
import { useNotify } from "../../lib/notifications";
import type { SelectedProductContext } from "../../lib/workspace";
import { CopilotCardRenderer, ResponseRenderer, TextAnswer } from "./ResponseRenderer";
import type { ActionProposalData, CopilotChatMessage, CopilotCtaOut } from "./types";
import { WelcomeState } from "./WelcomeState";

const DOWNVOTE_QUICK_TAGS = ["Chưa đúng ý", "Thiếu số liệu", "Quá dài"] as const;

const WIDE_CARD_TYPES = new Set([
  "comparison_table",
  "revenue_chart",
  "action_proposal",
  "budget_simulation",
]);

export interface MessageListProps {
  currentPage: string;
  missingCostCount?: number;
  selectedProduct?: SelectedProductContext | null;
  branchName?: string | null;
  isExpired?: boolean;
  lastSyncFooter?: string | null;
  wideLayout?: boolean;
  onTriggerCta: (cta: CopilotCtaOut) => void;
}

const STORE_DATA_TOOLS = new Set([
  "lookup_sku",
  "query_products",
  "compare_skus",
  "get_inventory_summary",
  "get_monthly_sales",
  "get_purchase_orders",
  "get_store_suppliers",
  "get_data_quality_and_sync",
  "simulate_scenario",
  "simulate_budget_plan",
  "draft_zalo_message",
  "propose_order_draft",
  "propose_confirm_purchase_order",
  "propose_sku_override",
  "propose_pos_sync",
]);

const STORE_DATA_CARD_TYPES = new Set([
  "product_insight",
  "budget_simulation",
  "revenue_chart",
  "product_ranking",
  "purchase_order",
  "comparison_table",
  "action_proposal",
]);

function messageUsesStoreData(msg: CopilotChatMessage): boolean {
  if (msg.dataScopeNote) {
    return true;
  }
  if (Array.isArray(msg.toolsUsed) && msg.toolsUsed.some((t) => STORE_DATA_TOOLS.has(t))) {
    return true;
  }
  if (Array.isArray(msg.cards) && msg.cards.some((c) => STORE_DATA_CARD_TYPES.has(c.card_type))) {
    return true;
  }
  return Boolean(msg.responseType && STORE_DATA_CARD_TYPES.has(msg.responseType));
}

function messageUsesOptimizer(msg: CopilotChatMessage): boolean {
  if (msg.intent === "budget_simulation" || msg.context?.source_kind === "optimizer") {
    return true;
  }
  if (
    Array.isArray(msg.toolsUsed) &&
    msg.toolsUsed.some((t) => t === "simulate_scenario" || t === "simulate_budget_plan")
  ) {
    return true;
  }
  if (Array.isArray(msg.cards) && msg.cards.some((c) => c.card_type === "budget_simulation")) {
    return true;
  }
  return msg.responseType === "budget_simulation";
}

function resolveMessageSourceAttribution(
  msg: CopilotChatMessage,
  lastSyncFooter: string | null
): { label: string; isStoreData: boolean; syncTime: string | null } | null {
  const sourceKind = msg.context?.source_kind;
  const intent = msg.intent;

  if (
    sourceKind === "user_profile" ||
    sourceKind === "store_context" ||
    intent === "user_profile" ||
    intent === "store_context"
  ) {
    return {
      label: "Nguồn: Thông tin tài khoản của bạn.",
      isStoreData: false,
      syncTime: null,
    };
  }

  if (
    sourceKind === "knowledge_base" ||
    intent === "knowledge_query" ||
    (Array.isArray(msg.toolsUsed) &&
      msg.toolsUsed.includes("search_product_guide") &&
      !messageUsesStoreData(msg))
  ) {
    return {
      label: "Nguồn: Hướng dẫn sử dụng RetailPilot AI.",
      isStoreData: false,
      syncTime: null,
    };
  }

  if (messageUsesOptimizer(msg)) {
    return {
      label: "Nguồn: Dữ liệu KiotViet và gợi ý nhập hàng.",
      isStoreData: true,
      syncTime: lastSyncFooter,
    };
  }

  if (messageUsesStoreData(msg)) {
    return {
      label: "Nguồn: Dữ liệu KiotViet.",
      isStoreData: true,
      syncTime: lastSyncFooter,
    };
  }

  return null;
}

function messageHasWideCard(msg: CopilotChatMessage): boolean {
  if (Array.isArray(msg.cards) && msg.cards.some((c) => WIDE_CARD_TYPES.has(c.card_type))) {
    return true;
  }
  return Boolean(msg.responseType && WIDE_CARD_TYPES.has(msg.responseType));
}

export function MessageList({
  currentPage,
  missingCostCount = 0,
  selectedProduct = null,
  branchName = null,
  isExpired = false,
  lastSyncFooter = null,
  wideLayout = false,
  onTriggerCta,
}: MessageListProps) {
  const {
    messages,
    messagesLoading,
    isStreaming,
    liveToolSteps,
    streamingText,
    liveCards,
    sendQuestion,
    stopStreaming,
    confirmProposal,
    cancelProposal,
    submitFeedback,
    editAndResend,
    regenerateLast,
    applyDraftHandoff,
  } = useCopilot();
  const notify = useNotify();

  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [editingMsgId, setEditingMsgId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [downNoteMsgId, setDownNoteMsgId] = useState<string | null>(null);
  const [downNoteText, setDownNoteText] = useState("");
  const [submittingNoteId, setSubmittingNoteId] = useState<string | null>(null);

  const messageEndRef = useRef<HTMLDivElement | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  // Keep latest message / streaming update scrolled into view
  useEffect(() => {
    if (messageEndRef.current && typeof messageEndRef.current.scrollIntoView === "function") {
      messageEndRef.current.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, isStreaming, liveToolSteps.length, liveCards.length, streamingText]);

  // Cancel inline editing if streaming starts
  useEffect(() => {
    if (isStreaming) {
      setEditingMsgId(null);
    }
  }, [isStreaming]);

  const lastUserIdx = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "user") {
        return i;
      }
    }
    return -1;
  }, [messages]);

  const lastAssistantIdx = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "assistant") {
        return i;
      }
    }
    return -1;
  }, [messages]);

  const latestActionableAssistantMsg = useMemo(
    () =>
      [...messages]
        .reverse()
        .find((m) => m.role === "assistant" && !m.isError && !m.securityBlocked),
    [messages]
  );

  const handleConfirmProposal = useCallback(
    async (proposalUid: string): Promise<ConfirmProposalResult> => {
      const result = await confirmProposal(proposalUid);
      if (result.ok) {
        notify.success("Đã hoàn tất", result.message, {
          dedupeKey: `proposal-ok-${proposalUid}`,
        });
      } else if (result.conflict) {
        notify.warning("Cần tính lại phương án", result.message, {
          dedupeKey: `proposal-409-${proposalUid}`,
        });
      }
      return result;
    },
    [confirmProposal, notify]
  );

  const handleCancelProposal = useCallback(
    async (proposalUid: string): Promise<ActionProposalData | null> => {
      const cancelled = await cancelProposal(proposalUid);
      if (cancelled) {
        notify.info("Đã hủy đề xuất", "Chưa có thay đổi nào được ghi vào cửa hàng.", {
          dedupeKey: `proposal-cancel-${proposalUid}`,
        });
      }
      return cancelled;
    },
    [cancelProposal, notify]
  );

  const handleRegenerateProposal = useCallback(
    (proposal: ActionProposalData) => {
      const prompt = proposal.summary
        ? `Hãy tính lại phương án mới cho: ${proposal.title} (${proposal.summary})`
        : `Hãy tính lại phương án mới cho: ${proposal.title}`;
      void sendQuestion(prompt);
    },
    [sendQuestion]
  );

  const handleCopyMessage = async (msg: CopilotChatMessage) => {
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
        notify.error("Chưa sao chép được", "Trình duyệt chưa hỗ trợ sao chép tự động.");
        return;
      }
      await navigator.clipboard.writeText(msg.text || "");
      setCopiedId(msg.id);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopiedId((curr) => (curr === msg.id ? null : curr));
      }, 1500);
    } catch {
      notify.error("Chưa sao chép được", "Vui lòng kiểm tra quyền bộ nhớ tạm.");
    }
  };

  const handleVoteUp = async (msg: CopilotChatMessage) => {
    if (!msg.messageId) {
      return;
    }
    const nextVote = msg.feedback === "up" ? null : "up";
    if (downNoteMsgId === msg.id) {
      setDownNoteMsgId(null);
      setDownNoteText("");
    }
    try {
      await submitFeedback(msg.messageId, nextVote, null);
      if (nextVote === "up") {
        notify.info(
          "Cảm ơn đánh giá của bạn",
          "Phản hồi giúp cải thiện độ rõ ràng của Trợ lý AI.",
          { dedupeKey: `copilot-fb-${msg.id}` }
        );
      }
    } catch {
      notify.error("Chưa lưu được đánh giá", "Vui lòng thử lại sau ít giây.");
    }
  };

  const handleVoteDown = async (msg: CopilotChatMessage) => {
    if (!msg.messageId) {
      return;
    }
    if (msg.feedback === "down") {
      setDownNoteMsgId(null);
      setDownNoteText("");
      try {
        await submitFeedback(msg.messageId, null, null);
      } catch {
        notify.error("Chưa lưu được phản hồi", "Vui lòng thử lại sau ít giây.");
      }
      return;
    }
    setDownNoteMsgId(msg.id);
    setDownNoteText(msg.feedbackNote ?? "");
    try {
      await submitFeedback(msg.messageId, "down", msg.feedbackNote ?? null);
    } catch {
      notify.error("Chưa lưu được phản hồi", "Vui lòng thử lại sau ít giây.");
    }
  };

  const handleQuickTagClick = (tag: string) => {
    setDownNoteText((prev) => {
      const trimmed = prev.trim();
      if (!trimmed) {
        return tag;
      }
      if (trimmed.toLowerCase().includes(tag.toLowerCase())) {
        return trimmed;
      }
      return `${trimmed}; ${tag}`;
    });
  };

  const handleSubmitDownNote = async (msg: CopilotChatMessage) => {
    if (!msg.messageId) {
      return;
    }
    const cleanNote = downNoteText.trim() || null;
    setSubmittingNoteId(msg.id);
    try {
      await submitFeedback(msg.messageId, "down", cleanNote);
      setDownNoteMsgId(null);
      notify.info(
        "Đã ghi nhận góp ý",
        "Chúng tôi sẽ dùng phản hồi này để hoàn thiện câu trả lời tốt hơn.",
        { dedupeKey: `copilot-fb-note-${msg.id}` }
      );
    } catch {
      notify.error("Chưa lưu được góp ý", "Vui lòng thử lại sau ít giây.");
    } finally {
      setSubmittingNoteId(null);
    }
  };

  const startEditUserMessage = (msg: CopilotChatMessage) => {
    setEditingMsgId(msg.id);
    setEditDraft(msg.text);
  };

  const commitEditUserMessage = async (msg: CopilotChatMessage) => {
    const trimmed = editDraft.trim();
    if (!trimmed) {
      return;
    }
    setEditingMsgId(null);
    setEditDraft("");
    await editAndResend(msg.id, trimmed);
  };

  const proseWidthClass = wideLayout ? "mx-auto w-full max-w-[840px] min-w-0" : "w-full max-w-full min-w-0";
  const wideCardWidthClass = wideLayout ? "mx-auto w-full max-w-[840px] min-w-0" : "w-full max-w-full min-w-0";

  return (
    <div className="space-y-6 w-full max-w-full min-w-0">
      {/* Initial Loading State */}
      {messagesLoading && messages.length === 0 && (
        <div className={`${proseWidthClass} py-8 flex items-center justify-center`}>
          <div className="rounded-[11px] border border-[#E3E7E4] bg-[#FFFFFF] px-4 py-2.5 inline-flex items-center gap-2 text-xs font-medium text-[#526058]">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            <span>Đang tải lịch sử hội thoại...</span>
          </div>
        </div>
      )}

      {/* Welcome State when Conversation is Empty */}
      {!messagesLoading && messages.length === 0 && !isStreaming && (
        <div className={proseWidthClass}>
          <WelcomeState
            currentPage={currentPage}
            missingCostCount={missingCostCount}
            selectedProduct={selectedProduct}
            branchName={branchName}
            disabled={isExpired || isStreaming}
            onSelectPrompt={(question) => void sendQuestion(question)}
          />
        </div>
      )}

      {/* Conversation Messages */}
      {messages.length > 0 && (
        <div className="space-y-7 w-full max-w-full min-w-0">
          {messages.map((msg, msgIdx) => {
            if (msg.role === "user") {
              const isLatestUser = msgIdx === lastUserIdx;
              const isEditing = editingMsgId === msg.id;

              return (
                <div key={msg.id} className={`${proseWidthClass} flex flex-col items-end gap-1.5 group`}>
                  {isEditing ? (
                    <div className="w-full max-w-full sm:max-w-[92%] min-w-0 rounded-[14px] border border-[#0F7B4F] bg-[#FFFFFF] p-3.5 space-y-2.5 shadow-[0_4px_14px_rgba(17,28,22,0.06)]">
                      <textarea
                        rows={2}
                        value={editDraft}
                        onChange={(e) => setEditDraft(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Escape") {
                            e.preventDefault();
                            setEditingMsgId(null);
                          } else if (
                            e.key === "Enter" &&
                            (e.ctrlKey || e.metaKey) &&
                            !e.nativeEvent.isComposing
                          ) {
                            e.preventDefault();
                            void commitEditUserMessage(msg);
                          }
                        }}
                        aria-label="Chỉnh sửa câu hỏi"
                        className="w-full px-3 py-2 rounded-[9px] border border-[#DCE2DE] bg-[#FAFBF9] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-[15px] text-[#111C16] leading-[1.6] resize-y"
                      />
                      <div className="flex items-center justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingMsgId(null);
                            setEditDraft("");
                          }}
                          className="min-h-[32px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] cursor-pointer"
                        >
                          Hủy
                        </button>
                        <button
                          type="button"
                          disabled={!editDraft.trim() || isStreaming}
                          onClick={() => void commitEditUserMessage(msg)}
                          className="min-h-[32px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                        >
                          Gửi lại
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="max-w-[88%] sm:max-w-[82%] min-w-0 rounded-[18px] rounded-tr-[4px] bg-[#EBF4EF] text-[#111C16] px-4 py-2.5 text-[15px] leading-[1.6] whitespace-pre-wrap break-words">
                        {msg.text}
                      </div>
                      {isLatestUser && !isStreaming && !isExpired && (
                        <button
                          type="button"
                          onClick={() => startEditUserMessage(msg)}
                          aria-label="Chỉnh sửa câu hỏi"
                          className="px-2 py-0.5 rounded-[6px] text-[11.5px] font-medium text-[#6E7B73] hover:text-[#0F7B4F] hover:bg-[#EBF4EF]/70 inline-flex items-center gap-1 transition-colors cursor-pointer"
                        >
                          <Pencil className="w-3 h-3 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                          <span>Chỉnh sửa</span>
                        </button>
                      )}
                    </>
                  )}
                </div>
              );
            }

            const isLatestAssistant = msgIdx === lastAssistantIdx;
            const widthClass = messageHasWideCard(msg) ? wideCardWidthClass : proseWidthClass;
            const hasDownNoteOpen = downNoteMsgId === msg.id;
            const sourceInfo = resolveMessageSourceAttribution(msg, lastSyncFooter);

            return (
              <article key={msg.id} className={`${widthClass} flex items-start gap-2.5 sm:gap-3`}>
                {/* Compact Trợ lý AI Avatar */}
                <span
                  aria-hidden="true"
                  className="w-7 h-7 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0 mt-0.5"
                >
                  <Sparkles className="w-3.5 h-3.5" strokeWidth={1.9} />
                </span>

                {/* Cardless Assistant Column — Zero Card-inside-Card */}
                <div className="flex-1 min-w-0 max-w-full space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13.5px] font-semibold text-[#111C16]">
                      Trợ lý AI
                    </span>
                  </div>

                  {/* Content Body: Direct on canvas for normal answers; subtle callout ONLY for errors/security */}
                  <div
                    className={
                      msg.isError
                        ? "w-full max-w-full min-w-0 rounded-[12px] border border-[#FECACA] bg-[#FEF2F2] p-3.5 space-y-3 text-[#C0362C]"
                        : msg.securityBlocked
                          ? "w-full max-w-full min-w-0 rounded-[12px] border border-[#EFE0C4] bg-[#FFFBF2] p-3.5 space-y-3 text-[#111C16]"
                          : "w-full max-w-full min-w-0 space-y-3.5 text-[#111C16]"
                    }
                  >
                    {msg.securityBlocked && (
                      <div className="flex items-center gap-1.5 text-xs font-semibold text-[#B45309]">
                        <ShieldAlert className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                        <span>Giới hạn bảo mật &amp; phân quyền</span>
                      </div>
                    )}

                    <ResponseRenderer
                      message={msg}
                      onTriggerCta={onTriggerCta}
                      onApplyDraftHandoff={applyDraftHandoff}
                      onConfirmProposal={handleConfirmProposal}
                      onCancelProposal={handleCancelProposal}
                      onRegenerateProposal={handleRegenerateProposal}
                      onSelectClarification={(val) => void sendQuestion(val)}
                    />

                    {msg.isError && msg.retryQuestion && (
                      <button
                        type="button"
                        disabled={isStreaming}
                        onClick={() => void sendQuestion(msg.retryQuestion!)}
                        className="min-h-[34px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-xs font-semibold text-[#C0362C] inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                        <span>Thử lại câu hỏi này</span>
                      </button>
                    )}
                  </div>

                  {/* Subtle Source Note + Compact Icon Action Row */}
                  {!msg.isError && !msg.securityBlocked && (
                    <div className="pt-1 space-y-2">
                      {sourceInfo && (
                        <p className="text-xs text-[#6E7B73] flex flex-wrap items-center gap-1.5">
                          {sourceInfo.isStoreData && (
                            <Store className="w-3 h-3 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                          )}
                          <span>{sourceInfo.label}</span>
                          {sourceInfo.syncTime && (
                            <span className="tnum text-[#8A968E]">· Cập nhật {sourceInfo.syncTime}</span>
                          )}
                        </p>
                      )}

                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => void handleCopyMessage(msg)}
                          aria-label="Sao chép câu trả lời"
                          title="Sao chép câu trả lời"
                          className="w-7 h-7 rounded-[7px] hover:bg-[#F3F5F4] text-[#6E7B73] hover:text-[#111C16] inline-flex items-center justify-center transition-colors cursor-pointer"
                        >
                          {copiedId === msg.id ? (
                            <Check className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={2} aria-hidden="true" />
                          ) : (
                            <Copy className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                          )}
                        </button>

                        {isLatestAssistant && !isStreaming && !isExpired && (
                          <button
                            type="button"
                            onClick={() => void regenerateLast()}
                            aria-label="Tạo lại câu trả lời"
                            title="Tạo lại câu trả lời"
                            className="w-7 h-7 rounded-[7px] hover:bg-[#F3F5F4] text-[#6E7B73] hover:text-[#111C16] inline-flex items-center justify-center transition-colors cursor-pointer"
                          >
                            <RotateCcw className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                          </button>
                        )}

                        <button
                          type="button"
                          disabled={!msg.messageId}
                          aria-pressed={msg.feedback === "up"}
                          onClick={() => void handleVoteUp(msg)}
                          aria-label="Câu trả lời hữu ích"
                          title="Hữu ích"
                          className={`w-7 h-7 rounded-[7px] inline-flex items-center justify-center transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                            msg.feedback === "up"
                              ? "bg-[#EBF4EF] text-[#0F7B4F]"
                              : "hover:bg-[#F3F5F4] text-[#6E7B73] hover:text-[#111C16]"
                          }`}
                        >
                          <ThumbsUp className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                        </button>

                        <button
                          type="button"
                          disabled={!msg.messageId}
                          aria-pressed={msg.feedback === "down"}
                          onClick={() => void handleVoteDown(msg)}
                          aria-label="Câu trả lời chưa rõ"
                          title="Chưa hữu ích"
                          className={`w-7 h-7 rounded-[7px] inline-flex items-center justify-center transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                            msg.feedback === "down"
                              ? "bg-[#FFFBF2] text-[#B45309]"
                              : "hover:bg-[#F3F5F4] text-[#6E7B73] hover:text-[#111C16]"
                          }`}
                        >
                          <ThumbsDown className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                        </button>
                      </div>

                      {/* Persisted Downvote Note Display */}
                      {!hasDownNoteOpen && msg.feedback === "down" && msg.feedbackNote && (
                        <p className="text-[11.5px] text-[#9A4A0B] bg-[#FFFBF2] border border-[#EFE0C4] rounded-[8px] px-2.5 py-1.5">
                          Góp ý đã ghi nhận: {msg.feedbackNote}
                        </p>
                      )}

                      {/* Inline Optional Downvote Note Strip */}
                      {hasDownNoteOpen && msg.messageId && (
                        <div className="rounded-[10px] bg-[#FAFBF9] border border-[#E3E7E4] p-2.5 space-y-2 w-full max-w-full sm:max-w-[460px]">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {DOWNVOTE_QUICK_TAGS.map((tag) => (
                              <button
                                key={tag}
                                type="button"
                                onClick={() => handleQuickTagClick(tag)}
                                className="px-2.5 py-1 rounded-full border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FFFBF2] hover:border-[#EFE0C4] text-[11px] font-medium text-[#526058] hover:text-[#9A4A0B] transition-colors cursor-pointer"
                              >
                                {tag}
                              </button>
                            ))}
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <input
                              type="text"
                              value={downNoteText}
                              onChange={(e) => setDownNoteText(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                                  e.preventDefault();
                                  if (submittingNoteId !== msg.id) {
                                    void handleSubmitDownNote(msg);
                                  }
                                } else if (e.key === "Escape") {
                                  e.preventDefault();
                                  setDownNoteMsgId(null);
                                }
                              }}
                              aria-label="Ghi chú góp ý"
                              placeholder="Góp ý thêm (tùy chọn)..."
                              className="flex-1 min-w-[160px] min-h-[32px] px-2.5 rounded-[7px] border border-[#DCE2DE] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-xs text-[#111C16]"
                            />
                            <button
                              type="button"
                              disabled={submittingNoteId === msg.id}
                              onClick={() => void handleSubmitDownNote(msg)}
                              className="min-h-[32px] px-3 rounded-[7px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold shrink-0 cursor-pointer"
                            >
                              Gửi góp ý
                            </button>
                            <button
                              type="button"
                              onClick={() => setDownNoteMsgId(null)}
                              className="min-h-[32px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] shrink-0 cursor-pointer"
                            >
                              Đóng
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Live Real SSE Tool Execution + Live Cards + Cardless Streaming Text */}
      {isStreaming && (
        <div
          role="status"
          aria-live="polite"
          className={`${wideCardWidthClass} flex items-start gap-3`}
        >
          <span
            aria-hidden="true"
            className="w-7 h-7 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0 mt-0.5"
          >
            <Sparkles className="w-3.5 h-3.5" strokeWidth={1.9} />
          </span>

          <div className="flex-1 min-w-0 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-[13px] font-medium text-[#0F7B4F]">
                <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>Trợ lý AI đang xử lý...</span>
              </div>
              <button
                type="button"
                onClick={stopStreaming}
                className="px-2.5 py-1 rounded-[7px] border border-[#E3E7E4] hover:bg-[#F6F7F6] text-[11px] font-semibold text-[#526058] inline-flex items-center gap-1 cursor-pointer"
              >
                <Square className="w-2.5 h-2.5 fill-current" aria-hidden="true" />
                <span>Dừng</span>
              </button>
            </div>

            {liveToolSteps.length > 0 && (
              <ul className="space-y-1.5 text-xs">
                {liveToolSteps.map((step) => (
                  <li
                    key={step.tool_id}
                    className={`flex items-center gap-2 ${
                      step.status === "done"
                        ? "text-[#0F7B4F]"
                        : step.status === "failed"
                          ? "text-[#C0362C]"
                          : "text-[#111C16] font-medium"
                    }`}
                  >
                    {step.status === "done" ? (
                      <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
                    ) : step.status === "failed" ? (
                      <AlertCircle className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
                    ) : (
                      <Loader2
                        className="w-3.5 h-3.5 animate-spin text-[#0F7B4F] shrink-0"
                        strokeWidth={2}
                        aria-hidden="true"
                      />
                    )}
                    <span>{step.label}</span>
                  </li>
                ))}
              </ul>
            )}

            {/* Live Cards Already Emitted During Tool Rounds */}
            {liveCards.length > 0 && (
              <div className="space-y-3">
                {liveCards.map((card, idx) => (
                  <CopilotCardRenderer
                    key={`live-card-${card.card_type}-${idx}`}
                    card={card}
                    onTriggerCta={onTriggerCta}
                    onApplyDraftHandoff={applyDraftHandoff}
                    onConfirmProposal={handleConfirmProposal}
                    onCancelProposal={handleCancelProposal}
                    onRegenerateProposal={handleRegenerateProposal}
                    onSelectClarification={(val) => void sendQuestion(val)}
                  />
                ))}
              </div>
            )}

            {/* Cardless Live Streaming Assistant Text + Pulsing Cursor */}
            {streamingText && (
              <div>
                <TextAnswer text={streamingText} />
                <span
                  aria-hidden="true"
                  className="inline-block w-2 h-4 mt-1 rounded-[2px] bg-[#0F7B4F] animate-pulse align-middle"
                />
              </div>
            )}
          </div>
        </div>
      )}

      {/* Dynamic Follow-up Chips Below Latest Assistant Response */}
      {!isStreaming &&
        latestActionableAssistantMsg?.followUps &&
        latestActionableAssistantMsg.followUps.length > 0 && (
          <div className={`${proseWidthClass} space-y-1.5 pt-1`}>
            <p className="text-[11px] font-medium text-[#6E7B73]">Hỏi tiếp nhanh</p>
            <div className="flex flex-wrap gap-1.5">
              {latestActionableAssistantMsg.followUps.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  disabled={isExpired}
                  onClick={() => void sendQuestion(chip)}
                  className="px-3 py-1.5 rounded-full border border-[#D4E6DC] bg-[#FFFFFF] hover:bg-[#EBF4EF] disabled:opacity-50 text-xs font-medium text-[#0F7B4F] transition-colors cursor-pointer text-left"
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>
        )}

      <div ref={messageEndRef} />
    </div>
  );
}
