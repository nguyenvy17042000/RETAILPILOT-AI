import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  X,
} from "lucide-react";
import { useEffect, useId, type ReactNode } from "react";

export type ConfirmTone = "primary" | "warning" | "danger";

export interface ConfirmDetailRow {
  label: string;
  value: string;
}

export interface ConfirmModalProps {
  open: boolean;
  tone?: ConfirmTone;
  title: string;
  description?: ReactNode;
  details?: ConfirmDetailRow[];
  note?: string;
  confirmLabel: string;
  cancelLabel?: string;
  loading?: boolean;
  loadingLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}

const TONE_CONFIG: Record<
  ConfirmTone,
  {
    iconBg: string;
    iconColor: string;
    confirmBtn: string;
  }
> = {
  primary: {
    iconBg: "bg-[#EBF4EF] border-[#C6DFD2]",
    iconColor: "text-[#0F7B4F]",
    confirmBtn: "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]",
  },
  warning: {
    iconBg: "bg-[#FFFBF2] border-[#EFE0C4]",
    iconColor: "text-[#B45309]",
    confirmBtn: "bg-[#B45309] hover:bg-[#92400E] text-[#FFFFFF]",
  },
  danger: {
    iconBg: "bg-[#FEF2F2] border-[#FECACA]",
    iconColor: "text-[#C0362C]",
    confirmBtn: "bg-[#C0362C] hover:bg-[#9E2A22] text-[#FFFFFF]",
  },
};

export function ConfirmModal({
  open,
  tone = "primary",
  title,
  description,
  details,
  note,
  confirmLabel,
  cancelLabel = "Hủy",
  loading = false,
  loadingLabel,
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  const titleId = useId();
  const descId = useId();

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !loading) {
        onCancel();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, loading, onCancel]);

  if (!open) {
    return null;
  }

  const cfg = TONE_CONFIG[tone];

  return (
    <div
      className="fixed inset-0 z-[65] bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
      onClick={(event) => {
        if (event.target === event.currentTarget && !loading) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        className="rp-modal-in w-full max-w-[460px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden"
      >
        <div className="p-5 sm:p-6 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-3 min-w-0">
              <span
                className={`w-10 h-10 rounded-[10px] border inline-flex items-center justify-center shrink-0 ${cfg.iconBg}`}
              >
                {tone === "danger" ? (
                  <AlertCircle className={`w-5 h-5 ${cfg.iconColor}`} strokeWidth={1.75} aria-hidden="true" />
                ) : tone === "warning" ? (
                  <AlertTriangle className={`w-5 h-5 ${cfg.iconColor}`} strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <CheckCircle2 className={`w-5 h-5 ${cfg.iconColor}`} strokeWidth={1.75} aria-hidden="true" />
                )}
              </span>
              <div className="min-w-0 space-y-1">
                <h2 id={titleId} className="text-base font-semibold text-[#111C16] leading-snug">
                  {title}
                </h2>
                {description && (
                  <div id={descId} className="text-sm text-[#526058] leading-relaxed">
                    {description}
                  </div>
                )}
              </div>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={onCancel}
              aria-label="Đóng hộp thoại xác nhận"
              className="w-8 h-8 -mr-1 -mt-1 rounded-[8px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] disabled:opacity-40 transition-colors duration-150 shrink-0 cursor-pointer"
            >
              <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
            </button>
          </div>

          {details && details.length > 0 && (
            <dl className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-4 py-1 divide-y divide-[#E3E7E4]">
              {details.map((row) => (
                <div
                  key={row.label}
                  className="py-2.5 flex items-baseline justify-between gap-4 text-sm"
                >
                  <dt className="text-[#526058] shrink-0">{row.label}</dt>
                  <dd className="font-semibold text-[#111C16] tnum text-right break-words">
                    {row.value}
                  </dd>
                </div>
              ))}
            </dl>
          )}

          {note && (
            <p className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 text-xs text-[#6B4E16] leading-relaxed">
              {note}
            </p>
          )}
        </div>

        <div className="px-5 sm:px-6 py-3.5 bg-[#F6F7F6] border-t border-[#E3E7E4] flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
          <button
            type="button"
            disabled={loading}
            onClick={onCancel}
            className="min-h-[40px] px-4 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-50 text-sm font-medium text-[#526058] hover:text-[#111C16] transition-colors duration-150 cursor-pointer"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            disabled={loading}
            aria-busy={loading}
            onClick={onConfirm}
            className={`min-h-[40px] px-4 rounded-[8px] disabled:opacity-65 text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer ${cfg.confirmBtn}`}
          >
            {loading && (
              <Loader2 className="w-4 h-4 animate-spin shrink-0" strokeWidth={1.8} aria-hidden="true" />
            )}
            <span>{loading && loadingLabel ? loadingLabel : confirmLabel}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
