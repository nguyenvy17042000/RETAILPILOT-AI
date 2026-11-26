import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Info,
  X,
} from "lucide-react";
import type { ReactNode } from "react";

export type AlertTone = "success" | "info" | "warning" | "error";

export interface AlertBannerProps {
  tone: AlertTone;
  title?: string;
  description?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  closable?: boolean;
  onClose?: () => void;
  closeLabel?: string;
  role?: "alert" | "status" | "note";
  className?: string;
}

const ALERT_STYLES: Record<
  AlertTone,
  {
    container: string;
    icon: string;
    title: string;
    body: string;
    closeBtn: string;
  }
> = {
  success: {
    container: "bg-[#EBF4EF] border-[#C6DFD2] border-l-[#0F7B4F]",
    icon: "text-[#0F7B4F]",
    title: "text-[#111C16]",
    body: "text-[#1F3A2C]",
    closeBtn: "text-[#0F7B4F] hover:bg-[#0F7B4F]/10",
  },
  info: {
    container: "bg-[#F6F8F7] border-[#D7E1DC] border-l-[#0F7B4F]",
    icon: "text-[#0F7B4F]",
    title: "text-[#111C16]",
    body: "text-[#526058]",
    closeBtn: "text-[#526058] hover:bg-[#111C16]/5",
  },
  warning: {
    container: "bg-[#FFFBF2] border-[#EFE0C4] border-l-[#B45309]",
    icon: "text-[#B45309]",
    title: "text-[#111C16]",
    body: "text-[#52432A]",
    closeBtn: "text-[#B45309] hover:bg-[#B45309]/10",
  },
  error: {
    container: "bg-[#FEF2F2] border-[#FECACA] border-l-[#C0362C]",
    icon: "text-[#C0362C]",
    title: "text-[#991B1B]",
    body: "text-[#B42318]",
    closeBtn: "text-[#C0362C] hover:bg-[#C0362C]/10",
  },
};

function AlertIcon({ tone }: { tone: AlertTone }) {
  const cls = `w-[18px] h-[18px] shrink-0 mt-0.5 ${ALERT_STYLES[tone].icon}`;
  if (tone === "success") {
    return <CheckCircle2 className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  if (tone === "warning") {
    return <AlertTriangle className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  if (tone === "error") {
    return <AlertCircle className={cls} strokeWidth={1.75} aria-hidden="true" />;
  }
  return <Info className={cls} strokeWidth={1.75} aria-hidden="true" />;
}

export function AlertBanner({
  tone,
  title,
  description,
  children,
  action,
  closable = false,
  onClose,
  closeLabel = "Đóng cảnh báo",
  role,
  className = "",
}: AlertBannerProps) {
  const styles = ALERT_STYLES[tone];
  const resolvedRole = role ?? (tone === "error" ? "alert" : tone === "warning" ? "note" : "status");

  return (
    <div
      role={resolvedRole}
      className={`rounded-[12px] border border-l-[3.5px] px-4 py-3.5 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 ${styles.container} ${className}`.trim()}
    >
      <div className="flex items-start gap-2.5 min-w-0 flex-1">
        <AlertIcon tone={tone} />
        <div className="min-w-0 flex-1 space-y-1">
          {title && (
            <p className={`text-sm font-semibold leading-snug ${styles.title}`}>{title}</p>
          )}
          {description && (
            <div className={`text-sm leading-relaxed ${styles.body}`}>{description}</div>
          )}
          {children && <div className={`text-sm leading-relaxed ${styles.body}`}>{children}</div>}
        </div>
      </div>

      {(action || (closable && onClose)) && (
        <div className="flex items-center gap-2 shrink-0 sm:self-center">
          {action}
          {closable && onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label={closeLabel}
              className={`w-8 h-8 rounded-[8px] inline-flex items-center justify-center transition-colors duration-150 cursor-pointer ${styles.closeBtn}`}
            >
              <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
