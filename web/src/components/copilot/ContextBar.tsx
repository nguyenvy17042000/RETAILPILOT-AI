import {
  Calendar,
  Loader2,
  Lock,
  Package,
  Store,
  Wallet,
  X,
} from "lucide-react";

import { formatVnd } from "../../lib/api";
import type { HorizonDays, SelectedProductContext } from "../../lib/workspace";

export interface ContextBarProps {
  branchName: string;
  lastSyncedAt?: string | null;
  horizonDays: HorizonDays;
  effectiveBudgetVnd: number;
  conversationBudgetVnd?: number | null;
  conversationHorizonDays?: HorizonDays | null;
  aiCloudEnabled?: boolean;
  aiMaskCost: boolean;
  isOwner?: boolean;
  memoryCount?: number;
  onEnableFullAi?: () => Promise<void> | void;
  enablingFullAi?: boolean;
  onClickMemories?: () => void;
  onToggleMaskCost?: () => Promise<void> | void;
  maskingBusy?: boolean;
  analyzedSkus?: number;
  totalCatalogSkus?: number;
  missingCostCount?: number;
  selectedProduct?: SelectedProductContext | null;
  onClearSelectedProduct?: () => void;
}

export function ContextBar({
  branchName,
  horizonDays,
  effectiveBudgetVnd,
  conversationBudgetVnd = null,
  conversationHorizonDays = null,
  aiMaskCost,
  isOwner = false,
  onToggleMaskCost,
  maskingBusy = false,
  selectedProduct,
  onClearSelectedProduct,
}: ContextBarProps) {
  const displayedBudgetVnd =
    conversationBudgetVnd && conversationBudgetVnd > 0
      ? conversationBudgetVnd
      : effectiveBudgetVnd;
  const isConversationBudgetOverride = Boolean(
    conversationBudgetVnd &&
      conversationBudgetVnd > 0 &&
      Math.round(conversationBudgetVnd) !== Math.round(effectiveBudgetVnd)
  );
  const displayedHorizonDays = conversationHorizonDays ?? horizonDays;
  const isConversationHorizonOverride = Boolean(
    conversationHorizonDays && conversationHorizonDays !== horizonDays
  );

  return (
    <div className="w-full max-w-full min-w-0 overflow-x-hidden bg-[#FFFFFF] border-b border-[#E3E7E4] px-3.5 sm:px-4 lg:px-6 py-2.5 space-y-2 shrink-0">
      {/* Row 1: Clean Context Pills (Store · Horizon · Budget · Ẩn giá vốn) */}
      <div className="flex flex-wrap items-center gap-1.5 text-xs min-w-0 max-w-full">
        <span
          title="Chi nhánh KiotViet đang hoạt động"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#111C16] font-medium max-w-[180px] min-w-0"
        >
          <Store className="w-3.5 h-3.5 text-[#526058] shrink-0" strokeWidth={1.7} aria-hidden="true" />
          <span className="truncate">{branchName}</span>
        </span>

        <span
          title={
            isConversationHorizonOverride
              ? `Khung ngày đang phân tích trong hội thoại này · Mặc định cửa hàng: ${horizonDays} ngày`
              : "Khung thời gian dự báo đang áp dụng"
          }
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border font-medium tnum shrink-0 ${
            isConversationHorizonOverride
              ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F] font-semibold"
              : "bg-[#F6F7F6] border-[#E3E7E4] text-[#111C16]"
          }`}
        >
          <Calendar className="w-3.5 h-3.5 opacity-80 shrink-0" strokeWidth={1.7} aria-hidden="true" />
          <span>{displayedHorizonDays} ngày</span>
        </span>

        {displayedBudgetVnd > 0 && (
          <span
            title={
              isConversationBudgetOverride
                ? `Ngân sách đang phân tích trong hội thoại này · Mặc định cửa hàng: ${formatVnd(effectiveBudgetVnd)}`
                : "Ngân sách mặc định của cửa hàng"
            }
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border font-semibold tnum shrink-0 ${
              isConversationBudgetOverride
                ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                : "bg-[#F6F7F6] border-[#E3E7E4] text-[#111C16]"
            }`}
          >
            <Wallet
              className={`w-3.5 h-3.5 shrink-0 ${
                isConversationBudgetOverride ? "text-[#0F7B4F]" : "text-[#526058]"
              }`}
              strokeWidth={1.7}
              aria-hidden="true"
            />
            <span>{formatVnd(displayedBudgetVnd)}</span>
          </span>
        )}

        {isOwner && onToggleMaskCost ? (
          <button
            type="button"
            role="switch"
            aria-checked={aiMaskCost}
            disabled={maskingBusy}
            onClick={() => void onToggleMaskCost()}
            title={
              aiMaskCost
                ? "Đang ẩn giá vốn và số tiền khi hỏi Trợ lý AI — bấm để tắt"
                : "Đang cho phép Trợ lý AI đọc giá vốn — bấm để bật ẩn giá vốn"
            }
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border font-semibold transition-colors cursor-pointer disabled:opacity-60 shrink-0 ${
              aiMaskCost
                ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                : "bg-[#F6F7F6] hover:bg-[#ECEFED] border-[#E3E7E4] text-[#526058]"
            }`}
          >
            {maskingBusy ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
            ) : (
              <Lock className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            )}
            <span>{aiMaskCost ? "Ẩn giá vốn: Bật" : "Ẩn giá vốn: Tắt"}</span>
          </button>
        ) : aiMaskCost ? (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] font-semibold shrink-0">
            <Lock className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            <span>Đang ẩn giá vốn</span>
          </span>
        ) : null}
      </div>

      {/* Optional Active Product Context Pill */}
      {selectedProduct && (
        <div className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[8px] bg-[#F5FAF7] border border-[#C6DFD2] text-xs min-w-0 max-w-full">
          <span className="inline-flex items-center gap-1.5 min-w-0 text-[#0F7B4F] font-medium">
            <Package className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            <span className="truncate">
              Đang xem: <strong className="font-semibold">{selectedProduct.productName}</strong>
            </span>
          </span>
          {onClearSelectedProduct && (
            <button
              type="button"
              onClick={onClearSelectedProduct}
              aria-label="Bỏ ngữ cảnh sản phẩm đang xem"
              className="text-[#6E7B73] hover:text-[#111C16] cursor-pointer shrink-0"
            >
              <X className="w-3.5 h-3.5" strokeWidth={1.8} />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
