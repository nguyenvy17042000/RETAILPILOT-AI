import { useQuery } from "@tanstack/react-query";
import {
  Info,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useState } from "react";

import { apiRequest } from "../lib/api";
import { useAuth } from "../lib/auth";

export interface CopilotUsageOut {
  month: string;
  used_this_month: number;
  monthly_limit: number;
  remaining: number;
  is_unlimited?: boolean;
  internal_calls?: number;
  cloud_llm_calls: number;
  blocked_count: number;
  estimated_tokens: number;
  plan_code: string;
  period_end?: string | null;
  quota_rule_note?: string;
  llm_configured: boolean;
  llm_model_label: string;
}

export interface CopilotAuditLogOut {
  id: number;
  store_id: number;
  user_id: number;
  user_role: string;
  session_id: number | null;
  question: string;
  intent: string;
  tools_called: string[];
  decision: string;
  denied_reason: string | null;
  used_cloud_llm: boolean;
  estimated_tokens: number;
  latency_ms: number;
  created_at: string;
}

export interface AiUsageAndAuditPanelProps {
  aiMaskCost?: boolean;
}

function formatDateVn(iso: string | null | undefined): string {
  if (!iso) {
    return "";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
  } catch {
    return date.toLocaleDateString("vi-VN");
  }
}

function formatAuditTimeVn(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  const tz = "Asia/Ho_Chi_Minh";
  const fmt = (d: Date, opts: Intl.DateTimeFormatOptions) => {
    try {
      return new Intl.DateTimeFormat("vi-VN", { ...opts, timeZone: tz }).format(d);
    } catch {
      return new Intl.DateTimeFormat("vi-VN", opts).format(d);
    }
  };
  const hhmm = fmt(date, { hour: "2-digit", minute: "2-digit", hour12: false });
  const dayKey = fmt(date, { day: "2-digit", month: "2-digit", year: "numeric" });
  const todayKey = fmt(new Date(), { day: "2-digit", month: "2-digit", year: "numeric" });
  if (dayKey === todayKey) {
    return `Hôm nay · ${hhmm}`;
  }
  const ddmm = fmt(date, { day: "2-digit", month: "2-digit" }).replace(/-/g, "/");
  return `${ddmm} · ${hhmm}`;
}

function formatBlockedReasonPlain(reason: string | null, decision: string): string {
  if (decision === "rate_limited" || reason === "rate_limit_exceeded") {
    return "Gửi câu hỏi quá nhanh, hệ thống tạm giới hạn tốc độ";
  }
  if (decision === "quota_exceeded" || reason === "monthly_quota_exceeded") {
    return "Đã đạt hạn mức lượt hỏi trong kỳ";
  }
  return "Nội dung không phù hợp với quyền truy cập dữ liệu cửa hàng";
}

export function AiUsageAndAuditPanel({ aiMaskCost = true }: AiUsageAndAuditPanelProps) {
  const { user, subscription } = useAuth();
  const isOwner = (user?.role || "owner").toLowerCase() === "owner";
  const [auditOpen, setAuditOpen] = useState(false);

  const usageQuery = useQuery<CopilotUsageOut>({
    queryKey: ["copilot-usage"],
    queryFn: () => apiRequest<CopilotUsageOut>("/api/v1/copilot/usage", { method: "GET" }),
  });

  const auditQuery = useQuery<CopilotAuditLogOut[]>({
    queryKey: ["copilot-audit"],
    queryFn: () =>
      apiRequest<CopilotAuditLogOut[]>("/api/v1/copilot/audit-logs", { method: "GET" }),
    enabled: isOwner,
  });

  const usage = usageQuery.data;
  const isUnlimited = Boolean(usage && (usage.is_unlimited || usage.monthly_limit === 0));
  const isPaidPlan =
    usage?.plan_code === "starter_monthly" ||
    usage?.plan_code === "starter_yearly" ||
    usage?.plan_code === "vip";
  const pct =
    usage && !isUnlimited && usage.monthly_limit > 0
      ? Math.min(100, Math.round((usage.used_this_month / usage.monthly_limit) * 100))
      : 0;

  const internalCalls =
    typeof usage?.internal_calls === "number"
      ? usage.internal_calls
      : usage
        ? Math.max(0, usage.used_this_month - usage.cloud_llm_calls)
        : 0;

  const periodEndText = formatDateVn(
    usage?.period_end || (isPaidPlan ? subscription?.current_period_end : subscription?.trial_ends_at)
  );

  const planBadge =
    usage?.plan_code === "vip"
      ? "Gói VIP"
      : usage?.plan_code === "starter_yearly"
        ? "Gói năm"
        : usage?.plan_code === "starter_monthly"
          ? "Gói tháng"
          : "Đang dùng thử";

  return (
    <div className="space-y-4">
      {/* Quota & Breakdown Card */}
      <section
        aria-label="Hạn mức Trợ lý AI"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-0.5">
            <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
              Lượt hỏi Trợ lý AI
            </h2>
            <p className="text-xs sm:text-sm text-[#526058]">
              Theo dõi hạn mức sử dụng Trợ lý nhập hàng của cửa hàng.
            </p>
          </div>
          {usage && (
            <span className="px-2.5 py-1 rounded-[8px] border border-[#E3E7E4] bg-[#F6F7F6] text-xs font-semibold text-[#526058]">
              {planBadge}
            </span>
          )}
        </div>

        {usageQuery.isLoading ? (
          <div className="h-24 rounded-[10px] bg-[#F6F7F6] animate-pulse" />
        ) : usage ? (
          <div className="space-y-4">
            {/* Hero Remaining Counter + Progress Bar */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                {isUnlimited ? (
                  <p className="text-2xl sm:text-[28px] font-bold text-[#0F7B4F] leading-tight">
                    Không giới hạn{" "}
                    <span className="text-base font-semibold text-[#526058]">lượt hỏi AI</span>
                  </p>
                ) : (
                  <p className="text-2xl sm:text-[28px] font-bold text-[#111C16] tnum leading-tight">
                    {usage.remaining.toLocaleString("vi-VN")}{" "}
                    <span className="text-base font-semibold text-[#526058]">lượt còn lại</span>
                  </p>
                )}
                <span className="text-xs sm:text-sm text-[#526058] tnum">
                  Đã sử dụng{" "}
                  <strong className="text-[#111C16] font-semibold">
                    {isUnlimited
                      ? `${usage.used_this_month.toLocaleString("vi-VN")} lượt tháng này`
                      : `${usage.used_this_month.toLocaleString("vi-VN")}/${usage.monthly_limit.toLocaleString("vi-VN")}`}
                  </strong>
                  {isUnlimited ? "" : " lượt"}
                  {periodEndText
                    ? isPaidPlan
                      ? ` · Làm mới ${periodEndText}`
                      : ` · Hết hạn ${periodEndText}`
                    : ""}
                </span>
              </div>

              {!isUnlimited && (
                <div className="h-2.5 rounded-full bg-[#ECEFED] overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-[width] duration-300 ${
                      pct >= 95 ? "bg-[#C0362C]" : pct >= 80 ? "bg-[#B45309]" : "bg-[#0F7B4F]"
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              )}
            </div>

            {/* Concise Usage Summary Line */}
            <p className="text-xs text-[#526058] tnum pt-0.5">
              Đã dùng{" "}
              <strong className="font-semibold text-[#111C16]">
                {usage.cloud_llm_calls.toLocaleString("vi-VN")} lượt
              </strong>{" "}
              chế độ thông minh và{" "}
              <strong className="font-semibold text-[#111C16]">
                {internalCalls.toLocaleString("vi-VN")} lượt
              </strong>{" "}
              chế độ cơ bản
              {usage.blocked_count > 0
                ? ` · ${usage.blocked_count.toLocaleString("vi-VN")} lượt được bảo vệ tự động`
                : ""}
              .
            </p>

            {/* Transparent Quota Rule */}
            <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-3.5 py-2.5 flex items-start gap-2 text-xs text-[#526058] leading-relaxed">
              <Info className="w-3.5 h-3.5 text-[#6E7B73] shrink-0 mt-0.5" strokeWidth={1.8} aria-hidden="true" />
              <span>
                {usage.quota_rule_note ||
                  (isPaidPlan
                    ? "Áp dụng chung cho tất cả câu hỏi Trợ lý AI, làm mới vào ngày 1 hàng tháng. Các lượt bị chặn bảo mật hoặc lỗi kết nối không bị trừ hạn mức."
                    : "Áp dụng chung cho tất cả câu hỏi Trợ lý AI trong suốt kỳ dùng thử 14 ngày. Các lượt bị chặn bảo mật hoặc lỗi kết nối không bị trừ hạn mức.")}
              </span>
            </div>
          </div>
        ) : (
          <p className="text-sm text-[#526058]">Không tải được thống kê lượt hỏi Trợ lý AI.</p>
        )}
      </section>

      {/* Owner-Only Collapsible Plain-Vietnamese AI Usage & Security Audit Log */}
      <section
        aria-label="Nhật ký sử dụng Trợ lý AI"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
      >
        <div className="p-5 sm:px-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
              Nhật ký sử dụng Trợ lý AI
            </h2>
            <p className="text-xs sm:text-sm text-[#526058] mt-0.5">
              {isOwner
                ? "Hiển thị phương thức xử lý và trạng thái bảo vệ dữ liệu từng lượt hỏi."
                : "Chỉ Chủ cửa hàng mới có quyền xem nhật ký sử dụng Trợ lý AI."}
            </p>
          </div>
          {isOwner && (
            <button
              type="button"
              aria-expanded={auditOpen}
              onClick={() => setAuditOpen((prev) => !prev)}
              className="min-h-[36px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#111C16] transition-colors cursor-pointer shrink-0"
            >
              {auditOpen ? "Thu gọn nhật ký" : "Xem nhật ký chi tiết"}
            </button>
          )}
        </div>

        {auditOpen && (
          <div className="border-t border-[#E3E7E4]">
            {!isOwner ? (
              <div className="p-6 text-sm text-[#526058]">
                Tài khoản nhân viên không thể xem nhật ký tương tác của toàn bộ cửa hàng.
              </div>
            ) : auditQuery.isLoading ? (
              <div className="p-5 space-y-3 animate-pulse">
                <div className="h-14 rounded-[10px] bg-[#F6F7F6]" />
                <div className="h-14 rounded-[10px] bg-[#F6F7F6]" />
              </div>
            ) : !auditQuery.data || auditQuery.data.length === 0 ? (
              <div className="p-6 text-sm text-[#526058]">
                Chưa có lượt hỏi nào được ghi nhận. Khi bạn trò chuyện với Trợ lý AI, lịch sử xử lý sẽ
                hiển thị tại đây để bạn kiểm tra tính minh bạch.
              </div>
            ) : (
              <ul className="divide-y divide-[#E3E7E4]">
                {auditQuery.data.map((row) => {
                  const isBlocked = row.decision !== "allowed";
                  const isCloud = !isBlocked && row.used_cloud_llm;

                  const statusText = isBlocked
                    ? "Đã chặn bảo mật"
                    : isCloud
                      ? aiMaskCost
                        ? "Trợ lý AI thông minh · Đang ẩn giá vốn"
                        : "Trợ lý AI thông minh"
                      : "Chế độ cơ bản";

                  const displayTitle = isBlocked
                    ? formatBlockedReasonPlain(row.denied_reason, row.decision)
                    : row.question;

                  return (
                    <li key={row.id} className="px-5 sm:px-6 py-3.5 flex items-start gap-3">
                      <span
                        className={`w-8 h-8 rounded-[8px] inline-flex items-center justify-center shrink-0 mt-0.5 ${
                          isBlocked
                            ? "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]"
                            : "bg-[#EBF4EF] text-[#0F7B4F] border border-[#D4E6DC]"
                        }`}
                      >
                        {isBlocked ? (
                          <ShieldAlert className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
                        ) : isCloud ? (
                          <Sparkles className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
                        ) : (
                          <ShieldCheck className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
                        )}
                      </span>

                      <div className="min-w-0 flex-1 space-y-0.5">
                        <p className="text-xs text-[#6E7B73] tnum">{formatAuditTimeVn(row.created_at)}</p>
                        <p className="text-sm font-semibold text-[#111C16] leading-snug break-words">
                          {displayTitle}
                        </p>
                        <p
                          className={`text-xs font-medium ${
                            isBlocked ? "text-[#B45309]" : "text-[#0F7B4F]"
                          }`}
                        >
                          {statusText}
                        </p>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
