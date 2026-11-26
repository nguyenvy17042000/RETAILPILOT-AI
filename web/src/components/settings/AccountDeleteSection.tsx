import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  Eye,
  EyeOff,
  Loader2,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useId, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import {
  ApiError,
  apiRequest,
  type DeleteAccountResponse,
} from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useNotify } from "../../lib/notifications";
import { AlertBanner } from "../AlertBanner";
import { Select } from "../Select";

const REQUIRED_CONFIRM_PHRASE = "XÓA TÀI KHOẢN";

const DELETE_REASON_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "", label: "Chọn lý do (không bắt buộc)" },
  { value: "paused_business", label: "Tạm ngừng kinh doanh hoặc đóng cửa hàng" },
  { value: "switched_tool", label: "Chuyển sang công cụ quản lý khác" },
  { value: "missing_features", label: "Chưa đáp ứng đủ nhu cầu nhập hàng hiện tại" },
  { value: "pricing", label: "Chi phí gói dịch vụ chưa phù hợp" },
  { value: "privacy", label: "Muốn xóa dữ liệu cửa hàng khỏi hệ thống" },
  { value: "other", label: "Lý do khác" },
];

function formatPlanLabel(planCode: string | null | undefined): string {
  if (planCode === "vip") {
    return "Gói VIP";
  }
  if (planCode === "starter_yearly") {
    return "Gói năm";
  }
  if (planCode === "starter_monthly") {
    return "Gói tháng";
  }
  return "Gói dịch vụ đang hoạt động";
}

function normalizeConfirmText(value: string): string {
  return value.trim().normalize("NFC").toUpperCase();
}

export function AccountDeleteSection() {
  const { user, subscription, clearLocalSession } = useAuth();
  const notify = useNotify();
  const navigate = useNavigate();
  const idPrefix = useId();
  const modalTitleId = useId();
  const modalDescId = useId();

  const role = (user?.role || "owner").toLowerCase();
  const isOwner = role === "owner";
  const hasActivePaidPlan = subscription?.status === "active";

  const [dialogOpen, setDialogOpen] = useState(false);
  const [currentPassword, setCurrentPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [reasonCode, setReasonCode] = useState("");
  const [reasonNote, setReasonNote] = useState("");
  const [acknowledgeForfeiture, setAcknowledgeForfeiture] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const deleteAccountMutation = useMutation({
    mutationFn: (payload: {
      current_password: string;
      confirm_text: string;
      reason: string | null;
      acknowledge_plan_forfeiture: boolean;
    }) =>
      apiRequest<DeleteAccountResponse>("/api/v1/auth/account/delete", {
        method: "POST",
        json: payload,
      }),
    onSuccess: (res) => {
      setDialogOpen(false);
      clearLocalSession();
      notify.success(
        "Tài khoản đã được xóa",
        res.message ||
          "Tài khoản và dữ liệu cửa hàng đã được xóa. Email xác nhận đã được gửi tới hộp thư của bạn."
      );
      navigate("/login", { replace: true });
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.detail
          : "Không thể xử lý yêu cầu xóa tài khoản lúc này. Vui lòng thử lại."
      );
    },
  });

  const resetDialogState = () => {
    setCurrentPassword("");
    setShowPassword(false);
    setConfirmText("");
    setReasonCode("");
    setReasonNote("");
    setAcknowledgeForfeiture(false);
    setFormError(null);
  };

  const closeDialog = () => {
    if (deleteAccountMutation.isPending) {
      return;
    }
    setDialogOpen(false);
    resetDialogState();
  };

  useEffect(() => {
    if (!dialogOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !deleteAccountMutation.isPending) {
        setDialogOpen(false);
        resetDialogState();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [dialogOpen, deleteAccountMutation.isPending]);

  if (!isOwner) {
    return (
      <div className="space-y-4">
        <AlertBanner
          tone="info"
          title="Chỉ Chủ cửa hàng mới có quyền xóa tài khoản cửa hàng"
          description={
            role === "admin"
              ? "Tài khoản quản trị hệ thống không hỗ trợ tự xóa trực tiếp trong phần cài đặt."
              : "Tài khoản nhân viên không thể tự xóa dữ liệu cửa hàng. Vui lòng liên hệ Chủ cửa hàng nếu bạn cần thu hồi quyền truy cập."
          }
        />
      </div>
    );
  }

  const isPhraseMatched = normalizeConfirmText(confirmText) === REQUIRED_CONFIRM_PHRASE;
  const canSubmit =
    currentPassword.length > 0 &&
    isPhraseMatched &&
    (!hasActivePaidPlan || acknowledgeForfeiture) &&
    !deleteAccountMutation.isPending;

  const remainingDaysText = subscription?.is_lifetime
    ? "gói VIP không giới hạn thời gian"
    : `còn ${Math.max(0, subscription?.days_remaining ?? 0)} ngày sử dụng`;

  const handleSubmitDelete = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);

    if (!currentPassword) {
      setFormError("Vui lòng nhập mật khẩu hiện tại để xác thực.");
      return;
    }
    if (!isPhraseMatched) {
      setFormError(`Vui lòng nhập chính xác cụm từ "${REQUIRED_CONFIRM_PHRASE}".`);
      return;
    }
    if (hasActivePaidPlan && !acknowledgeForfeiture) {
      setFormError(
        "Vui lòng xác nhận bạn hiểu rằng thời hạn còn lại của gói hiện tại sẽ không được hoàn tiền tự động."
      );
      return;
    }

    const selectedReasonLabel =
      DELETE_REASON_OPTIONS.find((opt) => opt.value === reasonCode && opt.value !== "")?.label ||
      "";
    const cleanedNote = reasonNote.trim();
    const combinedReason = [selectedReasonLabel, cleanedNote].filter(Boolean).join(" — ").slice(0, 500);

    deleteAccountMutation.mutate({
      current_password: currentPassword,
      confirm_text: confirmText.trim().normalize("NFC"),
      reason: combinedReason || null,
      acknowledge_plan_forfeiture: hasActivePaidPlan ? acknowledgeForfeiture : false,
    });
  };

  return (
    <div className="space-y-4">
      <section
        aria-label="Xóa tài khoản"
        className="bg-[#FFFFFF] border border-[#FECACA] rounded-[12px] p-5 sm:p-6 space-y-5"
      >
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-[10px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] inline-flex items-center justify-center shrink-0">
            <AlertTriangle className="w-5 h-5" strokeWidth={1.75} aria-hidden="true" />
          </span>
          <div className="min-w-0 space-y-1">
            <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
              Xóa tài khoản & dữ liệu cửa hàng
            </h2>
            <p className="text-xs sm:text-sm text-[#526058] leading-relaxed">
              Thao tác này không thể hoàn tác. Trước khi tiếp tục, vui lòng xem rõ các hạng mục dữ
              liệu sẽ được xóa ngay lập tức và phần lưu trữ tối thiểu theo quy định.
            </p>
          </div>
        </div>

        {/* Transparent 2-column Deletion Breakdown */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-[10px] bg-[#FEF2F2]/60 border border-[#FECACA] p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#991B1B]">
              <Trash2 className="w-4 h-4 text-[#C0362C] shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Sẽ xóa ngay lập tức</span>
            </div>
            <ul className="space-y-1.5 text-xs sm:text-[13px] text-[#526058] leading-relaxed list-disc pl-4 marker:text-[#C0362C]">
              <li>Thông tin kết nối & mã bảo mật KiotViet</li>
              <li>Lịch đồng bộ tự động & báo cáo email buổi sáng</li>
              <li>Dữ liệu đồng bộ KiotViet, báo cáo phân tích &amp; đơn nhập hàng</li>
              <li>Lịch sử hỏi đáp, quy tắc và nhật ký Trợ lý AI</li>
              <li>Toàn bộ phiên đăng nhập trên mọi thiết bị</li>
            </ul>
          </div>

          <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#111C16]">
              <Archive className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Lưu trữ tối thiểu theo quy định</span>
            </div>
            <ul className="space-y-1.5 text-xs sm:text-[13px] text-[#526058] leading-relaxed list-disc pl-4 marker:text-[#6E7B73]">
              <li>Lịch sử giao dịch thanh toán phục vụ đối soát kế toán và nghĩa vụ pháp lý</li>
              <li>Mã bảo mật ẩn danh (không chứa thông tin cá nhân hay số liệu cửa hàng)</li>
            </ul>
          </div>
        </div>

        {hasActivePaidPlan && (
          <AlertBanner
            tone="warning"
            title={`Cửa hàng đang sử dụng ${formatPlanLabel(subscription?.plan_code)} (${remainingDaysText})`}
            description="Nếu xóa tài khoản ngay bây giờ, quyền sử dụng phần thời gian còn lại sẽ kết thúc ngay và hệ thống không tự động hoàn tiền."
          />
        )}

        <div className="pt-1 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-t border-[#F1F3F1]">
          <p className="text-xs text-[#6E7B73]">
            Sau khi hoàn tất, một email xác nhận xóa tài khoản sẽ được gửi về{" "}
            <span className="font-medium text-[#526058]">{user?.identifier || "email của bạn"}</span>.
          </p>
          <button
            type="button"
            onClick={() => {
              resetDialogState();
              setDialogOpen(true);
            }}
            className="min-h-[42px] px-4 rounded-[9px] bg-[#C0362C] hover:bg-[#9E2A22] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer shrink-0"
          >
            <Trash2 className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            <span>Yêu cầu xóa tài khoản</span>
          </button>
        </div>
      </section>

      {/* Confirmation Modal */}
      {dialogOpen && (
        <div
          className="fixed inset-0 z-[65] bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4 overflow-y-auto"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeDialog();
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby={modalTitleId}
            aria-describedby={modalDescId}
            className="rp-modal-in w-full max-w-[500px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden my-auto"
          >
            <form onSubmit={handleSubmitDelete}>
              <div className="p-5 sm:p-6 space-y-4">
                {/* Modal Header */}
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0">
                    <span className="w-10 h-10 rounded-[10px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] inline-flex items-center justify-center shrink-0">
                      <AlertTriangle className="w-5 h-5" strokeWidth={1.75} aria-hidden="true" />
                    </span>
                    <div className="min-w-0 space-y-1">
                      <h3 id={modalTitleId} className="text-base font-semibold text-[#111C16] leading-snug">
                        Xác nhận xóa vĩnh viễn tài khoản
                      </h3>
                      <p id={modalDescId} className="text-xs sm:text-sm text-[#526058] leading-relaxed">
                        Vui lòng xác thực mật khẩu và nhập cụm từ xác nhận bên dưới để hoàn tất xóa
                        tài khoản.
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={deleteAccountMutation.isPending}
                    onClick={closeDialog}
                    aria-label="Đóng hộp thoại xóa tài khoản"
                    className="w-8 h-8 -mr-1 -mt-1 rounded-[8px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] disabled:opacity-40 transition-colors shrink-0 cursor-pointer"
                  >
                    <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                  </button>
                </div>

                {/* 1. Current Password */}
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-delete-password`}
                    className="block text-sm font-semibold text-[#111C16]"
                  >
                    Mật khẩu hiện tại <span className="text-[#C0362C]">*</span>
                  </label>
                  <div className="relative">
                    <input
                      id={`${idPrefix}-delete-password`}
                      type={showPassword ? "text" : "password"}
                      required
                      autoComplete="current-password"
                      value={currentPassword}
                      onChange={(event) => {
                        setCurrentPassword(event.target.value);
                        if (formError) {
                          setFormError(null);
                        }
                      }}
                      placeholder="Nhập mật khẩu hiện tại"
                      className="w-full min-h-[42px] pl-3.5 pr-11 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                      className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-[7px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors cursor-pointer"
                    >
                      {showPassword ? (
                        <EyeOff className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                      ) : (
                        <Eye className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>

                {/* 2. Exact Confirmation Input */}
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-confirm-text`}
                    className="block text-sm font-semibold text-[#111C16]"
                  >
                    Nhập chính xác{" "}
                    <span className="px-1.5 py-0.5 rounded bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] font-mono text-xs">
                      {REQUIRED_CONFIRM_PHRASE}
                    </span>{" "}
                    để xác nhận <span className="text-[#C0362C]">*</span>
                  </label>
                  <input
                    id={`${idPrefix}-confirm-text`}
                    type="text"
                    required
                    autoComplete="off"
                    value={confirmText}
                    onChange={(event) => {
                      setConfirmText(event.target.value);
                      if (formError) {
                        setFormError(null);
                      }
                    }}
                    placeholder={REQUIRED_CONFIRM_PHRASE}
                    className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#C0362C] focus:outline-none text-sm font-semibold text-[#111C16]"
                  />
                </div>

                {/* 3. Optional Reason */}
                <div className="space-y-2">
                  <label
                    htmlFor={`${idPrefix}-delete-reason`}
                    className="block text-sm font-semibold text-[#111C16]"
                  >
                    Lý do xóa tài khoản{" "}
                    <span className="text-xs font-normal text-[#6E7B73]">(không bắt buộc)</span>
                  </label>
                  <Select
                    id={`${idPrefix}-delete-reason`}
                    aria-label="Chọn lý do xóa tài khoản"
                    value={reasonCode}
                    onChange={(event) => setReasonCode(event.target.value)}
                    wrapperClassName="w-full"
                    className="min-h-[42px] px-3.5 rounded-[10px] text-sm"
                  >
                    {DELETE_REASON_OPTIONS.map((opt) => (
                      <option key={opt.value || "none"} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </Select>

                  <textarea
                    id={`${idPrefix}-delete-reason-note`}
                    rows={2}
                    maxLength={400}
                    value={reasonNote}
                    onChange={(event) => setReasonNote(event.target.value)}
                    placeholder="Góp ý thêm để giúp RetailPilot AI cải thiện (không bắt buộc)..."
                    className="w-full px-3.5 py-2.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] resize-none"
                  />
                </div>

                {/* 4. Mandatory Plan Forfeiture Checkbox when subscription is active */}
                {hasActivePaidPlan && (
                  <label
                    htmlFor={`${idPrefix}-ack-forfeiture`}
                    className="flex items-start gap-2.5 rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] p-3.5 cursor-pointer"
                  >
                    <input
                      id={`${idPrefix}-ack-forfeiture`}
                      type="checkbox"
                      checked={acknowledgeForfeiture}
                      onChange={(event) => {
                        setAcknowledgeForfeiture(event.target.checked);
                        if (formError) {
                          setFormError(null);
                        }
                      }}
                      className="mt-0.5 w-4 h-4 rounded border-[#B45309] accent-[#C0362C] shrink-0 cursor-pointer"
                    />
                    <span className="text-xs text-[#52432A] leading-relaxed">
                      Tôi hiểu rằng tài khoản hiện đang có{" "}
                      <strong className="font-semibold text-[#111C16]">
                        {formatPlanLabel(subscription?.plan_code)} ({remainingDaysText})
                      </strong>
                      . Việc xóa tài khoản sẽ từ bỏ phần thời gian còn lại và hệ thống không tự động
                      hoàn tiền.
                    </span>
                  </label>
                )}

                {formError && (
                  <AlertBanner
                    tone="error"
                    description={formError}
                    closable
                    onClose={() => setFormError(null)}
                  />
                )}
              </div>

              {/* Modal Footer */}
              <div className="px-5 sm:px-6 py-3.5 bg-[#F6F7F6] border-t border-[#E3E7E4] flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
                <button
                  type="button"
                  disabled={deleteAccountMutation.isPending}
                  onClick={closeDialog}
                  className="min-h-[40px] px-4 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-50 text-sm font-medium text-[#526058] hover:text-[#111C16] transition-colors cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={!canSubmit}
                  aria-busy={deleteAccountMutation.isPending}
                  className="min-h-[40px] px-4 rounded-[8px] bg-[#C0362C] hover:bg-[#9E2A22] disabled:opacity-45 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                >
                  {deleteAccountMutation.isPending && (
                    <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                  )}
                  <span>
                    {deleteAccountMutation.isPending
                      ? "Đang xóa tài khoản..."
                      : "Xóa vĩnh viễn tài khoản"}
                  </span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
