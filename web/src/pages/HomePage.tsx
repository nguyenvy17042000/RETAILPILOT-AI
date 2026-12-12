import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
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
  SeasonalTickerBanner,
  type SeasonalAdvisoryOut,
} from "../components/SeasonalTickerBanner";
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
  seasonal_advisory?: SeasonalAdvisoryOut | null;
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

function formatIsoVnDate(offsetDays = 0): string {
  const now = new Date();
  const vnMs = now.getTime() + 7 * 60 * 60 * 1000 + offsetDays * 24 * 60 * 60 * 1000;
  const d = new Date(vnMs);
  const yyyy = d.getUTCFullYear();
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(d.getUTCDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}`;
}

function formatBudgetDigits(amount: number): string {
  if (!Number.isFinite(amount) || amount <= 0) return "";
  return Math.round(amount).toLocaleString("vi-VN");
}

function parseBudgetDigits(raw: string): number {
  const digits = raw.replace(/\D/g, "");
  return digits ? Number(digits) : 0;
}

export function HomePage() {
  const { store, isExpired, isPendingActivation } = useAuth();
  const {
    horizonDays,
    setHorizonDays,
    setDraftBudgetVnd,
    setActiveBudgetVnd,
    setPreselectedSkus,
    setCopilotOpen,
  } = useWorkspace();
  const [methodModalOpen, setMethodModalOpen] = useState(false);
  const [impactExpanded, setImpactExpanded] = useState(false);
  const [budgetInputText, setBudgetInputText] = useState<string>("");
  const [budgetEdited, setBudgetEdited] = useState<boolean>(false);
  const [planFromDate, setPlanFromDate] = useState<string>(() => formatIsoVnDate(0));
  const [planToDate, setPlanToDate] = useState<string>(() => formatIsoVnDate(horizonDays));

  useEffect(() => {
    setPlanToDate(formatIsoVnDate(horizonDays));
  }, [horizonDays]);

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

  useEffect(() => {
    if (!budgetEdited && data?.budget_vnd && data.budget_vnd > 0) {
      setBudgetInputText(formatBudgetDigits(data.budget_vnd));
    }
  }, [budgetEdited, data?.budget_vnd]);

  const parsedCustomBudget = parseBudgetDigits(budgetInputText);
  const effectiveCustomBudget = parsedCustomBudget > 0 ? parsedCustomBudget : data?.budget_vnd ?? 0;

  const selectedRangeDays = useMemo(() => {
    const startMs = Date.parse(`${planFromDate}T00:00:00Z`);
    const endMs = Date.parse(`${planToDate}T00:00:00Z`);
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) {
      return horizonDays;
    }
    return Math.max(1, Math.round((endMs - startMs) / (24 * 60 * 60 * 1000)));
  }, [planFromDate, planToDate, horizonDays]);

  const mappedRangeHorizon: HorizonDays =
    selectedRangeDays <= 10 ? 7 : selectedRangeDays <= 21 ? 14 : 30;

  const isCustomPreviewActive =
    budgetEdited || mappedRangeHorizon !== horizonDays;

  const customPreviewQuery = useQuery<{
    total_cost_vnd: number;
    item_count: number;
    recommended_full_spend_vnd?: number;
  }>({
    queryKey: [
      "home-budget-preview",
      mappedRangeHorizon,
      effectiveCustomBudget,
    ],
    queryFn: () =>
      apiRequest("/api/v1/orders/optimize", {
        method: "POST",
        body: JSON.stringify({
          horizon_days: mappedRangeHorizon,
          preset_mode: "custom",
          budget_vnd: effectiveCustomBudget,
          risk_level: "expected",
        }),
      }),
    enabled:
      hasDataset &&
      !isExpired &&
      isCustomPreviewActive &&
      effectiveCustomBudget >= 100_000,
    placeholderData: keepPreviousData,
    retry: false,
  });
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

  const observedSalesDays = forecast?.reliability?.observed_sales_days ?? 0;
  const remainingLearningDays = Math.max(1, 14 - observedSalesDays);
  const learningProgressPct = Math.min(100, Math.max(8, Math.round((observedSalesDays / 14) * 100)));
  const isLearningShortHistory =
    !isExpired &&
    !isDemoMode &&
    Boolean(
      forecast?.reliability?.readiness_status || store?.active_dataset_summary?.readiness_status
    ) &&
    readinessInfo.status === "insufficient";

  const normalizedBaselineLabel = useMemo(() => {
    const raw = (baselineLabel || "mức trung bình gần đây").trim();
    return raw.replace(/^so với\s+/i, "").trim() || "mức trung bình gần đây";
  }, [baselineLabel]);

  const urgentTopItems = useMemo(
    () => [...reorderItems].sort((a, b) => a.days_of_cover - b.days_of_cover).slice(0, 3),
    [reorderItems]
  );

  const topOverstockItem = useMemo(() => {
    const items = data?.overstock_items ?? [];
    if (items.length === 0) {
      return null;
    }
    return [...items].sort((a, b) => b.capital_vnd - a.capital_vnd)[0] ?? null;
  }, [data?.overstock_items]);

  const reorderCount =
    data?.reorder_total_count && data.reorder_total_count > 0
      ? data.reorder_total_count
      : reorderItems.length;

  const storeSubtitle = (() => {
    const storeName = data?.store_name || store?.name || "Cửa hàng của bạn";
    if (!hasDataset) {
      return storeName;
    }
    if (isDemoMode) {
      return `${storeName} · Cửa hàng mẫu`;
    }
    if (freshness.mode === "manual_file") {
      return `${storeName} · ${freshness.sourceLabel} · ${freshness.ageLabel}`;
    }
    return `${storeName} · ${formatLastSyncedLabel(lastSyncedAt)}`;
  })();

  return (
    <div className="space-y-5">
      {/* Clean Page Header + Horizon Switcher */}
      <section className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
        <div className="space-y-0.5">
          <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
            Dự báo bán hàng
          </h1>
          <p className="text-sm text-[#526058] tnum">{storeSubtitle}</p>
        </div>

        {hasDataset && (
          <div className="shrink-0">
            <HorizonSwitcher variant="light" />
          </div>
        )}
      </section>

      <OnboardingChecklistCard />

      {/* Contextual Stale Data Alert ONLY when freshness has an issue */}
      {hasDataset && !isDemoMode && freshness.isStaleAlert && freshness.bannerMessage && (
        <div
          role="status"
          className={`rounded-[10px] border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2.5 text-xs sm:text-[13px] ${
            freshness.level === "stale"
              ? "bg-[#FEF2F2] border-[#FECACA] text-[#991B1B]"
              : "bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B]"
          }`}
        >
          <span className="inline-flex items-center gap-2 font-medium tnum">
            <AlertCircle className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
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
            {freshness.mode === "manual_file" ? "Cập nhật tồn kho →" : "Đồng bộ ngay →"}
          </Link>
        </div>
      )}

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
          title="Chưa tải được dự báo bán hàng lúc này. Vui lòng thử lại."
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
          {/* Seasonal Calendar Ticker Banner (Current Date -> Upcoming Peak -> 1-click to Orders) */}
          <SeasonalTickerBanner advisory={data.seasonal_advisory} mode="home" />

          {/* Card 1: Primary Forecast Revenue & Clean Comparison Chart (hidden when < 14 days learning mode) */}
          {!isLearningShortHistory && (
          <section
            aria-label="So sánh doanh thu dự báo"
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-5 sm:p-6 space-y-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <p className="text-xs sm:text-[13px] font-medium text-[#526058]">
                  Doanh thu dự kiến {horizonDays} ngày tới
                </p>

                {isExpired ? (
                  <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[7px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] text-xs font-semibold">
                      <Lock className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                      <span>Tạm khóa dự báo do gói đã hết hạn</span>
                    </span>
                    <Link
                      to="/app/checkout"
                      className="text-xs font-semibold text-[#0F7B4F] hover:underline inline-flex items-center gap-1"
                    >
                      <span>Gia hạn ngay</span>
                      <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                    </Link>
                  </div>
                ) : (
                  <>
                    <p
                      className="text-3xl sm:text-[34px] font-bold text-[#0F7B4F] tracking-[-0.02em] tnum leading-tight"
                      title={formatVnd(projectedRevenueVnd)}
                    >
                      {formatVnd(projectedRevenueVnd)}
                    </p>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs sm:text-[13px]">
                      {deltaPct !== null ? (
                        <span
                          className={`inline-flex items-center gap-1 font-medium tnum ${
                            deltaPct >= 0 ? "text-[#0F7B4F]" : "text-[#B45309]"
                          }`}
                        >
                          {deltaPct >= 0 ? (
                            <TrendingUp className="w-3.5 h-3.5 shrink-0" strokeWidth={1.9} aria-hidden="true" />
                          ) : (
                            <TrendingDown className="w-3.5 h-3.5 shrink-0" strokeWidth={1.9} aria-hidden="true" />
                          )}
                          <span>
                            {deltaPct >= 0 ? "Tăng" : "Giảm"}{" "}
                            {Math.abs(deltaPct).toFixed(1).replace(".", ",")}% so với{" "}
                            {normalizedBaselineLabel}
                          </span>
                        </span>
                      ) : (
                        <span className="text-[#526058]">
                          Ước tính từ lịch sử bán hàng của cửa hàng
                        </span>
                      )}

                      {forecast?.achievable_revenue_stock_only_vnd !== undefined && (
                        <span className="text-[#6E7B73] tnum">
                          · Nếu chỉ bán tồn hiện tại:{" "}
                          <strong className="font-semibold text-[#111C16]">
                            {formatCompactVnd(forecast.achievable_revenue_stock_only_vnd)}
                          </strong>
                        </span>
                      )}
                    </div>
                  </>
                )}
              </div>

              {!isExpired &&
                Boolean(
                  forecast?.reliability?.readiness_status ||
                    store?.active_dataset_summary?.readiness_status
                ) &&
                readinessInfo.status !== "full_model" && (
                  <button
                    type="button"
                    onClick={() => setMethodModalOpen(true)}
                    className="px-2.5 py-1 rounded-[7px] border border-[#EFE0C4] bg-[#FFFBF2] text-[#9A4A0B] text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer"
                  >
                    <Info className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>{readinessInfo.label}</span>
                  </button>
                )}
            </div>

            {isExpired ? (
              <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Gia hạn gói để mở lại dự báo nhu cầu &amp; gợi ý nhập hàng cho kỳ tới. Bạn vẫn xem được tồn kho và đơn nhập cũ bất cứ lúc nào.
                </p>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <Link
                    to="/app/checkout"
                    className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-1.5"
                  >
                    <span>Gia hạn gói</span>
                    <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                </div>
              </div>
            ) : displayChartPoints.length > 0 ? (
              <div className="w-full h-[196px]" aria-label="Biểu đồ so sánh doanh thu dự báo">
                {typeof ResizeObserver !== "undefined" ? (
                  <ResponsiveContainer width="100%" height={196}>
                    <BarChart
                      data={displayChartPoints}
                      margin={{ top: 24, right: 8, left: 0, bottom: 2 }}
                    >
                      <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                      <XAxis
                        dataKey="shortLabel"
                        interval={0}
                        tickLine={false}
                        axisLine={{ stroke: "#E3E7E4" }}
                        tick={{ fill: "#526058", fontSize: 11.5 }}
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
                        maxBarSize={68}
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
                    width={520}
                    height={196}
                    data={displayChartPoints}
                    margin={{ top: 24, right: 8, left: 0, bottom: 2 }}
                  >
                    <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                    <XAxis dataKey="shortLabel" interval={0} tickLine={false} tick={{ fontSize: 11.5 }} />
                    <YAxis tickLine={false} axisLine={false} width={54} />
                    <Bar dataKey="revenue_vnd" radius={[7, 7, 0, 0]} maxBarSize={68} isAnimationActive={false}>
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
            ) : null}

            <div className="pt-2.5 border-t border-[#EEF1EF] flex flex-wrap items-center justify-between gap-2 text-xs text-[#6E7B73]">
              <div className="flex flex-wrap items-center gap-1.5">
                <span>Ước tính dựa trên lịch sử bán hàng</span>
                {!isExpired && (
                  <>
                    <span aria-hidden="true">·</span>
                    <button
                      type="button"
                      onClick={() => setMethodModalOpen(true)}
                      className="font-semibold text-[#0F7B4F] hover:underline cursor-pointer"
                    >
                      Xem cách tính
                    </button>
                  </>
                )}
              </div>
              <Link
                to="/app/products"
                className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1"
              >
                <span>Xem nhu cầu từng mặt hàng</span>
                <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
              </Link>
            </div>
          </section>
          )}

          {/* Row 2: 2 Focused Inventory Risk Cards (Low Stock + Overstock) */}
          <section
            aria-label="Tình trạng hàng hóa cần chú ý"
            className="grid grid-cols-1 sm:grid-cols-2 gap-4"
          >
            {/* Card Left: Low Stock */}
            <Link
              to="/app/products?status=low"
              className="group bg-[#FFFFFF] border border-[#E3E7E4] hover:border-[#C0362C]/45 rounded-[14px] p-5 flex flex-col justify-between gap-3 transition-colors duration-150"
            >
              <div className="space-y-1.5">
                <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#526058]">
                  <Package className="w-4 h-4 text-[#C0362C] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Sắp hết hàng</span>
                </span>
                <p className="text-[26px] font-bold text-[#C0362C] tnum leading-tight">
                  {data.low_stock_count} mặt hàng
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] tnum">
                  {data.low_stock_count > 0 && minLowDays !== null
                    ? `Có hàng chỉ còn đủ bán ${formatNumber(minLowDays)} ngày`
                    : "Hiện chưa có mặt hàng sắp hết"}
                </p>
              </div>
              <span className="text-xs sm:text-[13px] font-semibold text-[#0F7B4F] group-hover:text-[#0B613E] inline-flex items-center gap-1">
                <span>Kiểm tra ngay</span>
                <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
              </span>
            </Link>

            {/* Card Right: Overstock Capital */}
            <Link
              to="/app/products?status=overstock"
              className="group bg-[#FFFFFF] border border-[#E3E7E4] hover:border-[#B45309]/45 rounded-[14px] p-5 flex flex-col justify-between gap-3 transition-colors duration-150"
            >
              <div className="space-y-1.5">
                <span className="inline-flex items-center gap-2 text-[13px] font-medium text-[#526058]">
                  <Wallet className="w-4 h-4 text-[#B45309] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Hàng tồn nhiều</span>
                </span>
                <p
                  className="text-[26px] font-bold text-[#B45309] tnum leading-tight"
                  title={formatVnd(data.overstock_capital_vnd)}
                >
                  {formatCompactVnd(data.overstock_capital_vnd)}
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] tnum">
                  Vốn nằm trong {data.overstock_count} mặt hàng
                </p>
              </div>
              <span className="text-xs sm:text-[13px] font-semibold text-[#0F7B4F] group-hover:text-[#0B613E] inline-flex items-center gap-1">
                <span>Xem hàng tồn</span>
                <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
              </span>
            </Link>
          </section>

          {/* Row 3: Actionable Today Checklist ("Việc bạn nên làm hôm nay") */}
          <section
            aria-label="Việc cần xử lý"
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-5 sm:p-6 space-y-3.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <h2 className="text-base font-semibold text-[#111C16]">
                  Việc bạn nên làm hôm nay
                </h2>
                <p className="text-xs text-[#6E7B73] inline-flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>{todayVnLabel}</span>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setCopilotOpen(true)}
                className="text-xs font-semibold text-[#0F7B4F] hover:text-[#0B613E] whitespace-nowrap cursor-pointer"
              >
                Hỏi trợ lý AI →
              </button>
            </div>

            {urgentTopItems.length === 0 && !topOverstockItem && missingCostCount === 0 ? (
              <div className="rounded-[10px] bg-[#F5FAF7] border border-[#D4E6DC] p-4 flex items-start gap-2.5">
                <CheckCircle2
                  className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                  strokeWidth={1.9}
                  aria-hidden="true"
                />
                <div className="space-y-0.5 text-xs sm:text-[13px] text-[#526058]">
                  <p className="font-semibold text-[#111C16]">
                    Kho hàng đang ổn định
                  </p>
                  <p>
                    Chưa có mặt hàng sắp hết hoặc tồn cao cần xử lý gấp hôm nay.
                  </p>
                </div>
              </div>
            ) : (
              <div className="divide-y divide-[#EEF1EF] border-t border-[#EEF1EF]">
                {urgentTopItems.map((item) => {
                  const isCritical = item.urgent || item.days_of_cover <= 2;
                  return (
                    <Link
                      key={item.sku}
                      to={isExpired ? "/app/products?status=low" : "/app/orders"}
                      onClick={() => {
                        if (!isExpired) {
                          setPreselectedSkus((prev) =>
                            prev.includes(item.sku) ? prev : [...prev, item.sku]
                          );
                        }
                      }}
                      className="group flex items-center justify-between gap-3 py-3 -mx-2 px-2 rounded-[9px] hover:bg-[#F6F7F6] transition-colors"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="w-9 h-9 rounded-[9px] bg-[#FEF2F2] border border-[#FECACA]/70 text-[#C0362C] inline-flex items-center justify-center shrink-0">
                          <Package className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                        </span>
                        <div className="min-w-0 space-y-0.5">
                          <p className="text-sm font-semibold text-[#111C16] truncate">
                            {item.product_name}
                          </p>
                          <p className="text-xs tnum">
                            <span
                              className={`font-medium ${
                                isCritical ? "text-[#C0362C]" : "text-[#B45309]"
                              }`}
                            >
                              {item.days_of_cover <= 3
                                ? `Dự kiến hết hàng sau ${formatNumber(item.days_of_cover)} ngày`
                                : "Sắp hết hàng"}
                            </span>
                            {item.order_qty > 0 && (
                              <span className="text-[#6E7B73]">
                                {" "}· Gợi ý nhập {item.order_qty} {item.unit}
                              </span>
                            )}
                          </p>
                        </div>
                      </div>
                      <span className="text-xs sm:text-[13px] font-semibold text-[#0F7B4F] group-hover:text-[#0B613E] whitespace-nowrap shrink-0">
                        {isExpired ? "Xem →" : "Nhập thêm →"}
                      </span>
                    </Link>
                  );
                })}

                {topOverstockItem && (
                  <Link
                    to={`/app/products?status=overstock&q=${encodeURIComponent(topOverstockItem.product_name)}`}
                    className="group flex items-center justify-between gap-3 py-3 -mx-2 px-2 rounded-[9px] hover:bg-[#F6F7F6] transition-colors"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="w-9 h-9 rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] inline-flex items-center justify-center shrink-0">
                        <Wallet className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                      </span>
                      <div className="min-w-0 space-y-0.5">
                        <p className="text-sm font-semibold text-[#111C16] truncate">
                          {topOverstockItem.product_name}
                        </p>
                        <p className="text-xs text-[#B45309] font-medium tnum">
                          {topOverstockItem.days_of_cover >= 60
                            ? "Còn đủ bán hơn 60 ngày"
                            : `Còn đủ bán ~${formatNumber(topOverstockItem.days_of_cover)} ngày`}
                          <span className="text-[#6E7B73] font-normal">
                            {" "}· Vốn tồn {formatCompactVnd(topOverstockItem.capital_vnd)}
                          </span>
                        </p>
                      </div>
                    </div>
                    <span className="text-xs sm:text-[13px] font-semibold text-[#0F7B4F] group-hover:text-[#0B613E] whitespace-nowrap shrink-0">
                      Xem cách xử lý →
                    </span>
                  </Link>
                )}

                {missingCostCount > 0 && (
                  <Link
                    to="/app/settings?section=kiotviet"
                    className="group flex items-center justify-between gap-3 py-3 -mx-2 px-2 rounded-[9px] hover:bg-[#FFFBF2] transition-colors"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="w-9 h-9 rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] inline-flex items-center justify-center shrink-0">
                        <AlertCircle className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                      </span>
                      <div className="min-w-0 space-y-0.5">
                        <p className="text-sm font-semibold text-[#111C16] tnum">
                          {missingCostCount} mặt hàng thiếu giá nhập
                        </p>
                        <p className="text-xs text-[#6E7B73]">
                          Bổ sung giá nhập để hệ thống tính chính xác số tiền cần chi
                        </p>
                      </div>
                    </div>
                    <span className="text-xs sm:text-[13px] font-semibold text-[#9A4A0B] whitespace-nowrap shrink-0">
                      Bổ sung →
                    </span>
                  </Link>
                )}
              </div>
            )}
          </section>

          {/* Row 4: Interactive Budget & Date-Range Purchase Recommendation Bar */}
          <section
            aria-label="Đề xuất nhập hàng theo ngân sách"
            className="rounded-[14px] bg-[#FFFFFF] border-2 border-[#C6DFD2] px-5 py-4 sm:px-6 sm:py-5 space-y-4"
          >
            {reorderItems.length > 0 || isCustomPreviewActive ? (
              <>
                <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
                  <div className="space-y-1 min-w-0">
                    <p className="text-xs sm:text-[13px] font-semibold text-[#0F7B4F]">
                      Đề xuất nhập hàng theo ngân sách ({selectedRangeDays} ngày)
                    </p>
                    <p className="text-2xl sm:text-[28px] font-bold tracking-[-0.015em] text-[#111C16] tnum leading-tight">
                      {customPreviewQuery.isFetching && isCustomPreviewActive
                        ? "Đang tính..."
                        : formatVnd(
                            isCustomPreviewActive && customPreviewQuery.data
                              ? customPreviewQuery.data.total_cost_vnd
                              : spendNeeded
                          )}
                    </p>
                    <p className="text-xs sm:text-[13px] text-[#526058] tnum">
                      {isCustomPreviewActive && customPreviewQuery.data
                        ? customPreviewQuery.data.item_count
                        : reorderCount}{" "}
                      mặt hàng cần nhập
                      {(() => {
                        const needRef =
                          isCustomPreviewActive &&
                          customPreviewQuery.data?.recommended_full_spend_vnd
                            ? customPreviewQuery.data.recommended_full_spend_vnd
                            : fullNeedVnd;
                        return needRef > effectiveCustomBudget && effectiveCustomBudget > 0
                          ? ` · Nhập đủ toàn bộ cần ${formatCompactVnd(needRef)}`
                          : "";
                      })()}
                    </p>
                  </div>

                  {isExpired ? (
                    <Link
                      to="/app/checkout"
                      className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors"
                    >
                      <Lock className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                      <span>Gia hạn để lên đơn nhập</span>
                      <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    </Link>
                  ) : (
                    <Link
                      to="/app/orders"
                      onClick={() => {
                        if (effectiveCustomBudget > 0) {
                          setDraftBudgetVnd(effectiveCustomBudget);
                        }
                        if (mappedRangeHorizon !== horizonDays) {
                          setHorizonDays(mappedRangeHorizon);
                        }
                      }}
                      className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors"
                    >
                      <ShoppingCart className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                      <span>Lên đơn nhập</span>
                      <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    </Link>
                  )}
                </div>

                {/* Inline editable budget + From/To date range controls */}
                {!isExpired && (
                  <div className="pt-3 border-t border-[#E6EFEA] grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
                    <div className="md:col-span-5 space-y-1">
                      <label
                        htmlFor="home-custom-budget"
                        className="block text-[11px] font-semibold text-[#526058]"
                      >
                        Số tiền ngân sách bạn muốn chi (VNĐ)
                      </label>
                      <div className="flex items-center gap-2">
                        <div className="relative flex-1">
                          <input
                            id="home-custom-budget"
                            type="text"
                            inputMode="numeric"
                            value={budgetInputText}
                            onChange={(e) => {
                              const num = parseBudgetDigits(e.target.value);
                              setBudgetEdited(true);
                              setBudgetInputText(num > 0 ? formatBudgetDigits(num) : "");
                            }}
                            placeholder="Nhập số tiền, vd 5.000.000"
                            className="w-full min-h-[38px] pl-3 pr-8 rounded-[8px] border border-[#CFDAD4] bg-[#FFFFFF] text-sm font-semibold text-[#111C16] tnum focus:outline-none focus:border-[#0F7B4F]"
                          />
                          <span className="absolute right-2.5 top-1/2 -translate-y-1/2 text-xs font-semibold text-[#6E7B73]">
                            đ
                          </span>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {[3_000_000, 5_000_000, 10_000_000].map((quickBudget) => (
                            <button
                              key={quickBudget}
                              type="button"
                              onClick={() => {
                                setBudgetEdited(true);
                                setBudgetInputText(formatBudgetDigits(quickBudget));
                              }}
                              className={`px-2 py-1.5 rounded-[7px] border text-[11px] font-semibold transition-colors cursor-pointer tnum ${
                                effectiveCustomBudget === quickBudget
                                  ? "bg-[#0F7B4F] border-[#0F7B4F] text-[#FFFFFF]"
                                  : "bg-[#F5FAF7] border-[#D4E6DC] text-[#0F7B4F] hover:bg-[#E7F4EC]"
                              }`}
                            >
                              {formatCompactVnd(quickBudget)}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>

                    <div className="md:col-span-7 grid grid-cols-2 gap-2.5">
                      <div className="space-y-1">
                        <label
                          htmlFor="home-plan-from"
                          className="block text-[11px] font-semibold text-[#526058]"
                        >
                          Từ ngày
                        </label>
                        <input
                          id="home-plan-from"
                          type="date"
                          value={planFromDate}
                          onChange={(e) => {
                            const val = e.target.value;
                            setPlanFromDate(val);
                            if (val && planToDate && val >= planToDate) {
                              const d = new Date(`${val}T00:00:00Z`);
                              d.setUTCDate(d.getUTCDate() + 7);
                              setPlanToDate(d.toISOString().slice(0, 10));
                            }
                          }}
                          className="w-full min-h-[38px] px-2.5 rounded-[8px] border border-[#CFDAD4] bg-[#FFFFFF] text-xs sm:text-sm font-medium text-[#111C16] tnum focus:outline-none focus:border-[#0F7B4F]"
                        />
                      </div>
                      <div className="space-y-1">
                        <label
                          htmlFor="home-plan-to"
                          className="block text-[11px] font-semibold text-[#526058]"
                        >
                          Đến ngày
                        </label>
                        <input
                          id="home-plan-to"
                          type="date"
                          min={planFromDate}
                          value={planToDate}
                          onChange={(e) => setPlanToDate(e.target.value)}
                          className="w-full min-h-[38px] px-2.5 rounded-[8px] border border-[#CFDAD4] bg-[#FFFFFF] text-xs sm:text-sm font-medium text-[#111C16] tnum focus:outline-none focus:border-[#0F7B4F]"
                        />
                      </div>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="space-y-1 min-w-0">
                  <p className="text-xs sm:text-[13px] font-medium text-[#526058]">
                    {getHeroBannerLabel(horizonDays)}
                  </p>
                  <p className="text-lg font-semibold text-[#111C16]">
                    Kho hiện ổn định, chưa có mặt hàng cần nhập gấp
                  </p>
                </div>
                <Link
                  to="/app/orders"
                  className="min-h-[44px] px-5 rounded-[10px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors"
                >
                  <span>Mở trang nhập hàng</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                </Link>
              </>
            )}
          </section>

          {/* Short-History Learning Card (< 14 days): placed AFTER immediately-working restock/capital cards */}
          {isLearningShortHistory && (
            <section
              aria-label="Hệ thống đang học dữ liệu bán hàng"
              className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-5 sm:p-6 space-y-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1 max-w-[640px]">
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-[11px] font-semibold tnum">
                    Hệ thống đang học dữ liệu · {observedSalesDays}/14 ngày
                  </span>
                  <h2 className="text-base sm:text-[17px] font-semibold text-[#111C16] pt-1">
                    Cần thêm {remainingLearningDays} ngày hóa đơn để bật biểu đồ dự báo xu hướng
                  </h2>
                  <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                    Hiện cửa hàng mới có {observedSalesDays} ngày lịch sử bán hàng nên hệ thống tạm ẩn
                    biểu đồ so sánh doanh thu để tránh số liệu chưa ổn định. Trong lúc tích lũy đủ 14
                    ngày (hoặc tải thêm hóa đơn 1–3 tháng trước), các tính năng sau đã hoạt động ngay:
                  </p>
                </div>
                <Link
                  to="/app/settings?section=kiotviet"
                  className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-[13px] font-semibold inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 transition-colors"
                >
                  <span>Tải thêm lịch sử bán hàng</span>
                  <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                </Link>
              </div>

              <div className="space-y-1.5">
                <div className="h-2 w-full rounded-full bg-[#EEF2EF] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#0F7B4F] transition-all duration-300"
                    style={{ width: `${learningProgressPct}%` }}
                  />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-[#6E7B73] tnum">
                  <span>Đã ghi nhận {observedSalesDays} ngày có hóa đơn</span>
                  <span>Mục tiêu tối thiểu: 14 ngày</span>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-1">
                {[
                  "Tồn kho thực tế & cảnh báo hàng sắp hết ngay hôm nay",
                  "Chia ngân sách nhập hàng vừa khít số vốn bạn có",
                  "Xuất tệp Excel / PDF & sao chép đơn đặt hàng gửi Zalo",
                ].map((readyItem) => (
                  <div
                    key={readyItem}
                    className="rounded-[10px] bg-[#F7FAF8] border border-[#DCECE3] px-3 py-2.5 flex items-start gap-2 text-xs text-[#1F3A2C]"
                  >
                    <CheckCircle2
                      className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0 mt-0.5"
                      strokeWidth={2}
                      aria-hidden="true"
                    />
                    <span>{readyItem}</span>
                  </div>
                ))}
              </div>

              <div className="pt-2 border-t border-[#EEF1EF] flex flex-wrap items-center justify-between gap-2 text-xs text-[#6E7B73]">
                <span>
                  Ước tính nhanh hiện tại ({horizonDays} ngày):{" "}
                  <strong className="font-semibold text-[#111C16] tnum">
                    {formatVnd(projectedRevenueVnd)}
                  </strong>
                </span>
                <button
                  type="button"
                  onClick={() => setMethodModalOpen(true)}
                  className="font-semibold text-[#0F7B4F] hover:underline cursor-pointer"
                >
                  Xem chi tiết phạm vi dữ liệu
                </button>
              </div>
            </section>
          )}

          {/* Row 5: Progressive Disclosure — 30-Day Usage Impact Details */}
          {impactQuery.data && (
            <div className="space-y-3">
              <button
                type="button"
                aria-expanded={impactExpanded}
                onClick={() => setImpactExpanded((prev) => !prev)}
                className="w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FAFBF9] px-4 py-3 flex items-center justify-between gap-2 text-xs sm:text-[13px] font-medium text-[#526058] hover:text-[#111C16] transition-colors cursor-pointer"
              >
                <span>Xem chi tiết hiệu quả sử dụng 30 ngày qua</span>
                {impactExpanded ? (
                  <ChevronUp className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                ) : (
                  <ChevronDown className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                )}
              </button>
              {impactExpanded && <ImpactReportCard impact={impactQuery.data} />}
            </div>
          )}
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
