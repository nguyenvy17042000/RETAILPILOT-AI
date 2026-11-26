import { ChevronDown, Minus, TrendingDown, TrendingUp } from "lucide-react";
import { useState } from "react";

import { formatCompactVnd, type DashboardImpactOut } from "../lib/api";

export interface ImpactReportCardProps {
  impact: DashboardImpactOut;
}

function formatSignedCompactVnd(delta: number): string {
  if (Math.abs(delta) < 1) {
    return "Không đổi so với đầu kỳ";
  }
  const sign = delta < 0 ? "−" : "+";
  return `${sign}${formatCompactVnd(Math.abs(delta))}`;
}

function formatSignedPct(delta: number): string {
  if (Math.abs(delta) < 0.05) {
    return "Không đổi so với đầu kỳ";
  }
  const sign = delta < 0 ? "−" : "+";
  return `${sign}${Math.abs(delta).toFixed(1).replace(/\.0$/, "").replace(".", ",")}%`;
}

export function ImpactReportCard({ impact }: ImpactReportCardProps) {
  const [detailsOpen, setDetailsOpen] = useState(false);

  if (
    !impact ||
    typeof impact.orders_used_count !== "number" ||
    !Array.isArray(impact.overstock_trend)
  ) {
    return null;
  }

  const hasBaseline = impact.has_baseline_comparison && impact.overstock_trend.length >= 2;
  const overstockDelta = hasBaseline ? impact.overstock_capital_delta_vnd : null;
  const lowRateDelta = hasBaseline ? impact.low_stock_rate_delta_pct : null;
  const baselineCap = impact.baseline_overstock_capital_vnd ?? 0;

  const overstockState: "insufficient" | "flat" | "down" | "up" =
    overstockDelta === null
      ? "insufficient"
      : Math.abs(overstockDelta) < 1
        ? "flat"
        : overstockDelta < 0
          ? "down"
          : "up";

  const lowRateState: "insufficient" | "flat" | "down" | "up" =
    lowRateDelta === null
      ? "insufficient"
      : Math.abs(lowRateDelta) < 0.05
        ? "flat"
        : lowRateDelta < 0
          ? "down"
          : "up";

  const overstockRelPct =
    overstockDelta !== null && baselineCap > 0
      ? Math.abs((overstockDelta / baselineCap) * 100)
      : null;

  const overstockDeltaColor =
    overstockState === "down"
      ? "text-[#0F7B4F]"
      : overstockState === "up"
        ? "text-[#C0362C]"
        : overstockState === "flat"
          ? "text-[#526058]"
          : "text-[#111C16]";

  const lowRateDeltaColor =
    lowRateState === "down"
      ? "text-[#0F7B4F]"
      : lowRateState === "up"
        ? "text-[#C0362C]"
        : lowRateState === "flat"
          ? "text-[#526058]"
          : "text-[#111C16]";

  const periodRangeLabel =
    hasBaseline && impact.overstock_trend.length >= 2
      ? `${impact.overstock_trend[0].label} → ${impact.overstock_trend[impact.overstock_trend.length - 1].label}`
      : "";

  const hasDetailedBreakdown = Boolean(
    hasBaseline || impact.baseline_note || impact.methodology_note
  );

  return (
    <section
      aria-label="Kết quả kinh doanh trong thời gian sử dụng"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 sm:p-5 space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <h2 className="text-base font-semibold text-[#111C16]">
            Kết quả kinh doanh trong thời gian sử dụng
          </h2>
          <p className="text-xs text-[#526058]">
            Ghi nhận thực tế từ các đợt nhập hàng đã chốt và biến động tồn kho qua các kỳ đồng bộ
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className="inline-flex items-center px-2.5 py-1 rounded-[6px] bg-[#F4F6F5] border border-[#E3E7E4] text-xs font-medium text-[#526058] tnum">
            {impact.window_days} ngày
          </span>
          {hasDetailedBreakdown && (
            <button
              type="button"
              aria-expanded={detailsOpen}
              onClick={() => setDetailsOpen((prev) => !prev)}
              className="min-h-[30px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1 transition-colors cursor-pointer"
            >
              <span>{detailsOpen ? "Thu gọn" : "Chi tiết"}</span>
              <ChevronDown
                className={`w-3.5 h-3.5 transition-transform ${detailsOpen ? "rotate-180" : ""}`}
                strokeWidth={1.8}
                aria-hidden="true"
              />
            </button>
          )}
        </div>
      </div>

      {/* 3 Compact Real Operational KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#FAFBF9] p-3.5 space-y-1">
          <span className="block text-xs font-medium text-[#526058]">Phương án đã sử dụng</span>
          <span className="block text-2xl font-bold text-[#0F7B4F] tnum leading-tight">
            {impact.orders_used_count}
          </span>
          <span className="block text-[11px] text-[#6E7B73]">
            Đo thực tế · Đợt nhập hàng đã chốt
          </span>
        </div>

        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#FAFBF9] p-3.5 space-y-1">
          <span className="block text-xs font-medium text-[#526058]">
            Biến động vốn tồn nhiều
          </span>
          <span
            className={`block font-bold tnum leading-tight ${
              overstockState === "flat" ? "text-base sm:text-lg pt-1" : "text-2xl"
            } ${overstockDeltaColor}`}
          >
            {overstockState === "insufficient"
              ? formatCompactVnd(impact.current_overstock_capital_vnd)
              : formatSignedCompactVnd(overstockDelta ?? 0)}
          </span>
          <span
            className={`inline-flex items-center gap-1 text-[11px] font-medium ${
              overstockState === "insufficient" ? "text-[#6E7B73]" : overstockDeltaColor
            }`}
          >
            {overstockState === "insufficient" ? (
              <span>Chưa đủ dữ liệu để đánh giá</span>
            ) : overstockState === "flat" ? (
              <>
                <Minus className="w-3 h-3 shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>
                  Đang ở mức {formatCompactVnd(impact.current_overstock_capital_vnd)}
                  {periodRangeLabel ? ` (${periodRangeLabel})` : ""}
                </span>
              </>
            ) : overstockState === "down" ? (
              <>
                <TrendingDown className="w-3 h-3 shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>
                  Giảm
                  {overstockRelPct !== null
                    ? ` ${overstockRelPct.toFixed(1).replace(/\.0$/, "").replace(".", ",")}%`
                    : ""}{" "}
                  so với đầu kỳ
                </span>
              </>
            ) : (
              <>
                <TrendingUp className="w-3 h-3 shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>
                  Tăng
                  {overstockRelPct !== null
                    ? ` ${overstockRelPct.toFixed(1).replace(/\.0$/, "").replace(".", ",")}%`
                    : ""}{" "}
                  so với đầu kỳ
                </span>
              </>
            )}
          </span>
        </div>

        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#FAFBF9] p-3.5 space-y-1">
          <span className="block text-xs font-medium text-[#526058]">
            Tỷ lệ mặt hàng thiếu hàng
          </span>
          <span
            className={`block font-bold tnum leading-tight ${
              lowRateState === "flat" ? "text-base sm:text-lg pt-1" : "text-2xl"
            } ${lowRateDeltaColor}`}
          >
            {lowRateState === "insufficient"
              ? `${impact.current_low_stock_rate_pct.toFixed(1).replace(/\.0$/, "").replace(".", ",")}%`
              : formatSignedPct(lowRateDelta ?? 0)}
          </span>
          <span
            className={`inline-flex items-center gap-1 text-[11px] font-medium ${
              lowRateState === "insufficient" ? "text-[#6E7B73]" : lowRateDeltaColor
            }`}
          >
            {lowRateState === "insufficient" ? (
              <span>Chưa đủ dữ liệu để đánh giá</span>
            ) : lowRateState === "flat" ? (
              <>
                <Minus className="w-3 h-3 shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>
                  Hiện tại{" "}
                  {impact.current_low_stock_rate_pct.toFixed(1).replace(/\.0$/, "").replace(".", ",")}%
                </span>
              </>
            ) : lowRateState === "down" ? (
              <>
                <TrendingDown className="w-3 h-3 shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>Giảm so với đầu kỳ</span>
              </>
            ) : (
              <>
                <TrendingUp className="w-3 h-3 shrink-0" strokeWidth={2} aria-hidden="true" />
                <span>Tăng so với đầu kỳ</span>
              </>
            )}
          </span>
        </div>
      </div>

      {/* Collapsible Detailed Breakdown */}
      {detailsOpen && hasDetailedBreakdown && (
        <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F8FAF9] px-4 py-3 space-y-2 text-xs text-[#526058] leading-relaxed">
          {hasBaseline && (
            <p className="font-medium text-[#111C16] tnum">
              Đối chiếu vốn tồn nhiều ({periodRangeLabel}):{" "}
              {formatCompactVnd(baselineCap)} → {formatCompactVnd(impact.current_overstock_capital_vnd)}
            </p>
          )}
          {!hasBaseline && impact.baseline_note && <p>{impact.baseline_note}</p>}
          {impact.methodology_note && <p className="text-[11px] text-[#6E7B73]">{impact.methodology_note}</p>}
        </div>
      )}
    </section>
  );
}
