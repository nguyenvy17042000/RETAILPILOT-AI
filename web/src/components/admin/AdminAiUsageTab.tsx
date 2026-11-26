import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Bot,
  Cloud,
  Coins,
  Cpu,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ApiError, formatCompactVnd, formatVnd } from "../../lib/api";
import { ListRowsSkeleton } from "../PageSkeleton";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  type AdminAiUsageResponse,
} from "./types";

export interface AdminAiUsageTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

type WindowDays = 7 | 30 | 90;
type ChartMetricMode = "calls" | "tokens" | "cost_vnd";

const WINDOW_OPTIONS: Array<{ days: WindowDays; label: string }> = [
  { days: 7, label: "7 ngày" },
  { days: 30, label: "30 ngày" },
  { days: 90, label: "90 ngày" },
];

const DENIED_REASON_LABELS: Record<string, string> = {
  rate_limit_exceeded: "Vượt giới hạn tốc độ gửi câu hỏi",
  monthly_quota_exceeded: "Hết hạn mức câu hỏi AI trong kỳ",
  cross_tenant: "Chặn truy vấn chéo cửa hàng khác",
  prompt_injection: "Chặn lộ bí mật / prompt injection",
  unauthorized_write: "Chặn yêu cầu SQL / sửa dữ liệu trực tiếp",
  rbac_denied: "Nhân viên truy cập thông tin nhạy cảm",
  out_of_scope: "Câu hỏi ngoài phạm vi bán lẻ",
};

function formatDeniedReason(reason: string): string {
  return DENIED_REASON_LABELS[reason] || reason || "Khác";
}

function formatUsd(amount: number): string {
  if (!Number.isFinite(amount)) return "$0.0000";
  if (amount >= 1) return `$${amount.toFixed(2)}`;
  return `$${amount.toFixed(4)}`;
}

function formatCompactCount(val: number): string {
  if (!Number.isFinite(val) || val <= 0) return "0";
  if (val >= 1_000_000) {
    return `${(val / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  }
  if (val >= 1_000) {
    return `${(val / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  }
  return String(Math.round(val));
}

export function AdminAiUsageTab({ adminKey, onActionError: _onActionError }: AdminAiUsageTabProps) {
  const [days, setDays] = useState<WindowDays>(30);
  const [chartMode, setChartMode] = useState<ChartMetricMode>("calls");

  const aiQuery = useQuery<AdminAiUsageResponse, ApiError>({
    queryKey: ["admin-ai-usage", adminKey, days],
    queryFn: () =>
      adminFetch<AdminAiUsageResponse>(`/api/v1/admin/ai-usage?days=${days}`, adminKey),
  });

  const data = aiQuery.data;
  const isJsdom =
    typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent || "");

  const cloudSharePct =
    data && data.total_calls > 0
      ? Math.round((data.cloud_calls / data.total_calls) * 100)
      : 0;

  const totalDeniedCount =
    data?.denied_reasons.reduce((acc, item) => acc + item.count, 0) ?? 0;

  return (
    <div className="space-y-5">
      {/* Header & Window Selector */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
            <Bot className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
          </span>
          <div className="space-y-0.5">
            <h2 className="text-base font-semibold text-[#111C16]">
              Báo cáo sử dụng &amp; Chi phí Trợ lý AI
            </h2>
            <p className="text-xs text-[#526058]">
              Thống kê lưu lượng hỏi đáp, tách số liệu thực đo từ hệ thống AI và mức ước tính dự phòng. Hoàn toàn không lưu hay hiển thị nội dung câu hỏi của cửa hàng.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="Chọn khoảng thời gian thống kê AI"
            className="inline-flex items-center gap-1 p-1 rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4]"
          >
            {WINDOW_OPTIONS.map((opt) => {
              const active = days === opt.days;
              return (
                <button
                  key={opt.days}
                  type="button"
                  onClick={() => setDays(opt.days)}
                  className={`min-h-[30px] px-3 rounded-[7px] text-xs transition-colors cursor-pointer ${
                    active
                      ? "bg-[#FFFFFF] text-[#0F7B4F] font-semibold shadow-xs"
                      : "text-[#526058] hover:text-[#111C16] font-medium"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => void aiQuery.refetch()}
            disabled={aiQuery.isFetching}
            className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-60 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${aiQuery.isFetching ? "animate-spin" : ""}`}
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <span>Làm mới</span>
          </button>
        </div>
      </section>

      {aiQuery.isLoading ? (
        <ListRowsSkeleton rows={4} />
      ) : aiQuery.isError ? (
        <div className="bg-[#FEF2F2] border border-[#FECACA] rounded-[12px] p-5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-[#B42318]">
            {aiQuery.error?.detail || "Không tải được dữ liệu sử dụng AI."}
          </p>
          <button
            type="button"
            onClick={() => void aiQuery.refetch()}
            className="min-h-[34px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] text-xs font-semibold text-[#C0362C] cursor-pointer"
          >
            Thử lại
          </button>
        </div>
      ) : data ? (
        <>
          {/* 4 KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[#526058]">
                  Tổng lượt hỏi ({data.days} ngày)
                </span>
                <Activity className="w-4 h-4 text-[#0F7B4F]" aria-hidden="true" />
              </div>
              <p className="text-2xl font-bold text-[#111C16] tnum">
                {data.total_calls.toLocaleString("vi-VN")}
              </p>
              <div className="flex flex-wrap items-center gap-2 text-xs tnum">
                <span className="text-[#0F7B4F] font-medium">
                  Hợp lệ: {data.allowed_calls.toLocaleString("vi-VN")}
                </span>
                <span className="text-[#E3E7E4]">·</span>
                <span
                  className={
                    data.blocked_calls > 0 ? "text-[#C0362C] font-medium" : "text-[#6E7B73]"
                  }
                >
                  Bị chặn: {data.blocked_calls.toLocaleString("vi-VN")}
                </span>
              </div>
            </div>

            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[#526058]">Cloud AI vs Nội bộ</span>
                <Cloud className="w-4 h-4 text-[#0F7B4F]" aria-hidden="true" />
              </div>
              <p className="text-2xl font-bold text-[#0F7B4F] tnum">
                {data.cloud_calls.toLocaleString("vi-VN")}
                <span className="ml-1.5 text-xs font-medium text-[#526058]">
                  ({cloudSharePct}% Cloud)
                </span>
              </p>
              <p className="text-xs text-[#526058] tnum">
                Xử lý nội bộ:{" "}
                <span className="font-semibold text-[#111C16]">
                  {data.internal_calls.toLocaleString("vi-VN")}
                </span>{" "}
                lượt
              </p>
            </div>

            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[#526058]">Token thực & Token ước tính</span>
                <Cpu className="w-4 h-4 text-[#0F7B4F]" aria-hidden="true" />
              </div>
              <p className="text-2xl font-bold text-[#111C16] tnum">
                {data.total_tokens.toLocaleString("vi-VN")}
              </p>
              <div className="text-[11px] text-[#526058] space-y-0.5 tnum">
                <p>
                  Thực đo:{" "}
                  <span className="font-semibold text-[#0F7B4F]">
                    {data.actual_tokens.toLocaleString("vi-VN")}
                  </span>{" "}
                  (In: {data.actual_prompt_tokens.toLocaleString("vi-VN")} · Out:{" "}
                  {data.actual_completion_tokens.toLocaleString("vi-VN")})
                </p>
                <p>
                  Ước tính dự phòng:{" "}
                  <span className="font-semibold text-[#111C16]">
                    {data.estimated_fallback_tokens.toLocaleString("vi-VN")}
                  </span>
                </p>
              </div>
            </div>

            <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-[#526058]">Chi phí ước tính</span>
                <Coins className="w-4 h-4 text-[#0F7B4F]" aria-hidden="true" />
              </div>
              <p className="text-2xl font-bold text-[#0F7B4F] tnum">
                {formatVnd(data.estimated_cost_vnd)}
              </p>
              <div className="flex flex-wrap items-center gap-2 text-xs text-[#526058] tnum">
                <span className="font-medium text-[#111C16]">
                  {formatUsd(data.estimated_cost_usd)} USD
                </span>
                <span className="text-[#E3E7E4]">·</span>
                <span>Độ trễ TB: {data.avg_latency_ms.toLocaleString("vi-VN")} ms</span>
              </div>
            </div>
          </div>

          {/* Pricing & Latency Footnote */}
          <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] px-4 py-2.5 text-xs text-[#526058] flex flex-wrap items-center justify-between gap-2 tnum">
            <span>
              Đơn giá quy chiếu: Input{" "}
              <strong className="text-[#111C16]">${data.input_cost_per_1m_usd}/1M</strong> · Output{" "}
              <strong className="text-[#111C16]">${data.output_cost_per_1m_usd}/1M</strong> · Tỷ giá{" "}
              <strong className="text-[#111C16]">
                1 USD = {data.usd_to_vnd_rate.toLocaleString("vi-VN")}đ
              </strong>
            </span>
            <span>
              Độ trễ trung bình:{" "}
              <strong className="text-[#111C16]">
                {data.avg_latency_ms.toLocaleString("vi-VN")} ms
              </strong>{" "}
              · Số liệu ước tính dùng tỷ lệ 70% đầu vào / 30% đầu ra khi hệ thống AI không trả về số liệu chi tiết
            </span>
          </div>

          {/* Daily Trend Chart */}
          <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm sm:text-base font-semibold text-[#111C16]">
                  Diễn biến theo ngày ({data.days} ngày gần nhất)
                </h3>
                <p className="text-xs text-[#526058]">
                  Theo dõi khối lượng câu hỏi, lượng token tiêu thụ và chi phí ước tính mỗi ngày.
                </p>
              </div>

              <div className="inline-flex items-center gap-1 p-1 rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4]">
                {(
                  [
                    { id: "calls", label: "Lượt hỏi" },
                    { id: "tokens", label: "Tokens" },
                    { id: "cost_vnd", label: "Chi phí (VND)" },
                  ] as const
                ).map((mode) => (
                  <button
                    key={mode.id}
                    type="button"
                    onClick={() => setChartMode(mode.id)}
                    className={`min-h-[30px] px-3 rounded-[7px] text-xs transition-colors cursor-pointer ${
                      chartMode === mode.id
                        ? "bg-[#FFFFFF] text-[#0F7B4F] font-semibold shadow-xs"
                        : "text-[#526058] hover:text-[#111C16] font-medium"
                    }`}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>
            </div>

            {data.daily_series.length === 0 ? (
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-8 text-center text-sm text-[#526058]">
                Chưa có dữ liệu gọi AI trong khoảng thời gian đã chọn.
              </div>
            ) : isJsdom ? (
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-4 text-xs text-[#526058]">
                Biểu đồ theo ngày ({data.daily_series.length} điểm dữ liệu)
              </div>
            ) : (
              <div className="h-[270px] w-full">
                {chartMode === "cost_vnd" ? (
                  <ResponsiveContainer width="100%" height={270}>
                    <AreaChart
                      data={data.daily_series}
                      margin={{ top: 10, right: 16, left: 4, bottom: 0 }}
                    >
                      <defs>
                        <linearGradient id="aiCostVndFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#0F7B4F" stopOpacity={0.22} />
                          <stop offset="95%" stopColor="#0F7B4F" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E8ECEA" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 11, fill: "#6E7B73" }}
                        axisLine={{ stroke: "#E3E7E4" }}
                        tickLine={false}
                      />
                      <YAxis
                        tickFormatter={(val: number) => formatCompactVnd(Number(val))}
                        tick={{ fontSize: 11, fill: "#6E7B73" }}
                        axisLine={false}
                        tickLine={false}
                        width={68}
                      />
                      <Tooltip
                        formatter={(val: unknown) => [formatVnd(Number(val ?? 0)), "Chi phí ước tính"]}
                        contentStyle={{
                          backgroundColor: "#FFFFFF",
                          borderRadius: "10px",
                          borderColor: "#E3E7E4",
                          fontSize: "12px",
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="estimated_cost_vnd"
                        name="Chi phí (VND)"
                        stroke="#0F7B4F"
                        strokeWidth={2}
                        fill="url(#aiCostVndFill)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : chartMode === "tokens" ? (
                  <ResponsiveContainer width="100%" height={270}>
                    <BarChart
                      data={data.daily_series}
                      margin={{ top: 10, right: 16, left: 4, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E8ECEA" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 11, fill: "#6E7B73" }}
                        axisLine={{ stroke: "#E3E7E4" }}
                        tickLine={false}
                      />
                      <YAxis
                        tickFormatter={(val: number) => formatCompactCount(Number(val))}
                        tick={{ fontSize: 11, fill: "#6E7B73" }}
                        axisLine={false}
                        tickLine={false}
                        width={56}
                      />
                      <Tooltip
                        cursor={{ fill: "#F6F7F6" }}
                        formatter={(val: unknown, name: unknown) => [
                          Number(val ?? 0).toLocaleString("vi-VN"),
                          String(name ?? ""),
                        ]}
                        contentStyle={{
                          backgroundColor: "#FFFFFF",
                          borderRadius: "10px",
                          borderColor: "#E3E7E4",
                          fontSize: "12px",
                        }}
                      />
                      <Bar
                        dataKey="actual_tokens"
                        name="Token thực đo"
                        stackId="tokens"
                        fill="#0F7B4F"
                        radius={[0, 0, 0, 0]}
                      />
                      <Bar
                        dataKey="estimated_fallback_tokens"
                        name="Token ước tính"
                        stackId="tokens"
                        fill="#94A39B"
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <ResponsiveContainer width="100%" height={270}>
                    <BarChart
                      data={data.daily_series}
                      margin={{ top: 10, right: 16, left: 4, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E8ECEA" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 11, fill: "#6E7B73" }}
                        axisLine={{ stroke: "#E3E7E4" }}
                        tickLine={false}
                      />
                      <YAxis
                        allowDecimals={false}
                        tick={{ fontSize: 11, fill: "#6E7B73" }}
                        axisLine={false}
                        tickLine={false}
                        width={46}
                      />
                      <Tooltip
                        cursor={{ fill: "#F6F7F6" }}
                        formatter={(val: unknown, name: unknown) => [
                          Number(val ?? 0).toLocaleString("vi-VN"),
                          String(name ?? ""),
                        ]}
                        contentStyle={{
                          backgroundColor: "#FFFFFF",
                          borderRadius: "10px",
                          borderColor: "#E3E7E4",
                          fontSize: "12px",
                        }}
                      />
                      <Bar
                        dataKey="allowed_calls"
                        name="Lượt hợp lệ"
                        stackId="calls"
                        fill="#0F7B4F"
                      />
                      <Bar
                        dataKey="blocked_calls"
                        name="Lượt bị chặn"
                        stackId="calls"
                        fill="#D97706"
                        radius={[4, 4, 0, 0]}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </div>
            )}
          </section>

          {/* Bottom 2-column grid: Top 10 Stores + Denied Reasons Breakdown */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            {/* Top 10 Stores Table */}
            <section className="xl:col-span-8 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
              <div className="px-5 py-4 border-b border-[#E3E7E4]">
                <h3 className="text-sm sm:text-base font-semibold text-[#111C16]">
                  Top 10 cửa hàng sử dụng AI nhiều nhất
                </h3>
                <p className="text-xs text-[#526058]">
                  Xếp hạng theo mức tiêu thụ lượt hỏi / token và tỷ lệ sử dụng hạn mức tháng hiện tại.
                </p>
              </div>

              {data.top_stores.length === 0 ? (
                <div className="p-8 text-center text-sm text-[#526058]">
                  Chưa có cửa hàng nào phát sinh lượt hỏi AI trong khoảng thời gian này.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs sm:text-sm border-collapse">
                    <thead>
                      <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                        <th className="py-3 px-4 font-semibold">Cửa hàng</th>
                        <th className="py-3 px-4 font-semibold whitespace-nowrap">Gói</th>
                        <th className="py-3 px-4 font-semibold whitespace-nowrap">Lượt hỏi</th>
                        <th className="py-3 px-4 font-semibold whitespace-nowrap">Token</th>
                        <th className="py-3 px-4 font-semibold whitespace-nowrap">Chi phí</th>
                        <th className="py-3 px-4 font-semibold min-w-[165px]">Hạn mức tháng</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                      {data.top_stores.map((st) => {
                        const isUnlimited = st.effective_monthly_quota === 0;
                        const pctRaw =
                          st.quota_usage_pct !== null && st.quota_usage_pct !== undefined
                            ? st.quota_usage_pct
                            : !isUnlimited && st.effective_monthly_quota > 0
                              ? (st.calls_this_month / st.effective_monthly_quota) * 100
                              : 0;
                        const pctClamped = Math.max(0, Math.min(100, Math.round(pctRaw)));
                        const barColor =
                          pctClamped >= 100
                            ? "bg-[#C0362C]"
                            : pctClamped >= 80
                              ? "bg-[#D97706]"
                              : "bg-[#0F7B4F]";

                        return (
                          <tr key={st.store_id} className="hover:bg-[#F6F7F6]/60">
                            <td className="py-3 px-4">
                              <div className="font-semibold text-[#111C16]">
                                {st.store_name}
                                <span className="ml-1 text-[11px] font-normal text-[#6E7B73] tnum">
                                  #{st.store_id}
                                </span>
                              </div>
                              <div className="text-xs text-[#526058] break-all">
                                {st.owner_identifier}
                              </div>
                            </td>
                            <td className="py-3 px-4 whitespace-nowrap">
                              <span className="px-2 py-0.5 rounded-[6px] bg-[#F1F3F1] text-xs font-semibold text-[#111C16]">
                                {formatAdminPlanLabel(st.plan_code)}
                              </span>
                            </td>
                            <td className="py-3 px-4 whitespace-nowrap tnum">
                              <div className="font-semibold">
                                {st.total_calls.toLocaleString("vi-VN")}
                              </div>
                              <div className="text-[11px] text-[#526058]">
                                Cloud: {st.cloud_calls} · Chặn: {st.blocked_calls}
                              </div>
                            </td>
                            <td className="py-3 px-4 whitespace-nowrap tnum">
                              <div className="font-semibold">
                                {st.total_tokens.toLocaleString("vi-VN")}
                              </div>
                              <div className="text-[11px] text-[#526058]">
                                Thực: {formatCompactCount(st.actual_tokens)} · Ước tính:{" "}
                                {formatCompactCount(st.estimated_fallback_tokens)}
                              </div>
                            </td>
                            <td className="py-3 px-4 whitespace-nowrap tnum">
                              <div className="font-semibold text-[#0F7B4F]">
                                {formatVnd(st.estimated_cost_vnd)}
                              </div>
                              <div className="text-[11px] text-[#526058]">
                                {formatUsd(st.estimated_cost_usd)}
                              </div>
                            </td>
                            <td className="py-3 px-4 tnum">
                              {isUnlimited ? (
                                <div className="space-y-1">
                                  <div className="flex items-center justify-between text-xs">
                                    <span className="font-semibold text-[#111C16]">
                                      {st.calls_this_month.toLocaleString("vi-VN")}
                                    </span>
                                    <span className="text-[#0F7B4F] font-medium">
                                      Không giới hạn
                                    </span>
                                  </div>
                                  <div className="h-1.5 w-full rounded-full bg-[#EBF4EF] overflow-hidden">
                                    <div className="h-full w-full bg-[#0F7B4F]/35 rounded-full" />
                                  </div>
                                </div>
                              ) : (
                                <div className="space-y-1">
                                  <div className="flex items-center justify-between text-xs">
                                    <span className="font-medium text-[#111C16]">
                                      {st.calls_this_month.toLocaleString("vi-VN")} /{" "}
                                      {st.effective_monthly_quota.toLocaleString("vi-VN")}
                                    </span>
                                    <span className="text-[#526058] font-semibold">
                                      {pctClamped}%
                                    </span>
                                  </div>
                                  <div className="h-1.5 w-full rounded-full bg-[#E3E7E4] overflow-hidden">
                                    <div
                                      className={`h-full rounded-full transition-all ${barColor}`}
                                      style={{ width: `${pctClamped}%` }}
                                    />
                                  </div>
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {/* Denied Reasons Breakdown Card */}
            <section className="xl:col-span-4 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
              <div className="flex items-start gap-2.5">
                <span className="w-8 h-8 rounded-[8px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] inline-flex items-center justify-center shrink-0">
                  <ShieldAlert className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                </span>
                <div>
                  <h3 className="text-sm sm:text-base font-semibold text-[#111C16]">
                    Lý do bị chặn / từ chối
                  </h3>
                  <p className="text-xs text-[#526058]">
                    Tổng hợp theo quy tắc bảo mật và hạn mức gói ({data.blocked_calls.toLocaleString("vi-VN")} lượt).
                  </p>
                </div>
              </div>

              {data.denied_reasons.length === 0 ? (
                <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-5 text-center text-xs text-[#526058]">
                  Không có lượt hỏi nào bị chặn trong khoảng thời gian này.
                </div>
              ) : (
                <ul className="space-y-3">
                  {data.denied_reasons.map((item) => {
                    const denominator = totalDeniedCount > 0 ? totalDeniedCount : 1;
                    const pct = Math.round((item.count / denominator) * 100);
                    return (
                      <li key={item.reason} className="space-y-1">
                        <div className="flex items-baseline justify-between gap-2 text-xs">
                          <span className="font-medium text-[#111C16]">
                            {formatDeniedReason(item.reason)}
                          </span>
                          <span className="font-semibold text-[#526058] tnum shrink-0">
                            {item.count.toLocaleString("vi-VN")} ({pct}%)
                          </span>
                        </div>
                        <div className="h-1.5 w-full rounded-full bg-[#F1F3F1] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[#D97706]"
                            style={{ width: `${Math.max(4, pct)}%` }}
                          />
                        </div>
                        <p className="font-mono text-[10px] text-[#6E7B73]">{item.reason}</p>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
}
