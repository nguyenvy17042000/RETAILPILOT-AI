import {
  ClipboardList,
  Lightbulb,
  Package,
  Sparkles,
  TrendingUp,
  Wallet,
} from "lucide-react";

import type { SelectedProductContext } from "../../lib/workspace";

export interface SuggestedPromptItem {
  title: string;
  question: string;
  subtitle: string;
  icon: typeof Wallet;
}

export interface WelcomeStateProps {
  currentPage: string;
  missingCostCount?: number;
  selectedProduct?: SelectedProductContext | null;
  branchName?: string | null;
  dataSourceLabel?: string | null;
  disabled?: boolean;
  onSelectPrompt: (question: string) => void;
}

export function getContextualPrompts(
  currentPage: string,
  _missingCostCount = 0,
  selectedProduct?: SelectedProductContext | null
): SuggestedPromptItem[] {
  if (selectedProduct) {
    const productName = selectedProduct.productName;
    if (selectedProduct.status === "overstock") {
      return [
        {
          title: "Tại sao mặt hàng này bán chậm?",
          question: `Tại sao ${productName} đang bán chậm và tồn nhiều?`,
          subtitle: `Xem sức bán gần đây và nguyên nhân tồn cao của ${productName}.`,
          icon: Package,
        },
        {
          title: "Giảm giá bao nhiêu thì không bị lỗ?",
          question: `Nếu xả hàng ${productName} thì giảm giá tối đa bao nhiêu để không bị lỗ?`,
          subtitle: `Tính mức giảm giá an toàn theo giá nhập của ${productName}.`,
          icon: Wallet,
        },
        {
          title: "Có nên tạm dừng nhập thêm?",
          question: `Có nên tạm dừng nhập thêm ${productName} trong kỳ tới không?`,
          subtitle: `Kiểm tra số ngày đủ bán và vốn đang nằm trong tồn kho.`,
          icon: Lightbulb,
        },
        {
          title: "So sánh với nhóm bán chạy",
          question: `So sánh tốc độ bán của ${productName} với các mặt hàng cần ưu tiên tuần này.`,
          subtitle: `Xem nên dồn vốn sang nhóm hàng nào hiệu quả hơn.`,
          icon: TrendingUp,
        },
      ];
    }

    return [
      {
        title: `Tại sao cần nhập ${productName}?`,
        question: `Tại sao cần nhập thêm ${productName}?`,
        subtitle: `Xem tồn kho, số ngày đủ bán và nhu cầu dự kiến của ${productName}.`,
        icon: Lightbulb,
      },
      {
        title: "Nên nhập bao nhiêu cho kỳ tới?",
        question: `Với ${productName}, tôi nên nhập bao nhiêu để đủ bán mà không ôm tồn?`,
        subtitle: `Gợi ý số lượng phù hợp theo tốc độ bán thực tế.`,
        icon: ClipboardList,
      },
      {
        title: "Nếu vốn hạn chế có nên ưu tiên?",
        question: `Nếu tuần này vốn hạn chế thì có nên ưu tiên giữ ${productName} trong đơn nhập không?`,
        subtitle: `So sánh mức độ cấp thiết của mặt hàng này với các món khác.`,
        icon: Wallet,
      },
      {
        title: "Mặt hàng nào sắp hết hàng?",
        question: "Mặt hàng nào sắp hết hàng cần ưu tiên nhập tuần này?",
        subtitle: "Xem toàn bộ các mặt hàng có nguy cơ thiếu hàng sớm.",
        icon: Package,
      },
    ];
  }

  if (currentPage === "home" || currentPage === "forecast") {
    return [
      {
        title: "Tại sao doanh thu tuần này dự kiến thay đổi?",
        question: "Tại sao doanh thu tuần này dự kiến thay đổi so với mức trung bình gần đây?",
        subtitle: "Giải thích xu hướng bán hàng và các nhóm hàng đóng góp chính.",
        icon: TrendingUp,
      },
      {
        title: "Cuối tuần tôi cần chuẩn bị những gì?",
        question: "Cuối tuần tôi cần chuẩn bị nhập thêm những mặt hàng nào?",
        subtitle: "Ưu tiên các món bán nhanh dễ hết hàng trước cuối tuần.",
        icon: ClipboardList,
      },
      {
        title: "Mặt hàng nào sắp hết hàng?",
        question: "Mặt hàng nào sắp hết hàng cần ưu tiên nhập tuần này?",
        subtitle: "Danh sách mặt hàng có số ngày đủ bán thấp nhất.",
        icon: Package,
      },
      {
        title: "Nếu tuần này có 4 triệu thì nhập gì?",
        question: "Nếu tuần này chỉ có 4 triệu thì tôi nên nhập gì?",
        subtitle: "Gợi ý danh sách nhập hàng vừa khít ngân sách dự kiến.",
        icon: Wallet,
      },
    ];
  }

  if (currentPage === "orders") {
    return [
      {
        title: "Nếu chỉ có 4 triệu thì tôi nên nhập gì?",
        question: "Nếu chỉ có 4 triệu thì tôi nên nhập gì?",
        subtitle: "Tính phương án ưu tiên những mặt hàng thiết yếu trong 4 triệu.",
        icon: Wallet,
      },
      {
        title: "Tại sao cần nhập nhiều mặt hàng đứng đầu?",
        question: "Tại sao hệ thống đề xuất nhập nhiều mặt hàng đứng đầu trong đơn?",
        subtitle: "Giải thích theo tốc độ bán, tồn kho hiện tại và quy cách nhập.",
        icon: Lightbulb,
      },
      {
        title: "Nếu giảm 20% vốn thì giữ món nào?",
        question: "Nếu tôi giảm bớt 20% tiền vốn nhập hàng thì nên giữ những mặt hàng nào?",
        subtitle: "Tập trung vốn vào các mặt hàng sắp hết sớm nhất.",
        icon: ClipboardList,
      },
      {
        title: "Đơn nhập gần nhất gồm những gì?",
        question: "Đơn nhập gần nhất của cửa hàng gồm những mặt hàng nào?",
        subtitle: "Đối chiếu nhanh với đợt nhập hàng trước đó.",
        icon: Package,
      },
    ];
  }

  if (currentPage === "inventory") {
    return [
      {
        title: "Tại sao hàng tồn nhiều bán chậm?",
        question: "Những mặt hàng đang tồn nhiều vì sao bán chậm và đang ôm bao nhiêu vốn?",
        subtitle: "Rà soát các mặt hàng tồn lâu ngày cần giải phóng vốn.",
        icon: Package,
      },
      {
        title: "Giảm giá bao nhiêu thì không bị lỗ?",
        question: "Các mặt hàng tồn nhiều nên giảm giá tối đa bao nhiêu phần trăm để không bị lỗ?",
        subtitle: "Tính biên hòa vốn gộp cho từng mặt hàng tồn cao.",
        icon: Wallet,
      },
      {
        title: "Mặt hàng nào sắp hết trong 3 ngày tới?",
        question: "Mặt hàng nào còn đủ bán dưới 3 ngày cần nhập ngay?",
        subtitle: "Kiểm tra các mặt hàng có nguy cơ đứt hàng sớm.",
        icon: TrendingUp,
      },
      {
        title: "Lập phương án nhập hàng ưu tiên",
        question: "Lập phương án nhập hàng ưu tiên cho các mặt hàng sắp hết.",
        subtitle: "Chuyển nhanh sang bản nháp đơn nhập hàng để rà soát.",
        icon: ClipboardList,
      },
    ];
  }

  return [
    {
      title: "Nếu chỉ có 4 triệu thì tôi nên nhập gì?",
      question: "Nếu chỉ có 4 triệu thì tôi nên nhập gì?",
      subtitle: "Ưu tiên những mặt hàng cần thiết nhất theo số vốn bạn có.",
      icon: Wallet,
    },
    {
      title: "Mặt hàng nào đang tồn nhiều vốn?",
      question: "Mặt hàng nào đang ôm vốn nhiều nhất?",
      subtitle: "Xem hàng bán chậm và cách giải phóng vốn tồn kho.",
      icon: Package,
    },
    {
      title: "Tuần tới dự kiến bán bao nhiêu?",
      question: "Tuần tới dự kiến bán bao nhiêu?",
      subtitle: "Ước tính doanh thu và nhu cầu từng mặt hàng sắp tới.",
      icon: TrendingUp,
    },
    {
      title: "Gợi ý đơn nhập hàng tuần này",
      question: "Lập phương án nhập hàng mới cho tuần này",
      subtitle: "Nhận bản nháp đơn nhập hàng để kiểm tra trước khi đặt.",
      icon: ClipboardList,
    },
  ];
}

export function WelcomeState({
  currentPage,
  missingCostCount = 0,
  selectedProduct,
  branchName,
  dataSourceLabel,
  disabled = false,
  onSelectPrompt,
}: WelcomeStateProps) {
  const prompts = getContextualPrompts(currentPage, missingCostCount, selectedProduct);

  return (
    <div className="flex flex-col items-center text-center pt-4 sm:pt-8 pb-4 space-y-5 sm:space-y-6 w-full max-w-[740px] min-w-0 mx-auto">
      <div className="space-y-2.5 max-w-[460px]">
        <span className="w-11 h-11 rounded-[12px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center mx-auto">
          <Sparkles className="w-5 h-5" strokeWidth={1.8} aria-hidden="true" />
        </span>
        <h2 className="text-xl sm:text-[24px] font-semibold text-[#111C16] tracking-[-0.02em] leading-tight">
          {selectedProduct
            ? `Bạn muốn hỏi gì về ${selectedProduct.productName}?`
            : "Bạn muốn kiểm tra điều gì hôm nay?"}
        </h2>
        <p className="text-[13.5px] sm:text-[14px] text-[#526058] leading-relaxed">
          Trợ lý RetailPilot đọc trực tiếp dữ liệu bán hàng và tồn kho của cửa hàng để giúp bạn quyết định nhập hàng nhanh hơn.
        </p>
      </div>

      <div className="w-full grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-left">
        {prompts.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.title}
              type="button"
              disabled={disabled}
              onClick={() => onSelectPrompt(item.question)}
              className="p-3.5 rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F7FBF9] hover:border-[#0F7B4F]/45 disabled:opacity-60 flex flex-col items-start gap-2 transition-colors duration-150 cursor-pointer group"
            >
              <span className="w-8 h-8 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                <Icon className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
              </span>
              <span className="space-y-0.5">
                <span className="block text-[13.5px] font-semibold text-[#111C16] group-hover:text-[#0F7B4F] transition-colors leading-snug">
                  {item.title}
                </span>
                <span className="block text-[12.5px] text-[#526058] leading-snug">
                  {item.subtitle}
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {(dataSourceLabel || branchName) && (
        <p className="text-xs text-[#6E7B73]">
          {[dataSourceLabel ? `Nguồn dữ liệu: ${dataSourceLabel}` : null, branchName]
            .filter(Boolean)
            .join(" · ")}
        </p>
      )}
    </div>
  );
}
