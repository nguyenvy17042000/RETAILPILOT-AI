import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Loader2, Play, RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";

import { activateDemoDataset, ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";

const DEMO_INVALIDATE_KEYS: readonly string[][] = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["uploads-list"],
  ["dataset-history"],
  ["pos-sync-config"],
  ["store-onboarding"],
];

export interface NoDatasetCardProps {
  title?: string;
  description?: string;
}

export function NoDatasetCard({
  title = "Chào mừng bạn đến với RetailPilot AI",
  description = "Thêm dữ liệu cửa hàng để nhận gợi ý nhập hàng phù hợp với số vốn của bạn.",
}: NoDatasetCardProps) {
  const { user, store, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();

  const isOwner = (user?.role || "owner").toLowerCase() !== "staff";
  const canTryDemo = isOwner && !store?.is_demo_mode;

  const demoMutation = useMutation({
    mutationFn: () => activateDemoDataset(),
    onSuccess: async () => {
      await refreshMe();
      await Promise.all(
        DEMO_INVALIDATE_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );
      notify.success(
        "Đã bật Chế độ dữ liệu mẫu",
        "Bạn đang xem thử dữ liệu tạp hóa 7,5 tháng — 14 ngày dùng thử miễn phí chưa bắt đầu tính cho đến khi bạn thêm dữ liệu thật của cửa hàng.",
        { dedupeKey: "demo-mode-activate" }
      );
    },
    onError: (err) => {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể bật Chế độ dữ liệu mẫu lúc này. Vui lòng thử lại.";
      notify.error("Không thể bật dữ liệu mẫu", message, {
        dedupeKey: "demo-mode-activate-error",
      });
    },
  });

  return (
    <section
      aria-label="Chưa có dữ liệu cửa hàng"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 sm:p-8 space-y-6"
    >
      <div className="space-y-1.5 max-w-[680px]">
        <h2 className="text-lg sm:text-xl font-bold text-[#111C16] leading-snug">{title}</h2>
        <p className="text-sm text-[#526058] leading-relaxed">{description}</p>
      </div>

      <div className="rounded-[14px] border border-[#E3E7E4] bg-[#F6F7F6]/50 p-4 sm:p-5 space-y-4">
        <h3 className="text-sm sm:text-base font-semibold text-[#111C16]">
          Bạn đang quản lý bán hàng bằng cách nào?
        </h3>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="rounded-[12px] bg-[#FFFFFF] border border-[#E3E7E4] p-5 flex flex-col justify-between gap-4">
            <div className="space-y-2.5">
              <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                <RefreshCw className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
              </span>
              <div className="space-y-1">
                <p className="text-[15px] font-semibold text-[#111C16]">Tôi sử dụng KiotViet</p>
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Kết nối một lần, tự động cập nhật doanh số và tồn kho mỗi ngày.
                </p>
              </div>
            </div>

            {isOwner ? (
              <Link
                to="/app/connect"
                className="min-h-[42px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center transition-colors"
              >
                Kết nối KiotViet
              </Link>
            ) : (
              <p className="text-xs text-[#6E7B73] rounded-[8px] bg-[#F6F7F6] px-3 py-2">
                Liên hệ chủ cửa hàng để kết nối gian hàng KiotViet.
              </p>
            )}
          </div>

          <div className="rounded-[12px] bg-[#FFFFFF] border border-[#E3E7E4] p-5 flex flex-col justify-between gap-4">
            <div className="space-y-2.5">
              <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                <FileSpreadsheet className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
              </span>
              <div className="space-y-1">
                <p className="text-[15px] font-semibold text-[#111C16]">
                  Tôi dùng phần mềm khác hoặc Excel
                </p>
                <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                  Tải dữ liệu từ Sapo, MISA, Sổ Bán Hàng, iPOS hoặc bảng tính của bạn.
                </p>
              </div>
            </div>

            {isOwner ? (
              <Link
                to="/app/connect?tab=upload"
                className="min-h-[42px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center transition-colors"
              >
                Tải dữ liệu bán hàng
              </Link>
            ) : (
              <p className="text-xs text-[#6E7B73] rounded-[8px] bg-[#F6F7F6] px-3 py-2">
                Liên hệ chủ cửa hàng để tải lên tệp dữ liệu bán hàng.
              </p>
            )}
          </div>
        </div>

        {canTryDemo && (
          <div className="pt-3 border-t border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start sm:items-center gap-2.5 min-w-0">
              <span className="w-6 h-6 rounded-full bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0 mt-0.5 sm:mt-0">
                {demoMutation.isPending ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="w-3 h-3 fill-current ml-0.5" aria-hidden="true" />
                )}
              </span>
              <div className="min-w-0">
                <p className="text-xs sm:text-[13px] font-semibold text-[#111C16]">
                  Chưa có dữ liệu sẵn?
                </p>
                <p className="text-xs text-[#526058]">
                  Khám phá sản phẩm bằng một cửa hàng mẫu.
                </p>
              </div>
            </div>

            <button
              type="button"
              disabled={demoMutation.isPending}
              aria-busy={demoMutation.isPending}
              onClick={() => demoMutation.mutate()}
              className="min-h-[36px] px-3 rounded-[8px] hover:bg-[#EBF4EF] disabled:opacity-60 text-[#0F7B4F] text-sm font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer shrink-0"
            >
              <span>{demoMutation.isPending ? "Đang bật..." : "Dùng thử →"}</span>
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
