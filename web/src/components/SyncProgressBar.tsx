import { CheckCircle2, Loader2 } from "lucide-react";

export interface SyncProgressSnapshot {
  running?: boolean;
  stage?: string;
  stage_label?: string;
  percent?: number;
  error?: string | null;
}

const STAGES = [
  { key: "auth", label: "Kết nối KiotViet" },
  { key: "catalog", label: "Tải danh mục & tồn kho" },
  { key: "invoices", label: "Tải hóa đơn bán hàng" },
  { key: "quality", label: "Kiểm tra chất lượng dữ liệu" },
  { key: "forecast", label: "Tính dự báo & gợi ý nhập" },
] as const;

export interface SyncProgressBarProps {
  progress: SyncProgressSnapshot | null;
  active: boolean;
  title?: string;
}

export function SyncProgressBar({ progress, active, title }: SyncProgressBarProps) {
  if (!active) {
    return null;
  }

  const currentStage = progress?.stage || "auth";
  const currentIdx = Math.max(
    0,
    STAGES.findIndex((s) => s.key === currentStage)
  );
  const pct =
    typeof progress?.percent === "number" && progress.percent > 0
      ? Math.min(98, Math.max(8, Math.round(progress.percent)))
      : Math.min(92, Math.round(((currentIdx + 1) / STAGES.length) * 100));

  return (
    <div
      role="status"
      aria-live="polite"
      className="rounded-[10px] border border-[#C6DFD2] bg-[#F5FAF7] p-4 space-y-3"
    >
      <div className="flex items-center justify-between gap-2 text-xs sm:text-sm">
        <span className="font-semibold text-[#0F7B4F] inline-flex items-center gap-2">
          <Loader2 className="w-4 h-4 animate-spin shrink-0" strokeWidth={2} aria-hidden="true" />
          <span>{title || progress?.stage_label || "Đang đồng bộ dữ liệu từ KiotViet..."}</span>
        </span>
        <span className="font-semibold text-[#0F7B4F] tnum">{pct}%</span>
      </div>

      <div className="h-2 rounded-full bg-[#DCEEE4] overflow-hidden">
        <div
          className="h-full rounded-full bg-[#0F7B4F] transition-[width] duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
        {STAGES.map((stage, idx) => {
          const done = idx < currentIdx;
          const isCurrent = idx === currentIdx;
          return (
            <span
              key={stage.key}
              className={`inline-flex items-center gap-1 ${
                done
                  ? "text-[#0F7B4F] font-medium"
                  : isCurrent
                    ? "text-[#111C16] font-semibold"
                    : "text-[#6E7B73]"
              }`}
            >
              {done ? (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
              ) : (
                <span
                  className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                    isCurrent ? "bg-[#0F7B4F]" : "bg-[#C5CEC8]"
                  }`}
                  aria-hidden="true"
                />
              )}
              <span>{stage.label}</span>
            </span>
          );
        })}
      </div>
    </div>
  );
}
