import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  ChevronRight,
  Info,
  Lock,
  Package,
  ShoppingCart,
  TrendingDown,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { AlertBanner } from "../components/AlertBanner";
import { HorizonSwitcher } from "../components/HorizonSwitcher";
import { ImpactReportCard } from "../components/ImpactReportCard";
import { NoDatasetCard } from "../components/NoDatasetCard";
import { OnboardingChecklistCard } from "../components/OnboardingChecklistCard";
import { HomeSkeleton } from "../components/PageSkeleton";
import {
  apiRequest,
  formatCompactVnd,
  formatVnd,
  type DashboardImpactOut,
  type ForecastOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { computeDataFreshness, formatReadinessBadge } from "../lib/dataFreshness";
import { useWorkspace, type HorizonDays } from "../lib/workspace";

export interface DashboardReorderItem {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  reason: string;
  order_qty: number;
  subtotal_vnd: number;
  urgent: boolean;
  days_of_cover: number;
  pack_size: number;
  opening_stock?: number;
  incoming_stock?: number;
}

export interface OverstockItem {
  sku: string;
  product_name: string;
  unit: string;
  opening_stock: number;
  days_of_cover: number;
  capital_vnd: number;
  note: string;
}

export interface DashboardSummaryOut {
  store_name: string;
  owner_name: string;
  is_demo_mode: boolean;
  horizon_days: number;
  budget_vnd: number;
  spend_needed_vnd: number;
  recommended_full_spend_vnd: number;
  low_stock_count: number;
  overstock_count: number;
  overstock_capital_vnd: number;
  projected_revenue_vnd: number;
  reorder_total_count?: number;
  top_reorder_items: DashboardReorderItem[];
  overstock_items: OverstockItem[];
  warnings: string[];
  short_history_fallback: boolean;
  missing_cost_count?: number;
  min_low_days_of_cover?: number | null;
  urgent_low_stock_2d_count?: number;
  last_synced_at?: string | null;
  unselected_low_stock_count?: number;
  unselected_low_reasons?: string[];
}

const VI_WEEKDAYS = [
  "Chủ Nhật",
  "Thứ Hai",
  "Thứ Ba",
  "Thứ Tư",
  "Thứ Năm",
  "Thứ Sáu",
  "Thứ Bảy",
] as const;

function formatTodayVnLabel(): string {
  const now = new Date();
  const vnDate = new Date(now.getTime() + 7 * 60 * 60 * 1000);
  const weekday = VI_WEEKDAYS[vnDate.getUTCDay()] ?? "Hôm nay";
  const dd = String(vnDate.getUTCDate()).padStart(2, "0");
  const mm = String(vnDate.getUTCMonth() + 1).padStart(2, "0");
  return `${weekday}, ${dd}/${mm}`;
}

function formatLastSyncedLabel(iso: string | null | undefined): string {
  if (!iso) {
    return "Cần kiểm tra thời điểm đồng bộ";
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return "Cần kiểm tra thời điểm đồng bộ";
  }
  const vn = new Date(dt.getTime() + 7 * 60 * 60 * 1000);
  const hh = String(vn.getUTCHours()).padStart(2, "0");
  const mi = String(vn.getUTCMinutes()).padStart(2, "0");
  const dd = String(vn.getUTCDate()).padStart(2, "0");
  const mm = String(vn.getUTCMonth() + 1).padStart(2, "0");
  return `Đồng bộ gần nhất ${hh}:${mi} ${dd}/${mm}`;
}

function getHeroBannerLabel(horizonDays: HorizonDays): string {
  if (horizonDays === 14) {
    return "Đề xuất nhập hàng 2 tuần tới";
  }
  if (horizonDays === 30) {
    return "Đề xuất nhập hàng tháng này";
  }
  return "Đề xuất nhập hàng tuần này";
}

function formatNumber(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Math.abs(value - Math.round(value)) < 1e-6) {
    return String(Math.round(value));
  }
  return value.toFixed(1).replace(".", ",");
}

function formatMillionsShort(value: number): string {
  if (!Number.isFinite(value)) {
    return "0đ";
  }
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) {
    return `${(value / 1_000_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")}tỷ`;
  }
  if (abs >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")}tr`;
  }
  if (abs >= 1_000) {
    return `${Math.round(value / 1_000)}k`;
  }
  return formatVnd(value);
}

function formatDateVi(iso: string | null | undefined): string | null {
  if (!iso) {
    return null;
  }
  const parts = iso.slice(0, 10).split("-");
  if (parts.length !== 3) {
    return iso;
  }
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

function formatConciseChartLabel(
  rawLabel: string,
  kind: "actual" | "forecast",
  horizonDays: HorizonDays
): string {
  const lower = rawLabel.toLowerCase();
  if (kind === "forecast" || lower.includes("dự báo")) {
    return `${horizonDays} ngày tới`;
  }
  if (lower.includes("3 tháng") || lower.includes("trung bình")) {
    return "TB 3 tháng";
  }
  if (lower.includes("cùng kỳ")) {
    return "Cùng kỳ";
  }
  if (lower.includes("gần nhất") || lower.includes("kỳ trước")) {
    return "Kỳ trước";
  }
  return rawLabel;
}

export function HomePage() {
  const { store, isExpired, isPendingActivation } = useAuth();
  const { horizonDays, setDraftBudgetVnd, setActiveBudgetVnd } = useWorkspace();
  const [methodModalOpen, setMethodModalOpen] = useState(false);

  const hasDataset = store ? store.active_upload_id !== null : true;

  const summaryQuery = useQuery<DashboardSummaryOut>({
    queryKey: ["dashboard-summary", horizonDays],
    queryFn: () =>
      apiRequest<DashboardSummaryOut>(
        `/api/v1/dashboard/summary?horizon_days=${horizonDays}`,
        { method: "GET" }
      ),
    enabled: hasDataset,
    placeholderData: keepPreviousData,
  });

  const forecastQuery = useQuery<ForecastOut>({
    queryKey: ["forecast", horizonDays, "expected"],
    queryFn: () =>
      apiRequest<ForecastOut>(
        `/api/v1/forecast?horizon_days=${horizonDays}&risk_level=expected`,
        { method: "GET" }
      ),
    enabled:
      Boolean(store?.active_upload_id) &&
      !isExpired &&
      (!isPendingActivation || Boolean(store?.is_demo_mode)),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const impactQuery = useQuery<DashboardImpactOut>({
    queryKey: ["dashboard-impact", 30],
    queryFn: () =>
      apiRequest<DashboardImpactOut>("/api/v1/dashboard/impact?days=30", {
        method: "GET",
      }),
    enabled: hasDataset,
    retry: false,
  });

  useEffect(() => {
    if (!methodModalOpen) {
      return;
    }
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMethodModalOpen(false);
      }
    };
    window.addEventListener("keydown", handleEsc);
    return () => window.removeEventListener("keydown", handleEsc);
  }, [methodModalOpen]);

  const data = summaryQuery.data;
  const forecast = forecastQuery.data;
  const budgetVnd = data?.budget_vnd ?? 0;

  useEffect(() => {
    if (budgetVnd > 0) {
      setActiveBudgetVnd(Math.round(budgetVnd));
    }
  }, [budgetVnd, setActiveBudgetVnd]);

  const spendNeeded = data?.spend_needed_vnd ?? 0;
  const fullNeedVnd = data?.recommended_full_spend_vnd ?? 0;
  const reorderItems = data?.top_reorder_items ?? [];
  const missingCostCount = data?.missing_cost_count ?? 0;

  const projectedRevenueVnd = forecast?.projected_revenue_vnd ?? data?.projected_revenue_vnd ?? 0;

  const { deltaPct, baselineLabel } = useMemo(() => {
    if (!forecast) {
      return { deltaPct: null as number | null, baselineLabel: "" };
    }
    if (
      typeof forecast.comparison_delta_pct === "number" &&
      forecast.comparison_baseline_label
    ) {
      return {
        deltaPct: forecast.comparison_delta_pct,
        baselineLabel: forecast.comparison_baseline_label,
      };
    }
    const recentActual = [...(forecast.chart_points || [])]
      .reverse()
      .find((pt) => pt.kind !== "forecast");
    if (recentActual && recentActual.revenue_vnd > 0) {
      const pct =
        Math.round(
          ((forecast.projected_revenue_vnd - recentActual.revenue_vnd) /
            recentActual.revenue_vnd) *
            1000
        ) / 10;
      return {
        deltaPct: pct,
        baselineLabel: `so với ${recentActual.label.toLowerCase()}`,
      };
    }
    return { deltaPct: null, baselineLabel: "" };
  }, [forecast]);

  const minLowDays =
    data?.min_low_days_of_cover !== undefined && data.min_low_days_of_cover !== null
      ? data.min_low_days_of_cover
      : reorderItems.length > 0
        ? Math.min(...reorderItems.map((it) => it.days_of_cover))
        : null;

  const displayChartPoints = useMemo(
    () =>
      (forecast?.chart_points ?? []).map((pt) => ({
        ...pt,
        shortLabel: formatConciseChartLabel(pt.label, pt.kind, horizonDays),
      })),
    [forecast?.chart_points, horizonDays]
  );
  const completeMonths = forecast?.reliability?.complete_months ?? 0;
  const dateRangeLabel =
    forecast?.reliability?.date_min && forecast?.reliability?.date_max
      ? `${formatDateVi(forecast.reliability.date_min)} – ${formatDateVi(forecast.reliability.date_max)}`
      : null;

  const isDemoMode = Boolean(store?.is_demo_mode || data?.is_demo_mode);
  const lastSyncedAt = data?.last_synced_at ?? store?.pos_sync_summary?.last_synced_at ?? null;
  const todayVnLabel = useMemo(() => formatTodayVnLabel(), []);
  const freshness = useMemo(
    () => computeDataFreshness(store, lastSyncedAt),
    [store, lastSyncedAt]
  );
  const readinessInfo = useMemo(
    () =>
      formatReadinessBadge(
        forecast?.reliability?.readiness_status ?? store?.active_dataset_summary?.readiness_status,
        forecast?.reliability?.coverage_status ?? store?.active_dataset_summary?.coverage_status,
        forecast?.reliability?.observed_sales_days,
        completeMonths
      ),
    [
      forecast?.reliability?.readiness_status,
      forecast?.reliability?.coverage_status,
      forecast?.reliability?.observed_sales_days,
      store?.active_dataset_summary?.readiness_status,
      store?.active_dataset_summary?.coverage_status,
      completeMonths,
    ]
  );

  const urgentTopItems = useMemo(
    () => [...reorderItems].sort((a, b) => a.days_of_cover - b.days_of_cover).slice(0, 4),
    [reorderItems]
  );

  return (
    <div className="space-y-5">
      {/* Clean Page Header + Horizon Switcher */}
      <section className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
        <div className="space-y-0.5">
          <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
            Tổng quan cửa hàng
          </h1>
          <p className="text-sm text-[#526058]">
            Tình hình kinh doanh, dự báo doanh thu và kế hoạch nhập hàng
          </p>
        </div>

        {hasDataset && (
          <div className="shrink-0">
            <HorizonSwitcher variant="light" />
          </div>
        )}
      </section>

      <OnboardingChecklistCard />

      {!hasDataset ? (
        <NoDatasetCard
          title="Chào mừng bạn đến với RetailPilot AI"
          description="Thêm dữ liệu cửa hàng để nhận gợi ý nhập hàng phù hợp với số vốn của bạn."
        />
      ) : summaryQuery.isLoading && !data ? (
        <HomeSkeleton />
      ) : summaryQuery.isError && !data ? (
        <AlertBanner
          tone="error"
          title="Chưa tải được tổng quan cửa hàng lúc này. Vui lòng thử lại."
          action={
            <button
              type="button"
              onClick={() => void summaryQuery.refetch()}
              className="min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer shrink-0"
            >
              Thử lại
            </button>
          }
        />
      ) : data ? (
        <>
          {/* Primary Decision Banner: One clear reorder recommendation & CTA */}
          <section
            aria-label="Đề xuất nhập hàng"
            className="rounded-[14px] bg-[#0F7B4F] text-[#FFFFFF] px-5 py-5 sm:px-6 sm:py-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4"
          >
            {reorderItems.length > 0 ? (
              <>
                <div className="space-y-1 min-w-0">
                  <p className="text-xs sm:text-[13px] font-medium text-[#D5EDE1]">
                    {getHeroBannerLabel(horizonDays)}
                  </p>
                  <p className="text-2xl sm:text-[28px] font-semibold tracking-[-0.01em] text-[#FFFFFF] tnum leading-tight">
                    {data.reorder_total_count && data.reorder_total_count > 0
                      ? data.reorder_total_count
                      : reorderItems.length}{" "}
                    mặt hàng · {formatVnd(spendNeeded)}
                  </p>
                  <p className="text-xs sm:text-[13px] text-[#D5EDE1] tnum">
                    Phương án theo ngân sách {formatVnd(budgetVnd)}
                    {fullNeedVnd > budgetVnd
                      ? ` · Nhu cầu đủ ${horizonDays} ngày: ${formatVnd(fullNeedVnd)}`
                      : ""}
                  </p>
                </div>

                {isExpired ? (
                  <Link
                    to="/app/checkout"
                    className="min-h-[44px] px-5 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors duration-150"
                  >
                    <Lock className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>Gia hạn để lên đơn nhập</span>
                    <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                ) : (
                  <Link
                    to="/app/orders"
                    onClick={() => {
                      if (budgetVnd > 0) {
                        setDraftBudgetVnd(budgetVnd);
                      }
                    }}
                    className="min-h-[44px] px-5 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors duration-150"
                  >
                    <ShoppingCart className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>Lên đơn nhập ngay</span>
                    <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                )}
              </>
            ) : (
              <>
                <div className="space-y-1 min-w-0">
                  <p className="text-xs sm:text-[13px] font-medium text-[#D5EDE1]">
                    {getHeroBannerLabel(horizonDays)}
                  </p>
                  <p className="text-lg sm:text-xl font-semibold text-[#FFFFFF] leading-snug">
                    Kho hiện ổn định, chưa có mặt hàng cần nhập gấp
                  </p>
                  <p className="text-xs sm:text-[13px] text-[#D5EDE1] tnum">
                    Ngân sách mặc định: {formatVnd(budgetVnd)}
                  </p>
                </div>
                {isExpired ? (
                  <Link
                    to="/app/checkout"
                    className="min-h-[44px] px-5 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors duration-150"
                  >
                    <Lock className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>Gia hạn để lên đơn nhập</span>
                    <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                ) : (
                  <Link
                    to="/app/orders"
                    onClick={() => {
                      if (budgetVnd > 0) {
                        setDraftBudgetVnd(budgetVnd);
                      }
                    }}
                    className="min-h-[44px] px-5 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors duration-150"
                  >
                    <span>Mở trang nhập hàng</span>
                    <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                )}
              </>
            )}
          </section>

          {/* 3 Focused KPI Cards: Forecast Revenue, Low Stock, Overstock Capital */}
          <section
            aria-label="Chỉ số nhanh của cửa hàng"
            className="grid grid-cols-1 sm:grid-cols-3 gap-4"
          >
            {/* KPI 1: Forecasted Revenue (with stock-only capacity surfaced directly, or locked state when expired) */}
            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#526058]">
                  <TrendingUp className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Doanh thu dự báo</span>
                </span>
                {isExpired && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] text-[11px] font-semibold shrink-0">
                    <Lock className="w-3 h-3" strokeWidth={1.8} aria-hidden="true" />
                    <span>Đã khóa</span>
                  </span>
                )}
              </div>
              {isExpired ? (
                <div className="space-y-1.5">
                  <p className="text-lg font-semibold text-[#526058] leading-snug">
                    Tạm khóa dự báo
                  </p>
                  <Link
                    to="/app/checkout"
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F7B4F] hover:underline"
                  >
                    <span>Gia hạn để mở lại dự báo</span>
                    <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                </div>
              ) : (
                <div className="space-y-1">
                  <p
                    className="text-[26px] font-semibold text-[#0F7B4F] tnum leading-tight"
                    title={formatVnd(projectedRevenueVnd)}
                  >
                    {formatCompactVnd(projectedRevenueVnd)}
                  </p>
                  {deltaPct !== null ? (
                    <p
                      className={`inline-flex items-center gap-1 text-xs font-medium tnum ${
                        deltaPct >= 0 ? "text-[#0F7B4F]" : "text-[#B45309]"
                      }`}
                    >
                      {deltaPct >= 0 ? (
                        <TrendingUp className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      ) : (
                        <TrendingDown className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      )}
                      <span>
                        {deltaPct >= 0 ? "+" : "−"}
                        {Math.abs(deltaPct).toFixed(1).replace(".", ",")}% {baselineLabel}
                      </span>
                    </p>
                  ) : (
                    <p className="text-xs text-[#526058] tnum">
                      Trong {horizonDays} ngày tới · Ước tính từ lịch sử bán hàng
                    </p>
                  )}
                  {forecast?.achievable_revenue_stock_only_vnd !== undefined && (
                    <p className="text-xs text-[#526058] tnum pt-0.5">
                      Nếu chỉ bán tồn hiện tại:{" "}
                      <strong className="font-semibold text-[#111C16]">
                        {formatCompactVnd(forecast.achievable_revenue_stock_only_vnd)}
                      </strong>
                    </p>
                  )}
                </div>
              )}
            </div>

            {/* KPI 2: Low Stock */}
            <Link
              to="/app/products?status=low"
              className="group bg-[#FFFFFF] border border-[#E3E7E4] hover:border-[#0F7B4F]/50 rounded-[12px] p-5 flex flex-col justify-between gap-2.5 transition-colors duration-150"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#526058]">
                  <Package className="w-4 h-4 text-[#C0362C] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Hàng sắp hết</span>
                </span>
                <ChevronRight
                  className="w-4 h-4 text-[#6E7B73] group-hover:text-[#0F7B4F] transition-colors shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
              </div>
              <div className="space-y-1">
                <p className="text-[26px] font-semibold text-[#C0362C] tnum leading-tight">
                  {data.low_stock_count}
                  <span className="text-sm font-normal text-[#526058] ml-1.5">mặt hàng</span>
                </p>
                <p className="text-xs text-[#526058] tnum">
                  {data.low_stock_count > 0 && minLowDays !== null
                    ? `Sớm nhất dự kiến hết sau ${formatNumber(minLowDays)} ngày`
                    : "Chưa có mặt hàng sắp hết"}
                </p>
              </div>
            </Link>

            {/* KPI 3: Overstock Capital */}
            <Link
              to="/app/products?status=overstock"
              className="group bg-[#FFFFFF] border border-[#E3E7E4] hover:border-[#0F7B4F]/50 rounded-[12px] p-5 flex flex-col justify-between gap-2.5 transition-colors duration-150"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#526058]">
                  <Wallet className="w-4 h-4 text-[#B45309] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Vốn trong hàng tồn nhiều</span>
                </span>
                <ChevronRight
                  className="w-4 h-4 text-[#6E7B73] group-hover:text-[#0F7B4F] transition-colors shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
              </div>
              <div className="space-y-1">
                <p
                  className="text-[26px] font-semibold text-[#B45309] tnum leading-tight"
                  title={formatVnd(data.overstock_capital_vnd)}
                >
                  {formatCompactVnd(data.overstock_capital_vnd)}
                </p>
                <p className="text-xs text-[#526058] tnum">
                  {data.overstock_count} mặt hàng · Cần xem xét giảm nhập
                </p>
              </div>
            </Link>
          </section>

          {/* Row 2: Forecast Revenue Comparison Chart (Left) + Actionable Triage (Right) */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
            {/* Left: Forecast Comparison BarChart */}
            <section
              aria-label="So sánh doanh thu dự báo"
              className="lg:col-span-7 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-0.5">
                  <h2 className="text-base font-semibold text-[#111C16]">
                    So sánh doanh thu dự báo
                  </h2>
                  <p className="text-xs text-[#526058] tnum">
                    Quy đổi cùng khung {horizonDays} ngày
                  </p>
                </div>

                {!isExpired && (
                  <button
                    type="button"
                    onClick={() => setMethodModalOpen(true)}
                    className="min-h-[30px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#F6F7F6] hover:bg-[#EBF4EF] hover:border-[#C6DFD2] text-xs font-medium text-[#526058] hover:text-[#0F7B4F] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                  >
                    <Info className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>Phương pháp dự báo</span>
                  </button>
                )}
              </div>

              {isExpired ? (
                <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] p-5 sm:p-6 my-auto flex flex-col items-start gap-3">
                  <div className="inline-flex items-center gap-2.5">
                    <span className="w-8 h-8 rounded-[8px] bg-[#FEF3C7] border border-[#F6DFB0] inline-flex items-center justify-center shrink-0">
                      <Lock className="w-4 h-4 text-[#9A4A0B]" strokeWidth={1.8} aria-hidden="true" />
                    </span>
                    <h3 className="text-sm sm:text-[15px] font-semibold text-[#111C16] leading-snug">
                      Dự báo nhu cầu tạm khóa do gói đã hết hạn
                    </h3>
                  </div>
                  <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                    Gia hạn gói để mở lại dự báo nhu cầu &amp; tối ưu nhập hàng cho các kỳ tiếp theo.
                    Bạn vẫn xem được tổng quan cửa hàng, tồn kho và tải lại các đơn nhập hàng cũ bất cứ lúc nào.
                  </p>
                  <div className="pt-1 flex flex-wrap items-center gap-2.5">
                    <Link
                      to="/app/checkout"
                      className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-1.5 transition-colors duration-150"
                    >
                      <span>Gia hạn gói ngay</span>
                      <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    </Link>
                    <Link
                      to="/app/orders"
                      className="min-h-[40px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-xs font-medium inline-flex items-center justify-center transition-colors duration-150"
                    >
                      Xem đơn nhập cũ
                    </Link>
                  </div>
                </div>
              ) : displayChartPoints.length === 0 ? (
                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-6 text-center space-y-1.5 my-auto">
                  <p className="text-sm font-medium text-[#111C16]">
                    Doanh thu dự báo {horizonDays} ngày tới: {formatVnd(projectedRevenueVnd)}
                  </p>
                  <p className="text-xs text-[#526058]">
                    {forecastQuery.isLoading
                      ? "Đang tải biểu đồ so sánh lịch sử bán hàng..."
                      : "Chưa đủ kỳ lịch sử để vẽ biểu đồ đối chiếu doanh thu."}
                  </p>
                </div>
              ) : (
                <div className="w-full h-[225px]" aria-label="Biểu đồ so sánh doanh thu dự báo">
                  {typeof ResizeObserver !== "undefined" ? (
                    <ResponsiveContainer width="100%" height={225}>
                      <BarChart
                        data={displayChartPoints}
                        margin={{ top: 24, right: 8, left: 0, bottom: 4 }}
                      >
                        <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                        <XAxis
                          dataKey="shortLabel"
                          interval={0}
                          tickLine={false}
                          axisLine={{ stroke: "#E3E7E4" }}
                          tick={{ fill: "#526058", fontSize: 11 }}
                        />
                        <YAxis
                          tickLine={false}
                          axisLine={false}
                          width={54}
                          tick={{ fill: "#6E7B73", fontSize: 11 }}
                          tickFormatter={(val: number) => formatCompactVnd(Number(val))}
                        />
                        <Tooltip
                          cursor={{ fill: "#F6F7F6" }}
                          labelFormatter={(_label, payload) => {
                            const orig = payload?.[0]?.payload as { label?: string } | undefined;
                            return orig?.label || String(_label ?? "");
                          }}
                          formatter={(value: number | string) => [
                            formatVnd(Number(value)),
                            "Doanh thu ước tính",
                          ]}
                          contentStyle={{
                            backgroundColor: "#FFFFFF",
                            borderColor: "#E3E7E4",
                            borderRadius: "10px",
                            fontSize: "13px",
                            color: "#111C16",
                            boxShadow: "0 8px 24px rgba(17,28,22,0.08)",
                          }}
                        />
                        <Bar
                          dataKey="revenue_vnd"
                          radius={[7, 7, 0, 0]}
                          maxBarSize={64}
                          isAnimationActive={false}
                        >
                          {displayChartPoints.map((point) => (
                            <Cell
                              key={point.label}
                              fill={point.kind === "forecast" ? "#0F7B4F" : "#C4D0C9"}
                            />
                          ))}
                          <LabelList
                            dataKey="revenue_vnd"
                            position="top"
                            formatter={(val: unknown) => formatMillionsShort(Number(val))}
                            style={{
                              fill: "#111C16",
                              fontSize: 12,
                              fontWeight: 600,
                            }}
                          />
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  ) : (
                    <BarChart
                      width={460}
                      height={225}
                      data={displayChartPoints}
                      margin={{ top: 24, right: 8, left: 0, bottom: 4 }}
                    >
                      <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                      <XAxis dataKey="shortLabel" interval={0} tickLine={false} tick={{ fontSize: 11 }} />
                      <YAxis tickLine={false} axisLine={false} width={54} />
                      <Bar dataKey="revenue_vnd" radius={[7, 7, 0, 0]} maxBarSize={64} isAnimationActive={false}>
                        {displayChartPoints.map((point) => (
                          <Cell
                            key={point.label}
                            fill={point.kind === "forecast" ? "#0F7B4F" : "#C4D0C9"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  )}
                </div>
              )}

              <div className="pt-2.5 border-t border-[#EEF1EF] flex flex-wrap items-center justify-between gap-2 text-xs text-[#6E7B73]">
                {isExpired ? (
                  <>
                    <span>Chế độ chỉ xem · Tổng quan &amp; đơn nhập cũ vẫn khả dụng</span>
                    <Link
                      to="/app/settings?section=billing"
                      className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1"
                    >
                      <span>Xem gói cước &amp; biên nhận</span>
                      <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                    </Link>
                  </>
                ) : (
                  <>
                    <span className="inline-flex items-center gap-3">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-[3px] bg-[#C4D0C9]" aria-hidden="true" />
                        <span>Lịch sử</span>
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="w-2.5 h-2.5 rounded-[3px] bg-[#0F7B4F]" aria-hidden="true" />
                        <span>Dự báo</span>
                      </span>
                    </span>
                    <Link
                      to="/app/products"
                      className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1"
                    >
                      <span>Xem nhu cầu từng mặt hàng</span>
                      <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                    </Link>
                  </>
                )}
              </div>
            </section>

            {/* Right: Daily Action Center ("Việc cần làm hôm nay") */}
            <section
              aria-label="Việc cần xử lý"
              className="lg:col-span-5 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4"
            >
              <div className="space-y-3.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <h2 className="text-base font-semibold text-[#111C16]">
                      Việc cần làm hôm nay
                    </h2>
                    <p className="text-xs text-[#526058]">{todayVnLabel}</p>
                  </div>
                  <Calendar
                    className="w-4 h-4 text-[#6E7B73] shrink-0 mt-0.5"
                    strokeWidth={1.7}
                    aria-hidden="true"
                  />
                </div>

                {urgentTopItems.length === 0 && missingCostCount === 0 ? (
                  <div className="rounded-[10px] bg-[#F5FAF7] border border-[#D4E6DC] p-4 flex items-start gap-2.5">
                    <CheckCircle2
                      className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                      strokeWidth={1.9}
                      aria-hidden="true"
                    />
                    <div className="space-y-1 text-xs text-[#526058]">
                      <p className="font-semibold text-[#111C16]">
                        Kho hàng đang ở trạng thái ổn định
                      </p>
                      <p className="leading-relaxed">
                        Hiện chưa phát hiện mặt hàng sắp hết hoặc thiếu giá vốn cần xử lý gấp.
                      </p>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {urgentTopItems.length > 0 && (
                      <ul className="divide-y divide-[#EEF1EF] border-t border-[#EEF1EF]">
                        {urgentTopItems.map((item) => {
                          const isCritical = item.urgent || item.days_of_cover <= 2;
                          return (
                            <li key={item.sku}>
                              <Link
                                to={isExpired ? "/app/products?status=low" : "/app/orders"}
                                className="group flex items-center justify-between gap-3 py-2.5 -mx-2 px-2 rounded-[9px] hover:bg-[#F6F7F6] transition-colors"
                              >
                                <div className="min-w-0 space-y-0.5">
                                  <p className="text-sm font-semibold text-[#111C16] truncate">
                                    {item.product_name}
                                  </p>
                                  <p className="text-xs tnum flex flex-wrap items-center gap-x-2 gap-y-0.5">
                                    <span
                                      className={`font-semibold ${
                                        isCritical ? "text-[#C0362C]" : "text-[#B45309]"
                                      }`}
                                    >
                                      Còn ~{formatNumber(item.days_of_cover)} ngày
                                    </span>
                                    <span className="text-[#C6CEC9]" aria-hidden="true">
                                      ·
                                    </span>
                                    <span className="text-[#526058]">
                                      Đề xuất {item.order_qty} {item.unit}
                                    </span>
                                  </p>
                                </div>
                                <span className="text-xs font-semibold text-[#0F7B4F] group-hover:text-[#0B613E] whitespace-nowrap shrink-0">
                                  {isExpired ? "Xem →" : "Nhập →"}
                                </span>
                              </Link>
                            </li>
                          );
                        })}
                      </ul>
                    )}

                    {data.low_stock_count > urgentTopItems.length && (
                      <Link
                        to="/app/products?status=low"
                        className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F7B4F] hover:text-[#0B613E]"
                      >
                        <span>Xem toàn bộ {data.low_stock_count} mặt hàng sắp hết</span>
                        <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                      </Link>
                    )}

                    {missingCostCount > 0 && (
                      <Link
                        to="/app/settings?section=quality"
                        className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2 flex items-center justify-between gap-2 text-xs hover:bg-[#FEF6E6] transition-colors"
                      >
                        <span className="inline-flex items-center gap-2 font-medium text-[#9A4A0B] tnum">
                          <AlertCircle className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                          <span>{missingCostCount} mặt hàng thiếu giá vốn</span>
                        </span>
                        <span className="font-semibold text-[#9A4A0B] whitespace-nowrap">
                          Cập nhật →
                        </span>
                      </Link>
                    )}
                  </div>
                )}
              </div>

              <div className="pt-2.5 border-t border-[#EEF1EF] space-y-2">
                {!isDemoMode && freshness.isStaleAlert && freshness.bannerMessage && (
                  <div
                    role="status"
                    className={`rounded-[8px] border px-3 py-2 flex items-center justify-between gap-2 text-xs ${
                      freshness.level === "stale"
                        ? "bg-[#FEF2F2] border-[#FECACA] text-[#991B1B]"
                        : "bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B]"
                    }`}
                  >
                    <span className="inline-flex items-center gap-1.5 font-medium tnum">
                      <AlertCircle className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      <span>{freshness.bannerMessage}</span>
                    </span>
                    <Link
                      to={
                        freshness.mode === "manual_file"
                          ? "/app/connect?tab=upload&scope=stock_only"
                          : "/app/settings?section=kiotviet"
                      }
                      className="font-semibold underline whitespace-nowrap shrink-0"
                    >
                      {freshness.mode === "manual_file" ? "Cập nhật tồn kho" : "Đồng bộ"}
                    </Link>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="text-[#6E7B73] tnum">
                    {isDemoMode
                      ? "Chế độ dữ liệu mẫu · Minh họa 7,5 tháng bán hàng"
                      : freshness.mode === "manual_file"
                        ? `Dữ liệu từ ${freshness.sourceLabel} · ${freshness.ageLabel}`
                        : `Dữ liệu từ KiotViet · ${formatLastSyncedLabel(lastSyncedAt)}`}
                  </span>
                  <Link
                    to="/app/assistant"
                    className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] whitespace-nowrap"
                  >
                    Hỏi Trợ lý AI →
                  </Link>
                </div>
              </div>
            </section>
          </div>

          {/* 30-Day Real Operational Impact Report */}
          {impactQuery.data && <ImpactReportCard impact={impactQuery.data} />}
        </>
      ) : null}

      {/* Explainable Forecast Method & Scope Modal */}
      {methodModalOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[1px] flex items-center justify-center p-4"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setMethodModalOpen(false);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Phương pháp dự báo"
            className="rp-modal-in w-full max-w-[540px] max-h-[88vh] overflow-y-auto bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_48px_rgba(17,28,22,0.18)]"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-start justify-between gap-3">
              <div className="space-y-0.5">
                <h2 className="text-base font-semibold text-[#111C16]">
                  Cách hệ thống dự báo doanh thu &amp; nhu cầu
                </h2>
                <p className="text-xs text-[#526058]">
                  {isDemoMode
                    ? "Dựa trên bộ dữ liệu tạp hóa mẫu 7,5 tháng"
                    : freshness.mode === "manual_file"
                      ? `Dựa trên tệp ${freshness.sourceLabel} bạn đã tải lên`
                      : "Dựa trên lịch sử bán hàng và tồn kho đồng bộ từ KiotViet"}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setMethodModalOpen(false)}
                aria-label="Đóng hộp thoại phương pháp dự báo"
                className="w-8 h-8 rounded-[8px] hover:bg-[#F6F7F6] text-[#526058] inline-flex items-center justify-center cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" strokeWidth={1.8} />
              </button>
            </div>

            <div className="p-5 space-y-4 text-xs sm:text-[13px]">
              {/* Revenue Potential vs Stock-Only Capacity */}
              <div className="rounded-[10px] bg-[#F5FAF7] border border-[#D4E6DC] p-3.5 space-y-2">
                <p className="font-semibold text-[#111C16]">
                  Phạm vi doanh thu dự báo ({horizonDays} ngày tới)
                </p>
                <dl className="space-y-1.5 tnum">
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-[#526058]">Nhu cầu tiềm năng (nếu đủ hàng)</dt>
                    <dd className="font-semibold text-[#0F7B4F]">
                      {formatVnd(projectedRevenueVnd)}
                    </dd>
                  </div>
                  {forecast?.achievable_revenue_stock_only_vnd !== undefined && (
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-[#526058]">Nếu chỉ bán lượng tồn hiện tại</dt>
                      <dd className="font-semibold text-[#111C16]">
                        {formatVnd(forecast.achievable_revenue_stock_only_vnd)}
                      </dd>
                    </div>
                  )}
                  {forecast?.achievable_revenue_with_incoming_vnd !== undefined &&
                    forecast.achievable_revenue_with_incoming_vnd >
                      (forecast.achievable_revenue_stock_only_vnd ?? 0) && (
                      <div className="flex items-center justify-between gap-2">
                        <dt className="text-[#526058]">Nếu nhận kịp hàng chờ nhập</dt>
                        <dd className="font-semibold text-[#111C16]">
                          {formatVnd(forecast.achievable_revenue_with_incoming_vnd)}
                        </dd>
                      </div>
                    )}
                </dl>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-0.5">
                  <span className="block text-[11px] text-[#6E7B73]">Nguồn &amp; độ phủ dữ liệu</span>
                  <span className="block font-semibold text-[#111C16]">
                    {isDemoMode
                      ? "Dữ liệu tạp hóa mẫu (7,5 tháng)"
                      : forecast?.reliability?.data_source_label || freshness.sourceLabel}
                  </span>
                  <span className="block text-[11px] text-[#526058] tnum">
                    {isDemoMode
                      ? "Minh họa 7,5 tháng bán hàng liên tục"
                      : completeMonths > 0
                        ? `${completeMonths} tháng đầy đủ${dateRangeLabel ? ` (${dateRangeLabel})` : ""} · ${readinessInfo.coverageLabel}`
                        : forecast?.reliability?.observed_sales_days
                          ? `${forecast.reliability.observed_sales_days} ngày bán hàng · ${readinessInfo.label}`
                          : readinessInfo.label}
                  </span>
                </div>

                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-0.5">
                  <span className="block text-[11px] text-[#6E7B73]">Mức sẵn sàng &amp; phương pháp</span>
                  <span className="block font-semibold text-[#111C16]">
                    {forecast?.reliability?.readiness_label ||
                      forecast?.reliability?.method_label ||
                      readinessInfo.label}
                  </span>
                </div>
              </div>

              {forecast?.reliability?.note && (
                <p className="text-xs text-[#526058] leading-relaxed">{forecast.reliability.note}</p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
