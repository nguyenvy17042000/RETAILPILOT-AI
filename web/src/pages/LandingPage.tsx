import { QueryClient, QueryClientContext, useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileCheck2,
  FileSpreadsheet,
  Lock,
  Package,
  Play,
  Send,
  ShieldCheck,
  ShoppingCart,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
  Upload,
  Wallet,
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

const SHOWCASE_SCREENS = [
  {
    id: "dashboard",
    label: "1. Dự báo bán hàng",
    title: "Đọc ngay doanh thu 7 ngày tới, hàng sắp hết và hàng tồn nhiều trong 5 giây",
    caption:
      "Ảnh chụp thật giao diện Dự báo trên cửa hàng tạp hóa mẫu (7,5 tháng dữ liệu): dự báo 11,79 triệu, cảnh báo 5 món sắp hết sớm nhất trong 1,8 ngày và 10,7 triệu vốn đang nằm trong 2 món tồn lâu.",
    image: "/showcase/dashboard.png",
    icon: TrendingUp,
  },
  {
    id: "orders",
    label: "2. Nhập hàng theo vốn",
    title: "Nhập số tiền bạn có — hệ thống chọn đúng món ưu tiên & số lượng vừa khít vốn",
    caption:
      "Ảnh chụp thật giao diện Nhập hàng: nhập trực tiếp số vốn dự chi (hoặc chọn nhanh 3tr / 5tr / 10tr), xem ngay 5 mặt hàng cần nhập, lãi gộp dự kiến và nút So sánh với phương án khác.",
    image: "/showcase/orders.png",
    icon: ShoppingCart,
  },
  {
    id: "products",
    label: "3. Phân tích hàng hóa",
    title: "Phân loại rõ 4 nhóm trạng thái & máy tính xả hàng không bị lỗ",
    caption:
      "Ảnh chụp thật giao diện Hàng hóa: tách gọn Sắp hết, Tồn nhiều, Ổn định với hành động riêng theo từng trạng thái (Nhập thêm / Xử lý hàng tồn / Chi tiết).",
    image: "/showcase/products.png",
    icon: Package,
  },
  {
    id: "assistant",
    label: "4. Trợ lý AI theo ngữ cảnh",
    title: "Mở ngay ngăn kéo Trợ lý AI trên màn hình đang xem mà không mất ngữ cảnh",
    caption:
      "Ảnh chụp thật Trợ lý AI: đọc trực tiếp tồn kho & khung ngày đang chọn để trả lời bằng tiếng Việt dễ hiểu, kèm nút 1 chạm Ẩn giá vốn.",
    image: "/showcase/assistant.png",
    icon: Sparkles,
  },
] as const;

const BENCHMARK_PROOFS = [
  {
    value: "91,2%",
    label: "Độ khớp tổng lượng bán dự báo 7 ngày",
    detail:
      "Sai số WAPE 8,78% trên bộ dữ liệu tạp hóa mẫu 39 mặt hàng · 7.915 dòng hóa đơn (8 tháng, kiểm thử cuốn chiếu 4 mốc thời gian), thấp hơn trung bình 28 ngày (9,55%).",
  },
  {
    value: "99,95%",
    label: "Mức dùng sát ngân sách, 0 lỗi biên âm",
    detail:
      "Thử nghiệm chia vốn 6.000.000đ chi sát 5.997.000đ cho 15 mặt hàng ưu tiên, tuân thủ quy cách kiện/MOQ và chặn 100% mặt hàng có giá nhập ≥ giá bán.",
  },
  {
    value: "3 tệp mẫu",
    label: "Tự ghép cột từ nhiều phần mềm POS",
    detail:
      "Hỗ trợ kết nối tự động KiotViet hoặc tải tệp Excel/CSV từ Sapo, MISA eShop, Sổ Bán Hàng, iPOS kèm bộ 3 tệp mẫu đồng bộ mã hàng và hỗ trợ kỹ thuật trong ứng dụng.",
  },
] as const;

const CORE_QUESTIONS = [
  {
    icon: TrendingUp,
    title: "Sắp tới tôi bán được bao nhiêu?",
    description:
      "Dự báo nhu cầu và doanh thu 7, 14 hoặc 30 ngày tới dựa trên lịch sử bán hàng thực tế của cửa hàng.",
  },
  {
    icon: Package,
    title: "Mặt hàng nào sắp hết hoặc tồn nhiều?",
    description:
      "Cảnh báo sớm những mặt hàng sắp hết hàng bán và chỉ rõ hàng tồn lâu đang đọng vốn để bạn xử lý kịp lúc.",
  },
  {
    icon: Wallet,
    title: "Với số tiền đang có, tôi nên nhập gì?",
    description:
      "Chỉ cần nhập số vốn muốn chi, hệ thống gợi ý mặt hàng nên ưu tiên nhập và số lượng phù hợp nhất.",
  },
  {
    icon: ShoppingCart,
    title: "Tôi cần đặt hàng như thế nào?",
    description:
      "Chốt đơn nhập ngay trên điện thoại hoặc máy tính, xuất Excel/PDF, gửi Zalo cho nhà cung cấp hoặc tạo phiếu tạm KiotViet.",
  },
];

const STEPS = [
  {
    step: "01",
    icon: Upload,
    title: "Thêm dữ liệu cửa hàng",
    detail:
      "Kết nối tự động KiotViet trong 2 phút, hoặc tải tệp Excel / CSV xuất từ Sapo, MISA eShop, Sổ Bán Hàng, iPOS hay bảng tính của bạn.",
  },
  {
    step: "02",
    icon: SlidersHorizontal,
    title: "Xem dự báo & chọn mức vốn",
    detail:
      "Xem doanh thu dự kiến, mặt hàng sắp hết và danh sách gợi ý nhập hàng vừa đúng số tiền bạn dự định chi.",
  },
  {
    step: "03",
    icon: Send,
    title: "Chốt đơn & gửi nhà cung cấp",
    detail:
      "Chỉnh sửa số lượng theo ý muốn, xuất tệp Excel / PDF, sao chép gửi Zalo cho nhà cung cấp hoặc đẩy phiếu nhập tạm sang KiotViet.",
  },
];

const DATA_TRUST_POINTS = [
  {
    icon: FileCheck2,
    title: "Chỉ dùng dữ liệu cần thiết để dự báo",
    detail:
      "Hệ thống chỉ xử lý mã hàng, hóa đơn bán, tồn kho và giá nhập để tính toán nhu cầu — tự động bỏ qua thông tin cá nhân của khách mua lẻ.",
  },
  {
    icon: Lock,
    title: "Tách riêng dữ liệu từng cửa hàng",
    detail:
      "Dữ liệu bán hàng, tệp Excel tải lên và khóa kết nối của mỗi cửa hàng được lưu tách biệt và mã hóa an toàn.",
  },
  {
    icon: ShieldCheck,
    title: "Bạn toàn quyền kiểm soát Trợ lý AI",
    detail:
      "Chủ tiệm có thể bật chế độ Ẩn giá vốn, tắt/mở tính năng AI hoặc xem lại nhật ký sử dụng bất cứ lúc nào trong phần Cài đặt.",
  },
  {
    icon: FileSpreadsheet,
    title: "Chủ tiệm luôn là người chốt đơn cuối cùng",
    detail:
      "Mọi gợi ý nhập hàng đều ở trạng thái bản nháp để bạn kiểm tra và điều chỉnh — hệ thống không tự đặt hàng hay tự nhập kho.",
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
  const [activeShowcaseId, setActiveShowcaseId] =
    useState<(typeof SHOWCASE_SCREENS)[number]["id"]>("dashboard");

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
                Trợ lý dự báo bán hàng &amp; quyết định nhập hàng
              </p>

              <h1 className="text-[28px] sm:text-[38px] font-semibold tracking-[-0.02em] leading-[1.16] text-[#FFFFFF]">
                Biết sắp tới bán được bao nhiêu và nên nhập gì với số vốn bạn có.
              </h1>

              <p className="text-[15px] sm:text-base text-[#E4F3EB] leading-relaxed max-w-[520px]">
                Dùng được với KiotViet, Sapo, MISA eShop, Sổ Bán Hàng, iPOS hoặc tệp Excel có sẵn.
                Xem dự báo nhu cầu, phát hiện hàng sắp hết và lập đơn nhập gửi nhà cung cấp trong vài phút.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  to="/demo"
                  className="min-h-[46px] px-5 rounded-[10px] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap transition-colors duration-150"
                >
                  <Play className="w-4 h-4 fill-current shrink-0" aria-hidden="true" />
                  <span>Xem thử cửa hàng mẫu</span>
                </Link>
                <Link
                  to="/register"
                  className="min-h-[46px] px-5 rounded-[10px] bg-[#0B613E] hover:bg-[#094F32] text-[#FFFFFF] border border-[#FFFFFF]/25 text-sm font-medium inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-colors duration-150"
                >
                  <span>Dùng thử {trialDays} ngày</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                </Link>
              </div>

              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-[#E4F3EB]">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>Vào xem thử ngay, không cần đăng ký</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>Hỗ trợ KiotViet &amp; tệp Excel / CSV</span>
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

        {/* Real Product Screenshots Showcase + Interactive Sandbox CTA */}
        <section
          aria-label="Giao diện thực tế của RetailPilot AI"
          className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-5 sm:p-8 space-y-6"
        >
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="max-w-[640px] space-y-1.5">
              <p className="text-xs font-semibold uppercase tracking-[0.04em] text-[#0F7B4F]">
                Giao diện thực tế trong ứng dụng
              </p>
              <h2 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
                Xem tận mắt 4 màn hình cốt lõi — hoặc bấm thử ngay không cần đăng ký
              </h2>
              <p className="text-sm text-[#526058] leading-relaxed">
                Toàn bộ ảnh chụp dưới đây được lấy trực tiếp từ ứng dụng đang chạy với bộ dữ liệu
                cửa hàng tạp hóa mẫu 7,5 tháng.
              </p>
            </div>
            <Link
              to="/demo"
              className="min-h-[42px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 whitespace-nowrap shrink-0 transition-colors"
            >
              <Play className="w-3.5 h-3.5 fill-current shrink-0" aria-hidden="true" />
              <span>Mở cửa hàng mẫu để bấm thử</span>
            </Link>
          </div>

          <div
            role="tablist"
            aria-label="Chọn màn hình thực tế"
            className="grid grid-cols-2 lg:grid-cols-4 gap-2"
          >
            {SHOWCASE_SCREENS.map((screen) => {
              const Icon = screen.icon;
              const isActive = screen.id === activeShowcaseId;
              return (
                <button
                  key={screen.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setActiveShowcaseId(screen.id)}
                  className={`min-h-[42px] px-3.5 rounded-[10px] border text-left text-xs sm:text-[13px] font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer ${
                    isActive
                      ? "bg-[#EBF4EF] border-[#0F7B4F] text-[#0F7B4F]"
                      : "bg-[#F6F7F6] border-[#E3E7E4] text-[#526058] hover:bg-[#FFFFFF] hover:text-[#111C16]"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span className="truncate">{screen.label}</span>
                </button>
              );
            })}
          </div>

          {(() => {
            const activeScreen =
              SHOWCASE_SCREENS.find((s) => s.id === activeShowcaseId) ?? SHOWCASE_SCREENS[0];
            return (
              <div className="space-y-3">
                <div className="rounded-[12px] border border-[#E3E7E4] bg-[#F6F7F6] overflow-hidden shadow-[0_6px_24px_rgba(17,28,22,0.06)]">
                  <img
                    src={activeScreen.image}
                    alt={activeScreen.title}
                    loading="lazy"
                    className="w-full h-auto block"
                  />
                </div>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pt-1">
                  <div className="space-y-0.5 min-w-0">
                    <p className="text-sm font-semibold text-[#111C16]">{activeScreen.title}</p>
                    <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                      {activeScreen.caption}
                    </p>
                  </div>
                  <Link
                    to="/demo"
                    className="text-xs sm:text-sm font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1 whitespace-nowrap shrink-0"
                  >
                    <span>Tự bấm thử màn hình này</span>
                    <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                  </Link>
                </div>
              </div>
            );
          })()}

          {/* Honest, Verifiable Benchmark Proof (Explicitly labeled as sample dataset) */}
          <div className="pt-6 border-t border-[#E3E7E4] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-base font-semibold text-[#111C16]">
                Kết quả kiểm chứng kỹ thuật trên bộ dữ liệu mẫu
              </h3>
              <span className="px-2.5 py-1 rounded-[7px] bg-[#F6F7F6] border border-[#E3E7E4] text-[11px] font-medium text-[#526058]">
                Số liệu kiểm thử nội bộ · Không phải đánh giá khách hàng thật
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {BENCHMARK_PROOFS.map((proof) => (
                <div
                  key={proof.label}
                  className="rounded-[12px] bg-[#F8FAF9] border border-[#E3E7E4] p-4 space-y-1.5"
                >
                  <p className="text-2xl font-bold text-[#0F7B4F] tnum leading-tight">
                    {proof.value}
                  </p>
                  <p className="text-sm font-semibold text-[#111C16]">{proof.label}</p>
                  <p className="text-xs text-[#526058] leading-relaxed">{proof.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* 4 Core Questions RetailPilot AI Answers */}
        <section className="space-y-6">
          <div className="max-w-[640px] space-y-1.5">
            <h2 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
              Trả lời gọn 4 câu hỏi quan trọng nhất của chủ cửa hàng
            </h2>
            <p className="text-sm sm:text-base text-[#526058] leading-relaxed">
              Không thay thế phần mềm bán hàng của bạn — RetailPilot AI tập trung giúp bạn dự báo
              sức bán và quyết định nhập hàng chắc vốn hơn mỗi tuần.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-5">
            {CORE_QUESTIONS.map(({ icon: Icon, title, description }) => (
              <article
                key={title}
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 flex flex-col gap-2.5"
              >
                <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                  <Icon className="w-4.5 h-4.5" strokeWidth={1.6} aria-hidden="true" />
                </span>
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
              3 bước để lên đơn nhập hàng chắc vốn hơn
            </h2>
            <p className="text-sm text-[#526058]">
              Bắt đầu bằng dữ liệu từ phần mềm bán hàng hiện có, không cần nhập lại danh mục thủ công.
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
                Dùng thử miễn phí {trialDays} ngày qua tệp Excel / CSV (giới hạn 50 lượt Trợ lý AI). Nâng cấp gói trả phí để mở khóa đồng bộ KiotViet và đầy đủ tính năng.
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
                  Gói cơ bản (giới hạn tính năng): chỉ hỗ trợ tải tệp Excel / CSV, 50 lượt hỏi Trợ lý AI trong {trialDays} ngày, chưa gồm kết nối tự động KiotViet.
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
                  Dự báo nhu cầu, gợi ý nhập hàng theo vốn (hỗ trợ KiotViet &amp; Excel / CSV) và 1.000 lượt Trợ lý AI mỗi tháng.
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
                  Toàn bộ quyền lợi Gói tháng trong 12 tháng kèm hỗ trợ thiết lập dữ liệu ban đầu cho cửa hàng.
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
              Dùng thử miễn phí {trialDays} ngày bằng tệp Excel / CSV với 50 lượt hỏi Trợ lý AI — không cần thẻ thanh toán. Nâng cấp gói trả phí bất cứ lúc nào để mở khóa kết nối tự động KiotViet.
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
