import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, X } from "lucide-react";
import { Link } from "react-router-dom";

import {
  ApiError,
  dismissOnboarding,
  fetchOnboardingStatus,
  type OnboardingStatusOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";

export function OnboardingChecklistCard() {
  const { user, store, isExpired } = useAuth();
  const queryClient = useQueryClient();
  const notify = useNotify();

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

  const nextStep = data.steps.find((step) => !step.completed);
  if (!nextStep) {
    return null;
  }

  const isSafeInternalUrl =
    nextStep.action_url.startsWith("/") && !nextStep.action_url.startsWith("//");

  return (
    <section
      aria-label="Bước tiếp theo"
      className="bg-[#FFFFFF] border border-[#D4E6DC] rounded-[12px] px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5"
    >
      <div className="flex items-center gap-2.5 min-w-0 flex-1">
        <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-[11px] font-semibold tnum whitespace-nowrap shrink-0">
          Bước tiếp theo · {data.completed_count}/{data.total_steps}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-[#111C16] truncate">{nextStep.title}</p>
        </div>
      </div>

      <div className="flex items-center justify-between sm:justify-end gap-2 shrink-0">
        {isSafeInternalUrl && (
          <Link
            to={nextStep.action_url}
            className="min-h-[36px] px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 whitespace-nowrap transition-colors"
          >
            <span>{nextStep.action_label}</span>
            <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
          </Link>
        )}
        <button
          type="button"
          disabled={dismissMutation.isPending}
          onClick={() => dismissMutation.mutate()}
          aria-label="Ẩn hướng dẫn"
          title="Ẩn hướng dẫn"
          className="min-w-[36px] min-h-[36px] rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center shrink-0 transition-colors cursor-pointer disabled:opacity-60"
        >
          <X className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
        </button>
      </div>
    </section>
  );
}
