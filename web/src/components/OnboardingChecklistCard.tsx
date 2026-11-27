import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Check, ChevronDown, ChevronUp, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import {
  ApiError,
  dismissOnboarding,
  fetchOnboardingStatus,
  type OnboardingStatusOut,
  type OnboardingStepOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { useWorkspace } from "../lib/workspace";

function getStepDisplay(step: OnboardingStepOut): {
  title: string;
  description: string;
  actionLabel: string;
  actionUrl: string;
  opensCopilot?: boolean;
} {
  if (step.key === "verify_email") {
    return {
      title: "Xác minh email tài khoản",
      description: "Bảo vệ tài khoản và nhận thông báo quan trọng.",
      actionLabel: "Kiểm tra tài khoản",
      actionUrl: "/app/settings?section=account",
    };
  }
  if (step.key === "connect_kiotviet") {
    return {
      title: "Thêm dữ liệu cửa hàng",
      description: "Kết nối KiotViet hoặc tải tệp Excel / CSV từ phần mềm bán hàng.",
      actionLabel: "Thêm dữ liệu",
      actionUrl: "/app/connect",
    };
  }
  if (step.key === "first_order") {
    return {
      title: "Tạo đơn nhập hàng đầu tiên",
      description: "Nhập số vốn bạn có để xem mặt hàng nên ưu tiên nhập.",
      actionLabel: "Lên đơn nhập",
      actionUrl: "/app/orders",
    };
  }
  if (step.key === "explore_ai_or_digest") {
    return {
      title: "Thử hỏi Trợ lý AI",
      description: "Hỏi nhanh mặt hàng sắp hết, hàng tồn lâu hoặc cách phân bổ vốn.",
      actionLabel: "Hỏi Trợ lý AI",
      actionUrl: "/app/settings?section=notifications",
      opensCopilot: true,
    };
  }
  return {
    title: step.title,
    description: step.description,
    actionLabel: step.action_label,
    actionUrl: step.action_url,
  };
}

export function OnboardingChecklistCard() {
  const { user, store, isExpired } = useAuth();
  const { setCopilotOpen } = useWorkspace();
  const queryClient = useQueryClient();
  const notify = useNotify();
  const [expanded, setExpanded] = useState(true);

  const role = (user?.role || "owner").toLowerCase();
  const isStaff = role === "staff";
  const isAdmin = role === "admin";
  const isDemoMode = Boolean(store?.is_demo_mode);
  const isEnabled = Boolean(
    user && store && user.email_verified !== false && !isStaff && !isAdmin && !isExpired && !isDemoMode
  );

  const onboardingQuery = useQuery<OnboardingStatusOut>({
    queryKey: ["store-onboarding"],
    queryFn: fetchOnboardingStatus,
    enabled: isEnabled,
  });

  const dismissMutation = useMutation({
    mutationFn: dismissOnboarding,
    onSuccess: (updated) => {
      queryClient.setQueryData(["store-onboarding"], updated);
      void queryClient.invalidateQueries({ queryKey: ["store-onboarding"] });
    },
    onError: (err) => {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể ẩn hướng dẫn lúc này. Vui lòng thử lại.";
      notify.error("Không thể ẩn hướng dẫn", message, {
        dedupeKey: "onboarding-dismiss",
      });
    },
  });

  const data = onboardingQuery.data;

  if (
    !isEnabled ||
    isExpired ||
    isDemoMode ||
    onboardingQuery.isLoading ||
    onboardingQuery.isError ||
    !data ||
    data.dismissed ||
    data.all_completed ||
    data.is_demo_mode
  ) {
    return null;
  }

  const steps = Array.isArray(data.steps) ? data.steps : [];
  const nextStep = steps.find((step) => !step.completed);
  if (!nextStep) {
    return null;
  }

  const nextDisplay = getStepDisplay(nextStep);
  const isNextSafeUrl =
    nextDisplay.actionUrl.startsWith("/") && !nextDisplay.actionUrl.startsWith("//");
  const totalSteps = data.total_steps || steps.length || 4;
  const completedCount = data.completed_count ?? steps.filter((s) => s.completed).length;
  const progressPct = totalSteps > 0 ? Math.min(100, Math.round((completedCount / totalSteps) * 100)) : 0;

  return (
    <section
      aria-label="Hướng dẫn bắt đầu nhanh"
      className="bg-[#FFFFFF] border border-[#D4E6DC] rounded-[14px] overflow-hidden"
    >
      <div className="px-4 py-3 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2.5 min-w-0 flex-1">
          <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-[11px] font-semibold tnum whitespace-nowrap shrink-0">
            Bắt đầu nhanh · {completedCount}/{totalSteps}
          </span>
          <p className="text-sm font-semibold text-[#111C16] truncate">
            {expanded ? "4 bước làm quen cửa hàng của bạn" : nextDisplay.title}
          </p>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {!expanded &&
            (nextDisplay.opensCopilot ? (
              <button
                type="button"
                onClick={() => setCopilotOpen(true)}
                className="min-h-[34px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap transition-colors cursor-pointer"
              >
                <Sparkles className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span>{nextDisplay.actionLabel}</span>
              </button>
            ) : isNextSafeUrl ? (
              <Link
                to={nextDisplay.actionUrl}
                className="min-h-[34px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap transition-colors"
              >
                <span>{nextDisplay.actionLabel}</span>
                <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              </Link>
            ) : null)}

          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            aria-expanded={expanded}
            aria-label={expanded ? "Thu gọn danh sách bước" : "Mở rộng danh sách bước"}
            className="min-w-[34px] min-h-[34px] px-2 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] text-xs font-medium inline-flex items-center gap-1 transition-colors cursor-pointer"
          >
            <span className="hidden sm:inline">{expanded ? "Thu gọn" : "Xem 4 bước"}</span>
            {expanded ? (
              <ChevronUp className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            )}
          </button>

          <button
            type="button"
            disabled={dismissMutation.isPending}
            onClick={() => dismissMutation.mutate()}
            aria-label="Ẩn hướng dẫn"
            title="Ẩn hướng dẫn"
            className="min-w-[34px] min-h-[34px] rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center shrink-0 transition-colors cursor-pointer disabled:opacity-60"
          >
            <X className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="h-1 w-full bg-[#EBF4EF]">
        <div
          className="h-full bg-[#0F7B4F] transition-all duration-300"
          style={{ width: `${progressPct}%` }}
        />
      </div>

      {expanded && (
        <ol className="divide-y divide-[#EFF2F0] px-4 py-1">
          {steps.map((step, index) => {
            const display = getStepDisplay(step);
            const isCurrent = step.key === nextStep.key;
            const isSafeUrl =
              display.actionUrl.startsWith("/") && !display.actionUrl.startsWith("//");

            return (
              <li
                key={step.key}
                className={`py-2.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 ${
                  step.completed ? "opacity-70" : ""
                }`}
              >
                <div className="flex items-start gap-2.5 min-w-0 flex-1">
                  <span
                    className={`w-5 h-5 rounded-full text-[11px] font-semibold inline-flex items-center justify-center shrink-0 mt-0.5 ${
                      step.completed
                        ? "bg-[#0F7B4F] text-[#FFFFFF]"
                        : isCurrent
                          ? "bg-[#EBF4EF] border border-[#0F7B4F] text-[#0F7B4F]"
                          : "bg-[#F6F7F6] border border-[#D4DCD7] text-[#6E7B73]"
                    }`}
                  >
                    {step.completed ? (
                      <Check className="w-3 h-3" strokeWidth={2.4} aria-hidden="true" />
                    ) : (
                      index + 1
                    )}
                  </span>
                  <div className="min-w-0">
                    <p
                      className={`text-[13px] font-semibold leading-snug ${
                        step.completed ? "line-through text-[#6E7B73]" : "text-[#111C16]"
                      }`}
                    >
                      {display.title}
                    </p>
                    {!step.completed && (
                      <p className="text-xs text-[#526058] leading-relaxed mt-0.5">
                        {display.description}
                      </p>
                    )}
                  </div>
                </div>

                {!step.completed && (
                  <div className="pl-7 sm:pl-0 shrink-0">
                    {display.opensCopilot ? (
                      <button
                        type="button"
                        onClick={() => setCopilotOpen(true)}
                        className={`min-h-[32px] px-3 rounded-[8px] text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap transition-colors cursor-pointer ${
                          isCurrent
                            ? "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]"
                            : "border border-[#D4E6DC] bg-[#F6F9F7] hover:bg-[#EBF4EF] text-[#0F7B4F]"
                        }`}
                      >
                        <Sparkles className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                        <span>{display.actionLabel}</span>
                      </button>
                    ) : isSafeUrl ? (
                      <Link
                        to={display.actionUrl}
                        className={`min-h-[32px] px-3 rounded-[8px] text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap transition-colors ${
                          isCurrent
                            ? "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]"
                            : "border border-[#D4E6DC] bg-[#F6F9F7] hover:bg-[#EBF4EF] text-[#0F7B4F]"
                        }`}
                      >
                        <span>{display.actionLabel}</span>
                        <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      </Link>
                    ) : null}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
