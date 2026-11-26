import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, FileSpreadsheet, Link2, Loader2, RefreshCw, Sparkles, Upload } from "lucide-react";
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
  ["pos-sync-config"],
  ["store-onboarding"],
];

export interface NoDatasetCardProps {
  title: string;
  description: string;
}

export function NoDatasetCard({ title, description }: NoDatasetCardProps) {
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
        "Bạn đang xem thử dữ liệu tạp hóa 7,5 tháng — 14 ngày dùng thử miễn phí chưa bắt đầu tính cho đến khi bạn kết nối KiotViet thật.",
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
      <div className="flex flex-col sm:flex-row sm:items-start gap-4">
        <span className="w-12 h-12 rounded-[12px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
          <Link2 className="w-6 h-6" strokeWidth={1.5} aria-hidden="true" />
        </span>

        <div className="space-y-2 max-w-[640px]">
          <h2 className="text-lg sm:text-xl font-bold text-[#111C16] leading-snug">
            {title}
          </h2>
          <p className="text-sm text-[#526058] leading-relaxed">{description}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#0F7B4F] tnum">
            <Link2 className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
            <span>Bước 1 · 1 phút</span>
          </div>
          <p className="text-sm font-semibold text-[#111C16]">Kết nối KiotViet</p>
          <p className="text-xs text-[#526058] leading-relaxed">
            Nhập Tên gian hàng, Client ID và Mã bảo mật một lần duy nhất, chọn đúng chi nhánh của
            tiệm.
          </p>
        </div>

        <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#0F7B4F] tnum">
            <RefreshCw className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
            <span>Bước 2 · Tự động mỗi đêm</span>
          </div>
          <p className="text-sm font-semibold text-[#111C16]">Đồng bộ hóa đơn &amp; tồn kho</p>
          <p className="text-xs text-[#526058] leading-relaxed">
            Kéo tối đa 12 tháng lịch sử bán hàng, tồn kho thực tế, hàng đang về và nhà cung cấp từ
            KiotViet.
          </p>
        </div>

        <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 space-y-1.5">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#0F7B4F] tnum">
            <FileSpreadsheet className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
            <span>Bước 3 · 1 chạm về KiotViet</span>
          </div>
          <p className="text-sm font-semibold text-[#111C16]">Xuất Excel hoặc đẩy phiếu tạm</p>
          <p className="text-xs text-[#526058] leading-relaxed">
            Lên đơn nhập theo vốn sẵn có, xuất tệp chuẩn nhập hàng KiotViet hoặc đẩy thẳng phiếu
            tạm lên KiotViet.
          </p>
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <Link
            to="/app/connect"
            className="min-h-[44px] px-5 rounded-[12px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors shrink-0"
          >
            <span>Kết nối KiotViet ngay</span>
            <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
          </Link>

          {isOwner && (
            <Link
              to="/app/connect?tab=upload"
              className="min-h-[44px] px-4 rounded-[12px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors shrink-0"
            >
              <Upload className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>Tải file Excel / CSV</span>
            </Link>
          )}

          {canTryDemo && (
            <button
              type="button"
              disabled={demoMutation.isPending}
              aria-busy={demoMutation.isPending}
              onClick={() => demoMutation.mutate()}
              className="min-h-[44px] px-4 rounded-[12px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer shrink-0"
            >
              {demoMutation.isPending ? (
                <Loader2 className="w-4 h-4 animate-spin shrink-0" strokeWidth={1.7} aria-hidden="true" />
              ) : (
                <Sparkles className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              )}
              <span>
                {demoMutation.isPending ? "Đang bật dữ liệu mẫu..." : "Xem thử dữ liệu mẫu (7,5 tháng)"}
              </span>
            </button>
          )}
        </div>

        <p className="text-xs text-[#526058] leading-relaxed">
          Dùng KiotViet thì kết nối API tự động; cửa hàng dùng Sapo, MISA eShop, Sổ Bán Hàng hoặc
          Excel tự ghi có thể tải bộ file mẫu sẵn sàng ngay trong màn hình <strong>Tải file Excel / CSV</strong>.
        </p>
      </div>
    </section>
  );
}
