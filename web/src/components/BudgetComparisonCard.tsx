import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowRight, Loader2, Plus, Scale } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import {
  apiRequest,
  formatVnd,
  type OrderCompareBudgetsResponse,
} from "../lib/api";
import type { HorizonDays } from "../lib/workspace";

export interface BudgetComparisonCardProps {
  horizonDays: HorizonDays;
  riskLevel: "conservative" | "expected" | "optimistic";
  currentBudgetVnd: number;
  enabled: boolean;
  onApplyBudget: (budgetVnd: number) => void;
  compact?: boolean;
  isInsideModal?: boolean;
}

function formatDigits(val: number): string {
  return val > 0 ? Math.round(val).toLocaleString("vi-VN") : "";
}

function parseDigits(raw: string): number {
  const digits = raw.replace(/\D/g, "");
  return digits ? Number(digits) : 0;
}

export function BudgetComparisonCard({
  horizonDays,
  riskLevel,
  currentBudgetVnd,
  enabled,
  onApplyBudget,
  compact = false,
  isInsideModal = false,
}: BudgetComparisonCardProps) {
  const [customBudgets, setCustomBudgets] = useState<number[] | null>(null);
  const [customInput, setCustomInput] = useState<string>("");
  const [pendingFocusBudget, setPendingFocusBudget] = useState<number | null>(null);

  const compareQuery = useQuery<OrderCompareBudgetsResponse>({
    queryKey: [
      "orders-compare-budgets",
      horizonDays,
      riskLevel,
      customBudgets ? customBudgets.join(",") : "default",
    ],
    queryFn: () =>
      apiRequest<OrderCompareBudgetsResponse>("/api/v1/orders/compare-budgets", {
        method: "POST",
        json: {
          horizon_days: horizonDays,
          risk_level: riskLevel,
          ...(customBudgets && customBudgets.length >= 2
            ? { budgets_vnd: customBudgets }
            : {}),
        },
      }),
    enabled,
    placeholderData: keepPreviousData,
    retry: false,
  });

  const data = compareQuery.data;
  const tiers = Array.isArray(data?.tiers) ? data.tiers : [];
  const [selectedIdx, setSelectedIdx] = useState<number>(1);

  useEffect(() => {
    if (tiers.length === 0) {
      return;
    }
    const targetBudget = pendingFocusBudget ?? currentBudgetVnd;
    let bestIdx = Math.min(1, tiers.length - 1);
    let bestDiff = Number.POSITIVE_INFINITY;
    tiers.forEach((t, idx) => {
      const diff = Math.abs(t.budget_vnd - targetBudget);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = idx;
      }
    });
    setSelectedIdx(bestIdx);
    if (pendingFocusBudget !== null && bestDiff < 10_000) {
      setPendingFocusBudget(null);
    }
  }, [tiers, currentBudgetVnd, pendingFocusBudget]);

  const handleAddCustomBudget = (e: FormEvent) => {
    e.preventDefault();
    const amount = parseDigits(customInput);
    if (amount < 100_000) {
      return;
    }
    const existing = tiers.map((t) => Math.round(t.budget_vnd));
    const alreadyExists = existing.some((v) => Math.abs(v - amount) < 10_000);
    if (alreadyExists) {
      setPendingFocusBudget(amount);
      setCustomInput("");
      return;
    }
    const merged = [...existing, amount].sort((a, b) => a - b);
    // Keep at most 6 budgets (backend max_length=6), always preserving the newly added amount
    const trimmed =
      merged.length <= 6
        ? merged
        : [
            ...merged.filter((v) => v !== amount).slice(0, 5),
            amount,
          ].sort((a, b) => a - b);
    setCustomBudgets(trimmed);
    setPendingFocusBudget(amount);
    setCustomInput("");
  };

  if (!data || tiers.length === 0) {
    if (!isInsideModal) {
      return null;
    }
    if (compareQuery.isError) {
      return (
        <div className="rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <p className="text-sm text-[#991B1B]">
            Không thể tải bảng so sánh các mức vốn lúc này. Vui lòng thử lại.
          </p>
          <button
            type="button"
            onClick={() => void compareQuery.refetch()}
            className="min-h-[36px] px-3.5 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-xs font-semibold text-[#991B1B] cursor-pointer shrink-0"
          >
            Thử lại
          </button>
        </div>
      );
    }
    return (
      <div className="py-10 flex flex-col items-center justify-center gap-2.5 text-sm text-[#526058]">
        <Loader2 className="w-5 h-5 animate-spin text-[#0F7B4F]" aria-hidden="true" />
        <span>Đang tính toán các phương án sử dụng vốn...</span>
      </div>
    );
  }

  const activeTier = tiers[Math.min(selectedIdx, tiers.length - 1)] ?? tiers[0];
  const maxRiskCount = Math.max(
    1,
    data.total_at_risk_before_order,
    ...tiers.map((t) => t.still_at_risk_count)
  );
  const isAlreadyCurrent = Math.abs(activeTier.budget_vnd - currentBudgetVnd) < 1_000;

  return (
    <section
      aria-label="So sánh các phương án sử dụng vốn"
      className={
        isInsideModal
          ? "space-y-4"
          : `${compact ? "pt-3" : "pt-4"} border-t border-[#E3E7E4] space-y-4`
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex items-center gap-1.5">
            <Scale className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.8} aria-hidden="true" />
            <h3 className="text-sm font-semibold text-[#111C16]">
              So sánh các phương án sử dụng vốn
            </h3>
          </div>
          <p className="text-xs text-[#526058]">
            Bạn muốn dành bao nhiêu vốn cho đợt nhập này? Xem rõ mức đánh đổi rủi ro thiếu hàng
          </p>
        </div>
        <span className="text-[11px] font-medium text-[#526058] px-2 py-0.5 rounded-[6px] bg-[#F4F6F5] border border-[#E3E7E4]">
          Tính từ dữ liệu cửa hàng
        </span>
      </div>

      {/* Budget tier selector pills + inline custom budget input */}
      <div className="flex flex-wrap items-center gap-2">
        <div
          role="group"
          aria-label="Chọn mức vốn so sánh"
          className="flex flex-wrap items-center gap-2"
        >
          {tiers.map((tier, idx) => {
            const active = idx === Math.min(selectedIdx, tiers.length - 1);
            return (
              <button
                key={tier.budget_vnd}
                type="button"
                aria-pressed={active}
                onClick={() => setSelectedIdx(idx)}
                className={`min-h-[36px] px-3.5 rounded-[9px] border text-xs sm:text-[13px] font-semibold tnum transition-colors cursor-pointer ${
                  active
                    ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                    : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                }`}
              >
                {tier.label}
              </button>
            );
          })}
        </div>

        <form
          onSubmit={handleAddCustomBudget}
          className="inline-flex items-center gap-1.5"
        >
          <div className="relative">
            <input
              type="text"
              inputMode="numeric"
              aria-label="Nhập mức vốn muốn so sánh"
              value={customInput}
              onChange={(e) => {
                const num = parseDigits(e.target.value);
                setCustomInput(num > 0 ? formatDigits(num) : "");
              }}
              placeholder="Nhập vốn khác..."
              className="w-[142px] min-h-[36px] pl-2.5 pr-6 rounded-[9px] border border-[#CFDAD4] bg-[#FFFFFF] text-xs sm:text-[13px] font-semibold text-[#111C16] tnum focus:outline-none focus:border-[#0F7B4F]"
            />
            <span className="absolute right-2 top-1/2 -translate-y-1/2 text-[11px] font-semibold text-[#6E7B73]">
              đ
            </span>
          </div>
          <button
            type="submit"
            disabled={parseDigits(customInput) < 100_000 || compareQuery.isFetching}
            className="min-h-[36px] px-3 rounded-[9px] border border-[#0F7B4F] bg-[#F2FAF6] hover:bg-[#E2F3EA] disabled:opacity-45 text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
            <span>So sánh</span>
          </button>
        </form>
      </div>

      {/* Clear Active vs Previewed budget context banner */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[9px] border border-[#E3E7E4] bg-[#F7F9F8] px-3 py-2 text-xs tnum">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="text-[#526058]">
            Phương án đang dùng:{" "}
            <strong className="text-[#111C16]">{formatVnd(currentBudgetVnd)}</strong>
          </span>
          <span className="text-[#526058]">
            Xem trước mức vốn:{" "}
            <strong className="text-[#0F7B4F]">{formatVnd(activeTier.budget_vnd)}</strong>
          </span>
        </div>
        {isAlreadyCurrent ? (
          <span className="inline-flex items-center px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold">
            Đang áp dụng
          </span>
        ) : (
          <span className="inline-flex items-center px-2 py-0.5 rounded-[6px] bg-[#FEF3C7] border border-[#FDE68A] text-[#92400E] text-[11px] font-semibold">
            Chưa áp dụng
          </span>
        )}
      </div>

      {/* 4 KPI summary metrics for selected tier (exact VND precision) */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 rounded-[10px] border border-[#E3E7E4] bg-[#FAFBF9] p-3.5 tnum">
        <div className="space-y-0.5">
          <span className="block text-[11px] text-[#526058]">Tiền nhập dự kiến</span>
          <span className="block text-base sm:text-lg font-bold text-[#0F7B4F]">
            {formatVnd(activeTier.spent_vnd)}
          </span>
        </div>
        <div className="space-y-0.5">
          <span className="block text-[11px] text-[#526058]">Vốn còn lại</span>
          <span className="block text-base sm:text-lg font-bold text-[#111C16]">
            {formatVnd(activeTier.remaining_vnd)}
          </span>
        </div>
        <div className="space-y-0.5">
          <span className="block text-[11px] text-[#526058]">Mặt hàng được bổ sung</span>
          <span className="block text-base sm:text-lg font-bold text-[#111C16]">
            {activeTier.restocked_item_count}
          </span>
        </div>
        <div className="space-y-0.5">
          <span className="block text-[11px] text-[#526058]">Hàng còn nguy cơ thiếu</span>
          <span
            className={`block text-base sm:text-lg font-bold ${
              activeTier.still_at_risk_count > 0 ? "text-[#B45309]" : "text-[#0F7B4F]"
            }`}
          >
            {activeTier.still_at_risk_count}
          </span>
        </div>
      </div>

      {/* Horizontal stockout risk comparison bars */}
      <div className="space-y-2">
        <span className="block text-xs font-semibold text-[#111C16]">
          So sánh rủi ro thiếu hàng
        </span>
        <div className="space-y-2">
          {tiers.map((tier, idx) => {
            const active = idx === Math.min(selectedIdx, tiers.length - 1);
            const widthPct =
              tier.still_at_risk_count > 0
                ? Math.max(8, Math.round((tier.still_at_risk_count / maxRiskCount) * 100))
                : 3;
            return (
              <button
                key={`bar-${tier.budget_vnd}`}
                type="button"
                onClick={() => setSelectedIdx(idx)}
                className={`w-full flex items-center gap-3 py-1 px-1.5 -mx-1.5 rounded-[8px] text-left transition-colors cursor-pointer ${
                  active ? "bg-[#F3F8F5]" : "hover:bg-[#F6F7F6]"
                }`}
              >
                <span
                  className={`w-16 sm:w-20 text-xs shrink-0 tnum ${
                    active ? "font-bold text-[#111C16]" : "font-medium text-[#526058]"
                  }`}
                >
                  {tier.label}
                </span>
                <span className="flex-1 h-3 rounded-full bg-[#E8ECEA] overflow-hidden block">
                  <span
                    className={`block h-full rounded-full transition-all ${
                      active ? "bg-[#0F7B4F]" : "bg-[#B7C7BE]"
                    }`}
                    style={{ width: `${widthPct}%` }}
                  />
                </span>
                <span
                  className={`w-24 text-right text-xs shrink-0 tnum ${
                    active ? "font-semibold text-[#111C16]" : "text-[#526058]"
                  }`}
                >
                  {tier.still_at_risk_count} mặt hàng
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Plain trade-off sentence + 1-click Apply */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pt-3 border-t border-[#E3E7E4]">
        <div className="space-y-0.5">
          <p className="text-xs text-[#526058] leading-relaxed">{activeTier.summary_text}</p>
          {!isAlreadyCurrent && (
            <p className="text-[11px] text-[#6E7B73]">
              Đơn nhập hiện tại chỉ thay đổi sau khi bạn bấm áp dụng.
            </p>
          )}
        </div>
        <button
          type="button"
          disabled={isAlreadyCurrent}
          onClick={() => onApplyBudget(activeTier.budget_vnd)}
          className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:bg-[#EBF4EF] disabled:text-[#0F7B4F] disabled:border disabled:border-[#C6DFD2] disabled:opacity-75 disabled:cursor-not-allowed text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap shrink-0 transition-colors cursor-pointer"
        >
          <span>
            {isAlreadyCurrent ? "Đang chọn mức này" : `Áp dụng mức ${activeTier.label}`}
          </span>
          {!isAlreadyCurrent && <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />}
        </button>
      </div>
    </section>
  );
}
