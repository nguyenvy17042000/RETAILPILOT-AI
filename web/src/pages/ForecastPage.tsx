import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  ArrowUpRight,
  Calendar,
  Check,
  ChevronDown,
  ChevronUp,
  Info,
  Lock,
  Package,
  Shield,
  Store,
  TrendingDown,
  TrendingUp,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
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
import { NoDatasetCard } from "../components/NoDatasetCard";
import { ForecastSkeleton } from "../components/PageSkeleton";
import { Select } from "../components/Select";
import { apiRequest, formatCompactVnd, formatVnd, type ForecastOut } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { useWorkspace } from "../lib/workspace";

export type { ForecastOut };

export type ForecastRiskLevel = "conservative" | "expected" | "optimistic";

export interface ForecastChartPointOut {
  label: string;
  revenue_vnd: number;
  kind: "actual" | "forecast";
}

export interface ForecastFastMoverOut {
  sku: string;
  product_name: string;
  unit: string;
  projected_qty: number;
  projected_revenue_vnd: number;
  reason: string;
}

export interface ForecastSlowingItemOut {
  sku: string;
  product_name: string;
  unit: string;
  opening_stock: number;
  days_of_cover: number;
  capital_vnd: number;
}

export interface ForecastModelBreakdownOut {
  model_name: string;
  sku_count: number;
}

export interface ForecastReliabilityOut {
  complete_months: number;
  method_label: string;
  note: string;
  short_history_fallback: boolean;
  analyzed_sku_count?: number;
  ml_sku_count?: number;
  fallback_sku_count?: number;
  data_source_label?: string;
  date_min?: string | null;
  date_max?: string | null;
  updated_at?: string | null;
  model_breakdown?: ForecastModelBreakdownOut[];
}

export interface ForecastScenarioSummaryOut {
  risk_level: ForecastRiskLevel;
  label: string;
  description: string;
  projected_revenue_vnd: number;
}

export interface ForecastDemandItemOut {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  status: "low" | "overstock" | "healthy";
  projected_qty: number;
  projected_revenue_vnd: number;
  opening_stock: number;
  incoming_stock: number;
  days_of_cover: number;
  shortage_without_incoming: number;
  shortage_with_incoming: number;
  is_negative_margin?: boolean;
  suggested_order_qty?: number;
  pack_size?: number;
  minimum_order_qty?: number;
  selected_model?: string;
  reason?: string;
}

export interface ForecastInsightOut {
  tone: "positive" | "neutral" | "warning" | "danger";
  title: string;
  detail: string;
}

type DemandSortKey = "revenue_desc" | "shortage_desc" | "qty_desc";

function formatQty(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Math.abs(value - Math.round(value)) < 1e-6) {
    return Math.round(value)
      .toString()
      .replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }
  return value.toFixed(1).replace(".", ",");
}

function formatMillionsFull(value: number): string {
  if (!Number.isFinite(value)) {
    return "0đ";
  }
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) {
    return `${(value / 1_000_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")} tỷ`;
  }
  if (abs >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")} triệu`;
  }
  if (abs >= 1_000) {
    return `${Math.round(value / 1_000)} nghìn`;
  }
  return formatVnd(value);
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

function formatSyncTimeLabel(iso: string | null | undefined): string | null {
  if (!iso) {
    return null;
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return null;
  }
  const now = new Date();
  const sameDay =
    dt.getFullYear() === now.getFullYear() &&
    dt.getMonth() === now.getMonth() &&
    dt.getDate() === now.getDate();
  const hhmm = new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(dt);
  if (sameDay) {
    return `Cập nhật lúc ${hhmm}`;
  }
  const ddmm = new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
  }).format(dt);
  return `Cập nhật ${ddmm} ${hhmm}`;
}

function formatDateVi(iso: string | null | undefined): string | null {
  if (!iso) {
    return null;
  }
  const raw = iso.slice(0, 10);
  const parts = raw.split("-");
  if (parts.length !== 3) {
    return iso;
  }
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

interface RevenueScopePopoverProps {
  horizonDays: number;
  potentialRevenueVnd: number;
  stockOnlyVnd: number;
  withIncomingVnd: number;
}

function RevenueScopePopover({
  horizonDays,
  potentialRevenueVnd,
  stockOnlyVnd,
  withIncomingVnd,
}: RevenueScopePopoverProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative inline-flex items-center">
      <button
        type="button"
        aria-label="Phân biệt doanh thu dự báo và doanh thu đạt được từ tồn hiện có"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="w-5 h-5 rounded-full text-[#6E7B73] hover:text-[#0F7B4F] hover:bg-[#EBF4EF] inline-flex items-center justify-center transition-colors cursor-pointer"
      >
        <Info className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Phạm vi doanh thu dự báo"
          className="absolute left-0 top-full mt-2 z-40 w-[300px] sm:w-[330px] rounded-[12px] bg-[#FFFFFF] border border-[#D6DDD8] shadow-[0_12px_32px_rgba(17,28,22,0.14)] p-4 text-left space-y-2.5"
        >
          <div className="flex items-start justify-between gap-2">
            <p className="text-xs font-semibold text-[#111C16]">
              Doanh thu tiềm năng vs khả năng đáp ứng
            </p>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Đóng giải thích doanh thu"
              className="text-[#6E7B73] hover:text-[#111C16] cursor-pointer"
            >
              <X className="w-3.5 h-3.5" strokeWidth={1.7} />
            </button>
          </div>
          <p className="text-xs text-[#526058] leading-relaxed">
            <strong>{formatMillionsFull(potentialRevenueVnd)}</strong> là doanh thu tiềm năng nếu
            cửa hàng có đủ hàng đáp ứng toàn bộ nhu cầu bán trong {horizonDays} ngày tới.
          </p>
          <dl className="pt-2 border-t border-[#E3E7E4] space-y-1.5 text-xs tnum">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#526058]">Nhu cầu tiềm năng (đủ hàng)</dt>
              <dd className="font-semibold text-[#0F7B4F]">{formatVnd(potentialRevenueVnd)}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#526058]">Nếu chỉ bán tồn hiện tại</dt>
              <dd className="font-semibold text-[#111C16]">{formatVnd(stockOnlyVnd)}</dd>
            </div>
            {withIncomingVnd > stockOnlyVnd && (
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[#526058]">Nếu nhận kịp hàng chờ nhập</dt>
                <dd className="font-semibold text-[#111C16]">{formatVnd(withIncomingVnd)}</dd>
              </div>
            )}
          </dl>
        </div>
      )}
    </div>
  );
}

const INSIGHT_DOT: Record<ForecastInsightOut["tone"], string> = {
  positive: "bg-[#0F7B4F]",
  neutral: "bg-[#526058]",
  warning: "bg-[#D97706]",
  danger: "bg-[#C0362C]",
};

export function ForecastPage() {
  const { store } = useAuth();
  const {
    horizonDays,
    preselectedSkus,
    setPreselectedSkus,
    setDraftOverrides,
  } = useWorkspace();
  const notify = useNotify();

  const [riskLevel, setRiskLevel] = useState<ForecastRiskLevel>("expected");
  const [methodOpen, setMethodOpen] = useState(false);
  const [assumeIncomingReceived, setAssumeIncomingReceived] = useState(true);
  const [demandSort, setDemandSort] = useState<DemandSortKey>("revenue_desc");
  const [showAllDemandRows, setShowAllDemandRows] = useState(false);

  const hasDataset = store ? store.active_upload_id !== null : true;

  const forecastQuery = useQuery<ForecastOut>({
    queryKey: ["forecast", horizonDays, riskLevel],
    queryFn: () =>
      apiRequest<ForecastOut>(
        `/api/v1/forecast?horizon_days=${horizonDays}&risk_level=${riskLevel}`,
        { method: "GET" }
      ),
    enabled: hasDataset,
    placeholderData: keepPreviousData,
  });

  const data = forecastQuery.data;

  // Derived delta & explicit comparison baseline (P0 #1)
  const { deltaPct, baselineLabel } = useMemo(() => {
    if (!data) {
      return { deltaPct: null as number | null, baselineLabel: "" };
    }
    if (typeof data.comparison_delta_pct === "number" && data.comparison_baseline_label) {
      return {
        deltaPct: data.comparison_delta_pct,
        baselineLabel: data.comparison_baseline_label,
      };
    }
    const recentActual = [...data.chart_points].reverse().find((pt) => pt.kind !== "forecast");
    if (recentActual && recentActual.revenue_vnd > 0) {
      const pct =
        Math.round(
          ((data.projected_revenue_vnd - recentActual.revenue_vnd) / recentActual.revenue_vnd) *
            1000
        ) / 10;
      return {
        deltaPct: pct,
        baselineLabel: `so với ${recentActual.label.toLowerCase()}`,
      };
    }
    return { deltaPct: null, baselineLabel: "" };
  }, [data]);

  const demandItems = useMemo<ForecastDemandItemOut[]>(() => {
    if (!data) {
      return [];
    }
    if (data.demand_items && data.demand_items.length > 0) {
      return data.demand_items;
    }
    // Graceful fallback for minimal mock responses
    return data.fast_movers.map((fm) => ({
      sku: fm.sku,
      product_name: fm.product_name,
      unit: fm.unit,
      supplier: "",
      status: "healthy",
      projected_qty: fm.projected_qty,
      projected_revenue_vnd: fm.projected_revenue_vnd,
      opening_stock: 0,
      incoming_stock: 0,
      days_of_cover: 0,
      shortage_without_incoming: fm.projected_qty,
      shortage_with_incoming: fm.projected_qty,
      is_negative_margin: false,
      suggested_order_qty: Math.max(1, Math.round(fm.projected_qty)),
      pack_size: 1,
      minimum_order_qty: 1,
      reason: fm.reason,
    }));
  }, [data]);

  const sortedDemandItems = useMemo(() => {
    const list = [...demandItems];
    list.sort((a, b) => {
      if (demandSort === "shortage_desc") {
        const sA = assumeIncomingReceived
          ? a.shortage_with_incoming
          : a.shortage_without_incoming;
        const sB = assumeIncomingReceived
          ? b.shortage_with_incoming
          : b.shortage_without_incoming;
        return sB - sA || b.projected_revenue_vnd - a.projected_revenue_vnd;
      }
      if (demandSort === "qty_desc") {
        return b.projected_qty - a.projected_qty || b.projected_revenue_vnd - a.projected_revenue_vnd;
      }
      return b.projected_revenue_vnd - a.projected_revenue_vnd || b.projected_qty - a.projected_qty;
    });
    return list;
  }, [demandItems, demandSort, assumeIncomingReceived]);

  const visibleDemandItems = useMemo(
    () => (showAllDemandRows ? sortedDemandItems : sortedDemandItems.slice(0, 8)),
    [sortedDemandItems, showAllDemandRows]
  );

  // Top 6 products for Coverage Visualization (prioritize shortage / incoming / high-demand mix)
  const coverageVisualItems = useMemo(() => {
    const active = demandItems.filter((it) => it.projected_qty > 0);
    const shortageOrIncoming = active.filter(
      (it) => it.shortage_without_incoming > 0 || it.incoming_stock > 0
    );
    const sufficientTop = active.filter(
      (it) => it.shortage_without_incoming <= 0 && it.incoming_stock === 0
    );
    const combined = [...shortageOrIncoming.slice(0, 4), ...sufficientTop.slice(0, 2)];
    if (combined.length < 5) {
      for (const it of active) {
        if (!combined.some((c) => c.sku === it.sku)) {
          combined.push(it);
        }
        if (combined.length >= 5) {
          break;
        }
      }
    }
    return combined.slice(0, 6);
  }, [demandItems]);

  const chartTakeaway = useMemo(() => {
    if (deltaPct === null || !baselineLabel) {
      return "Biểu đồ đối chiếu doanh thu ước tính cùng khung ngày dự báo.";
    }
    const absStr = Math.abs(deltaPct).toFixed(1).replace(".", ",");
    if (Math.abs(deltaPct) <= 3.0) {
      return `Nhu cầu dự báo tương đối ổn định (${deltaPct >= 0 ? "tăng" : "giảm"} khoảng ${absStr}% ${baselineLabel}).`;
    }
    if (deltaPct > 3.0) {
      return `Nhu cầu dự báo tăng khoảng ${absStr}% ${baselineLabel}.`;
    }
    return `Nhu cầu dự báo giảm khoảng ${absStr}% ${baselineLabel}.`;
  }, [deltaPct, baselineLabel]);

  const handleQuickAddItem = (item: ForecastDemandItemOut) => {
    if (item.is_negative_margin) {
      notify.warning(
        "Không thể thêm mặt hàng bán lỗ",
        `${item.product_name} đang có giá nhập cao hơn hoặc bằng giá bán.`
      );
      return;
    }
    if (item.status === "overstock") {
      notify.warning(
        "Mặt hàng đang tồn nhiều",
        `${item.product_name} đang đủ bán dài ngày — kiểm tra trong mục Hàng hóa trước khi nhập thêm.`,
        { action: { label: "Mở Hàng hóa", to: "/app/products?status=overstock" } }
      );
      return;
    }

    const minQty = Math.max(1, item.pack_size || 1, item.minimum_order_qty || 1);
    const targetQty =
      item.suggested_order_qty && item.suggested_order_qty >= minQty
        ? item.suggested_order_qty
        : Math.max(minQty, Math.ceil(item.shortage_with_incoming || item.projected_qty || 1));

    setPreselectedSkus((prev) => (prev.includes(item.sku) ? prev : [...prev, item.sku]));
    setDraftOverrides((prev) =>
      prev[item.sku] !== undefined ? prev : { ...prev, [item.sku]: targetQty }
    );
    notify.success(
      `Đã thêm ${item.product_name} (${targetQty} ${item.unit}) vào đơn nhập`,
      "Số lượng cuối cùng sẽ được cân đối theo ngân sách ở trang Nhập hàng.",
      {
        action: { label: "Mở trang Nhập hàng", to: "/app/orders" },
        dedupeKey: `forecast-add-${item.sku}`,
      }
    );
  };

  const analyzedSkuCount = data?.analyzed_sku_count ?? demandItems.length;
  const completeMonths = data?.reliability.complete_months ?? 0;
  const updatedTimeLabel = formatSyncTimeLabel(data?.reliability.updated_at);
  const dateRangeLabel =
    data?.reliability.date_min && data?.reliability.date_max
      ? `${formatDateVi(data.reliability.date_min)} – ${formatDateVi(data.reliability.date_max)}`
      : null;

  return (
    <div className="space-y-5">
      {/* Workspace Header + Labeled Horizon Switcher */}
      <section className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
        <div className="space-y-0.5">
          <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.01em] text-[#111C16] leading-tight">
            Dự báo bán hàng
          </h1>
          <p className="text-sm text-[#526058]">
            Dự báo nhu cầu khách mua, đối chiếu tồn kho và chuẩn bị hàng hóa cho kỳ tiếp theo
          </p>
        </div>
        {hasDataset && (
          <div className="flex items-center gap-2.5 shrink-0">
            <span className="text-xs font-medium text-[#6E7B73] whitespace-nowrap hidden sm:inline">
              Khung dự báo
            </span>
            <HorizonSwitcher variant="light" />
          </div>
        )}
      </section>

      {!hasDataset ? (
        <NoDatasetCard
          title="Chưa có dữ liệu để dự báo bán hàng"
          description="Kết nối KiotViet hoặc tải tệp Excel / CSV bán hàng để RetailPilot AI dự báo nhu cầu 7, 14, 30 ngày tới và phân tích mức đáp ứng tồn kho."
        />
      ) : forecastQuery.isLoading && !data ? (
        <ForecastSkeleton />
      ) : forecastQuery.isError && !data ? (
        <AlertBanner
          tone="error"
          title="Chưa tải được dữ liệu dự báo bán hàng"
          description="Vui lòng thử lại sau giây lát."
          action={
            <button
              type="button"
              onClick={() => void forecastQuery.refetch()}
              className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-medium cursor-pointer shrink-0"
            >
              Thử lại
            </button>
          }
        />
      ) : data ? (
        <>
          {/* P0: Data Reliability & Explainable Method Strip AT THE TOP (Wireframe #4 & #9) */}
          <section
            aria-label="Nguồn dữ liệu và phương pháp dự báo"
            className="rounded-[12px] bg-[#F5FAF7] border border-[#C6DFD2] overflow-hidden"
          >
            <div className="px-4 sm:px-5 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
              <div className="flex items-start sm:items-center gap-2.5 text-xs sm:text-[13px] text-[#111C16]">
                <Store
                  className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5 sm:mt-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                  <strong className="font-semibold">
                    {data.reliability.data_source_label || "Dự báo từ dữ liệu KiotViet"}
                  </strong>
                  <span className="text-[#0F7B4F]/40" aria-hidden="true">
                    ·
                  </span>
                  <span className="text-[#111C16] tnum">
                    {completeMonths > 0
                      ? `${completeMonths} tháng dữ liệu đầy đủ`
                      : "Ước tính nhanh từ dữ liệu ngắn ngày"}
                  </span>
                  {updatedTimeLabel && (
                    <>
                      <span className="text-[#0F7B4F]/40" aria-hidden="true">
                        ·
                      </span>
                      <span className="text-[#526058] tnum">{updatedTimeLabel}</span>
                    </>
                  )}
                </div>
              </div>

              <button
                type="button"
                aria-expanded={methodOpen}
                aria-controls="forecast-method-details"
                onClick={() => setMethodOpen((prev) => !prev)}
                className="inline-flex items-center gap-1.5 text-xs sm:text-[13px] font-semibold text-[#0F7B4F] hover:text-[#0B613E] transition-colors cursor-pointer whitespace-nowrap self-start sm:self-auto"
              >
                <span>{methodOpen ? "Thu gọn phương pháp" : "Xem cách hệ thống dự báo"}</span>
                {methodOpen ? (
                  <ChevronUp className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                ) : (
                  <ChevronDown className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                )}
              </button>
            </div>

            {methodOpen && (
              <div
                id="forecast-method-details"
                className="px-4 sm:px-5 pb-4 pt-3.5 bg-[#FFFFFF] border-t border-[#D4E6DC] space-y-3.5 text-xs sm:text-[13px]"
              >
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-0.5">
                    <span className="block text-[11px] font-medium text-[#6E7B73]">Nguồn dữ liệu</span>
                    <span className="block font-semibold text-[#111C16]">
                      {data.reliability.data_source_label || "Lịch sử hóa đơn KiotViet"}
                    </span>
                    {dateRangeLabel && (
                      <span className="block text-[11px] text-[#526058] tnum">{dateRangeLabel}</span>
                    )}
                  </div>

                  <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-0.5">
                    <span className="block text-[11px] font-medium text-[#6E7B73]">Phương pháp</span>
                    <span className="block font-semibold text-[#111C16]">
                      {data.reliability.method_label}
                    </span>
                    <span className="block text-[11px] text-[#526058] tnum">
                      {completeMonths} tháng hóa đơn đầy đủ
                    </span>
                  </div>

                  <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-0.5">
                    <span className="block text-[11px] font-medium text-[#6E7B73]">
                      Cách tính cho từng mặt hàng
                    </span>
                    <span className="block font-semibold text-[#111C16] tnum">
                      {data.reliability.ml_sku_count ?? 0}/{analyzedSkuCount} mặt hàng dùng dự báo thông minh
                    </span>
                    <span className="block text-[11px] text-[#526058] tnum">
                      {(data.reliability.fallback_sku_count ?? 0) > 0
                        ? `${data.reliability.fallback_sku_count} mặt hàng tính theo mức bán trung bình gần đây`
                        : "Tất cả mặt hàng đều đủ dữ liệu dự báo thông minh"}
                    </span>
                  </div>

                  <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] p-3 space-y-0.5">
                    <span className="block text-[11px] font-medium text-[#6E7B73]">
                      Lưu ý về độ chính xác
                    </span>
                    <span className="block text-xs text-[#526058] leading-snug">
                      Càng nhiều tháng hóa đơn giúp dự báo sát thực tế hơn, nhưng sức mua vẫn có
                      thể chênh lệch khi thị trường biến động đột xuất.
                    </span>
                  </div>
                </div>

                <p className="text-xs text-[#526058] leading-relaxed">{data.reliability.note}</p>

                {data.reliability.model_breakdown && data.reliability.model_breakdown.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <span className="text-[11px] font-semibold text-[#526058]">
                      Cách tính đang áp dụng cho các mặt hàng:
                    </span>
                    {data.reliability.model_breakdown.map((entry) => (
                      <span
                        key={entry.model_name}
                        className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-[6px] bg-[#F1F3F1] border border-[#E3E7E4] text-[11px] font-medium text-[#111C16] tnum"
                      >
                        <span>{entry.model_name}</span>
                        <span className="text-[#526058]">({entry.sku_count} mã)</span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 3 Business-Meaningful KPI Cards (Wireframe #1 & #9) */}
          <section
            aria-label="Chỉ số tổng quan dự báo"
            className="grid grid-cols-1 sm:grid-cols-3 gap-3.5"
          >
            {/* KPI 1: Rounded Demand Revenue + Explicit Comparison Baseline + Potential vs Achievable Popover */}
            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 sm:p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                  <TrendingUp className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                  <span>Doanh thu dự báo</span>
                  <RevenueScopePopover
                    horizonDays={horizonDays}
                    potentialRevenueVnd={data.projected_revenue_vnd}
                    stockOnlyVnd={
                      data.achievable_revenue_stock_only_vnd ?? data.projected_revenue_vnd
                    }
                    withIncomingVnd={
                      data.achievable_revenue_with_incoming_vnd ?? data.projected_revenue_vnd
                    }
                  />
                </span>
                <span className="text-[11px] text-[#6E7B73] tnum">Trong {horizonDays} ngày tới</span>
              </div>

              <p
                className="text-2xl sm:text-[28px] font-bold text-[#0F7B4F] tnum leading-tight"
                title={formatVnd(data.projected_revenue_vnd)}
              >
                {formatMillionsFull(data.projected_revenue_vnd)}
              </p>

              <div className="space-y-0.5">
                {deltaPct !== null && (
                  <p
                    className={`inline-flex items-center gap-1 text-xs font-semibold tnum ${
                      deltaPct >= 0 ? "text-[#0F7B4F]" : "text-[#B45309]"
                    }`}
                  >
                    {deltaPct >= 0 ? (
                      <TrendingUp className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} />
                    ) : (
                      <TrendingDown className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} />
                    )}
                    <span>
                      {deltaPct >= 0 ? "Tăng" : "Giảm"} khoảng{" "}
                      {Math.abs(deltaPct).toFixed(1).replace(".", ",")}%
                    </span>
                  </p>
                )}
                {baselineLabel && (
                  <p className="text-[11px] text-[#6E7B73] leading-snug">{baselineLabel}</p>
                )}
              </div>
            </div>

            {/* KPI 2: Forecasted SKUs Count (replaces meaningless mixed-unit sum) */}
            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 sm:p-5 space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                <Package className="w-4 h-4 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                <span>Mặt hàng đang dự báo</span>
              </div>
              <p className="text-2xl sm:text-[28px] font-bold text-[#111C16] tnum leading-tight">
                {analyzedSkuCount}{" "}
                <span className="text-base font-medium text-[#526058]">mặt hàng</span>
              </p>
              <p className="text-xs text-[#6E7B73]">Sản phẩm đủ dữ liệu phân tích</p>
            </div>

            {/* KPI 3: Complete Historical Months Used */}
            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 sm:p-5 space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                <Calendar className="w-4 h-4 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                <span>Lịch sử dùng để dự báo</span>
              </div>
              <p className="text-2xl sm:text-[28px] font-bold text-[#111C16] tnum leading-tight">
                {completeMonths > 0 ? (
                  <>
                    {completeMonths}{" "}
                    <span className="text-base font-medium text-[#526058]">tháng</span>
                  </>
                ) : (
                  <span className="text-xl">Dữ liệu ngắn ngày</span>
                )}
              </p>
              <p className="text-xs text-[#6E7B73]">
                {completeMonths > 0
                  ? "Các tháng có hóa đơn đầy đủ"
                  : "Ước tính từ tốc độ bán thực tế gần nhất"}
              </p>
            </div>
          </section>

          {/* P2: 3 Real Engine Demand Scenarios (Wireframe #8) */}
          {data.scenarios && data.scenarios.length > 0 && (
            <section
              aria-label="Kịch bản nhu cầu bán hàng"
              className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-4 sm:p-5 space-y-3"
            >
              <div className="flex flex-col sm:flex-row sm:items-baseline sm:justify-between gap-1">
                <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
                  Kịch bản nhu cầu bán hàng
                </h2>
                <p className="text-xs text-[#6E7B73]">
                  Xem các mức nhu cầu dự kiến trước khi lập kế hoạch ngân sách nhập hàng
                </p>
              </div>

              <div
                role="group"
                aria-label="Chọn kịch bản nhu cầu"
                className="grid grid-cols-1 sm:grid-cols-3 gap-2.5"
              >
                {data.scenarios.map((scen) => {
                  const active = riskLevel === scen.risk_level;
                  const Icon =
                    scen.risk_level === "conservative"
                      ? Shield
                      : scen.risk_level === "optimistic"
                        ? ArrowUpRight
                        : TrendingUp;
                  return (
                    <button
                      key={scen.risk_level}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setRiskLevel(scen.risk_level)}
                      className={`p-3.5 rounded-[10px] text-left transition-colors cursor-pointer space-y-1 ${
                        active
                          ? "bg-[#EBF4EF] border border-[#0F7B4F] ring-1 ring-[#0F7B4F]/15"
                          : "bg-[#FFFFFF] border border-[#E3E7E4] hover:border-[#B7C9BE] hover:bg-[#FAFBF9]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#111C16]">
                          <Icon
                            className={`w-3.5 h-3.5 ${
                              active ? "text-[#0F7B4F]" : "text-[#6E7B73]"
                            }`}
                            strokeWidth={1.8}
                            aria-hidden="true"
                          />
                          <span>{scen.label}</span>
                        </span>
                        {active && (
                          <span className="text-[11px] font-semibold text-[#0F7B4F]">Đang xem</span>
                        )}
                      </div>
                      <p
                        className={`text-lg font-bold tnum ${
                          active ? "text-[#0F7B4F]" : "text-[#111C16]"
                        }`}
                        title={formatVnd(scen.projected_revenue_vnd)}
                      >
                        {formatMillionsShort(scen.projected_revenue_vnd)}
                      </p>
                      <p className="text-xs text-[#526058] leading-snug">{scen.description}</p>
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {/* Focal 2-Column Row: Upgraded Comparison Bar Chart (Left) + Deterministic Insights (Right) */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
            {/* Left: Method A Upgraded Recharts BarChart with Direct Value Labels */}
            <section className="lg:col-span-7 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4">
              <div className="space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <h2 className="text-base font-semibold text-[#111C16]">
                      So sánh nhu cầu bán hàng
                    </h2>
                    <p className="text-xs text-[#526058] tnum">
                      Doanh thu ước tính cùng khung {horizonDays} ngày
                    </p>
                  </div>
                  <div className="flex items-center gap-3.5 text-xs font-medium text-[#526058]">
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className="w-2.5 h-2.5 rounded-[3px] bg-[#B8C4BE] inline-block"
                        aria-hidden="true"
                      />
                      <span>Lịch sử</span>
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className="w-2.5 h-2.5 rounded-[3px] bg-[#0F7B4F] inline-block"
                        aria-hidden="true"
                      />
                      <span>Dự báo</span>
                    </span>
                  </div>
                </div>

                {data.chart_points.length === 0 ? (
                  <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-6 text-center space-y-2">
                    <Package
                      className="w-5 h-5 text-[#6E7B73] mx-auto"
                      strokeWidth={1.5}
                      aria-hidden="true"
                    />
                    <p className="text-sm text-[#526058]">
                      Chưa đủ dữ liệu bán hàng để vẽ biểu đồ so sánh.
                    </p>
                  </div>
                ) : (
                  <div className="w-full h-[235px]" aria-label="Biểu đồ so sánh nhu cầu bán hàng">
                    <ResponsiveContainer width="100%" height={235}>
                      <BarChart
                        data={data.chart_points}
                        margin={{ top: 24, right: 12, left: 0, bottom: 4 }}
                      >
                        <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                        <XAxis
                          dataKey="label"
                          tickLine={false}
                          axisLine={{ stroke: "#E3E7E4" }}
                          tick={{ fill: "#526058", fontSize: 12 }}
                        />
                        <YAxis
                          tickLine={false}
                          axisLine={false}
                          width={72}
                          tick={{ fill: "#6E7B73", fontSize: 11 }}
                          tickFormatter={(val: number) => formatCompactVnd(Number(val))}
                        />
                        <Tooltip
                          cursor={{ fill: "#F6F7F6" }}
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
                          {data.chart_points.map((point) => (
                            <Cell
                              key={point.label}
                              fill={point.kind === "forecast" ? "#0F7B4F" : "#B8C4BE"}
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
                  </div>
                )}
              </div>

              <div className="pt-3 border-t border-[#EEF1EF] flex items-start gap-2 text-xs text-[#526058]">
                <Info className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0 mt-0.5" strokeWidth={1.7} />
                <span>{chartTakeaway}</span>
              </div>
            </section>

            {/* Right: Deterministic Forecast Insights (replaces duplicated overstock list) */}
            <section className="lg:col-span-5 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4">
              <div className="space-y-4">
                <div className="space-y-0.5">
                  <h2 className="text-base font-semibold text-[#111C16]">
                    Nhận định cho {horizonDays} ngày tới
                  </h2>
                  <p className="text-xs text-[#526058]">
                    Tổng hợp tự động từ kết quả dự báo, tồn kho và phiếu chờ nhập
                  </p>
                </div>

                {data.insights && data.insights.length > 0 ? (
                  <ul className="space-y-3.5">
                    {data.insights.map((insight, idx) => (
                      <li key={`${insight.title}-${idx}`} className="flex items-start gap-2.5">
                        <span
                          className={`w-2 h-2 rounded-full shrink-0 mt-1.5 ${
                            INSIGHT_DOT[insight.tone]
                          }`}
                          aria-hidden="true"
                        />
                        <div className="space-y-0.5 min-w-0">
                          <p className="text-sm font-semibold text-[#111C16] leading-snug">
                            {insight.title}
                          </p>
                          <p className="text-xs text-[#526058] leading-relaxed">{insight.detail}</p>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-[#526058]">
                    Chưa có nhận định bổ sung cho khung dự báo này.
                  </p>
                )}
              </div>

              <div className="pt-3 border-t border-[#EEF1EF] flex items-center justify-between gap-2 text-xs">
                <Link
                  to="/app/products"
                  className="font-semibold text-[#526058] hover:text-[#111C16] transition-colors"
                >
                  Kiểm tra hàng hóa →
                </Link>
                <Link
                  to="/app/orders"
                  className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] transition-colors"
                >
                  Lên đơn nhập hàng →
                </Link>
              </div>
            </section>
          </div>

          {/* P1: Interactive Demand Coverage Visualization (Demand vs Stock vs Pending Incoming — Wireframe #7) */}
          {coverageVisualItems.length > 0 && (
            <section
              aria-label="Khả năng đáp ứng nhu cầu"
              className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4"
            >
              <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
                <div className="space-y-0.5">
                  <h2 className="text-base font-semibold text-[#111C16]">
                    Khả năng đáp ứng nhu cầu {horizonDays} ngày tới
                  </h2>
                  <p className="text-xs text-[#526058]">
                    So sánh tồn hiện tại và hàng chờ nhập với nhu cầu bán dự báo của các mặt hàng
                    nổi bật
                  </p>
                </div>

                <label className="inline-flex items-center gap-2 text-xs font-medium text-[#111C16] bg-[#F6F7F6] border border-[#E3E7E4] rounded-[9px] px-3 py-2 cursor-pointer select-none self-start md:self-auto">
                  <input
                    type="checkbox"
                    checked={assumeIncomingReceived}
                    onChange={(event) => setAssumeIncomingReceived(event.target.checked)}
                    className="w-4 h-4 rounded border-[#C6CEC9] accent-[#0F7B4F] cursor-pointer"
                  />
                  <span>Giả định toàn bộ hàng chờ nhập được nhận kịp</span>
                </label>
              </div>

              {/* Legend */}
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-[#526058]">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-[3px] bg-[#0F7B4F]" aria-hidden="true" />
                  <span>Tồn hiện tại</span>
                </span>
                {assumeIncomingReceived && (
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-[3px] bg-[#9FD5B6]" aria-hidden="true" />
                    <span>Chờ nhập (phiếu tạm)</span>
                  </span>
                )}
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-[3px] bg-[#E39085]" aria-hidden="true" />
                  <span>Nhu cầu còn thiếu</span>
                </span>
              </div>

              <div className="space-y-4">
                {coverageVisualItems.map((item) => {
                  const demand = Math.max(0.1, item.projected_qty);
                  const stockCovered = Math.min(item.opening_stock, demand);
                  const remainingAfterStock = Math.max(0, demand - stockCovered);
                  const incomingCovered = assumeIncomingReceived
                    ? Math.min(item.incoming_stock, remainingAfterStock)
                    : 0;
                  const shortage = assumeIncomingReceived
                    ? item.shortage_with_incoming
                    : item.shortage_without_incoming;

                  const stockPct = Math.min(100, (stockCovered / demand) * 100);
                  const incomingPct = Math.min(100 - stockPct, (incomingCovered / demand) * 100);
                  const shortagePct = Math.max(0, 100 - stockPct - incomingPct);

                  return (
                    <div key={item.sku} className="space-y-1.5">
                      <div className="flex items-baseline justify-between gap-3 text-xs sm:text-[13px]">
                        <span className="font-semibold text-[#111C16] truncate">
                          {item.product_name}
                        </span>
                        <span className="text-[#526058] tnum whitespace-nowrap shrink-0">
                          Nhu cầu {formatQty(item.projected_qty)} {item.unit}
                        </span>
                      </div>

                      <div
                        className="h-2.5 w-full rounded-full bg-[#EEF1EF] overflow-hidden flex"
                        role="img"
                        aria-label={`${item.product_name}: tồn ${formatQty(item.opening_stock)}, chờ nhập ${item.incoming_stock}, nhu cầu ${formatQty(item.projected_qty)}`}
                      >
                        {stockPct > 0 && (
                          <div
                            className="h-full bg-[#0F7B4F] transition-all duration-200"
                            style={{ width: `${stockPct}%` }}
                          />
                        )}
                        {incomingPct > 0 && (
                          <div
                            className="h-full bg-[#9FD5B6] transition-all duration-200"
                            style={{ width: `${incomingPct}%` }}
                          />
                        )}
                        {shortagePct > 0.2 && (
                          <div
                            className="h-full bg-[#E39085] transition-all duration-200"
                            style={{ width: `${shortagePct}%` }}
                          />
                        )}
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs tnum">
                        <span className="text-[#526058]">
                          Tồn {formatQty(item.opening_stock)}
                          {item.incoming_stock > 0
                            ? ` + chờ nhập ${item.incoming_stock} ${item.unit}`
                            : ` ${item.unit}`}
                        </span>
                        {shortage > 0 ? (
                          <span className="font-semibold text-[#C0362C]">
                            Thiếu khoảng {formatQty(shortage)} {item.unit}
                          </span>
                        ) : (
                          <span className="font-semibold text-[#0F7B4F]">
                            Đủ đáp ứng tổng nhu cầu
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              <p className="pt-2.5 border-t border-[#EEF1EF] text-[11px] text-[#6E7B73] leading-relaxed">
                Thanh biểu diễn tối đa 100% nhu cầu dự báo của từng mặt hàng (chênh lệch số lượng
                thuần, chưa áp dụng giới hạn ngân sách, quy cách kiện và mức đặt tối thiểu ở trang
                Nhập hàng).
              </p>
            </section>
          )}

          {/* P1: Forecast Demand Data Table (Wireframe #6 & #9) */}
          <section
            aria-label="Dự báo nhu cầu theo mặt hàng"
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
          >
            <div className="p-4 sm:p-5 border-b border-[#E3E7E4] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="space-y-0.5">
                <h2 className="text-base font-semibold text-[#111C16]">
                  Dự báo nhu cầu theo mặt hàng
                </h2>
                <p className="text-xs text-[#526058] tnum">
                  {horizonDays} ngày tới · {sortedDemandItems.length} mặt hàng đủ dữ liệu phân tích
                </p>
              </div>

              <Select
                id="forecast-demand-sort"
                aria-label="Sắp xếp bảng dự báo nhu cầu"
                value={demandSort}
                onChange={(event) => setDemandSort(event.target.value as DemandSortKey)}
                wrapperClassName="w-full sm:w-[215px]"
              >
                <option value="revenue_desc">Doanh thu dự báo cao nhất</option>
                <option value="shortage_desc">Thiếu hàng nhiều nhất</option>
                <option value="qty_desc">Dự kiến bán nhiều nhất</option>
              </Select>
            </div>

            {sortedDemandItems.length === 0 ? (
              <div className="p-8 text-center text-sm text-[#526058]">
                Chưa có dữ liệu dự báo theo mặt hàng cho khung ngày này.
              </div>
            ) : (
              <>
                {/* Desktop Data Table */}
                <div className="hidden lg:block overflow-x-auto">
                  <table className="w-full text-sm border-collapse">
                    <thead>
                      <tr className="bg-[#FAFBF9] border-b border-[#E3E7E4] text-xs text-[#6E7B73]">
                        <th className="py-2.5 pl-5 pr-3 text-left font-medium">Mặt hàng</th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Dự kiến bán
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Tồn kho
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Chờ nhập
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Còn thiếu
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Doanh thu dự báo
                        </th>
                        <th className="py-2.5 pl-3 pr-5 text-right font-medium whitespace-nowrap">
                          Hành động
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EEF1EF]">
                      {visibleDemandItems.map((item) => {
                        const isAdded = preselectedSkus.includes(item.sku);
                        const shortage = assumeIncomingReceived
                          ? item.shortage_with_incoming
                          : item.shortage_without_incoming;

                        const statusLabel =
                          item.status === "low" && item.incoming_stock > 0
                            ? { text: "Có hàng chờ nhập", cls: "text-[#0F7B4F]" }
                            : item.status === "low"
                              ? { text: "Sắp hết", cls: "text-[#C0362C]" }
                              : item.status === "overstock"
                                ? { text: "Tồn nhiều", cls: "text-[#B45309]" }
                                : { text: "Ổn định", cls: "text-[#526058]" };

                        return (
                          <tr
                            key={item.sku}
                            className="hover:bg-[#FAFBF9] transition-colors duration-100"
                          >
                            <td className="py-3 pl-5 pr-3 align-middle">
                              <div className="space-y-0.5 max-w-[300px]">
                                <p className="text-sm font-medium text-[#111C16] leading-snug">
                                  {item.product_name}
                                </p>
                                <div className="flex flex-wrap items-center gap-x-2 text-xs">
                                  <span className={`font-medium ${statusLabel.cls}`}>
                                    {statusLabel.text}
                                  </span>
                                  {item.selected_model && (
                                    <>
                                      <span className="text-[#C6CEC9]" aria-hidden="true">
                                        ·
                                      </span>
                                      <span className="text-[#6E7B73]">{item.selected_model}</span>
                                    </>
                                  )}
                                </div>
                              </div>
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] font-semibold text-[#0F7B4F] tnum whitespace-nowrap">
                              {formatQty(item.projected_qty)} {item.unit}
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] text-[#111C16] tnum whitespace-nowrap">
                              {formatQty(item.opening_stock)} {item.unit}
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] tnum whitespace-nowrap">
                              {item.incoming_stock > 0 ? (
                                <span className="font-semibold text-[#0F7B4F]">
                                  +{item.incoming_stock}
                                </span>
                              ) : (
                                <span className="text-[#94A199]">—</span>
                              )}
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] tnum whitespace-nowrap">
                              {shortage > 0 ? (
                                <span className="font-semibold text-[#C0362C]">
                                  {formatQty(shortage)} {item.unit}
                                </span>
                              ) : (
                                <span className="text-[#6E7B73]">Đủ</span>
                              )}
                            </td>

                            <td
                              className="py-3 px-3 text-right align-middle text-[13px] font-semibold text-[#111C16] tnum whitespace-nowrap"
                              title={formatVnd(item.projected_revenue_vnd)}
                            >
                              {formatMillionsShort(item.projected_revenue_vnd)}
                            </td>

                            <td className="py-3 pl-3 pr-5 text-right align-middle whitespace-nowrap">
                              {item.is_negative_margin ? (
                                <span
                                  title="Bị khóa do giá nhập cao hơn hoặc bằng giá bán"
                                  className="min-h-[32px] px-2.5 rounded-[7px] bg-[#F1F3F1] border border-[#E3E7E4] text-[#6E7B73] text-xs font-medium inline-flex items-center gap-1 select-none"
                                >
                                  <Lock className="w-3 h-3 text-[#B45309]" strokeWidth={1.7} />
                                  <span>Không thể thêm</span>
                                </span>
                              ) : isAdded ? (
                                <Link
                                  to="/app/orders"
                                  className="min-h-[32px] px-2.5 rounded-[7px] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] border border-[#C6DFD2] text-xs font-semibold inline-flex items-center gap-1 transition-colors"
                                >
                                  <Check className="w-3.5 h-3.5" strokeWidth={1.8} />
                                  <span>Đã thêm</span>
                                </Link>
                              ) : item.status === "overstock" ? (
                                <Link
                                  to="/app/products?status=overstock"
                                  className="min-h-[32px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] text-xs font-medium inline-flex items-center transition-colors"
                                >
                                  Xem hàng hóa
                                </Link>
                              ) : shortage <= 0 && item.incoming_stock > 0 ? (
                                <Link
                                  to="/app/products?status=incoming"
                                  className="min-h-[32px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-xs font-medium inline-flex items-center transition-colors"
                                >
                                  Kiểm tra chờ nhập
                                </Link>
                              ) : shortage > 0 || item.status === "low" ? (
                                <button
                                  type="button"
                                  onClick={() => handleQuickAddItem(item)}
                                  className="min-h-[32px] px-3 rounded-[7px] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] border border-[#C6DFD2] hover:border-[#0F7B4F] text-xs font-semibold transition-colors cursor-pointer"
                                >
                                  + Thêm đơn
                                </button>
                              ) : (
                                <span className="text-xs text-[#6E7B73]">Đủ hàng</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Mobile Cards */}
                <div className="lg:hidden divide-y divide-[#E3E7E4]">
                  {visibleDemandItems.map((item) => {
                    const isAdded = preselectedSkus.includes(item.sku);
                    const shortage = assumeIncomingReceived
                      ? item.shortage_with_incoming
                      : item.shortage_without_incoming;

                    return (
                      <article key={item.sku} className="p-4 space-y-2.5">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0 space-y-0.5">
                            <p className="text-sm font-semibold text-[#111C16] leading-snug">
                              {item.product_name}
                            </p>
                            <p className="text-xs text-[#526058] tnum">
                              Dự kiến bán{" "}
                              <strong className="text-[#0F7B4F]">
                                {formatQty(item.projected_qty)} {item.unit}
                              </strong>{" "}
                              · Tồn {formatQty(item.opening_stock)}
                              {item.incoming_stock > 0 ? ` (+${item.incoming_stock} chờ)` : ""}
                            </p>
                          </div>
                          <span className="text-sm font-semibold text-[#111C16] tnum shrink-0">
                            {formatMillionsShort(item.projected_revenue_vnd)}
                          </span>
                        </div>

                        <div className="flex items-center justify-between gap-2 pt-1">
                          <span
                            className={`text-xs font-medium tnum ${
                              shortage > 0
                                ? "text-[#C0362C]"
                                : item.status === "overstock"
                                  ? "text-[#B45309]"
                                  : "text-[#0F7B4F]"
                            }`}
                          >
                            {shortage > 0
                              ? `Thiếu khoảng ${formatQty(shortage)} ${item.unit}`
                              : item.status === "overstock"
                                ? "Đang tồn nhiều"
                                : "Đủ đáp ứng nhu cầu"}
                          </span>

                          {item.is_negative_margin ? (
                            <span className="text-xs text-[#6E7B73] inline-flex items-center gap-1">
                              <Lock className="w-3 h-3 text-[#B45309]" /> Không thể thêm
                            </span>
                          ) : isAdded ? (
                            <Link
                              to="/app/orders"
                              className="text-xs font-semibold text-[#0F7B4F]"
                            >
                              ✓ Đã thêm
                            </Link>
                          ) : item.status === "overstock" ? (
                            <Link
                              to="/app/products?status=overstock"
                              className="text-xs font-medium text-[#526058]"
                            >
                              Xem hàng hóa
                            </Link>
                          ) : shortage > 0 || item.status === "low" ? (
                            <button
                              type="button"
                              onClick={() => handleQuickAddItem(item)}
                              className="min-h-[32px] px-3 rounded-[7px] bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2] text-xs font-semibold cursor-pointer"
                            >
                              + Thêm đơn
                            </button>
                          ) : null}
                        </div>
                      </article>
                    );
                  })}
                </div>

                {/* Expand More + Footer CTA (Wireframe #9) */}
                {sortedDemandItems.length > 8 && (
                  <div className="px-5 py-2.5 border-t border-[#EEF1EF] bg-[#FAFBF9] flex justify-center">
                    <button
                      type="button"
                      onClick={() => setShowAllDemandRows((prev) => !prev)}
                      className="text-xs font-semibold text-[#0F7B4F] hover:text-[#0B613E] cursor-pointer"
                    >
                      {showAllDemandRows
                        ? "Thu gọn còn 8 mặt hàng đầu"
                        : `Xem toàn bộ ${sortedDemandItems.length} mặt hàng đang dự báo`}
                    </button>
                  </div>
                )}

                <div className="px-5 py-3.5 border-t border-[#E3E7E4] bg-[#FFFFFF] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                  <p className="text-xs sm:text-[13px] text-[#526058]">
                    Sử dụng kết quả dự báo này để tối ưu số lượng nhập theo ngân sách cửa hàng.
                  </p>
                  <Link
                    to="/app/orders"
                    className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors whitespace-nowrap shrink-0"
                  >
                    <span>Lên đơn nhập hàng</span>
                    <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  </Link>
                </div>
              </>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
