import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  RefreshCw,
  Sparkles,
  Upload,
} from "lucide-react";
import { Link } from "react-router-dom";

import { useAuth } from "../lib/auth";
import {
  computeDataFreshness,
  formatDateViShort,
  formatReadinessBadge,
} from "../lib/dataFreshness";

export interface DataSourceCardProps {
  onOpenUpload?: () => void;
}

export function DataSourceCard({ onOpenUpload }: DataSourceCardProps) {
  const { user, store } = useAuth();
  const isStaff = (user?.role || "owner").toLowerCase() === "staff";
  const freshness = computeDataFreshness(store);
  const activeDs = store?.active_dataset_summary ?? null;
  const readiness = activeDs
    ? formatReadinessBadge(activeDs.readiness_status, activeDs.coverage_status)
    : null;

  const badgeClass =
    freshness.level === "stale"
      ? "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]"
      : freshness.level === "aging"
        ? "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]"
        : freshness.level === "fresh"
          ? "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]"
          : "bg-[#F6F7F6] text-[#526058] border-[#E3E7E4]";

  const SourceIcon =
    freshness.mode === "manual_file"
      ? FileSpreadsheet
      : freshness.mode === "demo"
        ? Sparkles
        : RefreshCw;

  return (
    <section
      aria-label="Nguồn dữ liệu cửa hàng"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
            <SourceIcon className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
          </span>
          <div className="space-y-0.5 min-w-0">
            <p className="text-xs font-medium text-[#6E7B73]">Nguồn dữ liệu cửa hàng</p>
            <h2 className="text-base font-semibold text-[#111C16]">{freshness.sourceLabel}</h2>
            <p className="text-xs text-[#526058] tnum">
              {freshness.ageLabel}
              {activeDs?.stock_date
                ? ` · Chốt tồn: ${formatDateViShort(activeDs.stock_date)}`
                : freshness.mode === "manual_file"
                  ? " · Chưa khai báo ngày chốt tồn"
                  : ""}
              {activeDs?.branch ? ` · ${activeDs.branch}` : ""}
            </p>
          </div>
        </div>

        <span
          className={`px-2.5 py-1 rounded-[7px] border text-xs font-semibold shrink-0 ${badgeClass}`}
        >
          {freshness.badgeLabel}
        </span>
      </div>

      {readiness && freshness.mode !== "none" && freshness.mode !== "demo" && (
        <div className="rounded-[9px] bg-[#F6F7F6]/70 border border-[#E3E7E4] px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="inline-flex items-center gap-1.5 font-medium text-[#111C16]">
            <CheckCircle2 className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0" aria-hidden="true" />
            <span>Mức độ dự báo: {readiness.label}</span>
          </span>
          <span className="text-[#526058]">{readiness.coverageLabel}</span>
        </div>
      )}

      {freshness.bannerMessage && (
        <div
          role="status"
          className={`rounded-[10px] border px-3.5 py-2.5 flex items-start gap-2 text-xs leading-relaxed ${
            freshness.level === "stale"
              ? "bg-[#FEF2F2] border-[#FECACA] text-[#991B1B]"
              : "bg-[#FFFBF2] border-[#EFE0C4] text-[#7C3F0E]"
          }`}
        >
          <AlertTriangle
            className={`w-4 h-4 shrink-0 mt-0.5 ${
              freshness.level === "stale" ? "text-[#C0362C]" : "text-[#B45309]"
            }`}
            aria-hidden="true"
          />
          <span>{freshness.bannerMessage}</span>
        </div>
      )}

      {!isStaff && freshness.mode !== "none" && (
        <div className="flex flex-wrap items-center gap-2.5 pt-1">
          {onOpenUpload && freshness.mode === "manual_file" ? (
            <button
              type="button"
              onClick={onOpenUpload}
              className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
            >
              <Upload className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>Cập nhật dữ liệu mới</span>
            </button>
          ) : (
            <Link
              to="/app/connect?tab=upload"
              className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 transition-colors"
            >
              <Upload className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>
                {freshness.mode === "kiotviet_live" ? "Tải tệp bổ sung" : "Cập nhật dữ liệu mới"}
              </span>
            </Link>
          )}

          {freshness.mode === "manual_file" && (
            <Link
              to="/app/connect?tab=upload&scope=stock_only"
              className="min-h-[40px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5 transition-colors"
            >
              <span>Cập nhật tồn kho hôm nay</span>
            </Link>
          )}
        </div>
      )}
    </section>
  );
}
