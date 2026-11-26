import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock,
  EyeOff,
  Inbox,
  LifeBuoy,
  Loader2,
  MessageSquare,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  Store,
  UserCheck,
} from "lucide-react";
import { useEffect, useId, useMemo, useState, type FormEvent } from "react";

import { ApiError } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { AlertBanner } from "../AlertBanner";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatTicketCategoryLabel,
  formatTicketPriorityLabel,
  formatTicketStatusLabel,
  type AdminSupportTicketDetailOut,
  type AdminSupportTicketRowOut,
  type AdminSupportTicketsResponse,
} from "./types";

export interface AdminSupportTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

const STATUS_OPTIONS = [
  { value: "open", label: "Mới mở" },
  { value: "in_progress", label: "Đang xử lý" },
  { value: "waiting_customer", label: "Chờ khách phản hồi" },
  { value: "resolved", label: "Đã giải quyết" },
  { value: "closed", label: "Đã đóng" },
] as const;

const CATEGORY_OPTIONS = [
  { value: "kiotviet_sync", label: "Đồng bộ KiotViet" },
  { value: "billing", label: "Thanh toán & gói cước" },
  { value: "forecast_order", label: "Dự báo & đơn nhập" },
  { value: "ai_copilot", label: "Trợ lý AI" },
  { value: "account", label: "Tài khoản & bảo mật" },
  { value: "bug", label: "Lỗi phần mềm" },
  { value: "other", label: "Khác" },
] as const;

const PRIORITY_OPTIONS = [
  { value: "urgent", label: "Khẩn cấp" },
  { value: "high", label: "Cao" },
  { value: "normal", label: "Bình thường" },
  { value: "low", label: "Thấp" },
] as const;

function getStatusBadgeClass(status: string): string {
  const norm = (status || "").toLowerCase();
  if (norm === "open") {
    return "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]";
  }
  if (norm === "in_progress") {
    return "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]";
  }
  if (norm === "waiting_customer") {
    return "bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]";
  }
  if (norm === "resolved") {
    return "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]";
  }
  return "bg-[#F1F3F1] text-[#526058] border-[#E3E7E4]";
}

function getPriorityBadgeClass(priority: string): string {
  const norm = (priority || "").toLowerCase();
  if (norm === "urgent") {
    return "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]";
  }
  if (norm === "high") {
    return "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]";
  }
  if (norm === "normal") {
    return "bg-[#F6F7F6] text-[#111C16] border-[#E3E7E4]";
  }
  return "bg-[#F6F7F6] text-[#6E7B73] border-[#E3E7E4]";
}

function formatRelativeTimeVn(iso: string | null | undefined): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const diffMs = Date.now() - dt.getTime();
  const diffMin = Math.floor(diffMs / 60_000);
  if (diffMin < 1) return "Vừa xong";
  if (diffMin < 60) return `${diffMin} phút trước`;
  const diffHours = Math.floor(diffMin / 60);
  if (diffHours < 24) return `${diffHours} giờ trước`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays <= 7) return `${diffDays} ngày trước`;
  return "";
}

function formatSubscriptionStatusShort(status: string | null | undefined): string {
  const norm = (status || "").toLowerCase();
  if (norm === "active") return "Đang hoạt động";
  if (norm === "trialing") return "Dùng thử";
  if (norm === "pending_activation") return "Chờ kích hoạt";
  if (norm === "expired") return "Hết hạn";
  return status || "—";
}

export function AdminSupportTab({ adminKey, onActionError }: AdminSupportTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [catFilter, setCatFilter] = useState<string>("all");
  const [prioFilter, setPrioFilter] = useState<string>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedQ, setDebouncedQ] = useState("");

  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [assigneeInput, setAssigneeInput] = useState("");

  const [replyBody, setReplyBody] = useState("");
  const [isInternal, setIsInternal] = useState(false);
  const [newStatus, setNewStatus] = useState<string>("");
  const [replyError, setReplyError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQ(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const ticketsQuery = useQuery<AdminSupportTicketsResponse, ApiError>({
    queryKey: ["admin-support-tickets", adminKey, statusFilter, catFilter, prioFilter, debouncedQ],
    queryFn: () => {
      const params = new URLSearchParams({
        status: statusFilter,
        category: catFilter,
        priority: prioFilter,
        q: debouncedQ,
      });
      return adminFetch<AdminSupportTicketsResponse>(
        `/api/v1/admin/support/tickets?${params.toString()}`,
        adminKey
      );
    },
  });

  const tickets: AdminSupportTicketRowOut[] = useMemo(
    () => ticketsQuery.data?.tickets ?? [],
    [ticketsQuery.data]
  );

  useEffect(() => {
    if (tickets.length === 0) {
      setSelectedCode(null);
      return;
    }
    const stillExists = selectedCode && tickets.some((t) => t.ticket_code === selectedCode);
    if (!stillExists) {
      setSelectedCode(tickets[0].ticket_code);
    }
  }, [tickets, selectedCode]);

  const detailQuery = useQuery<AdminSupportTicketDetailOut, ApiError>({
    queryKey: ["admin-support-ticket", selectedCode, adminKey],
    queryFn: () =>
      adminFetch<AdminSupportTicketDetailOut>(
        `/api/v1/admin/support/tickets/${encodeURIComponent(selectedCode!)}`,
        adminKey
      ),
    enabled: Boolean(selectedCode),
  });

  const activeTicket = detailQuery.data ?? null;

  useEffect(() => {
    setAssigneeInput(activeTicket?.assigned_admin ?? "");
  }, [activeTicket?.ticket_code, activeTicket?.assigned_admin]);

  const invalidateTicketQueries = (ticketCode: string) => {
    void queryClient.invalidateQueries({ queryKey: ["admin-support-tickets"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-support-ticket", ticketCode] });
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
  };

  const patchTicketMutation = useMutation<
    AdminSupportTicketDetailOut,
    ApiError,
    {
      ticketCode: string;
      payload: {
        status?: string;
        priority?: string;
        category?: string;
        assigned_admin?: string;
      };
      successMessage: string;
    }
  >({
    mutationFn: ({ ticketCode, payload }) =>
      adminFetch<AdminSupportTicketDetailOut>(
        `/api/v1/admin/support/tickets/${encodeURIComponent(ticketCode)}`,
        adminKey,
        "PATCH",
        payload
      ),
    onSuccess: (updated, vars) => {
      onActionError(null);
      queryClient.setQueryData(["admin-support-ticket", updated.ticket_code, adminKey], updated);
      invalidateTicketQueries(updated.ticket_code);
      notify.success(vars.successMessage);
    },
    onError: (err) => {
      const msg = err.detail || "Không cập nhật được thông tin phiếu hỗ trợ.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const replyMutation = useMutation<
    AdminSupportTicketDetailOut,
    ApiError,
    {
      ticketCode: string;
      body: string;
      is_internal: boolean;
      new_status?: string;
    }
  >({
    mutationFn: ({ ticketCode, body, is_internal, new_status }) =>
      adminFetch<AdminSupportTicketDetailOut>(
        `/api/v1/admin/support/tickets/${encodeURIComponent(ticketCode)}/reply`,
        adminKey,
        "POST",
        {
          body,
          is_internal,
          ...(new_status ? { new_status } : {}),
        }
      ),
    onMutate: () => {
      setReplyError(null);
    },
    onSuccess: (updated, vars) => {
      onActionError(null);
      setReplyBody("");
      setNewStatus("");
      queryClient.setQueryData(["admin-support-ticket", updated.ticket_code, adminKey], updated);
      invalidateTicketQueries(updated.ticket_code);
      notify.success(
        vars.is_internal
          ? "Đã lưu ghi chú nội bộ."
          : "Đã gửi phản hồi công khai tới khách hàng."
      );
    },
    onError: (err) => {
      const msg = err.detail || "Chưa gửi được phản hồi lúc này.";
      onActionError(msg);
      setReplyError(msg);
      notify.error(msg);
    },
  });

  const handleReplySubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!activeTicket || replyMutation.isPending) {
      return;
    }
    const cleanBody = replyBody.trim();
    if (!cleanBody) {
      setReplyError(
        isInternal ? "Vui lòng nhập nội dung ghi chú nội bộ." : "Vui lòng nhập nội dung phản hồi."
      );
      return;
    }
    replyMutation.mutate({
      ticketCode: activeTicket.ticket_code,
      body: cleanBody,
      is_internal: isInternal,
      new_status: newStatus || undefined,
    });
  };

  const handleSaveAssignee = (event: FormEvent) => {
    event.preventDefault();
    if (!activeTicket || patchTicketMutation.isPending) {
      return;
    }
    patchTicketMutation.mutate({
      ticketCode: activeTicket.ticket_code,
      payload: { assigned_admin: assigneeInput.trim() },
      successMessage: assigneeInput.trim()
        ? `Đã phân công ${assigneeInput.trim()} xử lý ${activeTicket.ticket_code}.`
        : `Đã gỡ người phụ trách khỏi ${activeTicket.ticket_code}.`,
    });
  };

  const handleRefresh = () => {
    void ticketsQuery.refetch();
    if (selectedCode) {
      void detailQuery.refetch();
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Filter Bar */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <LifeBuoy className="w-4.5 h-4.5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold text-[#111C16]">
                  Hàng đợi hỗ trợ khách hàng
                </h2>
                {ticketsQuery.data && (
                  <span className="px-2 py-0.5 rounded-full bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] text-xs font-semibold tnum">
                    {ticketsQuery.data.open_count} đang mở / {ticketsQuery.data.total} hiển thị
                  </span>
                )}
              </div>
              <p className="text-xs text-[#526058]">
                Tiếp nhận yêu cầu từ các cửa hàng, trao đổi công khai (tự động gửi email) hoặc lưu
                ghi chú nội bộ cho đội ngũ vận hành.
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={ticketsQuery.isFetching}
            onClick={handleRefresh}
            className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${ticketsQuery.isFetching ? "animate-spin" : ""}`}
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <span>Làm mới</span>
          </button>
        </div>

        {/* Status Pills */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setStatusFilter("all")}
            className={`min-h-[32px] px-3 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
              statusFilter === "all"
                ? "bg-[#0F7B4F] border-[#0F7B4F] text-[#FFFFFF]"
                : "bg-[#FFFFFF] border-[#E3E7E4] text-[#526058] hover:bg-[#F6F7F6]"
            }`}
          >
            Tất cả trạng thái
          </button>
          {STATUS_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setStatusFilter(opt.value)}
              className={`min-h-[32px] px-3 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                statusFilter === opt.value
                  ? "bg-[#0F7B4F] border-[#0F7B4F] text-[#FFFFFF]"
                  : "bg-[#FFFFFF] border-[#E3E7E4] text-[#526058] hover:bg-[#F6F7F6]"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        {/* Search + Category + Priority */}
        <div className="grid grid-cols-1 md:grid-cols-[minmax(0,1fr)_200px_180px] gap-2.5">
          <div className="relative">
            <Search
              className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <input
              type="search"
              aria-label="Tìm kiếm phiếu hỗ trợ"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Tìm theo mã TK-, tiêu đề, tên cửa hàng, email..."
              className="w-full min-h-[38px] pl-9 pr-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
            />
          </div>

          <select
            aria-label="Lọc theo chủ đề"
            value={catFilter}
            onChange={(e) => setCatFilter(e.target.value)}
            className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs sm:text-sm text-[#111C16]"
          >
            <option value="all">Tất cả chủ đề</option>
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            aria-label="Lọc theo mức ưu tiên"
            value={prioFilter}
            onChange={(e) => setPrioFilter(e.target.value)}
            className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs sm:text-sm text-[#111C16]"
          >
            <option value="all">Tất cả mức độ</option>
            {PRIORITY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </section>

      {/* Two-Pane Triage Workspace */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
        {ticketsQuery.isLoading ? (
          <div className="p-8 flex items-center gap-2.5 text-sm text-[#526058]">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            <span>Đang tải danh sách yêu cầu hỗ trợ...</span>
          </div>
        ) : ticketsQuery.isError ? (
          <div className="p-5">
            <AlertBanner
              tone="error"
              title="Không tải được hàng đợi hỗ trợ"
              description={ticketsQuery.error.detail || "Vui lòng thử làm mới lại."}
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
          <div className="p-10 text-center space-y-2">
            <span className="w-11 h-11 rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058] inline-flex items-center justify-center mx-auto">
              <Inbox className="w-5 h-5" strokeWidth={1.6} aria-hidden="true" />
            </span>
            <p className="text-sm font-semibold text-[#111C16]">
              Không có yêu cầu hỗ trợ nào khớp bộ lọc
            </p>
            <p className="text-xs text-[#526058]">
              Thử đổi trạng thái, chủ đề hoặc xóa từ khóa tìm kiếm để xem thêm phiếu hỗ trợ.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[340px_minmax(0,1fr)]">
            {/* Left Queue Pane */}
            <div className="border-b lg:border-b-0 lg:border-r border-[#E3E7E4] divide-y divide-[#E3E7E4] max-h-[680px] overflow-y-auto">
              {tickets.map((ticket) => {
                const isSelected = ticket.ticket_code === selectedCode;
                const relTime = formatRelativeTimeVn(ticket.updated_at || ticket.created_at);
                const exactTime = formatDateTimeVn(ticket.updated_at || ticket.created_at);

                return (
                  <button
                    key={ticket.ticket_code}
                    type="button"
                    onClick={() => {
                      setSelectedCode(ticket.ticket_code);
                      setReplyError(null);
                    }}
                    className={`w-full text-left p-4 space-y-2 transition-colors cursor-pointer ${
                      isSelected ? "bg-[#F5FAF7]" : "bg-[#FFFFFF] hover:bg-[#F6F7F6]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-[#0F7B4F]">
                        {ticket.ticket_code}
                      </span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <span
                          className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${getPriorityBadgeClass(
                            ticket.priority
                          )}`}
                        >
                          {formatTicketPriorityLabel(ticket.priority)}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${getStatusBadgeClass(
                            ticket.status
                          )}`}
                        >
                          {formatTicketStatusLabel(ticket.status)}
                        </span>
                      </div>
                    </div>

                    <p
                      className={`text-sm leading-snug line-clamp-2 ${
                        isSelected ? "font-semibold text-[#111C16]" : "font-medium text-[#111C16]"
                      }`}
                    >
                      {ticket.subject}
                    </p>

                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[#526058]">
                      <span className="font-medium text-[#111C16] truncate max-w-[180px]">
                        {ticket.store_name || `Cửa hàng #${ticket.store_id}`}
                      </span>
                      <span className="px-1.5 py-0.5 rounded-[5px] bg-[#F1F3F1] text-[10px] font-semibold text-[#526058]">
                        {formatAdminPlanLabel(ticket.plan_code)}
                      </span>
                    </div>

                    <div className="flex items-center justify-between gap-2 text-[11px] text-[#6E7B73]">
                      <span className="truncate inline-flex items-center gap-1.5">
                        <span>{formatTicketCategoryLabel(ticket.category)}</span>
                        <span>·</span>
                        <span className="inline-flex items-center gap-1 tnum">
                          <MessageSquare className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                          {ticket.messages_count}
                        </span>
                      </span>
                      <span className="tnum shrink-0" title={exactTime}>
                        {relTime ? `${relTime} · ${exactTime}` : exactTime}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Right Detail & Thread Pane */}
            <div className="p-5 sm:p-6 flex flex-col justify-between gap-5 min-w-0">
              {detailQuery.isLoading ? (
                <div className="py-12 flex items-center justify-center gap-2 text-sm text-[#526058]">
                  <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
                  <span>Đang tải chi tiết phiếu hỗ trợ...</span>
                </div>
              ) : detailQuery.isError ? (
                <AlertBanner
                  tone="error"
                  title="Không tải được chi tiết phiếu hỗ trợ"
                  description={detailQuery.error.detail || "Vui lòng thử lại."}
                />
              ) : activeTicket ? (
                <>
                  <div className="space-y-4">
                    {/* Ticket Header & Metadata */}
                    <div className="pb-4 border-b border-[#E3E7E4] space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded-[6px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#111C16]">
                          {activeTicket.ticket_code}
                        </span>
                        <span
                          className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${getStatusBadgeClass(
                            activeTicket.status
                          )}`}
                        >
                          {formatTicketStatusLabel(activeTicket.status)}
                        </span>
                        <span
                          className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${getPriorityBadgeClass(
                            activeTicket.priority
                          )}`}
                        >
                          Mức độ: {formatTicketPriorityLabel(activeTicket.priority)}
                        </span>
                        <span className="px-2.5 py-0.5 rounded-full bg-[#F1F3F1] text-[11px] font-medium text-[#526058]">
                          {formatTicketCategoryLabel(activeTicket.category)}
                        </span>
                      </div>

                      <h3 className="text-base sm:text-lg font-semibold text-[#111C16] leading-snug">
                        {activeTicket.subject}
                      </h3>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[#526058]">
                        <span className="inline-flex items-center gap-1.5">
                          <Store className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                          <strong className="font-semibold text-[#111C16]">
                            {activeTicket.store_name || `Cửa hàng #${activeTicket.store_id}`}
                          </strong>
                          <span className="text-[#6E7B73] tnum">(#{activeTicket.store_id})</span>
                        </span>
                        <span>
                          Chủ shop: <strong className="text-[#111C16]">{activeTicket.owner_identifier}</strong>
                        </span>
                        <span>
                          Gói:{" "}
                          <strong className="text-[#111C16]">
                            {formatAdminPlanLabel(activeTicket.plan_code)}
                          </strong>{" "}
                          ({formatSubscriptionStatusShort(activeTicket.subscription_status)})
                        </span>
                        {activeTicket.creator_identifier &&
                          activeTicket.creator_identifier !== activeTicket.owner_identifier && (
                            <span>
                              Người gửi:{" "}
                              <strong className="text-[#111C16]">{activeTicket.creator_identifier}</strong>
                            </span>
                          )}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#6E7B73] tnum">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                          Tạo lúc: {formatDateTimeVn(activeTicket.created_at)}
                        </span>
                        {activeTicket.last_customer_reply_at && (
                          <span>
                            Khách phản hồi cuối: {formatDateTimeVn(activeTicket.last_customer_reply_at)}
                          </span>
                        )}
                        {activeTicket.last_admin_reply_at && (
                          <span>
                            Admin phản hồi cuối: {formatDateTimeVn(activeTicket.last_admin_reply_at)}
                          </span>
                        )}
                        {activeTicket.resolved_at && (
                          <span>Giải quyết: {formatDateTimeVn(activeTicket.resolved_at)}</span>
                        )}
                        {activeTicket.closed_at && (
                          <span>Đóng lúc: {formatDateTimeVn(activeTicket.closed_at)}</span>
                        )}
                      </div>

                      {/* Quick Triage PATCH Controls */}
                      <div className="pt-2 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
                        <div className="space-y-1">
                          <label
                            htmlFor={`${idPrefix}-status`}
                            className="block text-[11px] font-semibold text-[#526058]"
                          >
                            Trạng thái
                          </label>
                          <select
                            id={`${idPrefix}-status`}
                            disabled={patchTicketMutation.isPending}
                            value={activeTicket.status}
                            onChange={(e) => {
                              const nextVal = e.target.value;
                              if (nextVal !== activeTicket.status) {
                                patchTicketMutation.mutate({
                                  ticketCode: activeTicket.ticket_code,
                                  payload: { status: nextVal },
                                  successMessage: `Đã chuyển trạng thái sang "${formatTicketStatusLabel(
                                    nextVal
                                  )}".`,
                                });
                              }
                            }}
                            className="w-full min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs font-medium text-[#111C16]"
                          >
                            {STATUS_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div className="space-y-1">
                          <label
                            htmlFor={`${idPrefix}-priority`}
                            className="block text-[11px] font-semibold text-[#526058]"
                          >
                            Mức ưu tiên
                          </label>
                          <select
                            id={`${idPrefix}-priority`}
                            disabled={patchTicketMutation.isPending}
                            value={activeTicket.priority}
                            onChange={(e) => {
                              const nextVal = e.target.value;
                              if (nextVal !== activeTicket.priority) {
                                patchTicketMutation.mutate({
                                  ticketCode: activeTicket.ticket_code,
                                  payload: { priority: nextVal },
                                  successMessage: `Đã đổi mức ưu tiên sang "${formatTicketPriorityLabel(
                                    nextVal
                                  )}".`,
                                });
                              }
                            }}
                            className="w-full min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs font-medium text-[#111C16]"
                          >
                            {PRIORITY_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        </div>

                        <div className="space-y-1">
                          <label
                            htmlFor={`${idPrefix}-category`}
                            className="block text-[11px] font-semibold text-[#526058]"
                          >
                            Chủ đề
                          </label>
                          <select
                            id={`${idPrefix}-category`}
                            disabled={patchTicketMutation.isPending}
                            value={activeTicket.category}
                            onChange={(e) => {
                              const nextVal = e.target.value;
                              if (nextVal !== activeTicket.category) {
                                patchTicketMutation.mutate({
                                  ticketCode: activeTicket.ticket_code,
                                  payload: { category: nextVal },
                                  successMessage: `Đã cập nhật chủ đề "${formatTicketCategoryLabel(
                                    nextVal
                                  )}".`,
                                });
                              }
                            }}
                            className="w-full min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs font-medium text-[#111C16]"
                          >
                            {CATEGORY_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        </div>

                        <form onSubmit={handleSaveAssignee} className="space-y-1">
                          <label
                            htmlFor={`${idPrefix}-assignee`}
                            className="block text-[11px] font-semibold text-[#526058]"
                          >
                            Người phụ trách
                          </label>
                          <div className="flex items-center gap-1.5">
                            <input
                              id={`${idPrefix}-assignee`}
                              type="text"
                              maxLength={255}
                              value={assigneeInput}
                              onChange={(e) => setAssigneeInput(e.target.value)}
                              placeholder="Email / tên Admin"
                              className="w-full min-w-0 min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16]"
                            />
                            <button
                              type="submit"
                              disabled={
                                patchTicketMutation.isPending ||
                                assigneeInput.trim() === (activeTicket.assigned_admin ?? "")
                              }
                              title="Lưu người phụ trách"
                              className="min-h-[34px] px-2.5 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-45 text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1 shrink-0 cursor-pointer"
                            >
                              <UserCheck className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                              <span>Lưu</span>
                            </button>
                          </div>
                        </form>
                      </div>
                    </div>

                    {/* Conversation Thread */}
                    <div className="space-y-3 max-h-[420px] overflow-y-auto pr-1">
                      {(!activeTicket.messages || activeTicket.messages.length === 0) ? (
                        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-3.5 space-y-1">
                          <p className="text-xs font-semibold text-[#111C16]">Nội dung yêu cầu ban đầu</p>
                          <p className="text-sm text-[#111C16] whitespace-pre-wrap leading-relaxed">
                            {activeTicket.description}
                          </p>
                        </div>
                      ) : (
                        activeTicket.messages.map((msg) => {
                          if (msg.is_internal) {
                            return (
                              <div
                                key={msg.id}
                                className="rounded-[10px] border border-[#EFE0C4] border-l-[3.5px] border-l-[#B45309] bg-[#FFFBF2] p-3.5 space-y-1.5"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#FEF3C7] border border-[#F59E0B]/40 text-[#9A4A0B] text-[11px] font-semibold">
                                      <EyeOff className="w-3 h-3" strokeWidth={1.9} aria-hidden="true" />
                                      <span>Ghi chú nội bộ (chỉ Admin thấy)</span>
                                    </span>
                                    <span className="text-xs font-semibold text-[#7C3A08]">
                                      {msg.sender_label}
                                    </span>
                                  </div>
                                  <span className="text-[11px] text-[#9A4A0B] tnum">
                                    {formatDateTimeVn(msg.created_at)}
                                  </span>
                                </div>
                                <p className="text-sm text-[#111C16] whitespace-pre-wrap leading-relaxed">
                                  {msg.body}
                                </p>
                              </div>
                            );
                          }

                          if (msg.sender_role === "system") {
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

                          const isAdmin = msg.sender_role === "admin";
                          return (
                            <div
                              key={msg.id}
                              className={`rounded-[10px] border p-3.5 space-y-1.5 ${
                                isAdmin
                                  ? "bg-[#F5FAF7] border-[#C6DFD2]"
                                  : "bg-[#FFFFFF] border-[#E3E7E4]"
                              }`}
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-2">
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
                                  <span
                                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                                      isAdmin
                                        ? "bg-[#EBF4EF] text-[#0F7B4F]"
                                        : "bg-[#F1F3F1] text-[#526058]"
                                    }`}
                                  >
                                    {isAdmin ? "Phản hồi công khai" : "Khách hàng"}
                                  </span>
                                </div>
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

                  {/* Reply / Internal Note Composer */}
                  <form
                    onSubmit={handleReplySubmit}
                    className={`pt-4 border-t border-[#E3E7E4] space-y-3 rounded-[10px] ${
                      isInternal ? "bg-[#FFFBF2]/70 p-3.5 border border-[#EFE0C4]" : ""
                    }`}
                  >
                    {activeTicket.status === "closed" && (
                      <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 flex items-center gap-2 text-xs text-[#526058]">
                        <ShieldAlert className="w-4 h-4 text-[#6E7B73] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                        <span>
                          Phiếu hỗ trợ này đang ở trạng thái <strong>Đã đóng</strong>. Bạn có thể lưu
                          ghi chú nội bộ hoặc chọn trạng thái mới bên dưới để mở lại khi phản hồi.
                        </span>
                      </div>
                    )}

                    {/* Mode Switcher */}
                    <div className="flex flex-wrap items-center justify-between gap-2.5">
                      <div
                        role="group"
                        aria-label="Chế độ phản hồi"
                        className="inline-flex rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] p-1 gap-1"
                      >
                        <button
                          type="button"
                          onClick={() => {
                            setIsInternal(false);
                            setReplyError(null);
                          }}
                          className={`min-h-[32px] px-3 rounded-[7px] text-xs font-semibold transition-colors cursor-pointer ${
                            !isInternal
                              ? "bg-[#0F7B4F] text-[#FFFFFF] shadow-xs"
                              : "text-[#526058] hover:text-[#111C16]"
                          }`}
                        >
                          Gửi phản hồi cho khách
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setIsInternal(true);
                            setReplyError(null);
                          }}
                          className={`min-h-[32px] px-3 rounded-[7px] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                            isInternal
                              ? "bg-[#B45309] text-[#FFFFFF] shadow-xs"
                              : "text-[#526058] hover:text-[#111C16]"
                          }`}
                        >
                          <EyeOff className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                          <span>Lưu ghi chú nội bộ</span>
                        </button>
                      </div>

                      <div className="flex items-center gap-2">
                        <label
                          htmlFor={`${idPrefix}-new-status`}
                          className="text-xs font-medium text-[#526058] whitespace-nowrap"
                        >
                          Đổi trạng thái sau khi gửi:
                        </label>
                        <select
                          id={`${idPrefix}-new-status`}
                          value={newStatus}
                          onChange={(e) => setNewStatus(e.target.value)}
                          className="min-h-[32px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16]"
                        >
                          <option value="">
                            {isInternal ? "Giữ nguyên trạng thái" : "Tự động (Chờ khách phản hồi)"}
                          </option>
                          {STATUS_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <p className="text-xs text-[#526058]">
                      {isInternal
                        ? "Ghi chú nội bộ chỉ hiển thị với quản trị viên, không gửi email và tuyệt đối ẩn với khách hàng."
                        : "Phản hồi công khai sẽ hiển thị trong mục Hỗ trợ của cửa hàng và tự động gửi email thông báo tới chủ cửa hàng (và nhân viên tạo phiếu nếu có)."}
                    </p>

                    <textarea
                      rows={3}
                      maxLength={4000}
                      aria-label={isInternal ? "Nội dung ghi chú nội bộ" : "Nội dung phản hồi khách hàng"}
                      value={replyBody}
                      onChange={(e) => setReplyBody(e.target.value)}
                      placeholder={
                        isInternal
                          ? "Nhập ghi chú nội bộ cho đội ngũ vận hành / kỹ thuật..."
                          : "Nhập hướng dẫn xử lý hoặc câu trả lời cho khách hàng..."
                      }
                      className={`w-full p-3 rounded-[10px] border bg-[#FFFFFF] focus:outline-none text-sm text-[#111C16] leading-relaxed ${
                        isInternal
                          ? "border-[#EFE0C4] focus:border-[#B45309]"
                          : "border-[#E3E7E4] focus:border-[#0F7B4F]"
                      }`}
                    />

                    {replyError && (
                      <AlertBanner
                        tone="error"
                        description={replyError}
                        closable
                        onClose={() => setReplyError(null)}
                      />
                    )}

                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="submit"
                        disabled={replyMutation.isPending || !replyBody.trim()}
                        className={`min-h-[38px] px-4 rounded-[9px] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                          isInternal
                            ? "bg-[#B45309] hover:bg-[#92400E]"
                            : "bg-[#0F7B4F] hover:bg-[#0B613E]"
                        }`}
                      >
                        {replyMutation.isPending ? (
                          <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                        ) : isInternal ? (
                          <EyeOff className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                        ) : (
                          <Send className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                        )}
                        <span>
                          {replyMutation.isPending
                            ? "Đang xử lý..."
                            : isInternal
                              ? "Lưu ghi chú nội bộ"
                              : "Gửi phản hồi cho khách"}
                        </span>
                      </button>
                    </div>
                  </form>
                </>
              ) : null}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
