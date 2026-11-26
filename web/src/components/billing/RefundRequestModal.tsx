import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Loader2, RotateCcw, X } from "lucide-react";
import { useEffect, useId, useState, type FormEvent } from "react";

import {
  ApiError,
  apiRequest,
  formatVnd,
  type CreateRefundRequestPayload,
  type RefundRequestOut,
  type StorePaymentTxOut,
} from "../../lib/api";
import { useNotify } from "../../lib/notifications";

export interface RefundRequestModalProps {
  open: boolean;
  tx: StorePaymentTxOut | null;
  onClose: () => void;
  onSubmitted?: () => void;
}

function formatPlanName(planCode: string | null | undefined): string {
  if (planCode === "vip") {
    return "Gói VIP";
  }
  if (planCode === "starter_yearly") {
    return "Gói năm";
  }
  if (planCode === "starter_monthly") {
    return "Gói tháng";
  }
  return "Dùng thử miễn phí";
}

function formatDateVn(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
  } catch {
    return date.toLocaleDateString("vi-VN");
  }
}

function getTransactionRef(tx: StorePaymentTxOut): string {
  if (tx.receipt_number && tx.receipt_number.trim()) {
    return tx.receipt_number.trim();
  }
  const maybeExternal = (tx as StorePaymentTxOut & { external_tx_id?: string | null })
    .external_tx_id;
  if (typeof maybeExternal === "string" && maybeExternal.trim()) {
    return maybeExternal.trim();
  }
  if (tx.order_code && tx.order_code.trim()) {
    return tx.order_code.trim();
  }
  return `TX-${tx.id}`;
}

export function RefundRequestModal({
  open,
  tx,
  onClose,
  onSubmitted,
}: RefundRequestModalProps) {
  const queryClient = useQueryClient();
  const notify = useNotify();
  const idPrefix = useId();
  const titleId = `${idPrefix}-title`;
  const descId = `${idPrefix}-desc`;

  const [reason, setReason] = useState("");
  const [bankName, setBankName] = useState("");
  const [bankAccountNo, setBankAccountNo] = useState("");
  const [bankAccountName, setBankAccountName] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const submitMutation = useMutation<RefundRequestOut, ApiError, CreateRefundRequestPayload>({
    mutationFn: (payload) =>
      apiRequest<RefundRequestOut>("/api/v1/billing/refund-requests", {
        method: "POST",
        json: payload,
      }),
    onSuccess: () => {
      notify.success(
        "Đã gửi yêu cầu hoàn tiền",
        "Đội ngũ hỗ trợ sẽ kiểm tra và cập nhật trạng thái xử lý qua email của bạn."
      );
      void queryClient.invalidateQueries({ queryKey: ["billing-refund-requests"] });
      onSubmitted?.();
      onClose();
    },
    onError: (err) => {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể gửi yêu cầu hoàn tiền lúc này. Vui lòng thử lại.";
      setFormError(detail);
      notify.error("Gửi yêu cầu hoàn tiền thất bại", detail);
    },
  });

  useEffect(() => {
    if (!open) {
      return;
    }
    setReason("");
    setBankName("");
    setBankAccountNo("");
    setBankAccountName("");
    setFormError(null);
    submitMutation.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, tx?.id]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitMutation.isPending) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, submitMutation.isPending, onClose]);

  if (!open || !tx) {
    return null;
  }

  const trimmedReason = reason.trim();
  const txReference = getTransactionRef(tx);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);

    const cleanedReason = reason.trim();
    const cleanedBankName = bankName.trim();
    const cleanedAccountNo = bankAccountNo.replace(/\s+/g, "").trim();
    const cleanedAccountName = bankAccountName.trim().toUpperCase();

    if (cleanedReason.length < 10) {
      setFormError("Vui lòng nhập lý do hoàn tiền ít nhất 10 ký tự.");
      return;
    }
    if (cleanedReason.length > 1000) {
      setFormError("Lý do hoàn tiền không được vượt quá 1.000 ký tự.");
      return;
    }
    if (cleanedBankName.length < 2) {
      setFormError("Vui lòng nhập tên ngân hàng nhận hoàn tiền.");
      return;
    }
    if (!/^[A-Za-z0-9]{4,64}$/.test(cleanedAccountNo)) {
      setFormError("Số tài khoản ngân hàng chỉ gồm chữ hoặc số (từ 4 đến 64 ký tự).");
      return;
    }
    if (cleanedAccountName.length < 2) {
      setFormError("Vui lòng nhập tên chủ tài khoản nhận hoàn tiền.");
      return;
    }

    submitMutation.mutate({
      payment_tx_id: tx.id,
      reason: cleanedReason,
      bank_name: cleanedBankName,
      bank_account_no: cleanedAccountNo,
      bank_account_name: cleanedAccountName,
    });
  };

  return (
    <div
      className="fixed inset-0 z-[65] bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4 overflow-y-auto"
      onClick={(event) => {
        if (event.target === event.currentTarget && !submitMutation.isPending) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        className="rp-modal-in w-full max-w-[520px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden my-auto"
      >
        {/* Header */}
        <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <span className="w-10 h-10 rounded-[10px] border bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B] inline-flex items-center justify-center shrink-0">
              <RotateCcw className="w-5 h-5" strokeWidth={1.75} aria-hidden="true" />
            </span>
            <div className="min-w-0 space-y-0.5">
              <h2 id={titleId} className="text-base font-semibold text-[#111C16] leading-snug">
                Gửi yêu cầu hoàn tiền
              </h2>
              <p id={descId} className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                Cung cấp lý do và thông tin tài khoản ngân hàng để đội ngũ RetailPilot AI đối soát
                và xử lý hoàn tiền.
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={submitMutation.isPending}
            onClick={onClose}
            aria-label="Đóng hộp thoại yêu cầu hoàn tiền"
            className="w-8 h-8 -mr-1 -mt-0.5 rounded-[8px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] disabled:opacity-40 transition-colors shrink-0 cursor-pointer"
          >
            <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="p-5 sm:p-6 space-y-4">
            {/* Transaction Summary */}
            <dl className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-4 py-1 divide-y divide-[#E3E7E4]">
              <div className="py-2 flex items-baseline justify-between gap-4 text-xs sm:text-sm">
                <dt className="text-[#526058] shrink-0">Mã biên nhận / giao dịch</dt>
                <dd className="font-mono font-semibold text-[#111C16] text-right break-all">
                  {txReference}
                </dd>
              </div>
              <div className="py-2 flex items-baseline justify-between gap-4 text-xs sm:text-sm">
                <dt className="text-[#526058] shrink-0">Gói dịch vụ</dt>
                <dd className="font-medium text-[#111C16] text-right">
                  {formatPlanName(tx.plan_code)}
                </dd>
              </div>
              <div className="py-2 flex items-baseline justify-between gap-4 text-xs sm:text-sm">
                <dt className="text-[#526058] shrink-0">Số tiền giao dịch</dt>
                <dd className="font-semibold text-[#0F7B4F] tnum text-right">
                  {formatVnd(tx.amount_vnd)}
                </dd>
              </div>
              <div className="py-2 flex items-baseline justify-between gap-4 text-xs sm:text-sm">
                <dt className="text-[#526058] shrink-0">Ngày thanh toán</dt>
                <dd className="font-medium text-[#111C16] tnum text-right">
                  {formatDateVn(tx.created_at)}
                </dd>
              </div>
            </dl>

            {/* Form Fields */}
            <div className="space-y-3.5">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor={`${idPrefix}-reason`}
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Lý do yêu cầu hoàn tiền <span className="text-[#C0362C]">*</span>
                  </label>
                  <span className="text-[11px] text-[#6E7B73] tnum">
                    {trimmedReason.length}/1.000
                  </span>
                </div>
                <textarea
                  id={`${idPrefix}-reason`}
                  required
                  minLength={10}
                  maxLength={1000}
                  rows={3}
                  disabled={submitMutation.isPending}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Mô tả ngắn gọn lý do cần hoàn tiền (tối thiểu 10 ký tự)..."
                  className="w-full px-3.5 py-2.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73] resize-y"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor={`${idPrefix}-bank-name`}
                  className="block text-[13px] font-semibold text-[#111C16]"
                >
                  Ngân hàng nhận hoàn tiền <span className="text-[#C0362C]">*</span>
                </label>
                <input
                  id={`${idPrefix}-bank-name`}
                  type="text"
                  required
                  minLength={2}
                  maxLength={128}
                  disabled={submitMutation.isPending}
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  placeholder="Ví dụ: MB Bank, Vietcombank, Techcombank..."
                  className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73]"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-account-no`}
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Số tài khoản <span className="text-[#C0362C]">*</span>
                  </label>
                  <input
                    id={`${idPrefix}-account-no`}
                    type="text"
                    required
                    minLength={4}
                    maxLength={64}
                    disabled={submitMutation.isPending}
                    value={bankAccountNo}
                    onChange={(e) => setBankAccountNo(e.target.value)}
                    placeholder="VD: 0123456789"
                    className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73] tnum"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-account-name`}
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Tên chủ tài khoản <span className="text-[#C0362C]">*</span>
                  </label>
                  <input
                    id={`${idPrefix}-account-name`}
                    type="text"
                    required
                    minLength={2}
                    maxLength={255}
                    disabled={submitMutation.isPending}
                    value={bankAccountName}
                    onChange={(e) => setBankAccountName(e.target.value.toUpperCase())}
                    placeholder="VD: NGUYEN VAN A"
                    className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73] uppercase"
                  />
                </div>
              </div>
            </div>

            {formError && (
              <div
                role="alert"
                className="rounded-[10px] bg-[#FEF2F2] border border-[#FECACA] px-3.5 py-2.5 flex items-start gap-2 text-xs sm:text-sm text-[#B83227]"
              >
                <AlertCircle
                  className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5"
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
                <span className="leading-relaxed">{formError}</span>
              </div>
            )}

            <p className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 text-xs text-[#6B4E16] leading-relaxed">
              Yêu cầu hoàn tiền áp dụng cho giao dịch thành công trong vòng 14 ngày. Quản trị viên
              sẽ xác minh thông tin và phản hồi tiến độ qua email đăng ký tài khoản.
            </p>
          </div>

          {/* Footer */}
          <div className="px-5 sm:px-6 py-3.5 bg-[#F6F7F6] border-t border-[#E3E7E4] flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
            <button
              type="button"
              disabled={submitMutation.isPending}
              onClick={onClose}
              className="min-h-[40px] px-4 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-50 text-sm font-medium text-[#526058] hover:text-[#111C16] transition-colors cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submitMutation.isPending}
              aria-busy={submitMutation.isPending}
              className="min-h-[40px] px-5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-65 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
            >
              {submitMutation.isPending && (
                <Loader2 className="w-4 h-4 animate-spin shrink-0" strokeWidth={2} aria-hidden="true" />
              )}
              <span>
                {submitMutation.isPending ? "Đang gửi yêu cầu..." : "Gửi yêu cầu hoàn tiền"}
              </span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
