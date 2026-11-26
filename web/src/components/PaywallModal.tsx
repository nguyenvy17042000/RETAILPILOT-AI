import { useQuery } from "@tanstack/react-query";
import { Check, CreditCard, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  apiRequest,
  formatVnd,
  onPaywallRequired,
  type PricingPlanOut,
  type PricingResponse,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { getPreferredPlan, setPreferredPlan, type PaidPlanCode } from "../lib/planIntent";
import { AlertBanner } from "./AlertBanner";

export interface PaywallModalProps {
  open?: boolean;
  onClose?: () => void;
}

export function PaywallModal({ open = false, onClose }: PaywallModalProps) {
  const { user, subscription } = useAuth();
  const navigate = useNavigate();

  const isOwner = (user?.role || "owner").toLowerCase() === "owner";
  const isActiveVip =
    subscription?.status === "active" && subscription?.plan_code === "vip";
  const isActiveYearly =
    subscription?.status === "active" && subscription?.plan_code === "starter_yearly";
  const isActiveMonthly =
    subscription?.status === "active" && subscription?.plan_code === "starter_monthly";

  const [triggeredOpen, setTriggeredOpen] = useState(false);
  const [triggerReason, setTriggerReason] = useState<string | null>(null);
  const [selectedPlan, setSelectedPlan] = useState<PaidPlanCode>(() =>
    isActiveYearly ? "starter_yearly" : getPreferredPlan() ?? "starter_monthly"
  );

  const isOpen = open || triggeredOpen;
  const effectivePlan: PaidPlanCode = isActiveYearly ? "starter_yearly" : selectedPlan;

  useEffect(() => {
    return onPaywallRequired((detail) => {
      setTriggerReason(
        detail ||
          "Gói dùng thử hoặc gói trả phí đã hết hạn. Vui lòng nâng cấp để tiếp tục sử dụng đầy đủ tính năng."
      );
      setTriggeredOpen(true);
    });
  }, []);

  const handleClose = useCallback(() => {
    setTriggeredOpen(false);
    onClose?.();
  }, [onClose]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    if (isActiveYearly) {
      setSelectedPlan("starter_yearly");
    } else {
      const preferred = getPreferredPlan();
      if (preferred) {
        setSelectedPlan(preferred);
      }
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        handleClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isActiveYearly, handleClose]);

  const pricingQuery = useQuery<PricingResponse>({
    queryKey: ["pricing"],
    queryFn: () => apiRequest<PricingResponse>("/api/v1/pricing", { method: "GET" }),
    enabled: isOpen && isOwner && !isActiveVip,
    staleTime: 5 * 60 * 1000,
  });

  if (!isOpen) {
    return null;
  }

  const plans: PricingPlanOut[] = (pricingQuery.data?.plans ?? []).filter(
    (p) => p.plan_code === "starter_monthly" || p.plan_code === "starter_yearly"
  );
  const monthlyPlan = plans.find((p) => p.plan_code === "starter_monthly");

  const handleContinueCheckout = () => {
    setPreferredPlan(effectivePlan);
    handleClose();
    navigate(`/app/checkout?plan=${encodeURIComponent(effectivePlan)}`);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#111C16]/45 backdrop-blur-[2px] overflow-y-auto">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="paywall-modal-title"
        className="rp-modal-in w-full max-w-[540px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] shadow-[0_20px_50px_rgba(17,28,22,0.18)] overflow-hidden my-auto"
      >
        <div className="bg-[#FFFFFF] border-b border-[#E3E7E4] px-6 py-4 flex items-start justify-between gap-4">
          <div className="space-y-1">
            <h2
              id="paywall-modal-title"
              className="text-base font-semibold text-[#111C16] leading-snug"
            >
              {isActiveYearly ? "Gia hạn Gói năm" : "Nâng cấp gói cho cửa hàng"}
            </h2>
            <p className="text-[13px] text-[#526058] leading-relaxed">
              {triggerReason ||
                (isActiveYearly
                  ? "Cửa hàng đang sử dụng Gói năm. Bạn có thể gia hạn cộng dồn thêm 365 ngày qua VietQR."
                  : "Chọn gói phù hợp và chuyển sang màn hình thanh toán VietQR để kích hoạt nhanh chóng.")}
            </p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Đóng cửa sổ nâng cấp"
            className="min-w-[36px] min-h-[36px] -mr-1.5 -mt-1 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F4F2] hover:text-[#111C16] transition-colors shrink-0 cursor-pointer"
          >
            <X className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          {!isOwner ? (
            <div className="space-y-4">
              <AlertBanner
                tone="warning"
                title="Chỉ Chủ cửa hàng mới có quyền nâng cấp gói"
                description="Tài khoản nhân viên không thể thực hiện thanh toán. Vui lòng thông báo cho Chủ cửa hàng để gia hạn hoặc nâng cấp dịch vụ."
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={handleClose}
                  className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer"
                >
                  Đóng
                </button>
              </div>
            </div>
          ) : isActiveVip ? (
            <div className="space-y-4">
              <AlertBanner
                tone="info"
                title="Cửa hàng đang sử dụng Gói VIP"
                description="Gói VIP của cửa hàng đang hoạt động nên không cần nâng cấp qua thanh toán tự phục vụ."
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={handleClose}
                  className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer"
                >
                  Đóng
                </button>
              </div>
            </div>
          ) : pricingQuery.isLoading ? (
            <div className="space-y-3 py-2" aria-busy="true" aria-label="Đang tải bảng giá">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="h-28 rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4]" />
                <div className="h-28 rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4]" />
              </div>
              <div className="h-11 rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4]" />
            </div>
          ) : pricingQuery.isError ? (
            <div className="space-y-4">
              <AlertBanner
                tone="error"
                title="Không tải được thông tin bảng giá"
                description="Vui lòng thử tải lại hoặc mở trực tiếp trang thanh toán."
                action={
                  <button
                    type="button"
                    onClick={() => void pricingQuery.refetch()}
                    className="min-h-[36px] px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                  >
                    Thử lại
                  </button>
                }
              />
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={handleClose}
                  className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-medium text-[#526058] transition-colors cursor-pointer"
                >
                  Đóng
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="space-y-2.5">
                <p className="text-[13px] font-semibold text-[#111C16]">Chọn gói dịch vụ</p>
                <div
                  className="grid grid-cols-1 sm:grid-cols-2 gap-3"
                  role="radiogroup"
                  aria-label="Chọn gói nâng cấp"
                >
                  {plans
                    .filter((plan) => !isActiveYearly || plan.plan_code === "starter_yearly")
                    .map((plan) => {
                    const code: PaidPlanCode =
                      plan.plan_code === "starter_yearly"
                        ? "starter_yearly"
                        : "starter_monthly";
                    const active = effectivePlan === code;
                    const disabledByYearly = isActiveYearly && code === "starter_monthly";
                    const yearlySavingsVnd =
                      code === "starter_yearly" && monthlyPlan
                        ? Math.max(0, monthlyPlan.price_vnd * 12 - plan.price_vnd)
                        : 0;

                    return (
                      <button
                        key={plan.plan_code}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        disabled={disabledByYearly}
                        onClick={() => setSelectedPlan(code)}
                        className={`text-left p-4 rounded-[12px] border min-h-[44px] flex flex-col justify-between gap-2 transition-colors ${
                          disabledByYearly
                            ? "border-[#E3E7E4] bg-[#F6F7F6] opacity-65 cursor-not-allowed"
                            : active
                              ? "border-[#0F7B4F] bg-[#EBF4EF] ring-1 ring-[#0F7B4F]/20 cursor-pointer"
                              : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] cursor-pointer"
                        }`}
                      >
                        <div className="space-y-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-sm font-semibold text-[#111C16]">
                              {plan.name}
                            </span>
                            {plan.savings_pct > 0 && (
                              <span className="text-[11px] font-semibold px-2 py-0.5 rounded-[6px] bg-[#0F7B4F] text-[#FFFFFF] tnum shrink-0">
                                Tiết kiệm {plan.savings_pct}%
                              </span>
                            )}
                          </div>
                          <p className="text-xl font-semibold text-[#0F7B4F] tnum leading-tight">
                            {formatVnd(plan.price_vnd)}
                            <span className="text-xs font-normal text-[#526058]">
                              /{plan.billing_cycle === "yearly" ? "năm" : "tháng"}
                            </span>
                          </p>
                          {yearlySavingsVnd > 0 && (
                            <p className="text-[11px] font-medium text-[#0F7B4F] tnum">
                              Tiết kiệm {formatVnd(yearlySavingsVnd)}/năm
                            </p>
                          )}
                        </div>

                        {disabledByYearly ? (
                          <p className="text-[11px] text-[#9A4A0B] leading-snug pt-1 border-t border-[#E3E7E4]">
                            Đang dùng Gói năm còn hạn — chỉ áp dụng gia hạn Gói năm.
                          </p>
                        ) : (
                          <div className="pt-1.5 border-t border-[#E3E7E4]/80 flex items-center gap-1.5 text-xs text-[#526058]">
                            <Check
                              className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0"
                              strokeWidth={1.9}
                              aria-hidden="true"
                            />
                            <span>
                              {plan.billing_cycle === "yearly"
                                ? "Trọn vẹn 365 ngày sử dụng"
                                : "Linh hoạt chu kỳ 30 ngày"}
                            </span>
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>

              {isActiveMonthly && effectivePlan === "starter_yearly" && (
                <div className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-3.5 py-2.5 text-xs text-[#1F3A2C] leading-relaxed">
                  Nâng cấp lên Gói năm sẽ giữ nguyên số ngày còn lại của Gói tháng và{" "}
                  <strong className="font-semibold text-[#0F7B4F]">cộng dồn +365 ngày</strong> sử
                  dụng.
                </div>
              )}

              <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-3.5 py-2.5 flex items-center gap-2 text-xs text-[#526058]">
                <ShieldCheck
                  className="w-4 h-4 text-[#0F7B4F] shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>
                  Thanh toán VietQR theo mã đơn riêng · Tự động kích hoạt · Không tự động thu phí.
                </span>
              </div>

              <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={handleClose}
                  className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-medium text-[#526058] transition-colors cursor-pointer"
                >
                  Để sau
                </button>
                <button
                  type="button"
                  onClick={handleContinueCheckout}
                  className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                >
                  <CreditCard className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                  <span>Tiếp tục thanh toán VietQR →</span>
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
