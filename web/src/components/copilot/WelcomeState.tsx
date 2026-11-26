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
  disabled?: boolean;
  onSelectPrompt: (question: string) => void;
}

export function getContextualPrompts(
  _currentPage: string,
  _missingCostCount = 0,
  selectedProduct?: SelectedProductContext | null
): SuggestedPromptItem[] {
  const coreCapabilities: SuggestedPromptItem[] = [
    {
      title: "Tối ưu vốn nhập hàng",
      question: "Nếu chỉ có 4 triệu thì nhập gì?",
      subtitle: "Nếu chỉ có 4 triệu thì nhập gì?",
      icon: Wallet,
    },
    {
      title: "Phân tích tồn kho",
      question: "Mặt hàng nào đang ôm vốn?",
      subtitle: "Mặt hàng nào đang ôm vốn?",
      icon: Package,
    },
    {
      title: "Dự báo bán hàng",
      question: "Tuần tới dự kiến bán bao nhiêu?",
      subtitle: "Tuần tới dự kiến bán bao nhiêu?",
      icon: TrendingUp,
    },
    {
      title: "Tạo đơn nhập hàng",
      question: "Lập phương án nhập hàng mới cho tuần này",
      subtitle: "Lập phương án nhập hàng mới.",
      icon: ClipboardList,
    },
  ];

  if (selectedProduct) {
    return [
      {
        title: `Phân tích ${selectedProduct.productName}`,
        question: `Tại sao cần nhập thêm ${selectedProduct.productName}?`,
        subtitle: `Xem tồn kho, nhu cầu và gợi ý nhập cho ${selectedProduct.productName}.`,
        icon: Lightbulb,
      },
      ...coreCapabilities.slice(0, 3),
    ];
  }

  return coreCapabilities;
}

export function WelcomeState({
  currentPage,
  missingCostCount = 0,
  selectedProduct,
  branchName,
  disabled = false,
  onSelectPrompt,
}: WelcomeStateProps) {
  const prompts = getContextualPrompts(currentPage, missingCostCount, selectedProduct);

  return (
    <div className="flex flex-col items-center text-center pt-4 sm:pt-12 pb-4 space-y-6 sm:space-y-7 w-full max-w-[740px] min-w-0 mx-auto">
      <div className="space-y-3 max-w-[460px]">
        <span className="w-12 h-12 rounded-[14px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center mx-auto">
          <Sparkles className="w-5 h-5" strokeWidth={1.8} aria-hidden="true" />
        </span>
        <h2 className="text-2xl sm:text-[26px] font-semibold text-[#111C16] tracking-[-0.02em] leading-tight">
          Hôm nay bạn muốn phân tích gì?
        </h2>
        <p className="text-[14.5px] text-[#526058] leading-relaxed">
          Trợ lý AI giúp bạn hiểu tình hình cửa hàng và đưa ra quyết định nhập hàng phù hợp.
        </p>
      </div>

      <div className="w-full grid grid-cols-1 sm:grid-cols-2 gap-3 text-left">
        {prompts.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.title}
              type="button"
              disabled={disabled}
              onClick={() => onSelectPrompt(item.question)}
              className="p-4 rounded-[14px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F7FBF9] hover:border-[#0F7B4F]/45 disabled:opacity-60 flex flex-col items-start gap-2 transition-colors duration-150 cursor-pointer group"
            >
              <span className="w-8 h-8 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                <Icon className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
              </span>
              <span className="space-y-0.5">
                <span className="block text-[14.5px] font-semibold text-[#111C16] group-hover:text-[#0F7B4F] transition-colors leading-snug">
                  {item.title}
                </span>
                <span className="block text-[13px] text-[#526058] leading-snug">
                  {item.subtitle}
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {branchName && (
        <p className="text-xs text-[#6E7B73]">
          Kết nối với KiotViet · {branchName}
        </p>
      )}
    </div>
  );
}
