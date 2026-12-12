import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpRight,
  ChevronRight,
  Clock,
  Crown,
  LifeBuoy,
  Link2,
  Mail,
  Receipt,
  RefreshCw,
  Store,
  TrendingUp,
  Users,
} from "lucide-react";
import { useState } from "react";
import { AdminUnitEconomicsCard } from "./AdminUnitEconomicsCard";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ApiError, formatCompactVnd, formatVnd } from "../../lib/api";
import { AlertBanner } from "../AlertBanner";
import { SkeletonBar } from "../PageSkeleton";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  type AdminDashboardAnalyticsOut,
  type AdminMonthlyMetricPointOut,
} from "./types";

export type AdminSection =
  | "overview"
  | "users"
  | "stores"
  | "plans"
  | "payments"
  | "kiotviet"
  | "ai"
  | "support"
  | "logs"
  | "config";

export interface AdminOverviewTabProps {
  adminKey: string;
  onSelectSection: (
    section: AdminSection,
    opts?: { kiotvietFilter?: string; supportFilter?: string }
  ) => void;
  onActionError: (msg: string | null) => void;
}

function getSubscriptionStatusMeta(status: string): { label: string; className: string } {
  switch ((status || "").toLowerCase()) {
    case "active":
      return {
        label: "Đang hoạt động",
        className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
      };
    case "trialing":
      return {
        label: "Dùng thử",
        className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
      };
    case "pending_activation":
      return {
        label: "Chờ kích hoạt",
        className: "bg-[#F1F3F1] text-[#526058] border border-[#D8DED9]",
      };
    default:
      return {
        label: "Đã hết hạn",
        className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      };
  }
}

function getKiotVietBadgeMeta(
  connected: boolean,
  lastSyncStatus: string | null | undefined
): { label: string; className: string } {
  if (!connected) {
    return {
      label: "Chưa kết nối",
      className: "bg-[#F6F7F6] text-[#6E7B73] border border-[#E3E7E4]",
    };
  }
  const norm = (lastSyncStatus || "").toLowerCase();
  if (norm === "failed") {
    return {
      label: "Lỗi đồng bộ",
      className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
    };
  }
  if (norm === "running") {
    return {
      label: "Đang đồng bộ",
      className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
    };
  }
  if (norm === "ready" || norm === "success") {
    return {
      label: "Đã kết nối",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
    };
  }
  return {
    label: "Chờ đồng bộ",
    className: "bg-[#F1F3F1] text-[#526058] border border-[#D8DED9]",
  };
}

interface ChartTooltipProps {
  active?: boolean;
  payload?: Array<{
    payload?: AdminMonthlyMetricPointOut;
  }>;
  label?: string;
}

function RevenueGrowthTooltip({ active, payload, label }: ChartTooltipProps) {
  if (!active || !payload || payload.length === 0) {
    return null;
  }
  const point = payload[0]?.payload;
  if (!point) {
    return null;
  }
  return (
    <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[10px] shadow-[0_10px_28px_rgba(17,28,22,0.10)] px-3.5 py-2.5 text-xs space-y-1.5 min-w-[200px]">
      <p className="font-semibold text-[#111C16] border-b border-[#E3E7E4] pb-1">
        {label || point.label}
      </p>
      <div className="flex items-center justify-between gap-4">
        <span className="text-[#526058]">Doanh thu thực thu</span>
        <span className="font-semibold text-[#0F7B4F] tnum">
          {formatVnd(point.collected_revenue_vnd)}
        </span>
      </div>
      <div className="flex items-center justify-between gap-4">
        <span className="text-[#526058]">Cửa hàng mới</span>
        <span className="font-semibold text-[#111C16] tnum">
          {point.new_stores.toLocaleString("vi-VN")} cửa hàng
        </span>
      </div>
      <div className="flex items-center justify-between gap-4">
        <span className="text-[#6E7B73]">Giao dịch đã ghi nhận</span>
        <span className="font-medium text-[#526058] tnum">
          {point.paid_transactions.toLocaleString("vi-VN")} GD
        </span>
      </div>
    </div>
  );
}

export function AdminOverviewTab({
  adminKey,
  onSelectSection,
  onActionError,
}: AdminOverviewTabProps) {
  const [months, setMonths] = useState<6 | 12>(6);

  const dashboardQuery = useQuery<AdminDashboardAnalyticsOut, ApiError>({
    queryKey: ["admin-dashboard-analytics", adminKey, months],
    queryFn: () =>
      adminFetch<AdminDashboardAnalyticsOut>(
        `/api/v1/admin/analytics/dashboard?months=${months}`,
        adminKey
      ),
  });

  const analytics = dashboardQuery.data;

  const totalCollectedWindow = (analytics?.monthly_series ?? []).reduce(
    (sum, item) => sum + (item.collected_revenue_vnd || 0),
    0
  );
  const totalNewStoresWindow = (analytics?.monthly_series ?? []).reduce(
    (sum, item) => sum + (item.new_stores || 0),
    0
  );

  const queueItems = analytics
    ? [
        {
          id: "pending_payment_orders",
          label: "Đơn VietQR chờ duyệt",
          hint: "Kiểm tra đối soát chuyển khoản",
          count: analytics.action_queue.pending_payment_orders,
          icon: Receipt,
          tone: "warning" as const,
          onClick: () => onSelectSection("payments"),
        },
        {
          id: "unreconciled_transactions",
          label: "Giao dịch chưa đối soát",
          hint: "Cần khớp thủ công với cửa hàng",
          count: analytics.action_queue.unreconciled_transactions,
          icon: AlertTriangle,
          tone: "warning" as const,
          onClick: () => onSelectSection("payments"),
        },
        {
          id: "open_refund_requests",
          label: "Yêu cầu hoàn tiền mở",
          hint: "Đang chờ duyệt hoặc chuyển hoàn",
          count: analytics.action_queue.open_refund_requests,
          icon: ArrowUpRight,
          tone: "danger" as const,
          onClick: () => onSelectSection("payments"),
        },
        {
          id: "kiotviet_error_stores",
          label: "Cửa hàng lỗi KiotViet",
          hint: "Đồng bộ gần nhất thất bại",
          count: analytics.action_queue.kiotviet_error_stores,
          icon: Link2,
          tone: "danger" as const,
          onClick: () => onSelectSection("kiotviet", { kiotvietFilter: "failed" }),
        },
        {
          id: "open_support_tickets",
          label: "Ticket hỗ trợ đang mở",
          hint: "Chờ phản hồi hoặc đang xử lý",
          count: analytics.action_queue.open_support_tickets,
          icon: LifeBuoy,
          tone: "warning" as const,
          onClick: () => onSelectSection("support", { supportFilter: "open" }),
        },
        {
          id: "failed_emails_24h",
          label: "Email lỗi trong 24 giờ",
          hint: "Kiểm tra nhật ký & gửi lại",
          count: analytics.action_queue.failed_emails_24h,
          icon: Mail,
          tone: "danger" as const,
          onClick: () => onSelectSection("logs"),
        },
      ]
    : [];

  const totalPendingQueue = queueItems.reduce((sum, item) => sum + item.count, 0);

  if (dashboardQuery.isLoading) {
    return (
      <div className="space-y-5" aria-busy="true" aria-label="Đang tải tổng quan quản trị">
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {[0, 1, 2, 3].map((idx) => (
            <div
              key={idx}
              className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3"
            >
              <SkeletonBar className="h-3.5 w-28" />
              <SkeletonBar className="h-8 w-40" />
              <SkeletonBar className="h-3 w-48" />
            </div>
          ))}
        </div>
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          <div className="xl:col-span-8 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
            <SkeletonBar className="h-5 w-56" />
            <SkeletonBar className="h-[260px] w-full" />
          </div>
          <div className="xl:col-span-4 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3">
            <SkeletonBar className="h-5 w-36" />
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <SkeletonBar key={i} className="h-11 w-full" />
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (dashboardQuery.isError || !analytics) {
    return (
      <div className="space-y-4">
        <AlertBanner
          tone="error"
          title="Không tải được dữ liệu tổng quan"
          description={
            dashboardQuery.error?.detail ||
            "Không thể kết nối máy chủ phân tích quản trị lúc này."
          }
          action={
            <button
              type="button"
              onClick={() => {
                onActionError(null);
                void dashboardQuery.refetch();
              }}
              className="min-h-[34px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] text-xs font-semibold text-[#C0362C] hover:bg-[#FEF2F2] cursor-pointer"
            >
              Thử lại
            </button>
          }
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header row */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg sm:text-xl font-semibold text-[#111C16]">
            Tổng quan vận hành
          </h1>
          <p className="text-xs sm:text-sm text-[#526058]">
            Theo dõi doanh thu định kỳ, cửa hàng trả phí (tách riêng VIP), tăng trưởng cửa hàng và các việc cần xử lý.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div
            role="group"
            aria-label="Khoảng thời gian biểu đồ"
            className="inline-flex items-center rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] p-0.5"
          >
            {([6, 12] as const).map((option) => {
              const active = months === option;
              return (
                <button
                  key={option}
                  type="button"
                  onClick={() => setMonths(option)}
                  className={`min-h-[32px] px-3 rounded-[7px] text-xs font-medium transition-colors cursor-pointer tnum ${
                    active
                      ? "bg-[#0F7B4F] text-[#FFFFFF] font-semibold"
                      : "text-[#526058] hover:text-[#111C16]"
                  }`}
                >
                  {option} tháng
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => {
              onActionError(null);
              void dashboardQuery.refetch();
            }}
            disabled={dashboardQuery.isFetching}
            className="min-h-[36px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-60"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${dashboardQuery.isFetching ? "animate-spin" : ""}`}
              strokeWidth={1.6}
              aria-hidden="true"
            />
            <span>Làm mới</span>
          </button>
        </div>
      </div>

      {/* 4 Calm High-Contrast SaaS KPI Cards */}
      <section
        aria-label="Chỉ số tổng quan vận hành"
        className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4"
      >
        {/* 1. MRR định kỳ */}
        <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#526058]">MRR định kỳ</span>
            <span className="w-7 h-7 rounded-[7px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <TrendingUp className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            </span>
          </div>
          <p className="text-2xl font-semibold text-[#0F7B4F] tnum leading-tight">
            {formatVnd(analytics.mrr_vnd)}
          </p>
          <p className="text-xs text-[#526058] tnum leading-relaxed">
            ARR quy năm:{" "}
            <span className="font-semibold text-[#111C16]">{formatVnd(analytics.arr_vnd)}</span>
            {" · "}Thực thu tháng:{" "}
            <span className="font-semibold text-[#111C16]">
              {formatVnd(analytics.revenue_this_month_vnd)}
            </span>
          </p>
        </article>

        {/* 2. Khách trả phí (tách rõ VIP) */}
        <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#526058]">Khách trả phí</span>
            <span className="px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#E7C78C] text-[#9A4A0B] text-[11px] font-semibold tnum inline-flex items-center gap-1">
              <Crown className="w-3 h-3 text-[#B45309]" strokeWidth={2} aria-hidden="true" />
              <span>{analytics.vip_stores.toLocaleString("vi-VN")} VIP</span>
            </span>
          </div>
          <p className="text-2xl font-semibold text-[#111C16] tnum leading-tight">
            {analytics.active_paid_stores.toLocaleString("vi-VN")}{" "}
            <span className="text-xs font-medium text-[#6E7B73]">cửa hàng</span>
          </p>
          <p className="text-xs text-[#526058] leading-relaxed">
            Đã tách riêng {analytics.vip_stores.toLocaleString("vi-VN")} cửa hàng VIP khỏi gói trả phí &amp; MRR
          </p>
        </article>

        {/* 3. Đang dùng thử */}
        <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#526058]">Đang dùng thử</span>
            <span className="w-7 h-7 rounded-[7px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] inline-flex items-center justify-center shrink-0">
              <Clock className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            </span>
          </div>
          <p className="text-2xl font-semibold text-[#B45309] tnum leading-tight">
            {analytics.trialing_stores.toLocaleString("vi-VN")}{" "}
            <span className="text-xs font-medium text-[#6E7B73]">cửa hàng</span>
          </p>
          <p className="text-xs text-[#526058] tnum leading-relaxed">
            Chờ kích hoạt:{" "}
            <span className="font-semibold text-[#111C16]">
              {analytics.pending_activation_stores.toLocaleString("vi-VN")}
            </span>{" "}
            cửa hàng
          </p>
        </article>

        {/* 4. Tổng cửa hàng */}
        <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#526058]">Tổng cửa hàng</span>
            <span className="w-7 h-7 rounded-[7px] bg-[#F1F3F1] text-[#526058] inline-flex items-center justify-center shrink-0">
              <Store className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            </span>
          </div>
          <p className="text-2xl font-semibold text-[#111C16] tnum leading-tight">
            {analytics.total_stores.toLocaleString("vi-VN")}
          </p>
          <p className="text-xs text-[#526058] tnum leading-relaxed">
            <span className="inline-flex items-center gap-1 font-semibold text-[#111C16]">
              <Users className="w-3 h-3 text-[#6E7B73]" strokeWidth={1.7} aria-hidden="true" />
              {analytics.total_users.toLocaleString("vi-VN")}
            </span>{" "}
            người dùng ·{" "}
            <span className="font-medium text-[#C0362C]">
              {analytics.expired_stores.toLocaleString("vi-VN")} hết hạn
            </span>
          </p>
        </article>
      </section>

      {/* Mid Row: Revenue & New Stores Chart + Action Queue */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-stretch">
        {/* Left: Chart */}
        <section className="xl:col-span-8 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-[#111C16]">
                Doanh thu thực thu &amp; Cửa hàng mới ({months} tháng)
              </h2>
              <p className="text-xs text-[#526058] mt-0.5">
                Thực thu từ giao dịch đã áp dụng theo tháng (UTC+7) so với số cửa hàng đăng ký mới.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs tnum">
              <div className="px-2.5 py-1.5 rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4]">
                <span className="text-[#6E7B73]">Tổng thực thu {months}T: </span>
                <span className="font-semibold text-[#0F7B4F]">
                  {formatVnd(totalCollectedWindow)}
                </span>
              </div>
              <div className="px-2.5 py-1.5 rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4]">
                <span className="text-[#6E7B73]">Cửa hàng mới: </span>
                <span className="font-semibold text-[#111C16]">
                  {totalNewStoresWindow.toLocaleString("vi-VN")}
                </span>
              </div>
            </div>
          </div>

          {analytics.monthly_series.length === 0 ? (
            <div className="h-[260px] rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] flex items-center justify-center text-sm text-[#526058]">
              Chưa có dữ liệu chuỗi thời gian cho giai đoạn này.
            </div>
          ) : (
            <div className="w-full h-[275px]" aria-label="Biểu đồ doanh thu thực thu và cửa hàng mới">
              {typeof ResizeObserver !== "undefined" ? (
                <ResponsiveContainer width="100%" height={275}>
                  <ComposedChart
                    data={analytics.monthly_series}
                    margin={{ top: 12, right: 10, left: 0, bottom: 4 }}
                  >
                    <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="label"
                      tickLine={false}
                      axisLine={{ stroke: "#E3E7E4" }}
                      tick={{ fill: "#526058", fontSize: 12 }}
                    />
                    <YAxis
                      yAxisId="revenue"
                      tickLine={false}
                      axisLine={false}
                      width={68}
                      tick={{ fill: "#6E7B73", fontSize: 11 }}
                      tickFormatter={(val: number) => formatCompactVnd(Number(val))}
                    />
                    <YAxis
                      yAxisId="stores"
                      orientation="right"
                      allowDecimals={false}
                      tickLine={false}
                      axisLine={false}
                      width={34}
                      tick={{ fill: "#6E7B73", fontSize: 11 }}
                    />
                    <Tooltip
                      cursor={{ fill: "#F6F7F6" }}
                      content={<RevenueGrowthTooltip />}
                    />
                    <Legend
                      verticalAlign="top"
                      align="right"
                      height={28}
                      iconType="circle"
                      wrapperStyle={{ fontSize: "12px", color: "#526058" }}
                    />
                    <Bar
                      yAxisId="revenue"
                      dataKey="collected_revenue_vnd"
                      name="Doanh thu thực thu"
                      fill="#0F7B4F"
                      radius={[6, 6, 0, 0]}
                      maxBarSize={42}
                      isAnimationActive={false}
                    />
                    <Line
                      yAxisId="stores"
                      type="monotone"
                      dataKey="new_stores"
                      name="Cửa hàng mới"
                      stroke="#111C16"
                      strokeWidth={2}
                      dot={{ r: 3.5, fill: "#FFFFFF", stroke: "#111C16", strokeWidth: 2 }}
                      activeDot={{ r: 5, fill: "#0F7B4F", stroke: "#FFFFFF", strokeWidth: 2 }}
                      isAnimationActive={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              ) : (
                <ComposedChart
                  width={540}
                  height={275}
                  data={analytics.monthly_series}
                  margin={{ top: 12, right: 10, left: 0, bottom: 4 }}
                >
                  <CartesianGrid vertical={false} stroke="#EEF1EF" strokeDasharray="3 3" />
                  <XAxis dataKey="label" tickLine={false} />
                  <YAxis yAxisId="revenue" tickLine={false} axisLine={false} width={68} />
                  <YAxis yAxisId="stores" orientation="right" allowDecimals={false} width={34} />
                  <Bar
                    yAxisId="revenue"
                    dataKey="collected_revenue_vnd"
                    name="Doanh thu thực thu"
                    fill="#0F7B4F"
                    radius={[6, 6, 0, 0]}
                    maxBarSize={42}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="stores"
                    type="monotone"
                    dataKey="new_stores"
                    name="Cửa hàng mới"
                    stroke="#111C16"
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              )}
            </div>
          )}
        </section>

        {/* Right: Action Queue */}
        <section className="xl:col-span-4 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden flex flex-col">
          <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-[#111C16]">Cần xử lý</h2>
              <p className="text-xs text-[#526058]">Nhấn để đi thẳng tới hàng đợi tương ứng</p>
            </div>
            <span
              className={`px-2 py-0.5 rounded-full text-xs font-semibold tnum ${
                totalPendingQueue > 0
                  ? "bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309]"
                  : "bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F]"
              }`}
            >
              {totalPendingQueue.toLocaleString("vi-VN")} việc
            </span>
          </div>

          <div className="divide-y divide-[#E3E7E4] flex-1">
            {queueItems.map((item) => {
              const Icon = item.icon;
              const hasItems = item.count > 0;
              const countBadgeCls = !hasItems
                ? "bg-[#F1F3F1] text-[#6E7B73] border border-[#E3E7E4]"
                : item.tone === "danger"
                  ? "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]"
                  : "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]";
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={item.onClick}
                  className="w-full px-5 py-3 flex items-center justify-between gap-3 text-left hover:bg-[#F6F7F6] transition-colors cursor-pointer"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <span
                      className={`w-8 h-8 rounded-[8px] inline-flex items-center justify-center shrink-0 ${
                        hasItems
                          ? item.tone === "danger"
                            ? "bg-[#FEF2F2] text-[#C0362C]"
                            : "bg-[#FFFBF2] text-[#B45309]"
                          : "bg-[#F6F7F6] text-[#6E7B73]"
                      }`}
                    >
                      <Icon className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                    </span>
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-[#111C16] truncate">{item.label}</p>
                      <p className="text-[11px] text-[#6E7B73] truncate">{item.hint}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span
                      className={`min-w-[28px] text-center px-2 py-0.5 rounded-full text-xs font-semibold tnum ${countBadgeCls}`}
                    >
                      {item.count.toLocaleString("vi-VN")}
                    </span>
                    <ChevronRight className="w-4 h-4 text-[#6E7B73]" aria-hidden="true" />
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      </div>

      {/* Bottom Card: Recent Customers */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
        <div className="px-5 py-4 border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[#111C16]">Khách hàng gần đây</h2>
            <p className="text-xs text-[#526058]">
              Danh sách các cửa hàng đăng ký mới nhất cùng gói cước và trạng thái kết nối KiotViet.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onSelectSection("stores")}
            className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs font-medium text-[#0F7B4F] inline-flex items-center gap-1 cursor-pointer"
          >
            <span>Quản lý cửa hàng</span>
            <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>

        {analytics.recent_customers.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#526058]">
            Chưa có cửa hàng nào được tạo trên hệ thống.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#E3E7E4] bg-[#F6F7F6] text-[11px] font-semibold text-[#526058] uppercase tracking-[0.04em]">
                  <th className="py-2.5 px-5">Cửa hàng</th>
                  <th className="py-2.5 px-4">Chủ cửa hàng</th>
                  <th className="py-2.5 px-4">Gói cước</th>
                  <th className="py-2.5 px-4">Trạng thái</th>
                  <th className="py-2.5 px-4">Thời hạn</th>
                  <th className="py-2.5 px-5">KiotViet</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E3E7E4] text-sm">
                {analytics.recent_customers.map((customer) => {
                  const statusMeta = getSubscriptionStatusMeta(customer.subscription_status);
                  const kiotMeta = getKiotVietBadgeMeta(
                    customer.kiotviet_connected,
                    customer.kiotviet_last_sync_status
                  );
                  const isVip = customer.plan_code === "vip";
                  return (
                    <tr
                      key={customer.store_id}
                      className="hover:bg-[#F6F7F6]/70 transition-colors"
                    >
                      <td className="py-3 px-5 align-middle">
                        <p className="font-semibold text-[#111C16]">
                          #{customer.store_id} · {customer.store_name}
                        </p>
                        <p className="text-[11px] text-[#6E7B73] tnum">
                          Tạo lúc {formatDateTimeVn(customer.created_at)}
                        </p>
                      </td>
                      <td className="py-3 px-4 align-middle">
                        <p className="text-sm font-medium text-[#111C16]">{customer.owner_name}</p>
                        <p className="text-xs text-[#526058]">{customer.owner_identifier}</p>
                      </td>
                      <td className="py-3 px-4 align-middle">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] text-xs font-medium ${
                            isVip
                              ? "bg-[#FFFBF2] border border-[#E7C78C] text-[#9A4A0B] font-semibold"
                              : "bg-[#F1F3F1] border border-[#E3E7E4] text-[#111C16]"
                          }`}
                        >
                          {isVip && (
                            <Crown className="w-3 h-3 text-[#B45309]" strokeWidth={2} aria-hidden="true" />
                          )}
                          <span>{formatAdminPlanLabel(customer.plan_code)}</span>
                        </span>
                      </td>
                      <td className="py-3 px-4 align-middle">
                        <span
                          className={`inline-flex px-2 py-0.5 rounded-[6px] text-xs font-medium ${statusMeta.className}`}
                        >
                          {statusMeta.label}
                        </span>
                      </td>
                      <td className="py-3 px-4 align-middle text-xs font-medium text-[#526058] tnum whitespace-nowrap">
                        {customer.is_lifetime
                          ? "Vĩnh viễn"
                          : customer.days_remaining > 0
                            ? `Còn ${customer.days_remaining} ngày`
                            : "0 ngày"}
                      </td>
                      <td className="py-3 px-5 align-middle">
                        <span
                          className={`inline-flex px-2 py-0.5 rounded-[6px] text-xs font-medium ${kiotMeta.className}`}
                        >
                          {kiotMeta.label}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Internal TCO & Unit Economics Scaling Projection (Admin-only) */}
      <AdminUnitEconomicsCard />
    </div>
  );
}
