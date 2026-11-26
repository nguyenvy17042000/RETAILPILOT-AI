import { QueryClient, QueryClientContext, useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardList,
  FileCheck2,
  FileSpreadsheet,
  Link2,
  Lock,
  RefreshCw,
  Send,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import { useContext, useState } from "react";
import { Link } from "react-router-dom";

import { PublicFooter, PublicHeader } from "../components/PublicLayout";
import { apiRequest, formatVnd, type PricingResponse } from "../lib/api";

interface SampleOrderItem {
  name: string;
  reason: string;
  qty: string;
  cost: number;
  urgent: boolean;
  deferred?: boolean;
}

interface SampleBudgetPreset {
  id: "3_5m" | "5m" | "8m";
  label: string;
  budgetVnd: number;
  budgetNote: string;
  items: SampleOrderItem[];
}

const SAMPLE_PRESETS: SampleBudgetPreset[] = [
  {
    id: "3_5m",
    label: "3,5 triệu",
    budgetVnd: 3500000,
    budgetNote:
      "Còn dư 200.000đ — chưa đủ nhập kiện tối thiểu 12 chai Nước mắm (624.000đ), ưu tiên giữ 2 mặt hàng sắp hết.",
    items: [
      {
        name: "Sữa tươi tiệt trùng 48 hộp",
        reason: "Dự kiến hết sau 2 ngày",
        qty: "6 thùng",
        cost: 1920000,
        urgent: true,
      },
      {
        name: "Mì ăn liền 30 gói",
        reason: "Bán đều cuối tuần",
        qty: "12 thùng",
        cost: 1380000,
        urgent: true,
      },
      {
        name: "Nước mắm chai 500ml",
        reason: "Tạm hoãn để giữ trong mức vốn",
        qty: "0 chai",
        cost: 0,
        urgent: false,
        deferred: true,
      },
    ],
  },
  {
    id: "5m",
    label: "5 triệu",
    budgetVnd: 5000000,
    budgetNote: "Đủ vốn nhập 4 mặt hàng thiết yếu cho 7 ngày, giữ lại 150.000đ dự phòng.",
    items: [
      {
        name: "Sữa tươi tiệt trùng 48 hộp",
        reason: "Dự kiến hết sau 2 ngày",
        qty: "6 thùng",
        cost: 1920000,
        urgent: true,
      },
      {
        name: "Mì ăn liền 30 gói",
        reason: "Bán đều cuối tuần",
        qty: "12 thùng",
        cost: 1380000,
        urgent: true,
      },
      {
        name: "Nước mắm chai 500ml",
        reason: "Bổ sung đủ bán 7 ngày",
        qty: "20 chai",
        cost: 1040000,
        urgent: false,
      },
      {
        name: "Dầu ăn thực vật 1L",
        reason: "Tồn thấp, cần nhập kèm",
        qty: "12 chai",
        cost: 510000,
        urgent: false,
      },
    ],
  },
  {
    id: "8m",
    label: "8 triệu",
    budgetVnd: 8000000,
    budgetNote: "Đủ vốn nhập 6 mặt hàng với mức tồn an toàn hơn cho 10–14 ngày bán.",
    items: [
      {
        name: "Sữa tươi tiệt trùng 48 hộp",
        reason: "Ưu tiên nhập đủ bán 14 ngày",
        qty: "8 thùng",
        cost: 2560000,
        urgent: true,
      },
      {
        name: "Mì ăn liền 30 gói",
        reason: "Bán chạy cuối tuần",
        qty: "16 thùng",
        cost: 1840000,
        urgent: true,
      },
      {
        name: "Nước mắm chai 500ml",
        reason: "Bổ sung đủ bán 14 ngày",
        qty: "24 chai",
        cost: 1248000,
        urgent: false,
      },
      {
        name: "Nước ngọt lon thùng 24",
        reason: "Nhu cầu tăng cuối tuần",
        qty: "4 thùng",
        cost: 780000,
        urgent: false,
      },
      {
        name: "Dầu ăn thực vật 1L",
        reason: "Bổ sung đủ tồn tuần tới",
        qty: "18 chai",
        cost: 765000,
        urgent: false,
      },
      {
        name: "Gạo thơm ST25 túi 5kg",
        reason: "Giữ đủ tồn an toàn",
        qty: "4 túi",
        cost: 632000,
        urgent: false,
      },
    ],
  },
];

const BENEFITS = [
  {
    icon: RefreshCw,
    title: "Tự động cập nhật dữ liệu từ KiotViet",
    description:
      "Hóa đơn, tồn kho và hàng đang về được đồng bộ định kỳ theo chi nhánh. Không cần xuất Excel thủ công mỗi ngày.",
  },
  {
    icon: ClipboardList,
    title: "Nhập hàng vừa với ngân sách",
    description:
      "Biết hàng nào sắp hết, hàng nào đang tồn nhiều và nên ưu tiên nhập gì với số tiền đang có.",
  },
  {
    icon: Send,
    title: "Tạo phiếu nhập tạm trực tiếp trên KiotViet",
    description:
      "Duyệt đơn nhập đề xuất, tạo phiếu nhập tạm trên KiotViet, xuất tệp Excel nhập hàng hoặc gửi đơn cho nhà cung cấp qua Zalo.",
  },
];

const STEPS = [
  {
    step: "01",
    icon: Link2,
    title: "Kết nối cửa hàng KiotViet",
    detail:
      "Kết nối một lần, chọn chi nhánh và để hệ thống tự động đồng bộ dữ liệu bán hàng định kỳ.",
  },
  {
    step: "02",
    icon: SlidersHorizontal,
    title: "Xem gợi ý theo số vốn",
    detail:
      "Chọn ngân sách, xem hàng cần nhập và điều chỉnh số lượng trước khi chốt đơn.",
  },
  {
    step: "03",
    icon: FileSpreadsheet,
    title: "Tạo phiếu nhập tạm",
    detail:
      "Đẩy phiếu tạm sang KiotViet, xuất Excel nhập hàng hoặc gửi Zalo cho nhà cung cấp. Việc hoàn tất nhập kho vẫn do bạn xác nhận trên KiotViet.",
  },
];

const DATA_TRUST_POINTS = [
  {
    icon: FileCheck2,
    title: "Chỉ lấy dữ liệu cần thiết để phân tích",
    detail:
      "Đồng bộ mã hàng, hóa đơn bán, tồn kho và nhà cung cấp của chi nhánh bạn chọn để tính toán nhập hàng — không thu thập danh bạ khách mua lẻ.",
  },
  {
    icon: Lock,
    title: "Tách riêng dữ liệu từng cửa hàng",
    detail:
      "Khóa kết nối KiotViet được mã hóa khi lưu trữ; dữ liệu bán hàng và lịch sử đơn của mỗi cửa hàng được quản lý tách biệt.",
  },
  {
    icon: ShieldCheck,
    title: "Bạn toàn quyền kiểm soát Trợ lý AI",
    detail:
      "Chủ tiệm có thể bật chế độ Ẩn giá vốn, chuyển về Chế độ cơ bản hoặc xem lại toàn bộ nhật ký sử dụng bất cứ lúc nào trong Tài khoản.",
  },
  {
    icon: SlidersHorizontal,
    title: "Chủ tiệm luôn là người chốt cuối cùng",
    detail:
      "Hệ thống chỉ tạo phiếu nhập tạm trên KiotViet sau khi bạn xác nhận trong hộp thoại kiểm tra — không tự hoàn tất nhập kho.",
  },
];

const MAX_COLLAPSED_PREVIEW_ROWS = 3;
const FALLBACK_TRIAL_DAYS = 14;
const FALLBACK_MONTHLY_PRICE_VND = 199000;
const FALLBACK_YEARLY_PRICE_VND = 1990000;
const FALLBACK_YEARLY_SAVINGS_PCT = 17;
const FALLBACK_PRICING_QUERY_CLIENT = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

export function LandingPage() {
  const [selectedPresetId, setSelectedPresetId] = useState<SampleBudgetPreset["id"]>("5m");
  const [showAllSampleItems, setShowAllSampleItems] = useState(false);

  const existingQueryClient = useContext(QueryClientContext);
  const pricingQuery = useQuery<PricingResponse>(
    {
      queryKey: ["pricing"],
      queryFn: () => apiRequest<PricingResponse>("/api/v1/pricing", { method: "GET" }),
      staleTime: 5 * 60 * 1000,
      enabled: Boolean(existingQueryClient),
    },
    existingQueryClient ?? FALLBACK_PRICING_QUERY_CLIENT
  );

  const pricing = pricingQuery.data;
  const trialDays = pricing?.trial_days ?? FALLBACK_TRIAL_DAYS;
  const monthlyPlan = pricing?.plans.find((plan) => plan.plan_code === "starter_monthly");
  const yearlyPlan = pricing?.plans.find((plan) => plan.plan_code === "starter_yearly");
  const monthlyPrice = monthlyPlan?.price_vnd ?? FALLBACK_MONTHLY_PRICE_VND;
  const yearlyPrice = yearlyPlan?.price_vnd ?? FALLBACK_YEARLY_PRICE_VND;
  const savingsPct =
    yearlyPlan?.savings_pct ??
    (pricing && monthlyPrice > 0
      ? Math.max(0, Math.round(((monthlyPrice * 12 - yearlyPrice) / (monthlyPrice * 12)) * 100))
      : FALLBACK_YEARLY_SAVINGS_PCT);

  const activePreset =
    SAMPLE_PRESETS.find((preset) => preset.id === selectedPresetId) ?? SAMPLE_PRESETS[1];

  const selectedItems = activePreset.items.filter((item) => !item.deferred);
  const deferredItems = activePreset.items.filter((item) => item.deferred);
  const spendVnd = selectedItems.reduce((sum, item) => sum + item.cost, 0);
  const remainingVnd = Math.max(0, activePreset.budgetVnd - spendVnd);

  const hasHiddenItems = activePreset.items.length > MAX_COLLAPSED_PREVIEW_ROWS;
  const visibleItems =
    showAllSampleItems || !hasHiddenItems
      ? activePreset.items
      : activePreset.items.slice(0, MAX_COLLAPSED_PREVIEW_ROWS);
  const hiddenItems =
    showAllSampleItems || !hasHiddenItems
      ? []
      : activePreset.items.slice(MAX_COLLAPSED_PREVIEW_ROWS);
  const hiddenCostVnd = hiddenItems.reduce((sum, item) => sum + item.cost, 0);

  const visibleSelectedCount = visibleItems.filter((item) => !item.deferred).length;
  const displayCaption =
    selectedItems.length > visibleSelectedCount
      ? `Hiển thị ${visibleSelectedCount}/${selectedItems.length} mặt hàng chọn nhập`
      : deferredItems.length > 0
        ? `Chọn ${selectedItems.length} mặt hàng · tạm hoãn ${deferredItems.length}`
        : `Hiển thị đủ ${selectedItems.length}/${selectedItems.length} mặt hàng`;

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col overflow-x-clip">
      <PublicHeader activePage="landing" />

      <main className="flex-1 max-w-[1200px] w-full mx-auto px-4 lg:px-6 py-8 lg:py-12 space-y-14 lg:space-y-16">
        {/* Focal Product Hero (Green Canvas + Interactive Sample Order Preview) */}
        <section className="bg-[#0F7B4F] text-[#FFFFFF] rounded-[16px] p-5 sm:p-8 lg:p-12">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-center">
            <div className="lg:col-span-6 space-y-5 sm:space-y-6">
              <p className="text-xs sm:text-[13px] font-semibold uppercase tracking-[0.04em] text-[#E4F3EB]">
                Dành cho cửa hàng đang dùng KiotViet
              </p>

              <h1 className="text-[28px] sm:text-[38px] font-semibold tracking-[-0.02em] leading-[1.16] text-[#FFFFFF]">
                Biết cần nhập hàng gì, nhập bao nhiêu — vừa đúng số vốn bạn có.
              </h1>

              <p className="text-[15px] sm:text-base text-[#E4F3EB] leading-relaxed max-w-[520px]">
                Kết nối cửa hàng KiotViet, xem gợi ý nhập hàng dựa trên doanh số và tồn kho thực tế.
                Bạn duyệt đơn, RetailPilot AI tạo phiếu nhập tạm trực tiếp trên KiotViet.
              </p>

              <div className="flex flex-col sm:flex-row gap-3 pt-1">
                <Link
                  to="/register"
                  className="min-h-[46px] px-6 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150"
                >
                  <span>Dùng thử miễn phí {trialDays} ngày</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                </Link>
                <Link
                  to="/pricing"
                  className="min-h-[46px] px-5 rounded-[10px] bg-[#0B613E] hover:bg-[#094F32] text-[#FFFFFF] border border-[#FFFFFF]/20 text-sm font-medium inline-flex items-center justify-center transition-colors duration-150"
                >
                  Xem bảng giá
                </Link>
              </div>

              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-[#E4F3EB]">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>Không cần thẻ thanh toán</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>Kết nối KiotViet trong 2 phút</span>
                </span>
              </div>
            </div>

            {/* Crisp Mathematically Consistent Interactive Sample Purchase Order Card */}
            <div className="lg:col-span-6">
              <div className="bg-[#FFFFFF] text-[#111C16] rounded-[14px] shadow-[0_16px_40px_rgba(7,36,23,0.22)] p-4 sm:p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-[#111C16]">Gợi ý nhập hàng 7 ngày tới</p>
                  <span className="px-2 py-0.5 rounded-[6px] bg-[#F1F3F1] border border-[#E3E7E4] text-xs font-medium text-[#526058]">
                    Dữ liệu minh họa
                  </span>
                </div>

                {/* Interactive Sample Budget Switcher */}
                <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center sm:justify-between gap-2.5 bg-[#F6F7F6] border border-[#E3E7E4] rounded-[10px] p-2.5">
                  <span className="text-xs font-medium text-[#526058] pl-1 whitespace-nowrap">
                    Thử mức vốn có sẵn:
                  </span>
                  <div
                    role="group"
                    aria-label="Chọn mức vốn minh họa"
                    className="grid grid-cols-3 sm:inline-flex items-center gap-1.5"
                  >
                    {SAMPLE_PRESETS.map((preset) => {
                      const active = preset.id === activePreset.id;
                      return (
                        <button
                          key={preset.id}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            setSelectedPresetId(preset.id);
                            setShowAllSampleItems(false);
                          }}
                          className={`min-h-[40px] px-3.5 rounded-[8px] text-xs tnum whitespace-nowrap select-none touch-manipulation transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0F7B4F] focus-visible:ring-offset-1 cursor-pointer ${
                            active
                              ? "bg-[#0F7B4F] text-[#FFFFFF] font-semibold shadow-[0_1px_2px_rgba(7,36,23,0.18)]"
                              : "bg-[#FFFFFF]/80 text-[#3F4D45] border border-[#E3E7E4] hover:bg-[#FFFFFF] hover:text-[#111C16] hover:border-[#C7D0CA] font-medium"
                          }`}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Reconciled KPI Pair */}
                <div className="grid grid-cols-2 divide-x divide-[#E3E7E4] py-3 border-y border-[#E3E7E4]">
                  <div className="pr-3 sm:pr-4 min-w-0">
                    <p className="text-xs font-medium text-[#526058]">Tổng vốn nhập</p>
                    <p className="text-xl sm:text-[26px] font-semibold text-[#111C16] mt-1 tnum leading-none">
                      {formatVnd(spendVnd)}
                    </p>
                    <p className="text-xs text-[#0F7B4F] font-medium mt-1.5 tnum">
                      Còn dư {formatVnd(remainingVnd)}
                    </p>
                  </div>
                  <div className="pl-3 sm:pl-4 min-w-0 flex flex-col justify-between">
                    <p className="text-xs font-medium text-[#526058]">Mặt hàng chọn nhập</p>
                    <p className="text-xl sm:text-[26px] font-semibold text-[#111C16] mt-1 tnum leading-none">
                      {selectedItems.length}
                    </p>
                    <p className="text-xs text-[#526058] mt-1.5 tnum leading-snug">
                      {displayCaption}
                    </p>
                  </div>
                </div>

                {/* Itemized List with Exact Total Reconciliation */}
                <div className="divide-y divide-[#E3E7E4]">
                  {visibleItems.map((item) => (
                    <div
                      key={item.name}
                      className={`py-2.5 first:pt-0 last:pb-0 flex items-center justify-between gap-3 ${
                        item.deferred ? "opacity-65" : ""
                      }`}
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-[#111C16] truncate">{item.name}</p>
                        <p
                          className={`text-xs mt-0.5 leading-snug ${
                            item.urgent ? "text-[#C0362C] font-medium" : "text-[#526058]"
                          }`}
                        >
                          {item.reason}
                        </p>
                      </div>
                      <div className="text-right shrink-0">
                        <p
                          className={`text-sm font-semibold tnum ${
                            item.deferred ? "text-[#526058]" : "text-[#0F7B4F]"
                          }`}
                        >
                          {item.qty}
                        </p>
                        <p className="text-xs text-[#526058] tnum">{formatVnd(item.cost)}</p>
                      </div>
                    </div>
                  ))}

                  {hasHiddenItems && (
                    <div className="pt-2.5">
                      <button
                        type="button"
                        aria-expanded={showAllSampleItems}
                        onClick={() => setShowAllSampleItems((prev) => !prev)}
                        className="w-full min-h-[36px] px-2.5 rounded-[8px] bg-[#F6F7F6] hover:bg-[#ECEFED] border border-[#E3E7E4] flex items-center justify-between gap-2 text-xs font-medium text-[#111C16] transition-colors duration-150 cursor-pointer"
                      >
                        <span className="inline-flex items-center gap-1.5 text-[#0F7B4F] font-semibold">
                          {showAllSampleItems ? (
                            <>
                              <ChevronUp className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                              <span>Thu gọn danh sách minh họa</span>
                            </>
                          ) : (
                            <>
                              <ChevronDown className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                              <span>+ {hiddenItems.length} mặt hàng khác trong đơn</span>
                            </>
                          )}
                        </span>
                        {!showAllSampleItems && (
                          <span className="font-semibold text-[#111C16] tnum shrink-0">
                            {formatVnd(hiddenCostVnd)}
                          </span>
                        )}
                      </button>
                    </div>
                  )}
                </div>

                {/* Capital-Fit Explanation Note (handles min-pack / leftover clarity) */}
                <p className="pt-3 border-t border-[#E3E7E4] text-xs text-[#526058] leading-relaxed tnum">
                  {activePreset.budgetNote}
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* 3 Crisp Shop-Owner Benefits */}
        <section className="space-y-6">
          <div className="max-w-[580px] space-y-1.5">
            <h2 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
              Giúp chủ tiệm quyết định nhập hàng nhanh và chắc vốn hơn
            </h2>
            <p className="text-sm sm:text-base text-[#526058] leading-relaxed">
              Mọi con số đều trình bày dễ hiểu, xem gọn trên điện thoại ngay tại quầy.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {BENEFITS.map(({ icon: Icon, title, description }) => (
              <article
                key={title}
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 flex flex-col gap-2.5"
              >
                <Icon className="w-5 h-5 text-[#0F7B4F] shrink-0" strokeWidth={1.5} aria-hidden="true" />
                <h3 className="text-base font-semibold text-[#111C16] leading-snug pt-0.5">
                  {title}
                </h3>
                <p className="text-sm text-[#526058] leading-relaxed">{description}</p>
              </article>
            ))}
          </div>
        </section>

        {/* 3 Simple Steps */}
        <section
          id="cach-hoat-dong"
          className="scroll-mt-20 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 sm:p-8 space-y-6"
        >
          <div className="space-y-1">
            <h2 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
              3 bước để nhập hàng thông minh hơn
            </h2>
            <p className="text-sm text-[#526058]">
              Kết nối một lần, duyệt đơn theo vốn có sẵn và tạo phiếu tạm ngay trên máy tính hoặc
              điện thoại.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-6 pt-5 border-t border-[#E3E7E4]">
            {STEPS.map(({ step, icon: Icon, title, detail }) => (
              <div key={step} className="space-y-2.5">
                <div className="inline-flex items-center gap-2 text-xs font-semibold text-[#0F7B4F] tnum">
                  <Icon className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>Bước {step}</span>
                </div>
                <h3 className="text-base font-semibold text-[#111C16]">{title}</h3>
                <p className="text-sm text-[#526058] leading-relaxed">{detail}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Data Privacy & Processing Transparency Section */}
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 sm:p-8 space-y-6">
          <div className="max-w-[660px] space-y-1.5">
            <h2 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
              Dữ liệu kinh doanh của bạn được xử lý như thế nào?
            </h2>
            <p className="text-sm text-[#526058] leading-relaxed">
              Số liệu bán hàng và giá nhập là tài sản quan trọng của cửa hàng. RetailPilot AI tách
              rõ dữ liệu cần phân tích và luôn để chủ tiệm quyết định cuối cùng.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-6 pt-5 border-t border-[#E3E7E4]">
            {DATA_TRUST_POINTS.map(({ icon: Icon, title, detail }) => (
              <div key={title} className="flex items-start gap-3.5">
                <Icon
                  className="w-5 h-5 text-[#0F7B4F] shrink-0 mt-0.5"
                  strokeWidth={1.5}
                  aria-hidden="true"
                />
                <div className="space-y-1">
                  <h3 className="text-[15px] font-semibold text-[#111C16]">{title}</h3>
                  <p className="text-sm text-[#526058] leading-relaxed">{detail}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Concise Pricing Summary Section (links to standalone /pricing for full FAQ) */}
        <section
          id="bang-gia"
          aria-label="Tóm tắt bảng giá"
          className="scroll-mt-20 space-y-6"
        >
          <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-3">
            <div className="max-w-[580px] space-y-1.5">
              <h2 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
                Chi phí minh bạch cho cửa hàng
              </h2>
              <p className="text-sm sm:text-base text-[#526058] leading-relaxed">
                Dùng thử miễn phí {trialDays} ngày đầy đủ tính năng. Không cần thẻ, không tự động thu phí.
              </p>
            </div>
            <Link
              to="/pricing"
              className="text-sm font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1.5 whitespace-nowrap shrink-0"
            >
              <span>Xem bảng giá chi tiết &amp; câu hỏi thường gặp</span>
              <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5 items-stretch">
            <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2">
                <h3 className="text-base font-semibold text-[#111C16]">Dùng thử</h3>
                <p className="text-2xl font-semibold text-[#111C16] tnum">
                  {formatVnd(0)}
                  <span className="text-xs font-normal text-[#526058]"> / {trialDays} ngày</span>
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Đầy đủ tính năng cho 1 chi nhánh KiotViet và 100 lượt Trợ lý AI trong {trialDays} ngày.
                </p>
              </div>
              <Link
                to="/register"
                className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] hover:bg-[#F6F7F6] text-sm font-semibold text-[#111C16] inline-flex items-center justify-center transition-colors"
              >
                Bắt đầu dùng thử
              </Link>
            </article>

            <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2">
                <h3 className="text-base font-semibold text-[#111C16]">
                  {monthlyPlan?.name || "Gói tháng"}
                </h3>
                <p className="text-2xl font-semibold text-[#111C16] tnum">
                  {formatVnd(monthlyPrice)}
                  <span className="text-xs font-normal text-[#526058]"> / tháng</span>
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Đồng bộ KiotViet mỗi đêm, tối ưu đơn nhập theo vốn và 1.000 lượt Trợ lý AI mỗi tháng.
                </p>
              </div>
              <Link
                to="/register?plan=starter_monthly"
                className="min-h-[40px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-sm font-semibold text-[#0F7B4F] inline-flex items-center justify-center transition-colors"
              >
                Chọn gói tháng
              </Link>
            </article>

            <article className="bg-[#FFFFFF] border-2 border-[#0F7B4F] rounded-[12px] p-5 flex flex-col justify-between gap-4">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-[#111C16]">
                    {yearlyPlan?.name || "Gói năm"}
                  </h3>
                  {savingsPct > 0 && (
                    <span className="px-2 py-0.5 rounded-[6px] bg-[#0F7B4F] text-[#FFFFFF] text-[11px] font-semibold tnum">
                      Tiết kiệm {savingsPct}%
                    </span>
                  )}
                </div>
                <p className="text-2xl font-semibold text-[#0F7B4F] tnum">
                  {formatVnd(yearlyPrice)}
                  <span className="text-xs font-normal text-[#526058]"> / năm</span>
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Toàn bộ quyền lợi Gói tháng trong 12 tháng kèm hỗ trợ thiết lập kết nối KiotViet ban đầu.
                </p>
              </div>
              <Link
                to="/register?plan=starter_yearly"
                className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-sm font-semibold text-[#FFFFFF] inline-flex items-center justify-center transition-colors"
              >
                Chọn gói năm
              </Link>
            </article>
          </div>
        </section>

        {/* Calm Closing CTA Band */}
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 sm:p-8 flex flex-col md:flex-row md:items-center md:justify-between gap-6">
          <div className="space-y-1 max-w-[580px]">
            <h2 className="text-xl sm:text-2xl font-semibold text-[#111C16]">
              Bắt đầu lên đơn nhập hàng vừa đúng số vốn bạn có
            </h2>
            <p className="text-sm text-[#526058] leading-relaxed">
              Dùng thử miễn phí {trialDays} ngày đầy đủ tính năng cho 1 chi nhánh KiotViet. Không cần thẻ
              thanh toán, không tự động thu phí.
            </p>
          </div>

          <div className="flex flex-col sm:flex-row gap-3 shrink-0">
            <Link
              to="/register"
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150"
            >
              <span>Dùng thử miễn phí {trialDays} ngày</span>
              <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
            </Link>
            <Link
              to="/login"
              className="min-h-[44px] px-5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#111C16] text-sm font-medium inline-flex items-center justify-center transition-colors duration-150"
            >
              Đăng nhập
            </Link>
          </div>
        </section>
      </main>

      <PublicFooter />
    </div>
  );
}
