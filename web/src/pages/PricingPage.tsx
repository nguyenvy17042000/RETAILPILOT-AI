import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BarChart3,
  Check,
  ChevronDown,
  ChevronUp,
  FileCheck2,
  FileSpreadsheet,
  Link2,
  MessageSquare,
  Package,
  QrCode,
  ShieldCheck,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { SkeletonBar } from "../components/PageSkeleton";
import { PublicFooter, PublicHeader } from "../components/PublicLayout";
import { apiRequest, formatVnd, type PricingResponse } from "../lib/api";
import { useOptionalAuth } from "../lib/auth";
import { setPreferredPlan, type PaidPlanCode } from "../lib/planIntent";

const INCLUDED_FEATURES = [
  {
    icon: Link2,
    title: "Kết nối KiotViet & Excel / CSV",
    detail: "Đồng bộ tự động KiotViet hoặc nhập tệp từ Sapo, MISA, Sổ Bán Hàng, iPOS.",
  },
  {
    icon: BarChart3,
    title: "Dự báo bán hàng",
    detail: "Dự báo nhu cầu và doanh thu cho khung 7, 14 hoặc 30 ngày tới.",
  },
  {
    icon: Package,
    title: "Phát hiện hàng sắp hết & tồn nhiều",
    detail: "Cảnh báo sớm hàng cần nhập gấp và hàng tồn lâu đang đọng vốn.",
  },
  {
    icon: SlidersHorizontal,
    title: "Gợi ý nhập hàng theo vốn",
    detail: "Ưu tiên mặt hàng và số lượng phù hợp nhất với ngân sách bạn có.",
  },
  {
    icon: FileSpreadsheet,
    title: "Xuất & gửi đơn nhà cung cấp",
    detail: "Xuất Excel, PDF, gửi Zalo hoặc tạo phiếu nhập tạm trên KiotViet.",
  },
  {
    icon: MessageSquare,
    title: "Trợ lý AI",
    detail: "Hỏi đáp nhanh về doanh số, hàng tồn và phương án chia vốn.",
  },
];

const PAYMENT_TRUST_ITEMS = [
  {
    icon: QrCode,
    title: "Thanh toán VietQR",
    detail: "Chọn gói sau khi đăng nhập và quét mã bằng ứng dụng ngân hàng.",
  },
  {
    icon: ShieldCheck,
    title: "Không tự động thu phí",
    detail: "Bạn tự quyết định khi nào nâng cấp hoặc gia hạn, không lưu thẻ.",
  },
  {
    icon: FileCheck2,
    title: "Giữ lại lịch sử đơn",
    detail: "Khi hết hạn, bạn vẫn xem và tải lại các phiếu nhập đã tạo.",
  },
];

const PRICING_FAQS = [
  {
    question: "Dùng thử 14 ngày có cần trả tiền trước không?",
    answer:
      "Không. Bạn không cần cung cấp thẻ thanh toán khi đăng ký và hệ thống không tự động thu phí khi hết thời gian dùng thử.",
  },
  {
    question: "Tôi có thể chuyển từ gói tháng sang gói năm không?",
    answer:
      "Có. Bạn có thể chuyển sang Gói năm ngay trong mục Cài đặt → Gói dịch vụ bất cứ lúc nào để áp dụng chu kỳ 12 tháng tiết kiệm hơn.",
  },
  {
    question: "Chính sách hoàn tiền sau khi thanh toán hoạt động ra sao?",
    answer:
      "Bạn có thể gửi yêu cầu hoàn tiền trong vòng 14 ngày kể từ khi thanh toán thành công ngay tại mục Cài đặt → Gói dịch vụ → Lịch sử thanh toán.",
  },
  {
    question: "Hết hạn sử dụng thì dữ liệu và đơn hàng cũ có bị mất không?",
    answer:
      "Không. Dữ liệu và lịch sử đơn nhập đã chốt vẫn được giữ nguyên — bạn vẫn xem lại được các đơn cũ và tải lại tệp Excel, PDF hoặc tin nhắn Zalo.",
  },
];

const QUOTA_LINE_REGEX = /^(?:\d[\d.,]*\s*lượt hỏi Trợ lý AI|không giới hạn lượt hỏi Trợ lý AI)/i;

function formatPlanAiQuotaLine(quota: number, suffix: string): string {
  if (quota === 0) {
    return "Không giới hạn lượt hỏi Trợ lý AI";
  }
  return `${quota.toLocaleString("vi-VN")} lượt hỏi Trợ lý AI ${suffix}`;
}

function normalizeNeutralFeatureCopy(line: string): string {
  return line
    .replace(/cho\s+1\s+chi\s+nhánh\s+KiotViet/gi, "cho 1 cửa hàng (KiotViet hoặc Excel / CSV)")
    .replace(/Đồng bộ dữ liệu KiotViet tự động mỗi đêm/gi, "Hỗ trợ đồng bộ KiotViet tự động & nhập tệp Excel / CSV")
    .replace(/Hỗ trợ thiết lập kết nối KiotViet ban đầu/gi, "Hỗ trợ thiết lập dữ liệu cửa hàng ban đầu");
}

function resolvePlanFeatures(
  serverFeatures: string[] | undefined,
  quota: number,
  quotaLine: string,
  fallback: string[]
): string[] {
  if (Array.isArray(serverFeatures) && serverFeatures.length > 0) {
    return serverFeatures.map((line) => {
      const trimmed = line.trim();
      if (!QUOTA_LINE_REGEX.test(trimmed)) {
        return normalizeNeutralFeatureCopy(line);
      }
      if (quota > 0) {
        const numMatch = trimmed.match(/^(\d[\d.,]*)/);
        if (numMatch) {
          const parsed = Number.parseInt(numMatch[1].replace(/[.,]/g, ""), 10);
          if (parsed === quota) {
            return line;
          }
        }
      }
      return quotaLine;
    });
  }
  return fallback;
}

export function PricingPage() {
  const auth = useOptionalAuth();
  const isLoggedIn = Boolean(auth && !auth.loading && auth.user);
  const [openFaqIndex, setOpenFaqIndex] = useState<number | null>(0);

  const pricingQuery = useQuery<PricingResponse>({
    queryKey: ["pricing"],
    queryFn: () => apiRequest<PricingResponse>("/api/v1/pricing", { method: "GET" }),
    staleTime: 5 * 60 * 1000,
  });

  const data = pricingQuery.data;
  const trialDays = data?.trial_days ?? 14;
  const trialAiQuota = data?.trial_ai_quota ?? 50;
  const monthlyPlan = data?.plans.find((p) => p.plan_code === "starter_monthly");
  const yearlyPlan = data?.plans.find((p) => p.plan_code === "starter_yearly");

  const monthlyPrice = monthlyPlan?.price_vnd ?? 199000;
  const yearlyPrice = yearlyPlan?.price_vnd ?? 1990000;
  const yearlyMonthlyEquivalent = Math.round(yearlyPrice / 12 / 1000) * 1000;
  const yearlySavingsVnd = Math.max(0, monthlyPrice * 12 - yearlyPrice);
  const savingsPct =
    yearlyPlan?.savings_pct ??
    (monthlyPrice > 0 ? Math.round((yearlySavingsVnd / (monthlyPrice * 12)) * 100) : 17);

  const getPaidPlanHref = (plan: PaidPlanCode) =>
    isLoggedIn ? `/app/settings?section=billing&plan=${plan}` : `/register?plan=${plan}`;

  const handleSelectPaidPlan = (plan: PaidPlanCode) => {
    setPreferredPlan(plan);
  };

  const trialFeatures = [
    "Dự báo nhu cầu & gợi ý nhập hàng cơ bản cho 1 cửa hàng",
    formatPlanAiQuotaLine(trialAiQuota, "trong kỳ dùng thử"),
    "Chỉ hỗ trợ tải tệp Excel / CSV (không cần thẻ thanh toán)",
  ];
  const trialRestrictions = [
    "Chưa hỗ trợ kết nối đồng bộ tự động KiotViet",
    "Chưa hỗ trợ tạo phiếu nhập tạm trực tiếp lên KiotViet",
  ];

  const monthlyAiQuota = monthlyPlan?.ai_quota_monthly ?? 1000;
  const monthlyQuotaLine = formatPlanAiQuotaLine(monthlyAiQuota, "mỗi tháng");
  const monthlyFeatures = resolvePlanFeatures(
    monthlyPlan?.features,
    monthlyAiQuota,
    monthlyQuotaLine,
    [
      "Đầy đủ tính năng cho 1 cửa hàng",
      monthlyQuotaLine,
      "Hỗ trợ đồng bộ KiotViet tự động & nhập tệp Excel / CSV",
      "Gia hạn chủ động từng tháng",
    ]
  );

  const yearlyAiQuota = yearlyPlan?.ai_quota_monthly ?? 1000;
  const yearlyQuotaLine = formatPlanAiQuotaLine(yearlyAiQuota, "mỗi tháng");
  const yearlyFeatures = resolvePlanFeatures(
    yearlyPlan?.features,
    yearlyAiQuota,
    yearlyQuotaLine,
    [
      "Toàn bộ quyền lợi Gói tháng trong 12 tháng",
      yearlyQuotaLine,
      yearlySavingsVnd > 0
        ? `Tiết kiệm ${formatVnd(yearlySavingsVnd)} (khoảng ${savingsPct}%) mỗi năm`
        : `Tiết kiệm khoảng ${savingsPct}% so với đóng từng tháng`,
      "Hỗ trợ thiết lập dữ liệu cửa hàng ban đầu",
    ]
  );

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col overflow-x-clip">
      <PublicHeader activePage="pricing" />

      <main className="flex-1 max-w-[1200px] w-full mx-auto px-4 lg:px-6 py-8 lg:py-12 space-y-12">
        {/* Focused Page Title */}
        <section className="max-w-[760px] space-y-2.5">
          <h1 className="text-[28px] sm:text-[34px] font-semibold tracking-[-0.02em] text-[#111C16] leading-tight">
            Nhập hàng thông minh với chi phí hợp lý
          </h1>
          <p className="text-sm sm:text-base text-[#526058] leading-relaxed">
            Trải nghiệm miễn phí {trialDays} ngày qua tệp Excel / CSV với {trialAiQuota} lượt Trợ lý AI.
            <br className="hidden sm:inline" /> Nâng cấp gói trả phí để mở khóa kết nối tự động KiotViet và đầy đủ tính năng.
          </p>
        </section>

        {pricingQuery.isLoading ? (
          <div
            className="grid grid-cols-1 md:grid-cols-3 gap-6"
            aria-busy="true"
            aria-label="Đang tải bảng giá"
          >
            {[0, 1, 2].map((idx) => (
              <div
                key={idx}
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 flex flex-col justify-between gap-6 min-h-[360px]"
              >
                <div className="space-y-4">
                  <div className="space-y-2">
                    <SkeletonBar className="h-5 w-32" />
                    <SkeletonBar className="h-4 w-48" />
                  </div>
                  <div className="pt-4 border-t border-[#E3E7E4] space-y-2">
                    <SkeletonBar className="h-8 w-40" />
                    <SkeletonBar className="h-3.5 w-44" />
                  </div>
                  <div className="space-y-3 pt-1">
                    {[0, 1, 2, 3].map((row) => (
                      <div key={row} className="flex items-center gap-2.5">
                        <SkeletonBar className="h-4 w-4 rounded-[4px] shrink-0" />
                        <SkeletonBar className="h-3.5 flex-1" />
                      </div>
                    ))}
                  </div>
                </div>
                <SkeletonBar className="h-11 w-full rounded-[10px]" />
              </div>
            ))}
          </div>
        ) : pricingQuery.isError ? (
          <AlertBanner
            tone="error"
            title="Chưa tải được bảng giá từ máy chủ. Vui lòng thử tải lại."
            action={
              <button
                type="button"
                onClick={() => void pricingQuery.refetch()}
                className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-medium transition-colors duration-150 cursor-pointer shrink-0"
              >
                Thử lại
              </button>
            }
          />
        ) : (
          <>
            {/* 3 Clean, Horizontally Aligned Pricing Tiers */}
            <section aria-label="Các gói dịch vụ" className="grid grid-cols-1 md:grid-cols-3 gap-6 items-stretch">
              {/* Card 1: Free Trial */}
              <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 flex flex-col justify-between gap-6">
                <div className="space-y-5">
                  <div className="min-h-[54px] space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <h2 className="text-lg font-semibold text-[#111C16]">Dùng thử (Miễn phí)</h2>
                      <span className="px-2 py-0.5 rounded-[6px] bg-[#F4F6F5] border border-[#DCE3DF] text-[#526058] text-[11px] font-semibold">
                        Giới hạn tính năng
                      </span>
                    </div>
                    <p className="text-sm text-[#526058]">Chỉ dùng tải file Excel / CSV</p>
                  </div>

                  <div className="pt-4 border-t border-[#E3E7E4] min-h-[78px] space-y-1">
                    <p className="text-3xl font-semibold text-[#111C16] tnum leading-tight">
                      {formatVnd(0)}
                      <span className="text-sm font-normal text-[#526058]"> / {trialDays} ngày</span>
                    </p>
                    <p className="text-xs text-[#526058]">{trialDays} ngày miễn phí · không cần thẻ</p>
                  </div>

                  <ul className="space-y-2.5 pt-1">
                    {trialFeatures.map((feature) => (
                      <li key={feature} className="flex items-start gap-2.5 text-sm text-[#526058]">
                        <Check
                          className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                          strokeWidth={1.7}
                          aria-hidden="true"
                        />
                        <span>{feature}</span>
                      </li>
                    ))}
                    {trialRestrictions.map((limit) => (
                      <li key={limit} className="flex items-start gap-2.5 text-sm text-[#84918A]">
                        <X
                          className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                        <span>{limit}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <Link
                  to={isLoggedIn ? "/app" : "/register"}
                  className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#111C16] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150"
                >
                  <span>{isLoggedIn ? "Vào cửa hàng của bạn" : "Dùng thử miễn phí"}</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                </Link>
              </article>

              {/* Card 2: Monthly Plan */}
              <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 flex flex-col justify-between gap-6">
                <div className="space-y-5">
                  <div className="min-h-[54px] space-y-1">
                    <h2 className="text-lg font-semibold text-[#111C16]">
                      {monthlyPlan?.name || "Gói tháng"}
                    </h2>
                    <p className="text-sm text-[#526058]">Linh hoạt từng tháng</p>
                  </div>

                  <div className="pt-4 border-t border-[#E3E7E4] min-h-[78px] space-y-1">
                    <p className="text-3xl font-semibold text-[#111C16] tnum leading-tight">
                      {formatVnd(monthlyPrice)}
                      <span className="text-sm font-normal text-[#526058]"> / tháng</span>
                    </p>
                    <p className="text-xs text-[#526058]">Thanh toán theo tháng · gia hạn chủ động</p>
                  </div>

                  <ul className="space-y-2.5 pt-1">
                    {monthlyFeatures.map((feature) => (
                      <li key={feature} className="flex items-start gap-2.5 text-sm text-[#526058]">
                        <Check
                          className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                          strokeWidth={1.7}
                          aria-hidden="true"
                        />
                        <span>{feature}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <Link
                  to={getPaidPlanHref("starter_monthly")}
                  onClick={() => handleSelectPaidPlan("starter_monthly")}
                  className="min-h-[44px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150"
                >
                  <span>Chọn gói tháng</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                </Link>
              </article>

              {/* Card 3: Yearly Plan (Single Highlighted Tier, Aligned Title & Price Baseline) */}
              <article className="bg-[#0F7B4F] border border-[#0F7B4F] text-[#FFFFFF] rounded-[14px] p-6 flex flex-col justify-between gap-6">
                <div className="space-y-5">
                  <div className="min-h-[54px] space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <h2 className="text-lg font-semibold text-[#FFFFFF] whitespace-nowrap">
                        {yearlyPlan?.name || "Gói năm"}
                      </h2>
                      {savingsPct > 0 && (
                        <span className="text-xs font-semibold px-2 py-0.5 rounded-[6px] bg-[#0B613E] text-[#E4F3EB] tnum whitespace-nowrap">
                          -{savingsPct}%
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-[#E4F3EB]">Tiết kiệm chi phí nhất</p>
                  </div>

                  <div className="pt-4 border-t border-[#FFFFFF]/15 min-h-[78px] space-y-1">
                    <p className="text-3xl font-semibold text-[#FFFFFF] tnum leading-tight">
                      {formatVnd(yearlyPrice)}
                      <span className="text-sm font-normal text-[#E4F3EB]"> / năm</span>
                    </p>
                    <p className="text-xs text-[#E4F3EB] tnum">
                      Tương đương {formatVnd(yearlyMonthlyEquivalent)}/tháng
                    </p>
                  </div>

                  <ul className="space-y-2.5 pt-1">
                    {yearlyFeatures.map((feature) => (
                      <li key={feature} className="flex items-start gap-2.5 text-sm text-[#E4F3EB]">
                        <Check
                          className="w-4 h-4 text-[#FFFFFF] shrink-0 mt-0.5"
                          strokeWidth={1.7}
                          aria-hidden="true"
                        />
                        <span>{feature}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <Link
                  to={getPaidPlanHref("starter_yearly")}
                  onClick={() => handleSelectPaidPlan("starter_yearly")}
                  className="min-h-[44px] px-4 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150"
                >
                  <span>Chọn gói năm</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                </Link>
              </article>
            </section>

            {/* Shared Core Capabilities (Eliminates Card Repetition) */}
            <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 sm:p-8 space-y-6">
              <div className="space-y-1">
                <h2 className="text-xl font-semibold tracking-[-0.01em] text-[#111C16]">
                  Tất cả các gói đều bao gồm
                </h2>
                <p className="text-sm text-[#526058]">
                  Trọn bộ tính năng dự báo bán hàng, phân tích tồn kho và gợi ý nhập hàng theo vốn
                  cho 1 cửa hàng.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-6 gap-y-5 pt-5 border-t border-[#E3E7E4]">
                {INCLUDED_FEATURES.map(({ icon: Icon, title, detail }) => (
                  <div key={title} className="flex items-start gap-3">
                    <span className="w-8 h-8 rounded-[8px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0 mt-0.5">
                      <Icon className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                    </span>
                    <div className="space-y-0.5 min-w-0">
                      <h3 className="text-sm font-semibold text-[#111C16]">{title}</h3>
                      <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                        {detail}
                      </p>
                    </div>
                  </div>
                ))}
              </div>

              <p className="pt-4 border-t border-[#E3E7E4] text-xs text-[#526058] leading-relaxed">
                Mỗi gói áp dụng cho 1 cửa hàng (kết nối KiotViet hoặc nhập tệp Excel / CSV). Giá
                dịch vụ chưa bao gồm phí phần mềm bán hàng bên thứ ba nếu có.
              </p>
            </section>

            {/* Concise Payment Trust Block */}
            <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 sm:p-8 space-y-6">
              <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
                <div className="space-y-1">
                  <h2 className="text-xl font-semibold tracking-[-0.01em] text-[#111C16]">
                    Thanh toán an toàn và chủ động
                  </h2>
                  <p className="text-sm text-[#526058]">
                    Thông tin chuyển khoản VietQR chỉ hiển thị riêng cho từng cửa hàng sau khi bạn đăng
                    nhập và chọn gói.
                  </p>
                </div>
                <Link
                  to="/refund-policy"
                  className="text-xs sm:text-sm font-semibold text-[#0F7B4F] hover:underline whitespace-nowrap shrink-0"
                >
                  Chính sách thanh toán &amp; hoàn tiền →
                </Link>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-6 pt-5 border-t border-[#E3E7E4]">
                {PAYMENT_TRUST_ITEMS.map(({ icon: Icon, title, detail }) => (
                  <div key={title} className="space-y-2">
                    <Icon className="w-5 h-5 text-[#0F7B4F]" strokeWidth={1.5} aria-hidden="true" />
                    <h3 className="text-[15px] font-semibold text-[#111C16]">{title}</h3>
                    <p className="text-sm text-[#526058] leading-relaxed">{detail}</p>
                  </div>
                ))}
              </div>
            </section>

            {/* Interactive Accordion FAQ */}
            <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 sm:p-8 space-y-5">
              <div className="space-y-1">
                <h2 className="text-xl font-semibold tracking-[-0.01em] text-[#111C16]">
                  Câu hỏi thường gặp
                </h2>
                <p className="text-sm text-[#526058]">
                  Giải đáp nhanh trước khi bạn bắt đầu dùng thử.
                </p>
              </div>

              <div className="divide-y divide-[#E3E7E4] border-t border-[#E3E7E4]">
                {PRICING_FAQS.map((faq, idx) => {
                  const isOpen = openFaqIndex === idx;
                  const panelId = `pricing-faq-panel-${idx}`;
                  return (
                    <div key={faq.question}>
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        aria-controls={panelId}
                        onClick={() => setOpenFaqIndex((prev) => (prev === idx ? null : idx))}
                        className="w-full min-h-[52px] py-3.5 flex items-center justify-between gap-4 text-left hover:text-[#0F7B4F] transition-colors duration-150 cursor-pointer"
                      >
                        <span className="text-[15px] font-semibold text-[#111C16] leading-snug">
                          {faq.question}
                        </span>
                        {isOpen ? (
                          <ChevronUp
                            className="w-4 h-4 text-[#526058] shrink-0"
                            strokeWidth={1.7}
                            aria-hidden="true"
                          />
                        ) : (
                          <ChevronDown
                            className="w-4 h-4 text-[#526058] shrink-0"
                            strokeWidth={1.7}
                            aria-hidden="true"
                          />
                        )}
                      </button>
                      {isOpen && (
                        <div id={panelId} className="pb-4 pr-6 text-sm text-[#526058] leading-relaxed">
                          {faq.answer}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              <p className="pt-4 border-t border-[#E3E7E4] text-sm text-[#526058] leading-relaxed">
                Cần xem thêm hướng dẫn thêm dữ liệu cửa hàng hoặc câu hỏi chi tiết?{" "}
                <Link to="/help" className="font-semibold text-[#0F7B4F] hover:underline">
                  Mở Trung tâm trợ giúp →
                </Link>
              </p>
            </section>
          </>
        )}
      </main>

      <PublicFooter />
    </div>
  );
}
