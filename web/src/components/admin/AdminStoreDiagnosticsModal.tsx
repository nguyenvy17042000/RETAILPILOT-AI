import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  CreditCard,
  FileSpreadsheet,
  Link2,
  Mail,
  ShieldAlert,
  ShoppingCart,
  Stethoscope,
  Store,
  X,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { ApiError, formatVnd } from "../../lib/api";
import { AlertBanner } from "../AlertBanner";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatKiotVietHealthLabel,
  formatTicketCategoryLabel,
  formatTicketPriorityLabel,
  formatTicketStatusLabel,
  type AdminStoreDiagnosticsOut,
} from "./types";

export interface AdminStoreDiagnosticsModalProps {
  open: boolean;
  storeId: number | null;
  storeName: string;
  adminKey: string;
  onClose: () => void;
  onActionError: (msg: string | null) => void;
}

const PRESET_DIAGNOSTIC_REASONS = [
  "Hỗ trợ xử lý lỗi đồng bộ KiotViet cho cửa hàng",
  "Kiểm tra hạn mức AI và cấu hình gói dịch vụ",
  "Kiểm tra sự cố đơn nhập hàng & dữ liệu đầu vào",
  "Xử lý ticket hỗ trợ hoặc đối soát thanh toán",
] as const;

const MIN_REASON_LENGTH = 10;

function formatAiQuotaDisplay(quota: number): string {
  if (quota === 0) return "Không giới hạn";
  return `${quota.toLocaleString("vi-VN")} lượt/tháng`;
}

function getKiotVietHealthBadgeClass(health: string | undefined): string {
  const norm = (health || "").toLowerCase();
  if (norm === "healthy") return "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]";
  if (norm === "failed") return "bg-[#FEF2F2] border-[#FECACA] text-[#C0362C]";
  if (norm === "stale" || norm === "never_synced") {
    return "bg-[#FFFBF2] border-[#EFE0C4] text-[#B45309]";
  }
  return "bg-[#F1F3F1] border-[#D8DED9] text-[#526058]";
}

export function AdminStoreDiagnosticsModal({
  open,
  storeId,
  storeName,
  adminKey,
  onClose,
  onActionError,
}: AdminStoreDiagnosticsModalProps) {
  const queryClient = useQueryClient();
  const [reason, setReason] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const [diagnostics, setDiagnostics] = useState<AdminStoreDiagnosticsOut | null>(null);

  useEffect(() => {
    setReason("");
    setLocalError(null);
    setDiagnostics(null);
  }, [open, storeId]);

  const diagnosticsMutation = useMutation<
    AdminStoreDiagnosticsOut,
    ApiError,
    { targetStoreId: number; cleanedReason: string }
  >({
    mutationFn: ({ targetStoreId, cleanedReason }) =>
      adminFetch<AdminStoreDiagnosticsOut>(
        `/api/v1/admin/stores/${targetStoreId}/diagnostics`,
        adminKey,
        "POST",
        { reason: cleanedReason }
      ),
    onSuccess: (res) => {
      setLocalError(null);
      onActionError(null);
      setDiagnostics(res);
      void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
    onError: (err) => {
      const msg = err.detail || "Không tải được dữ liệu chẩn đoán cửa hàng.";
      setLocalError(msg);
      onActionError(msg);
    },
  });

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !diagnosticsMutation.isPending) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, diagnosticsMutation.isPending, onClose]);

  if (!open || storeId === null) {
    return null;
  }

  const trimmedReason = reason.trim();
  const isReasonValid = trimmedReason.length >= MIN_REASON_LENGTH && trimmedReason.length <= 500;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!isReasonValid) {
      setLocalError("Vui lòng nhập lý do truy cập chẩn đoán từ 10 đến 500 ký tự.");
      return;
    }
    setLocalError(null);
    diagnosticsMutation.mutate({
      targetStoreId: storeId,
      cleanedReason: trimmedReason,
    });
  };

  const kv = diagnostics?.kiotviet ?? {};
  const kvSummary = kv.sync_diagnostics_summary ?? null;
  const copilot = diagnostics?.copilot_summary ?? {};
  const intentEntries = Object.entries(copilot.intent_counts ?? {});
  const deniedEntries = Object.entries(copilot.denied_reasons ?? {});

  return (
    <div
      className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-3 sm:p-5"
      onClick={(e) => {
        if (e.target === e.currentTarget && !diagnosticsMutation.isPending) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Chẩn đoán cửa hàng ${storeName}`}
        className="rp-modal-in w-full max-w-[920px] max-h-[92vh] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_24px_56px_rgba(17,28,22,0.20)] flex flex-col overflow-hidden"
      >
        {/* Modal Header */}
        <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3 shrink-0 bg-[#FFFFFF]">
          <div className="flex items-center gap-3 min-w-0">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Stethoscope className="w-4.5 h-4.5" strokeWidth={1.8} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h2 className="text-base font-semibold text-[#111C16] truncate">
                Chẩn đoán cửa hàng #{storeId} · {storeName}
              </h2>
              <p className="text-xs text-[#526058]">
                Chế độ chỉ-đọc có kiểm toán (Read-Only Store Diagnostics)
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={diagnosticsMutation.isPending}
            onClick={onClose}
            aria-label="Đóng hộp thoại chẩn đoán cửa hàng"
            className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] disabled:opacity-40 cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-5 sm:p-6 space-y-5 bg-[#F6F7F6]">
          {localError && (
            <AlertBanner
              tone="error"
              description={localError}
              closable
              onClose={() => setLocalError(null)}
            />
          )}

          {!diagnostics ? (
            /* Step 1: Mandatory Audited Reason Form */
            <form
              onSubmit={handleSubmit}
              className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4"
            >
              <AlertBanner
                tone="info"
                title="Truy cập chỉ-đọc được ghi nhận kiểm toán"
                description="Hệ thống chỉ cho phép xem thông số kỹ thuật tổng hợp (chỉ-đọc) và tự động lưu lý do truy cập vào Nhật ký quản trị. Tuyệt đối không hiển thị mật khẩu, khóa kết nối KiotViet, nội dung email, câu hỏi chat thô hay danh sách mặt hàng chi tiết."
              />

              <div className="space-y-1.5">
                <span className="block text-xs font-semibold text-[#526058]">
                  Chọn nhanh lý do phổ biến (tùy chọn)
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {PRESET_DIAGNOSTIC_REASONS.map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => {
                        setReason(preset);
                        setLocalError(null);
                      }}
                      className={`min-h-[30px] px-2.5 rounded-[7px] border text-xs transition-colors cursor-pointer ${
                        trimmedReason === preset
                          ? "border-[#0F7B4F] bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                          : "border-[#E3E7E4] bg-[#F6F7F6] text-[#526058] hover:bg-[#FFFFFF]"
                      }`}
                    >
                      {preset}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor="diagnostics-reason-input"
                    className="block text-xs font-semibold text-[#111C16]"
                  >
                    Lý do truy cập chẩn đoán <span className="text-[#C0362C]">*</span>
                  </label>
                  <span
                    className={`text-[11px] tnum ${
                      trimmedReason.length >= MIN_REASON_LENGTH
                        ? "text-[#0F7B4F] font-medium"
                        : "text-[#6E7B73]"
                    }`}
                  >
                    {trimmedReason.length}/500 ký tự (tối thiểu {MIN_REASON_LENGTH})
                  </span>
                </div>
                <textarea
                  id="diagnostics-reason-input"
                  rows={3}
                  maxLength={500}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Ví dụ: Hỗ trợ chủ cửa hàng kiểm tra lỗi đồng bộ KiotViet ngày 26/11..."
                  className="w-full px-3 py-2.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73]"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={diagnosticsMutation.isPending}
                  onClick={onClose}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={diagnosticsMutation.isPending || !isReasonValid}
                  className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <ShieldAlert className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                  <span>
                    {diagnosticsMutation.isPending ? "Đang tải chẩn đoán..." : "Ghi nhận lý do & Xem chẩn đoán"}
                  </span>
                </button>
              </div>
            </form>
          ) : (
            /* Step 2: Read-Only Diagnostic Cards */
            <div className="space-y-4">
              {/* Audit Confirmation Bar */}
              <div className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-[#0F7B4F]">
                <div className="space-y-0.5 min-w-0">
                  <p className="font-semibold">
                    Đã ghi nhận kiểm toán lúc {formatDateTimeVn(diagnostics.viewed_at)}
                  </p>
                  <p className="text-[#1F3A2C] break-words">
                    Lý do: &ldquo;{diagnostics.diagnostics_reason}&rdquo;
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setDiagnostics(null);
                    setLocalError(null);
                  }}
                  className="min-h-[30px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#F6FAF8] text-xs font-medium text-[#0F7B4F] cursor-pointer shrink-0"
                >
                  Đổi lý do / Truy vấn lại
                </button>
              </div>

              {/* Row 1: Store & Owner + Subscription & AI */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* Store & Owner */}
                <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <Store className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Thông tin cửa hàng &amp; chủ sở hữu</h3>
                  </div>
                  <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                    <div>
                      <dt className="text-[#6E7B73]">Cửa hàng</dt>
                      <dd className="font-medium text-[#111C16]">
                        #{diagnostics.store_id} · {diagnostics.store_name}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Loại hình / Nguồn dữ liệu</dt>
                      <dd className="font-medium text-[#111C16]">
                        {diagnostics.business_type} · {diagnostics.pos_source}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Chủ cửa hàng</dt>
                      <dd className="font-medium text-[#111C16]">
                        {diagnostics.owner_name} (#{diagnostics.owner_id})
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Tài khoản</dt>
                      <dd className="font-medium text-[#111C16] break-all">
                        {diagnostics.owner_identifier}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Trạng thái TK / Email</dt>
                      <dd className="font-medium text-[#111C16]">
                        {diagnostics.owner_is_active ? "Hoạt động" : "Đang khóa"} ·{" "}
                        {diagnostics.owner_email_verified ? "Email đã xác minh" : "Chưa xác minh"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Chế độ dữ liệu</dt>
                      <dd className="font-medium text-[#111C16]">
                        {diagnostics.is_demo_mode ? "Dữ liệu mẫu" : "Dữ liệu thật"} (Lần đồng bộ #{diagnostics.active_upload_id ?? "—"})
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Cấu hình nhập hàng</dt>
                      <dd className="font-medium text-[#111C16] tnum">
                        {formatVnd(diagnostics.default_budget_vnd)} · {diagnostics.default_horizon_days} ngày
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">AI &amp; Bản tin sáng</dt>
                      <dd className="font-medium text-[#111C16] tnum">
                        AI thông minh: {diagnostics.ai_cloud_enabled ? "Bật" : "Tắt"}
                        {diagnostics.ai_mask_cost ? " (Ẩn giá vốn)" : ""} · Bản tin sáng:{" "}
                        {diagnostics.morning_digest_enabled
                          ? `${diagnostics.morning_digest_hour_vn}h VN`
                          : "Tắt"}
                      </dd>
                    </div>
                  </dl>
                </section>

                {/* Subscription & AI Quota */}
                <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <CreditCard className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Gói dịch vụ &amp; Hạn mức AI</h3>
                  </div>
                  <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                    <div>
                      <dt className="text-[#6E7B73]">Gói hiện tại</dt>
                      <dd className="font-semibold text-[#111C16]">
                        {formatAdminPlanLabel(diagnostics.subscription?.plan_code)}
                        {diagnostics.subscription?.is_lifetime ? " · Vĩnh viễn" : ""}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Trạng thái &amp; còn lại</dt>
                      <dd className="font-medium text-[#111C16] tnum">
                        {diagnostics.subscription?.status || "—"} ·{" "}
                        {diagnostics.subscription?.is_lifetime
                          ? "Không giới hạn"
                          : `${diagnostics.subscription?.days_remaining ?? 0} ngày`}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Hạn mức AI hiệu lực</dt>
                      <dd className="font-semibold text-[#0F7B4F] tnum">
                        {formatAiQuotaDisplay(diagnostics.effective_ai_quota)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Lượt AI tháng này</dt>
                      <dd className="font-medium text-[#111C16] tnum">
                        {diagnostics.ai_calls_this_month.toLocaleString("vi-VN")} lượt (bị chặn:{" "}
                        {diagnostics.blocked_ai_calls_this_month.toLocaleString("vi-VN")})
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Hết hạn dùng thử / Chu kỳ</dt>
                      <dd className="font-medium text-[#111C16] tnum">
                        {formatDateTimeVn(
                          diagnostics.subscription?.current_period_end ||
                            diagnostics.subscription?.trial_ends_at
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#6E7B73]">Ghi chú quản trị</dt>
                      <dd className="font-medium text-[#526058] break-words">
                        {diagnostics.subscription?.admin_note || "—"}
                      </dd>
                    </div>
                  </dl>
                </section>
              </div>

              {/* Row 2: KiotViet Safe Summary */}
              <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <Link2 className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Kết nối KiotViet (Tóm tắt an toàn, đã ẩn thông tin xác thực)</h3>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-[6px] border text-xs font-semibold ${getKiotVietHealthBadgeClass(
                      kv.sync_health
                    )}`}
                  >
                    {formatKiotVietHealthLabel(kv.sync_health)}
                  </span>
                </div>

                <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  <div>
                    <dt className="text-[#6E7B73]">Gian hàng</dt>
                    <dd className="font-medium text-[#111C16]">
                      {kv.retailer_name || "Chưa thiết lập"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#6E7B73]">Chi nhánh</dt>
                    <dd className="font-medium text-[#111C16]">
                      {kv.branch_name || "—"} ({kv.branches_count ?? 0} CN / {kv.suppliers_count ?? 0} NCC)
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#6E7B73]">Đồng bộ tự động</dt>
                    <dd className="font-medium text-[#111C16] tnum">
                      {kv.auto_sync_enabled ? `Bật (${kv.sync_hour_vn ?? 22}h VN)` : "Tắt"}
                      {kv.use_test_mode ? " · Dữ liệu mẫu" : ""}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#6E7B73]">Đồng bộ lần cuối</dt>
                    <dd className="font-medium text-[#111C16] tnum">
                      {formatDateTimeVn(kv.last_synced_at)} ({kv.last_sync_status || "—"})
                    </dd>
                  </div>
                </dl>

                {kv.last_sync_message && (
                  <p className="text-xs rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 text-[#526058]">
                    <span className="font-semibold text-[#111C16]">Thông điệp gần nhất: </span>
                    {kv.last_sync_message}
                  </p>
                )}

                {kvSummary && (
                  <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-2 text-xs">
                    <p className="font-semibold text-[#111C16]">
                      Tóm tắt chẩn đoán dữ liệu đồng bộ (chỉ số đếm)
                    </p>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 tnum text-[#526058]">
                      <span>
                        Tổng mặt hàng: <strong className="text-[#111C16]">{kvSummary.total_catalog_skus ?? "—"}</strong>
                      </span>
                      <span>
                        Mặt hàng đạt chuẩn: <strong className="text-[#0F7B4F]">{kvSummary.synced_skus ?? "—"}</strong>
                      </span>
                      <span>
                        Thiếu giá vốn: <strong className="text-[#111C16]">{kvSummary.skipped_missing_cost_count ?? 0}</strong>
                      </span>
                      <span>
                        Chưa phát sinh bán: <strong className="text-[#111C16]">{kvSummary.skipped_unsold_count ?? 0}</strong>
                      </span>
                      <span>
                        Tháng đủ dữ liệu: <strong className="text-[#111C16]">{kvSummary.complete_months_count ?? "—"}</strong>
                      </span>
                      <span>
                        Hóa đơn hủy loại trừ: <strong className="text-[#111C16]">{kvSummary.cancelled_invoices_excluded ?? 0}</strong>
                      </span>
                      <span>
                        Đơn nhập đang về: <strong className="text-[#111C16]">{kvSummary.incoming_po_sync_status || "—"}</strong>
                      </span>
                      <span>
                        Tỷ trọng DT phân tích:{" "}
                        <strong className="text-[#111C16]">
                          {kvSummary.analyzed_revenue_share_pct != null
                            ? `${kvSummary.analyzed_revenue_share_pct}%`
                            : "—"}
                        </strong>
                      </span>
                    </div>
                    {kvSummary.sync_warnings && kvSummary.sync_warnings.length > 0 && (
                      <ul className="list-disc pl-4 text-[#9A4A0B] space-y-0.5 pt-1">
                        {kvSummary.sync_warnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </section>

              {/* Row 3: Recent Uploads & Recent Orders */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <FileSpreadsheet className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Tải dữ liệu gần đây ({diagnostics.recent_uploads.length})</h3>
                  </div>
                  {diagnostics.recent_uploads.length === 0 ? (
                    <p className="text-xs text-[#6E7B73]">Chưa có lần tải dữ liệu nào.</p>
                  ) : (
                    <ul className="divide-y divide-[#E3E7E4] text-xs">
                      {diagnostics.recent_uploads.map((up) => (
                        <li key={up.id} className="py-2 first:pt-0 last:pb-0 flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <p className="font-medium text-[#111C16] tnum">
                              Lần đồng bộ #{up.id} · {up.pos_source} {up.is_demo ? "(Dữ liệu mẫu)" : ""}
                            </p>
                            <p className="text-[#6E7B73] tnum">
                              {up.branch || "Mặc định"} · Cảnh báo: {up.warnings_count} · Lệch đối soát:{" "}
                              {up.reconciliation_issues_count}
                            </p>
                          </div>
                          <div className="text-right shrink-0">
                            <span className="px-1.5 py-0.5 rounded-[5px] bg-[#F1F3F1] text-[#111C16] font-medium">
                              {up.status}
                            </span>
                            <p className="text-[11px] text-[#6E7B73] tnum mt-0.5">
                              {formatDateTimeVn(up.created_at)}
                            </p>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <ShoppingCart className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Đơn nhập hàng gần đây ({diagnostics.recent_orders.length})</h3>
                  </div>
                  {diagnostics.recent_orders.length === 0 ? (
                    <p className="text-xs text-[#6E7B73]">Chưa có đơn nhập hàng nào.</p>
                  ) : (
                    <ul className="divide-y divide-[#E3E7E4] text-xs">
                      {diagnostics.recent_orders.map((ord) => (
                        <li key={ord.id} className="py-2 first:pt-0 last:pb-0 flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <p className="font-medium text-[#111C16] tnum">
                              Đơn #{ord.id} · {ord.item_count} mặt hàng ({ord.horizon_days} ngày)
                            </p>
                            <p className="text-[#6E7B73] tnum">
                              Ngân sách: {formatVnd(ord.budget_vnd)} · Tổng chi:{" "}
                              <strong className="text-[#0F7B4F]">{formatVnd(ord.total_cost_vnd)}</strong>
                            </p>
                          </div>
                          <div className="text-right shrink-0">
                            <span className="px-1.5 py-0.5 rounded-[5px] bg-[#F1F3F1] text-[#111C16] font-medium">
                              {ord.status}
                            </span>
                            <p className="text-[11px] text-[#6E7B73] tnum mt-0.5">
                              {formatDateTimeVn(ord.created_at)}
                            </p>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              </div>

              {/* Row 4: Copilot Summary (Zero raw questions!) */}
              <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <Bot className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Tóm tắt Trợ lý AI trong tháng (đã ẩn toàn bộ câu hỏi gốc)</h3>
                  </div>
                  <span className="text-xs text-[#6E7B73] tnum">
                    Lượt gần nhất: {formatDateTimeVn(copilot.last_call_at)}
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs tnum">
                  <div className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2">
                    <span className="text-[#6E7B73] block">Tổng lượt gọi</span>
                    <span className="text-sm font-semibold text-[#111C16]">
                      {(copilot.total_calls ?? 0).toLocaleString("vi-VN")}
                    </span>
                  </div>
                  <div className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2">
                    <span className="text-[#6E7B73] block">Lượt bị chặn</span>
                    <span className="text-sm font-semibold text-[#C0362C]">
                      {(copilot.blocked_calls ?? 0).toLocaleString("vi-VN")}
                    </span>
                  </div>
                  <div className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2">
                    <span className="text-[#6E7B73] block">Nhóm ý định ghi nhận</span>
                    <span className="text-sm font-semibold text-[#111C16]">
                      {intentEntries.length} nhóm
                    </span>
                  </div>
                </div>

                {(intentEntries.length > 0 || deniedEntries.length > 0) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    {intentEntries.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="font-semibold text-[#526058]">Phân bố ý định (Intent)</p>
                        <div className="flex flex-wrap gap-1.5">
                          {intentEntries.map(([intent, count]) => (
                            <span
                              key={intent}
                              className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] font-medium tnum"
                            >
                              {intent}: {count}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                    {deniedEntries.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="font-semibold text-[#526058]">Lý do bị chặn</p>
                        <div className="flex flex-wrap gap-1.5">
                          {deniedEntries.map(([denied, count]) => (
                            <span
                              key={denied}
                              className="px-2 py-0.5 rounded-[6px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] font-medium tnum"
                            >
                              {denied}: {count}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </section>

              {/* Row 5: Payment Orders, Refunds, Support Tickets & Failed Emails */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                  <h3 className="text-sm font-semibold text-[#111C16]">
                    Đơn thanh toán &amp; Hoàn tiền gần đây
                  </h3>
                  {diagnostics.recent_payment_orders.length === 0 &&
                  diagnostics.recent_refund_requests.length === 0 ? (
                    <p className="text-xs text-[#6E7B73]">Chưa có đơn thanh toán hay yêu cầu hoàn tiền.</p>
                  ) : (
                    <div className="space-y-2 text-xs">
                      {diagnostics.recent_payment_orders.map((po) => (
                        <div
                          key={`po-${po.id}`}
                          className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 flex items-center justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <p className="font-mono font-semibold text-[#111C16] tnum">
                              {po.order_code} · {formatAdminPlanLabel(po.plan_code)}
                            </p>
                            <p className="text-[#6E7B73] tnum">{formatDateTimeVn(po.created_at)}</p>
                          </div>
                          <div className="text-right shrink-0">
                            <p className="font-semibold text-[#0F7B4F] tnum">{formatVnd(po.amount_vnd)}</p>
                            <p className="text-[#526058]">{po.status}</p>
                          </div>
                        </div>
                      ))}
                      {diagnostics.recent_refund_requests.map((rf) => (
                        <div
                          key={`rf-${rf.id}`}
                          className="rounded-[8px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2 flex items-center justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <p className="font-semibold text-[#9A4A0B] tnum">
                              Hoàn tiền #{rf.id} (GD #{rf.payment_tx_id})
                            </p>
                            <p className="text-[#6E7B73] tnum">{formatDateTimeVn(rf.created_at)}</p>
                          </div>
                          <div className="text-right shrink-0">
                            <p className="font-semibold text-[#C0362C] tnum">{formatVnd(rf.amount_vnd)}</p>
                            <p className="text-[#9A4A0B]">{rf.status}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 space-y-3">
                  <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
                    <Mail className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.75} aria-hidden="true" />
                    <h3>Ticket hỗ trợ &amp; Email lỗi gần đây</h3>
                  </div>
                  {diagnostics.recent_support_tickets.length === 0 &&
                  diagnostics.recent_failed_emails.length === 0 ? (
                    <p className="text-xs text-[#6E7B73]">Không có ticket hỗ trợ hoặc email lỗi.</p>
                  ) : (
                    <div className="space-y-2 text-xs">
                      {diagnostics.recent_support_tickets.map((tk) => (
                        <div
                          key={`tk-${tk.id}`}
                          className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 space-y-0.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-[#111C16] tnum">
                              {tk.ticket_code}
                            </span>
                            <span className="text-[#0F7B4F] font-medium">
                              {formatTicketStatusLabel(tk.status)} · {formatTicketPriorityLabel(tk.priority)}
                            </span>
                          </div>
                          <p className="text-[#111C16] font-medium truncate">{tk.subject}</p>
                          <p className="text-[#6E7B73] tnum">
                            {formatTicketCategoryLabel(tk.category)} · {formatDateTimeVn(tk.created_at)}
                          </p>
                        </div>
                      ))}
                      {diagnostics.recent_failed_emails.map((em) => (
                        <div
                          key={`em-${em.id}`}
                          className="rounded-[8px] bg-[#FEF2F2] border border-[#FECACA] px-3 py-2 space-y-0.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-[#C0362C]">
                              Email lỗi: {em.email_type}
                            </span>
                            <span className="text-[#6E7B73] tnum">
                              {em.status} ({em.attempt_count} lần)
                            </span>
                          </div>
                          <p className="text-[#526058] truncate">Người nhận: {em.recipient}</p>
                          {em.last_error && (
                            <p className="text-[#C0362C] break-words">Lỗi: {em.last_error}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              </div>
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="px-5 sm:px-6 py-3.5 border-t border-[#E3E7E4] bg-[#FFFFFF] flex items-center justify-end shrink-0">
          <button
            type="button"
            disabled={diagnosticsMutation.isPending}
            onClick={onClose}
            className="min-h-[36px] px-4 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
          >
            Đóng
          </button>
        </div>
      </div>
    </div>
  );
}
