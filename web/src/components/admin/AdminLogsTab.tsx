import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  KeyRound,
  Loader2,
  Mail,
  RefreshCw,
  RotateCw,
  Search,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useEffect, useState } from "react";

import { ApiError } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { AlertBanner } from "../AlertBanner";
import { adminFetch } from "./adminApi";
import {
  formatAuditActionLabel,
  formatDateTimeVn,
  formatSecurityEventLabel,
  type AdminAuditLogsResponse,
  type AdminEmailLogOut,
  type AdminEmailLogsResponse,
  type AdminSecurityLogsResponse,
} from "./types";

export interface AdminLogsTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

type LogSubTab = "audit" | "security" | "email";

const AUDIT_ACTION_OPTIONS = [
  "subscription.vip_grant",
  "subscription.activate",
  "subscription.upgrade_rejected",
  "subscription.revoke",
  "subscription.quota_update",
  "user.create",
  "user.update",
  "user.status_change",
  "user.reset_password",
  "user.revoke_sessions",
  "user.delete",
  "store.delete",
  "store.diagnostics_view",
  "vietqr.simulate",
  "pos_sync.run_scheduled",
  "kiotviet.manual_sync",
  "payment_order.approve",
  "payment_order.reject",
  "payment_tx.reconcile",
  "refund.approved",
  "refund.rejected",
  "refund.refunded",
  "email.retry",
  "plan.update",
  "announcement.create",
  "announcement.update",
  "announcement.delete",
  "feature_flag.update",
  "support.reply",
  "support.update",
] as const;

const SECURITY_EVENT_OPTIONS = [
  "register",
  "email_verified",
  "unverified_email_changed",
  "login_success",
  "login_failed",
  "account_locked",
  "logout",
  "password_reset_requested",
  "password_reset_completed",
  "password_changed",
  "email_change_requested",
  "email_changed",
  "session_revoked",
  "sessions_revoked_all",
  "account_deleted",
  "refund_requested",
  "trial_activated",
  "trial_abuse_blocked",
] as const;

const EMAIL_TYPE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "verify_email", label: "Xác minh email" },
  { value: "welcome", label: "Chào mừng" },
  { value: "reset_password", label: "Đặt lại mật khẩu" },
  { value: "password_changed", label: "Đã đổi mật khẩu" },
  { value: "email_change_otp", label: "OTP đổi email" },
  { value: "email_changed", label: "Đổi email thành công" },
  { value: "account_deleted", label: "Xóa tài khoản" },
  { value: "security_alert", label: "Cảnh báo bảo mật" },
  { value: "payment_success", label: "Thanh toán thành công" },
  { value: "payment_failed", label: "Thanh toán thất bại" },
  { value: "trial_ending", label: "Sắp hết dùng thử" },
  { value: "subscription_expiring", label: "Gói sắp hết hạn" },
  { value: "subscription_expired", label: "Gói đã hết hạn" },
  { value: "refund_status_updated", label: "Cập nhật hoàn tiền" },
  { value: "support_ticket_reply", label: "Phản hồi hỗ trợ" },
];

const EMAIL_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  EMAIL_TYPE_OPTIONS.map((item) => [item.value, item.label])
);

const EMAIL_STATUS_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "all", label: "Tất cả trạng thái" },
  { value: "sent", label: "Đã gửi" },
  { value: "queued", label: "Đang chờ gửi" },
  { value: "retrying", label: "Đang thử lại" },
  { value: "failed", label: "Thất bại" },
];

function getSecurityEventBadgeClass(eventType: string): string {
  const norm = (eventType || "").toLowerCase();
  if (
    norm === "account_locked" ||
    norm === "login_failed" ||
    norm === "trial_abuse_blocked" ||
    norm === "account_deleted"
  ) {
    return "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]";
  }
  if (
    norm === "password_reset_requested" ||
    norm === "email_change_requested" ||
    norm === "session_revoked" ||
    norm === "sessions_revoked_all"
  ) {
    return "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]";
  }
  if (
    norm === "login_success" ||
    norm === "email_verified" ||
    norm === "register" ||
    norm === "trial_activated" ||
    norm === "password_reset_completed" ||
    norm === "email_changed"
  ) {
    return "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]";
  }
  return "bg-[#F1F3F1] text-[#111C16] border-[#E3E7E4]";
}

function getEmailStatusBadge(status: string): { label: string; className: string } {
  const norm = (status || "").toLowerCase();
  if (norm === "sent") {
    return {
      label: "Đã gửi",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
    };
  }
  if (norm === "queued" || norm === "retrying") {
    return {
      label: norm === "retrying" ? "Đang thử lại" : "Đang chờ",
      className: "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]",
    };
  }
  if (norm === "failed") {
    return {
      label: "Thất bại",
      className: "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]",
    };
  }
  return {
    label: status || "—",
    className: "bg-[#F1F3F1] text-[#526058] border-[#E3E7E4]",
  };
}

function formatSafeDetailsJson(details: Record<string, unknown> | null | undefined): string {
  if (!details || typeof details !== "object" || Object.keys(details).length === 0) {
    return "—";
  }
  try {
    return JSON.stringify(details);
  } catch {
    return "—";
  }
}

export function AdminLogsTab({ adminKey, onActionError }: AdminLogsTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [subTab, setSubTab] = useState<LogSubTab>("audit");

  // 1. Audit log filters
  const [actionFilter, setActionFilter] = useState("all");
  const [auditSearchInput, setAuditSearchInput] = useState("");
  const [debouncedAuditQ, setDebouncedAuditQ] = useState("");

  // 2. Security log filters
  const [eventFilter, setEventFilter] = useState("all");

  // 3. Email log filters & retry tracking
  const [emailStatusFilter, setEmailStatusFilter] = useState("all");
  const [emailTypeFilter, setEmailTypeFilter] = useState("all");
  const [retryingLogId, setRetryingLogId] = useState<number | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedAuditQ(auditSearchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [auditSearchInput]);

  const auditQuery = useQuery<AdminAuditLogsResponse, ApiError>({
    queryKey: ["admin-audit-logs", adminKey, actionFilter, debouncedAuditQ],
    queryFn: () => {
      const params = new URLSearchParams({
        action: actionFilter,
        q: debouncedAuditQ,
        limit: "100",
      });
      return adminFetch<AdminAuditLogsResponse>(
        `/api/v1/admin/audit-logs?${params.toString()}`,
        adminKey
      );
    },
    enabled: subTab === "audit",
  });

  const securityQuery = useQuery<AdminSecurityLogsResponse, ApiError>({
    queryKey: ["admin-security-logs", adminKey, eventFilter],
    queryFn: () => {
      const params = new URLSearchParams({
        event_type: eventFilter,
        limit: "100",
      });
      return adminFetch<AdminSecurityLogsResponse>(
        `/api/v1/admin/logs/security?${params.toString()}`,
        adminKey
      );
    },
    enabled: subTab === "security",
  });

  const emailQuery = useQuery<AdminEmailLogsResponse, ApiError>({
    queryKey: ["admin-email-logs", adminKey, emailStatusFilter, emailTypeFilter],
    queryFn: () => {
      const params = new URLSearchParams({
        status: emailStatusFilter,
        email_type: emailTypeFilter,
        limit: "100",
      });
      return adminFetch<AdminEmailLogsResponse>(
        `/api/v1/admin/logs/emails?${params.toString()}`,
        adminKey
      );
    },
    enabled: subTab === "email",
  });

  const retryEmailMutation = useMutation<AdminEmailLogOut, ApiError, number>({
    mutationFn: (logId) =>
      adminFetch<AdminEmailLogOut>(
        `/api/v1/admin/logs/emails/${logId}/retry`,
        adminKey,
        "POST"
      ),
    onMutate: (logId) => {
      setRetryingLogId(logId);
    },
    onSuccess: (updated) => {
      onActionError(null);
      if (updated.status === "sent") {
        notify.success(`Đã gửi lại email tới ${updated.recipient} thành công.`);
      } else {
        notify.warning(
          `Đã thử gửi lại email #${updated.id}`,
          updated.last_error || `Trạng thái hiện tại: ${updated.status}`
        );
      }
      void queryClient.invalidateQueries({ queryKey: ["admin-email-logs"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    },
    onError: (err) => {
      const msg = err.detail || "Không thể gửi lại email này.";
      onActionError(msg);
      notify.error(msg);
    },
    onSettled: () => {
      setRetryingLogId(null);
    },
  });

  return (
    <div className="space-y-5">
      {/* Sub-tab Switcher */}
      <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-2 inline-flex flex-wrap gap-1.5">
        <button
          type="button"
          onClick={() => setSubTab("audit")}
          className={`min-h-[38px] px-4 rounded-[9px] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer ${
            subTab === "audit"
              ? "bg-[#0F7B4F] text-[#FFFFFF]"
              : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16]"
          }`}
        >
          <ShieldCheck className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Nhật ký quản trị</span>
        </button>

        <button
          type="button"
          onClick={() => setSubTab("security")}
          className={`min-h-[38px] px-4 rounded-[9px] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer ${
            subTab === "security"
              ? "bg-[#0F7B4F] text-[#FFFFFF]"
              : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16]"
          }`}
        >
          <KeyRound className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Nhật ký bảo mật</span>
        </button>

        <button
          type="button"
          onClick={() => setSubTab("email")}
          className={`min-h-[38px] px-4 rounded-[9px] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer ${
            subTab === "email"
              ? "bg-[#0F7B4F] text-[#FFFFFF]"
              : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16]"
          }`}
        >
          <Mail className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Nhật ký Email</span>
        </button>
      </div>

      {/* Sub-tab 1: Admin Audit Logs */}
      {subTab === "audit" && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <ShieldCheck className="w-4.5 h-4.5 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                <div>
                  <h2 className="text-base font-semibold text-[#111C16]">
                    Nhật ký thao tác quản trị
                  </h2>
                  <p className="text-xs text-[#526058]">
                    Ghi nhận bất biến mọi thao tác duyệt gói, hoàn tiền, chẩn đoán cửa hàng, chỉnh sửa
                    bảng giá, thông báo, tính năng hệ thống và hỗ trợ khách hàng.
                  </p>
                </div>
              </div>

              <button
                type="button"
                disabled={auditQuery.isFetching}
                onClick={() => void auditQuery.refetch()}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${auditQuery.isFetching ? "animate-spin" : ""}`}
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>Làm mới</span>
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-[minmax(0,1fr)_260px] gap-2.5">
              <div className="relative">
                <Search
                  className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <input
                  type="search"
                  aria-label="Tìm kiếm nhật ký quản trị"
                  value={auditSearchInput}
                  onChange={(e) => setAuditSearchInput(e.target.value)}
                  placeholder="Tìm theo người thực hiện, đối tượng, hành động..."
                  className="w-full min-h-[36px] pl-9 pr-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-xs sm:text-sm text-[#111C16]"
                />
              </div>

              <select
                aria-label="Lọc loại hành động quản trị"
                value={actionFilter}
                onChange={(e) => setActionFilter(e.target.value)}
                className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs sm:text-sm text-[#111C16]"
              >
                <option value="all">Tất cả hành động</option>
                {AUDIT_ACTION_OPTIONS.map((actionCode) => (
                  <option key={actionCode} value={actionCode}>
                    {formatAuditActionLabel(actionCode)} ({actionCode})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {auditQuery.isLoading ? (
            <div className="p-6 flex items-center gap-2 text-sm text-[#526058]">
              <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
              <span>Đang tải nhật ký quản trị...</span>
            </div>
          ) : auditQuery.isError ? (
            <div className="p-5">
              <AlertBanner
                tone="error"
                title="Không tải được nhật ký quản trị"
                description={auditQuery.error.detail || "Vui lòng thử lại."}
              />
            </div>
          ) : !auditQuery.data || auditQuery.data.logs.length === 0 ? (
            <div className="p-8 text-center text-sm text-[#526058]">
              Chưa có thao tác quản trị nào khớp bộ lọc.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Thời gian</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Người thực hiện</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Hành động</th>
                    <th className="py-3 px-4 font-semibold">Đối tượng</th>
                    <th className="py-3 px-4 font-semibold">Chi tiết</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {auditQuery.data.logs.map((log) => (
                    <tr key={log.id} className="hover:bg-[#F6F7F6]/60 align-top">
                      <td className="py-3 px-4 whitespace-nowrap tnum text-[#526058]">
                        {formatDateTimeVn(log.created_at)}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap font-medium">
                        {log.actor_identifier}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#F1F3F1] text-[#111C16] text-xs font-semibold">
                          {formatAuditActionLabel(log.action)}
                        </span>
                        <span className="block text-[11px] text-[#6E7B73] font-mono mt-0.5">
                          {log.action}
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <span className="font-medium block">{log.target_label}</span>
                        <span className="text-[11px] text-[#6E7B73] font-mono">
                          {log.target_type}
                          {log.target_id !== null ? ` #${log.target_id}` : ""}
                        </span>
                      </td>
                      <td
                        className="py-3 px-4 text-xs text-[#526058] font-mono max-w-[340px] break-all"
                        title={formatSafeDetailsJson(log.details_json)}
                      >
                        {formatSafeDetailsJson(log.details_json)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Sub-tab 2: Security Audit Logs */}
      {subTab === "security" && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <KeyRound className="w-4.5 h-4.5 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
              <div>
                <h2 className="text-base font-semibold text-[#111C16]">
                  Nhật ký bảo mật &amp; phiên đăng nhập
                </h2>
                <p className="text-xs text-[#526058]">
                  Theo dõi đăng nhập thất bại, tạm khóa tài khoản, đổi mật khẩu/email, thu hồi phiên
                  và chặn lạm dụng dùng thử.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Lọc loại sự kiện bảo mật"
                value={eventFilter}
                onChange={(e) => setEventFilter(e.target.value)}
                className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16]"
              >
                <option value="all">Tất cả sự kiện</option>
                {SECURITY_EVENT_OPTIONS.map((evt) => (
                  <option key={evt} value={evt}>
                    {formatSecurityEventLabel(evt)} ({evt})
                  </option>
                ))}
              </select>

              <button
                type="button"
                disabled={securityQuery.isFetching}
                onClick={() => void securityQuery.refetch()}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${securityQuery.isFetching ? "animate-spin" : ""}`}
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>Làm mới</span>
              </button>
            </div>
          </div>

          {securityQuery.isLoading ? (
            <div className="p-6 flex items-center gap-2 text-sm text-[#526058]">
              <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
              <span>Đang tải nhật ký bảo mật...</span>
            </div>
          ) : securityQuery.isError ? (
            <div className="p-5">
              <AlertBanner
                tone="error"
                title="Không tải được nhật ký bảo mật"
                description={securityQuery.error.detail || "Vui lòng thử lại."}
              />
            </div>
          ) : !securityQuery.data || securityQuery.data.logs.length === 0 ? (
            <div className="p-8 text-center text-sm text-[#526058]">
              Chưa có sự kiện bảo mật nào khớp bộ lọc.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Thời gian</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Sự kiện</th>
                    <th className="py-3 px-4 font-semibold">Tài khoản / Cửa hàng</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Địa chỉ IP</th>
                    <th className="py-3 px-4 font-semibold">Chi tiết</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {securityQuery.data.logs.map((row) => (
                    <tr key={row.id} className="hover:bg-[#F6F7F6]/60 align-top">
                      <td className="py-3 px-4 whitespace-nowrap tnum text-[#526058]">
                        {formatDateTimeVn(row.created_at)}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span
                          className={`px-2 py-0.5 rounded-full border text-xs font-semibold ${getSecurityEventBadgeClass(
                            row.event_type
                          )}`}
                        >
                          {formatSecurityEventLabel(row.event_type)}
                        </span>
                        <span className="block text-[11px] text-[#6E7B73] font-mono mt-0.5">
                          {row.event_type}
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <span className="font-medium block">
                          {row.user_identifier || (row.user_id ? `Tài khoản #${row.user_id}` : "—")}
                        </span>
                        {row.store_name && (
                          <span className="text-xs text-[#526058] block">{row.store_name}</span>
                        )}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className="font-mono text-xs text-[#111C16] block">
                          {row.ip_address || "—"}
                        </span>
                        {row.user_agent && (
                          <span
                            className="text-[11px] text-[#6E7B73] block max-w-[200px] truncate"
                            title={row.user_agent}
                          >
                            {row.user_agent}
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-xs text-[#526058] font-mono max-w-[320px] break-all">
                        {formatSafeDetailsJson(row.details_json)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Sub-tab 3: Email Metadata Logs */}
      {subTab === "email" && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <Mail className="w-4.5 h-4.5 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                <div>
                  <h2 className="text-base font-semibold text-[#111C16]">
                    Nhật ký gửi Email giao dịch (chỉ siêu dữ liệu)
                  </h2>
                  <p className="text-xs text-[#526058]">
                    Giám sát trạng thái gửi, số lần thử lại và gửi lại các email thông báo bị lỗi
                    (tuyệt đối ẩn nội dung email và mã OTP).
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Lọc trạng thái email"
                  value={emailStatusFilter}
                  onChange={(e) => setEmailStatusFilter(e.target.value)}
                  className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16]"
                >
                  {EMAIL_STATUS_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Lọc loại email"
                  value={emailTypeFilter}
                  onChange={(e) => setEmailTypeFilter(e.target.value)}
                  className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs text-[#111C16]"
                >
                  <option value="all">Tất cả loại email</option>
                  {EMAIL_TYPE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>

                <button
                  type="button"
                  disabled={emailQuery.isFetching}
                  onClick={() => void emailQuery.refetch()}
                  className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <RefreshCw
                    className={`w-3.5 h-3.5 ${emailQuery.isFetching ? "animate-spin" : ""}`}
                    strokeWidth={1.7}
                    aria-hidden="true"
                  />
                  <span>Làm mới</span>
                </button>
              </div>
            </div>

            <div className="rounded-[9px] bg-[#F6F8F7] border border-[#D7E1DC] px-3.5 py-2 flex items-center gap-2 text-xs text-[#526058]">
              <ShieldAlert className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>
                Bảo mật dữ liệu: Bảng này chỉ hiển thị thông tin tóm tắt (người nhận, tiêu đề, trạng thái,
                lỗi). Nội dung email và mã OTP được che hoàn toàn và không thể gửi lại từ trang quản trị.
              </span>
            </div>
          </div>

          {emailQuery.isLoading ? (
            <div className="p-6 flex items-center gap-2 text-sm text-[#526058]">
              <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
              <span>Đang tải nhật ký email...</span>
            </div>
          ) : emailQuery.isError ? (
            <div className="p-5">
              <AlertBanner
                tone="error"
                title="Không tải được nhật ký email"
                description={emailQuery.error.detail || "Vui lòng thử lại."}
              />
            </div>
          ) : !emailQuery.data || emailQuery.data.logs.length === 0 ? (
            <div className="p-8 text-center text-sm text-[#526058]">
              Không có bản ghi email nào khớp bộ lọc.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Thời gian</th>
                    <th className="py-3 px-4 font-semibold">Người nhận</th>
                    <th className="py-3 px-4 font-semibold">Tiêu đề &amp; Loại email</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Kênh gửi</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Trạng thái</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Lượt thử</th>
                    <th className="py-3 px-4 font-semibold">Lỗi gần nhất</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {emailQuery.data.logs.map((row) => {
                    const statusBadge = getEmailStatusBadge(row.status);
                    const isRetryingRow =
                      retryEmailMutation.isPending && retryingLogId === row.id;

                    return (
                      <tr key={row.id} className="hover:bg-[#F6F7F6]/60 align-top">
                        <td className="py-3 px-4 whitespace-nowrap tnum text-[#526058]">
                          <span className="block">{formatDateTimeVn(row.created_at)}</span>
                          {row.sent_at && (
                            <span className="block text-[11px] text-[#0F7B4F]">
                              Gửi: {formatDateTimeVn(row.sent_at)}
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <span className="font-medium block break-all">{row.recipient}</span>
                          {row.store_name && (
                            <span className="text-xs text-[#526058] block">{row.store_name}</span>
                          )}
                        </td>
                        <td className="py-3 px-4 max-w-[280px]">
                          <span className="font-medium block truncate" title={row.subject}>
                            {row.subject}
                          </span>
                          <span className="inline-flex items-center gap-1.5 text-[11px] text-[#526058] mt-0.5">
                            <span className="px-1.5 py-0.5 rounded-[5px] bg-[#F1F3F1] font-medium">
                              {EMAIL_TYPE_LABELS[row.email_type] || row.email_type}
                            </span>
                            <span className="font-mono text-[#6E7B73]">{row.email_type}</span>
                          </span>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap uppercase font-mono text-xs text-[#526058]">
                          {row.provider || "—"}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded-full border text-xs font-semibold ${statusBadge.className}`}
                          >
                            {statusBadge.label}
                          </span>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap tnum text-xs text-[#526058]">
                          {row.attempt_count}/{row.max_attempts}
                        </td>
                        <td
                          className="py-3 px-4 text-xs text-[#C0362C] max-w-[240px] break-words"
                          title={row.last_error || undefined}
                        >
                          {row.last_error || <span className="text-[#6E7B73]">—</span>}
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          {row.can_retry ? (
                            <button
                              type="button"
                              disabled={retryEmailMutation.isPending}
                              onClick={() => retryEmailMutation.mutate(row.id)}
                              className="min-h-[32px] px-3 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-50 text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                            >
                              {isRetryingRow ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                              ) : (
                                <RotateCw className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                              )}
                              <span>{isRetryingRow ? "Đang gửi..." : "Gửi lại"}</span>
                            </button>
                          ) : (
                            <span className="text-[11px] text-[#6E7B73]">
                              {row.status === "sent" ? "Hoàn tất" : "Không thể gửi lại"}
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
