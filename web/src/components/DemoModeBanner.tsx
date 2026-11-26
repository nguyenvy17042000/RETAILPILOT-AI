import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Info } from "lucide-react";
import { Link } from "react-router-dom";

import { ApiError, exitDemoDataset } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";

const DEMO_EXIT_INVALIDATE_KEYS = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["uploads-list"],
  ["pos-sync-config"],
  ["store-onboarding"],
] as const;

export function DemoModeBanner() {
  const { user, store, refreshMe } = useAuth();
  const queryClient = useQueryClient();
  const notify = useNotify();

  const exitMutation = useMutation({
    mutationFn: exitDemoDataset,
    onSuccess: async (res) => {
      await refreshMe();
      await Promise.all(
        DEMO_EXIT_INVALIDATE_KEYS.map((queryKey) =>
          queryClient.invalidateQueries({ queryKey })
        )
      );
      notify.success(
        "Đã thoát chế độ dữ liệu mẫu",
        res.message || "Bạn có thể kết nối KiotViet hoặc tải dữ liệu cửa hàng thật.",
        { dedupeKey: "demo-mode-exit" }
      );
    },
    onError: (err) => {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể thoát chế độ mẫu lúc này. Vui lòng thử lại.";
      notify.error("Không thể thoát chế độ mẫu", message, {
        dedupeKey: "demo-mode-exit",
      });
    },
  });

  if (store?.is_demo_mode !== true) {
    return null;
  }

  const isStaff = (user?.role || "owner").toLowerCase() === "staff";

  return (
    <div
      role="region"
      aria-label="Chế độ dữ liệu mẫu"
      className="w-full max-w-full overflow-x-clip bg-[#FFFBF2] border-b border-[#EFE0C4] text-[#7C3F0E]"
    >
      <div className="max-w-[1200px] mx-auto px-4 lg:px-6 py-2 flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-start sm:items-center gap-2 min-w-0 flex-1">
          <Info
            className="w-4 h-4 shrink-0 mt-0.5 sm:mt-0 text-[#B45309]"
            strokeWidth={1.8}
            aria-hidden="true"
          />
          <p className="text-xs sm:text-[13px] font-medium leading-relaxed">
            Bạn đang xem Chế độ dữ liệu tạp hóa mẫu (7,5 tháng) — kỳ dùng thử 14 ngày chưa bắt đầu tính.
          </p>
        </div>

        {!isStaff && (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Link
              to="/app/connect"
              className="min-h-[30px] px-2.5 rounded-[7px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold whitespace-nowrap inline-flex items-center transition-colors"
            >
              Kết nối KiotViet ngay →
            </Link>
            <Link
              to="/app/connect?tab=upload"
              className="min-h-[30px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-xs font-semibold whitespace-nowrap inline-flex items-center transition-colors"
            >
              Tải file Excel / CSV
            </Link>
            <button
              type="button"
              disabled={exitMutation.isPending}
              onClick={() => exitMutation.mutate()}
              className="min-h-[30px] px-2.5 rounded-[7px] border border-[#EFE0C4] bg-[#FFFFFF] hover:bg-[#FFF5E0] text-[#7C3F0E] text-xs font-semibold whitespace-nowrap inline-flex items-center transition-colors cursor-pointer disabled:opacity-60"
            >
              {exitMutation.isPending ? "Đang thoát..." : "Thoát chế độ mẫu"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
