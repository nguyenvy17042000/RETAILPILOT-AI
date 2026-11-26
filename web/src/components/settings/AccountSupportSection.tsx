import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock,
  LifeBuoy,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
} from "lucide-react";
import { useEffect, useId, useMemo, useState, type FormEvent } from "react";

import {
  ApiError,
  apiRequest,
  type SupportTicketDetailOut,
  type SupportTicketSummaryOut,
  type SystemFeaturesOut,
} from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useNotify } from "../../lib/notifications";
import {
  formatDateTimeVn,
  formatTicketCategoryLabel,
} from "../admin/types";
import { AlertBanner } from "../AlertBanner";
import { Select } from "../Select";

const TICKET_CATEGORY_OPTIONS = [
  { value: "kiotviet_sync", label: "Đồng bộ KiotViet" },
  { value: "billing", label: "Thanh toán & gói cước" },
  { value: "forecast_order", label: "Dự báo & đơn nhập" },
  { value: "ai_copilot", label: "Trợ lý AI" },
  { value: "account", label: "Tài khoản & bảo mật" },
  { value: "bug", label: "Lỗi phần mềm" },
  { value: "other", label: "Khác" },
] as const;

function formatCustomerTicketStatus(status: string): string {
  const norm = (status || "").toLowerCase();
  if (norm === "open") {
    return "Đã tiếp nhận";
  }
  if (norm === "in_progress") {
    return "Đang xử lý";
  }
  if (norm === "waiting_customer") {
    return "Chờ phản hồi từ bạn";
  }
  if (norm === "resolved") {
    return "Đã giải quyết";
  }
  if (norm === "closed") {
    return "Đã đóng";
  }
  return "Đang xử lý";
}

function getTicketStatusBadgeClass(status: string): string {
  const norm = (status || "").toLowerCase();
  if (norm === "open" || norm === "in_progress") {
    return "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]";
  }
  if (norm === "waiting_customer") {
    return "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]";
  }
  if (norm === "resolved") {
    return "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]";
  }
  return "bg-[#F6F7F6] text-[#526058] border-[#E3E7E4]";
}

export function AccountSupportSection() {
  const { user, store, subscription } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  const [showCreateForm, setShowCreateForm] = useState(false);
  const [category, setCategory] = useState<string>("kiotviet_sync");
  const priority = "normal";
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);

  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [replyBody, setReplyBody] = useState("");
  const [replyError, setReplyError] = useState<string | null>(null);

  const featuresQuery = useQuery<SystemFeaturesOut>({
    queryKey: [
      "system-features",
      user?.id ?? "anon",
      store?.id ?? 0,
      subscription?.plan_code ?? "none",
      subscription?.status ?? "none",
    ],
    queryFn: () => apiRequest<SystemFeaturesOut>("/api/v1/system/features", { method: "GET" }),
    staleTime: 2 * 60 * 1000,
    retry: false,
  });

  const supportTicketsEnabled = featuresQuery.data?.flags?.support_tickets !== false;

  const ticketsQuery = useQuery<SupportTicketSummaryOut[]>({
    queryKey: ["support-tickets", user?.id ?? "anon", store?.id ?? 0],
    queryFn: () => apiRequest<SupportTicketSummaryOut[]>("/api/v1/support/tickets", { method: "GET" }),
    enabled: Boolean(user && store),
  });

  const tickets = useMemo(
    () => (Array.isArray(ticketsQuery.data) ? ticketsQuery.data : []),
    [ticketsQuery.data]
  );

  useEffect(() => {
    if (tickets.length === 0) {
      setSelectedCode(null);
      return;
    }
    const exists = selectedCode && tickets.some((item) => item.ticket_code === selectedCode);
    if (!exists) {
      setSelectedCode(tickets[0].ticket_code);
    }
  }, [tickets, selectedCode]);

  const detailQuery = useQuery<SupportTicketDetailOut>({
    queryKey: ["support-ticket", selectedCode],
    queryFn: () =>
      apiRequest<SupportTicketDetailOut>(
        `/api/v1/support/tickets/${encodeURIComponent(selectedCode!)}`,
        { method: "GET" }
      ),
    enabled: Boolean(selectedCode),
  });

  const createTicketMutation = useMutation<
    SupportTicketDetailOut,
    ApiError,
    { category: string; priority: string; subject: string; description: string }
  >({
    mutationFn: (payload) =>
      apiRequest<SupportTicketDetailOut>("/api/v1/support/tickets", {
        method: "POST",
        json: payload,
      }),
    onMutate: () => {
      setCreateError(null);
    },
    onSuccess: (created) => {
      setShowCreateForm(false);
      setSubject("");
      setDescription("");
      setCategory("kiotviet_sync");
      queryClient.setQueryData(["support-ticket", created.ticket_code], created);
      setSelectedCode(created.ticket_code);
      void queryClient.invalidateQueries({ queryKey: ["support-tickets"] });
      notify.success(
        "Đã gửi yêu cầu hỗ trợ",
        `Mã yêu cầu ${created.ticket_code} đã được tiếp nhận.`
      );
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Không thể gửi yêu cầu hỗ trợ lúc này. Vui lòng thử lại.";
      setCreateError(msg);
      notify.error("Gửi yêu cầu hỗ trợ thất bại", msg);
    },
  });

  const replyMutation = useMutation<
    SupportTicketDetailOut,
    ApiError,
    { ticketCode: string; body: string }
  >({
    mutationFn: ({ ticketCode, body }) =>
      apiRequest<SupportTicketDetailOut>(
        `/api/v1/support/tickets/${encodeURIComponent(ticketCode)}/reply`,
        {
          method: "POST",
          json: { body },
        }
      ),
    onMutate: () => {
      setReplyError(null);
    },
    onSuccess: (updated) => {
      setReplyBody("");
      queryClient.setQueryData(["support-ticket", updated.ticket_code], updated);
      void queryClient.invalidateQueries({ queryKey: ["support-tickets"] });
      notify.success("Đã gửi phản hồi");
    },
    onError: (err) => {
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Không thể gửi phản hồi lúc này. Vui lòng thử lại.";
      setReplyError(msg);
      notify.error("Chưa gửi được phản hồi", msg);
    },
  });

  const handleCreateSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!supportTicketsEnabled || createTicketMutation.isPending) {
      return;
    }
    const cleanSubject = subject.trim();
    const cleanDescription = description.trim();
    if (cleanSubject.length < 3) {
      setCreateError("Tiêu đề cần có ít nhất 3 ký tự.");
      return;
    }
    if (cleanDescription.length < 10) {
      setCreateError("Vui lòng mô tả chi tiết vấn đề ít nhất 10 ký tự.");
      return;
    }
    createTicketMutation.mutate({
      category,
      priority,
      subject: cleanSubject,
      description: cleanDescription,
    });
  };

  const handleReplySubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!selectedCode || replyMutation.isPending) {
      return;
    }
    const cleanBody = replyBody.trim();
    if (!cleanBody) {
      setReplyError("Vui lòng nhập nội dung phản hồi.");
      return;
    }
    replyMutation.mutate({ ticketCode: selectedCode, body: cleanBody });
  };

  const activeDetail = detailQuery.data;
  const visibleMessages = useMemo(() => {
    if (!activeDetail) {
      return [];
    }
    return (activeDetail.messages ?? []).filter((msg) => !msg.is_internal);
  }, [activeDetail]);

  const isClosedTicket = activeDetail?.status === "closed";

  return (
    <div className="space-y-4">
      {/* Header & Create Ticket Card */}
      <section
        aria-label="Yêu cầu hỗ trợ"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
      >
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <LifeBuoy className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                Hỗ trợ kỹ thuật &amp; chăm sóc cửa hàng
              </h2>
              <p className="text-xs sm:text-sm text-[#526058]">
                Gửi yêu cầu xử lý sự cố đồng bộ KiotViet, thanh toán hoặc tư vấn sử dụng trực tiếp
                cho đội ngũ RetailPilot AI.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0 self-start">
            <button
              type="button"
              disabled={ticketsQuery.isFetching}
              onClick={() => {
                void ticketsQuery.refetch();
                if (selectedCode) {
                  void detailQuery.refetch();
                }
              }}
              aria-label="Làm mới danh sách yêu cầu hỗ trợ"
              className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${ticketsQuery.isFetching ? "animate-spin" : ""}`}
                strokeWidth={1.8}
                aria-hidden="true"
              />
              <span>Làm mới</span>
            </button>

            {supportTicketsEnabled && (
              <button
                type="button"
                onClick={() => {
                  setShowCreateForm((prev) => !prev);
                  setCreateError(null);
                }}
                className="min-h-[38px] px-3.5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <Plus className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span>{showCreateForm ? "Đóng biểu mẫu" : "Tạo yêu cầu mới"}</span>
              </button>
            )}
          </div>
        </div>

        {!supportTicketsEnabled && (
          <AlertBanner
            tone="info"
            title="Tính năng tạo yêu cầu hỗ trợ mới đang tạm khóa"
            description="Quản trị viên hiện đang tạm tắt tiếp nhận yêu cầu mới trên ứng dụng. Bạn vẫn có thể theo dõi các yêu cầu đã tạo trước đây hoặc gửi email tới hotro@retailpilot.vn."
          />
        )}

        {supportTicketsEnabled && showCreateForm && (
          <form
            onSubmit={handleCreateSubmit}
            className="pt-4 border-t border-[#E3E7E4] space-y-4"
          >
            <div className="space-y-1.5">
              <label
                htmlFor={`${idPrefix}-category`}
                className="block text-sm font-semibold text-[#111C16]"
              >
                Chủ đề cần hỗ trợ
              </label>
              <Select
                id={`${idPrefix}-category`}
                aria-label="Chọn chủ đề hỗ trợ"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                wrapperClassName="w-full"
                className="w-full min-h-[40px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16]"
              >
                {TICKET_CATEGORY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor={`${idPrefix}-subject`}
                className="block text-sm font-semibold text-[#111C16]"
              >
                Tiêu đề ngắn gọn
              </label>
              <input
                id={`${idPrefix}-subject`}
                type="text"
                required
                maxLength={200}
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Ví dụ: Lỗi đồng bộ hóa đơn KiotViet chi nhánh chính"
                className="w-full min-h-[40px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor={`${idPrefix}-description`}
                className="block text-sm font-semibold text-[#111C16]"
              >
                Mô tả chi tiết
              </label>
              <textarea
                id={`${idPrefix}-description`}
                required
                rows={4}
                maxLength={4000}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Mô tả thao tác bạn đang thực hiện, thông báo lỗi hiển thị hoặc mã đơn thanh toán liên quan (tối thiểu 10 ký tự)..."
                className="w-full p-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] leading-relaxed"
              />
            </div>

            {createError && (
              <AlertBanner
                tone="error"
                description={createError}
                closable
                onClose={() => setCreateError(null)}
              />
            )}

            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                disabled={createTicketMutation.isPending}
                onClick={() => {
                  setShowCreateForm(false);
                  setCreateError(null);
                }}
                className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-sm font-semibold text-[#111C16] cursor-pointer"
              >
                Hủy
              </button>
              <button
                type="submit"
                disabled={createTicketMutation.isPending}
                className="min-h-[40px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 cursor-pointer"
              >
                {createTicketMutation.isPending ? (
                  <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                ) : (
                  <Send className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                )}
                <span>{createTicketMutation.isPending ? "Đang gửi..." : "Gửi yêu cầu"}</span>
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Ticket List & Conversation Split */}
      <section
        aria-label="Lịch sử yêu cầu hỗ trợ"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
      >
        {ticketsQuery.isLoading ? (
          <div className="p-6 flex items-center gap-2.5 text-sm text-[#526058]">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            <span>Đang tải danh sách yêu cầu hỗ trợ...</span>
          </div>
        ) : ticketsQuery.isError ? (
          <div className="p-5">
            <AlertBanner
              tone="error"
              title="Chưa tải được danh sách yêu cầu hỗ trợ"
              description={
                ticketsQuery.error instanceof ApiError
                  ? ticketsQuery.error.detail
                  : "Vui lòng thử làm mới lại."
              }
              action={
                <button
                  type="button"
                  onClick={() => void ticketsQuery.refetch()}
                  className="min-h-[34px] px-3 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                >
                  Thử lại
                </button>
              }
            />
          </div>
        ) : tickets.length === 0 ? (
          <div className="p-8 text-center space-y-3">
            <span className="w-11 h-11 rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058] inline-flex items-center justify-center mx-auto">
              <MessageSquare className="w-5 h-5" strokeWidth={1.6} aria-hidden="true" />
            </span>
            <div className="space-y-1 max-w-[420px] mx-auto">
              <p className="text-sm font-semibold text-[#111C16]">
                Cửa hàng chưa có yêu cầu hỗ trợ nào
              </p>
              <p className="text-xs sm:text-sm text-[#526058] leading-relaxed">
                Khi gặp vướng mắc trong quá trình đồng bộ KiotViet, đối soát thanh toán hoặc tạo
                đơn nhập hàng, bạn có thể bấm &ldquo;Tạo yêu cầu mới&rdquo; ở trên để được hỗ trợ.
              </p>
            </div>
            {supportTicketsEnabled && !showCreateForm && (
              <button
                type="button"
                onClick={() => setShowCreateForm(true)}
                className="min-h-[38px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <Plus className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                <span>Gửi yêu cầu đầu tiên</span>
              </button>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-[290px_minmax(0,1fr)]">
            {/* Left List */}
            <div className="border-b md:border-b-0 md:border-r border-[#E3E7E4] divide-y divide-[#E3E7E4] max-h-[460px] overflow-y-auto">
              {tickets.map((ticket) => {
                const active = ticket.ticket_code === selectedCode;
                return (
                  <button
                    key={ticket.ticket_code}
                    type="button"
                    onClick={() => {
                      setSelectedCode(ticket.ticket_code);
                      setReplyError(null);
                    }}
                    className={`w-full text-left p-4 space-y-1.5 transition-colors cursor-pointer ${
                      active ? "bg-[#F5FAF7]" : "bg-[#FFFFFF] hover:bg-[#F6F7F6]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-[#0F7B4F]">
                        {ticket.ticket_code}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold whitespace-nowrap ${getTicketStatusBadgeClass(
                          ticket.status
                        )}`}
                      >
                        {formatCustomerTicketStatus(ticket.status)}
                      </span>
                    </div>
                    <p
                      className={`text-sm leading-snug line-clamp-2 ${
                        active ? "font-semibold text-[#111C16]" : "font-medium text-[#111C16]"
                      }`}
                    >
                      {ticket.subject}
                    </p>
                    <div className="flex items-center justify-between gap-2 text-[11px] text-[#6E7B73]">
                      <span className="truncate">{formatTicketCategoryLabel(ticket.category)}</span>
                      <span className="tnum shrink-0">{formatDateTimeVn(ticket.updated_at)}</span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Right Conversation Thread */}
            <div className="p-5 sm:p-6 flex flex-col justify-between gap-5 min-w-0">
              {detailQuery.isLoading ? (
                <div className="py-10 flex items-center justify-center gap-2 text-sm text-[#526058]">
                  <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
                  <span>Đang tải nội dung trao đổi...</span>
                </div>
              ) : detailQuery.isError ? (
                <AlertBanner
                  tone="error"
                  title="Không tải được chi tiết yêu cầu"
                  description={
                    detailQuery.error instanceof ApiError
                      ? detailQuery.error.detail
                      : "Vui lòng thử lại."
                  }
                />
              ) : activeDetail ? (
                <>
                  <div className="space-y-4">
                    {/* Ticket Header */}
                    <div className="pb-4 border-b border-[#E3E7E4] space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded-[6px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#111C16]">
                          {activeDetail.ticket_code}
                        </span>
                        <span
                          className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${getTicketStatusBadgeClass(
                            activeDetail.status
                          )}`}
                        >
                          {formatCustomerTicketStatus(activeDetail.status)}
                        </span>
                        <span className="text-xs text-[#6E7B73]">
                          · {formatTicketCategoryLabel(activeDetail.category)}
                        </span>
                      </div>
                      <h3 className="text-base font-semibold text-[#111C16]">
                        {activeDetail.subject}
                      </h3>
                      <p className="text-xs text-[#6E7B73] flex items-center gap-1.5 tnum">
                        <Clock className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                        <span>Tạo lúc {formatDateTimeVn(activeDetail.created_at)}</span>
                      </p>
                    </div>

                    {/* Thread Messages */}
                    <div className="space-y-3 max-h-[380px] overflow-y-auto pr-1">
                      {visibleMessages.length === 0 ? (
                        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-3.5 space-y-1">
                          <p className="text-xs font-semibold text-[#111C16]">Nội dung yêu cầu</p>
                          <p className="text-sm text-[#526058] whitespace-pre-wrap leading-relaxed">
                            {activeDetail.description}
                          </p>
                        </div>
                      ) : (
                        visibleMessages.map((msg) => {
                          const isAdmin = msg.sender_role === "admin";
                          const isSystem = msg.sender_role === "system";
                          if (isSystem) {
                            return (
                              <div
                                key={msg.id}
                                className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 text-xs text-[#526058] flex items-center justify-between gap-2"
                              >
                                <span>{msg.body}</span>
                                <span className="text-[11px] text-[#6E7B73] tnum shrink-0">
                                  {formatDateTimeVn(msg.created_at)}
                                </span>
                              </div>
                            );
                          }
                          return (
                            <div
                              key={msg.id}
                              className={`rounded-[10px] border p-3.5 space-y-1.5 ${
                                isAdmin
                                  ? "bg-[#F5FAF7] border-[#C6DFD2]"
                                  : "bg-[#FFFFFF] border-[#E3E7E4]"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span
                                  className={`text-xs font-semibold inline-flex items-center gap-1.5 ${
                                    isAdmin ? "text-[#0F7B4F]" : "text-[#111C16]"
                                  }`}
                                >
                                  {isAdmin && (
                                    <CheckCircle2
                                      className="w-3.5 h-3.5 shrink-0"
                                      strokeWidth={2}
                                      aria-hidden="true"
                                    />
                                  )}
                                  <span>{msg.sender_label}</span>
                                </span>
                                <span className="text-[11px] text-[#6E7B73] tnum">
                                  {formatDateTimeVn(msg.created_at)}
                                </span>
                              </div>
                              <p className="text-sm text-[#111C16] whitespace-pre-wrap leading-relaxed">
                                {msg.body}
                              </p>
                            </div>
                          );
                        })
                      )}
                    </div>
                  </div>

                  {/* Customer Reply Composer or Closed State */}
                  {isClosedTicket ? (
                    <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3.5 flex items-start gap-2.5 text-xs sm:text-sm text-[#526058]">
                      <ShieldAlert
                        className="w-4 h-4 text-[#6E7B73] shrink-0 mt-0.5"
                        strokeWidth={1.8}
                        aria-hidden="true"
                      />
                      <span>
                        Yêu cầu hỗ trợ này đã được đóng. Nếu phát sinh vấn đề mới, vui lòng tạo một
                        yêu cầu hỗ trợ khác.
                      </span>
                    </div>
                  ) : (
                    <form
                      onSubmit={handleReplySubmit}
                      className="pt-4 border-t border-[#E3E7E4] space-y-3"
                    >
                      {(activeDetail.status === "resolved" ||
                        activeDetail.status === "waiting_customer") && (
                        <p className="text-xs text-[#0F7B4F] font-medium">
                          Gửi phản hồi sẽ tự động mở lại yêu cầu để đội ngũ hỗ trợ xử lý tiếp.
                        </p>
                      )}

                      <div className="space-y-1.5">
                        <label
                          htmlFor={`${idPrefix}-reply`}
                          className="block text-xs font-semibold text-[#111C16]"
                        >
                          Phản hồi bổ sung
                        </label>
                        <textarea
                          id={`${idPrefix}-reply`}
                          rows={3}
                          maxLength={4000}
                          value={replyBody}
                          onChange={(e) => setReplyBody(e.target.value)}
                          placeholder="Nhập thêm thông tin hoặc phản hồi cho đội ngũ hỗ trợ..."
                          className="w-full p-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] leading-relaxed"
                        />
                      </div>

                      {replyError && (
                        <AlertBanner
                          tone="error"
                          description={replyError}
                          closable
                          onClose={() => setReplyError(null)}
                        />
                      )}

                      <div className="flex justify-end">
                        <button
                          type="submit"
                          disabled={replyMutation.isPending || !replyBody.trim()}
                          className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                        >
                          {replyMutation.isPending ? (
                            <Loader2
                              className="w-4 h-4 animate-spin"
                              strokeWidth={2}
                              aria-hidden="true"
                            />
                          ) : (
                            <Send className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                          )}
                          <span>{replyMutation.isPending ? "Đang gửi..." : "Gửi phản hồi"}</span>
                        </button>
                      </div>
                    </form>
                  )}
                </>
              ) : null}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
