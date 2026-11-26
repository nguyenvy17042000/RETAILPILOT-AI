import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  Download,
  Loader2,
  QrCode,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { SkeletonBar } from "../components/PageSkeleton";
import {
  ApiError,
  apiRequest,
  downloadApiFile,
  formatVnd,
  type PaymentOrderDetailOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { clearPreferredPlan, type PaidPlanCode } from "../lib/planIntent";

function formatDateVn(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
  } catch {
    return date.toLocaleDateString("vi-VN");
  }
}

function formatDateTimeVn(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
  } catch {
    return date.toLocaleString("vi-VN");
  }
}

function formatPlanName(planCode: string | null | undefined): string {
  if (planCode === "vip") {
    return "Gói VIP";
  }
  if (planCode === "starter_yearly") {
    return "Gói năm";
  }
  if (planCode === "starter_monthly") {
    return "Gói tháng";
  }
  return "Dùng thử miễn phí";
}

function toSafePaidPlanCode(planCode: string | null | undefined): PaidPlanCode {
  return planCode === "starter_yearly" ? "starter_yearly" : "starter_monthly";
}

export function PaymentResultPage() {
  const { user, subscription, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();

  const isOwner = (user?.role || "owner").toLowerCase() === "owner";
  const orderCode = (searchParams.get("order") || "").trim().toUpperCase();

  const [downloadingReceipt, setDownloadingReceipt] = useState(false);
  const refreshedPaidOrderRef = useRef<string | null>(null);

  const orderQuery = useQuery<PaymentOrderDetailOut, ApiError>({
    queryKey: ["billing-order", orderCode],
    queryFn: () =>
      apiRequest<PaymentOrderDetailOut>(
        `/api/v1/billing/orders/${encodeURIComponent(orderCode)}`,
        { method: "GET" }
      ),
    enabled: Boolean(orderCode) && isOwner,
    staleTime: 0,
    retry: (failureCount, err) => {
      if (err instanceof ApiError && (err.status === 404 || err.status === 403)) {
        return false;
      }
      return failureCount < 1;
    },
    refetchInterval: (query) => {
      if (query.state.status === "error") {
        return false;
      }
      const status = query.state.data?.status;
      if (status === "awaiting_review" || status === "pending") {
        return 5000;
      }
      return false;
    },
  });

  const data = orderQuery.data;

  // Refresh auth/subscription context the moment order resolves as "paid"
  useEffect(() => {
    if (!data || data.status !== "paid") {
      return;
    }
    if (refreshedPaidOrderRef.current === data.order_code) {
      return;
    }
    refreshedPaidOrderRef.current = data.order_code;
    clearPreferredPlan();
    void Promise.allSettled([
      refreshMe(),
      queryClient.invalidateQueries({ queryKey: ["subscription-detail"] }),
      queryClient.invalidateQueries({ queryKey: ["subscription-payments"] }),
      queryClient.invalidateQueries({ queryKey: ["billing-orders"] }),
    ]);
  }, [data, queryClient, refreshMe]);

  const handleDownloadReceipt = async () => {
    if (!data?.payment_tx_id || downloadingReceipt) {
      return;
    }
    setDownloadingReceipt(true);
    try {
      const filename = `bien-nhan-${data.receipt_number || data.order_code}.pdf`;
      await downloadApiFile(
        `/api/v1/billing/payments/${data.payment_tx_id}/receipt`,
        filename
      );
      notify.success("Đã tải biên nhận thanh toán (PDF)", filename, {
        dedupeKey: `receipt-dl-${data.payment_tx_id}`,
      });
    } catch (err) {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể tải tệp biên nhận PDF lúc này. Vui lòng thử lại.";
      notify.error("Chưa tải được biên nhận PDF", detail);
    } finally {
      setDownloadingReceipt(false);
    }
  };

  // Owner-only guard
  if (!isOwner) {
    return (
      <div className="max-w-[680px] mx-auto space-y-5">
        <Link
          to="/app"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
        >
          <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Quay lại cửa hàng</span>
        </Link>

        <AlertBanner
          tone="warning"
          title="Chỉ Chủ cửa hàng mới có quyền xem kết quả thanh toán"
          description="Vui lòng đăng nhập bằng tài khoản Chủ cửa hàng để kiểm tra trạng thái đơn thanh toán và tải biên nhận PDF."
          action={
            <Link
              to="/app"
              className="min-h-[40px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center transition-colors"
            >
              Về Tổng quan
            </Link>
          }
        />
      </div>
    );
  }

  // Missing ?order= param
  if (!orderCode) {
    return (
      <div className="max-w-[680px] mx-auto space-y-5">
        <Link
          to="/app/settings?section=billing"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
        >
          <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Gói cước & thanh toán</span>
        </Link>

        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 sm:p-8 space-y-5">
          <div className="flex items-start gap-3">
            <span className="w-10 h-10 rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058] inline-flex items-center justify-center shrink-0">
              <AlertCircle className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-1">
              <h1 className="text-lg font-semibold text-[#111C16]">
                Chưa có mã đơn thanh toán
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                Đường dẫn không chứa mã đơn thanh toán hợp lệ. Bạn có thể tạo đơn thanh toán mới
                hoặc xem lịch sử giao dịch trong mục Gói cước & thanh toán.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Link
              to="/app/checkout"
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors"
            >
              <span>Đi tới trang thanh toán</span>
              <ArrowRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            </Link>
            <Link
              to="/app/settings?section=billing"
              className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-sm font-medium inline-flex items-center transition-colors"
            >
              Gói cước & thanh toán
            </Link>
          </div>
        </section>
      </div>
    );
  }

  // Loading state
  if (orderQuery.isLoading) {
    return (
      <div className="max-w-[680px] mx-auto space-y-5" aria-busy="true" aria-label="Đang tải kết quả thanh toán">
        <SkeletonBar className="h-4 w-40" />
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 sm:p-8 space-y-5">
          <div className="flex items-center gap-3">
            <SkeletonBar className="w-12 h-12 rounded-full shrink-0" />
            <div className="space-y-2 flex-1">
              <SkeletonBar className="h-6 w-56" />
              <SkeletonBar className="h-4 w-72" />
            </div>
          </div>
          <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 space-y-3">
            <SkeletonBar className="h-4 w-full" />
            <SkeletonBar className="h-4 w-full" />
            <SkeletonBar className="h-4 w-3/4" />
          </div>
          <div className="flex gap-3">
            <SkeletonBar className="h-11 w-48 rounded-[10px]" />
            <SkeletonBar className="h-11 w-40 rounded-[10px]" />
          </div>
        </div>
      </div>
    );
  }

  // Error / Not Found state
  if (orderQuery.isError || !data) {
    const err = orderQuery.error;
    return (
      <div className="max-w-[680px] mx-auto space-y-5">
        <Link
          to="/app/settings?section=billing"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
        >
          <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Gói cước & thanh toán</span>
        </Link>

        <AlertBanner
          tone="error"
          title="Không tải được thông tin đơn thanh toán"
          description={
            err?.status === 404
              ? `Không tìm thấy đơn thanh toán ${orderCode} hoặc đơn này không thuộc cửa hàng của bạn.`
              : err?.detail || "Đã có lỗi xảy ra khi kiểm tra trạng thái đơn thanh toán."
          }
          action={
            <button
              type="button"
              onClick={() => void orderQuery.refetch()}
              className="min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
            >
              Thử lại
            </button>
          }
        />

        <div className="flex flex-wrap items-center gap-3">
          <Link
            to="/app/checkout"
            className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors"
          >
            <span>Tạo đơn thanh toán mới</span>
            <ArrowRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          </Link>
          <Link
            to="/app/settings?section=billing"
            className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-sm font-medium inline-flex items-center transition-colors"
          >
            Về Gói cước & thanh toán
          </Link>
        </div>
      </div>
    );
  }

  const effectiveSubscription = data.subscription ?? subscription;
  const newExpiryLabel = effectiveSubscription?.is_lifetime
    ? "Vĩnh viễn"
    : formatDateVn(
        effectiveSubscription?.current_period_end ?? data.projected_period_end
      );
  const safePlanCode = toSafePaidPlanCode(data.plan_code);
  const planDisplayName = data.plan_name || formatPlanName(data.plan_code);

  return (
    <div className="max-w-[680px] mx-auto space-y-5">
      <Link
        to="/app/settings?section=billing"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
      >
        <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
        <span>Gói cước & thanh toán</span>
      </Link>

      {/* STATE 1: PAID */}
      {data.status === "paid" && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 sm:p-8 space-y-6">
          <div className="flex items-start gap-4">
            <span className="w-12 h-12 rounded-full bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <CheckCircle2 className="w-6 h-6" strokeWidth={2} aria-hidden="true" />
            </span>
            <div className="space-y-1 min-w-0">
              <h1 className="text-xl sm:text-2xl font-semibold tracking-[-0.015em] text-[#111C16]">
                Thanh toán thành công!
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                Gói dịch vụ của cửa hàng đã được kích hoạt. Bạn có thể tải biên nhận điện tử (PDF)
                bất cứ lúc nào để lưu trữ kế toán.
              </p>
            </div>
          </div>

          <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 sm:p-5">
            <dl className="space-y-3 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Gói dịch vụ</dt>
                <dd className="font-semibold text-[#111C16] text-right">{planDisplayName}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Số tiền đã thanh toán</dt>
                <dd className="font-semibold text-[#0F7B4F] text-base tnum text-right">
                  {formatVnd(data.amount_vnd)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3 pt-2.5 border-t border-[#E3E7E4]">
                <dt className="text-[#526058]">Mã đơn thanh toán</dt>
                <dd className="font-medium text-[#111C16] tnum text-right">{data.order_code}</dd>
              </div>
              {data.receipt_number && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#526058]">Số biên nhận</dt>
                  <dd className="font-medium text-[#111C16] tnum text-right">
                    {data.receipt_number}
                  </dd>
                </div>
              )}
              {data.paid_at && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#526058]">Thời gian xác nhận</dt>
                  <dd className="font-medium text-[#111C16] tnum text-right">
                    {formatDateTimeVn(data.paid_at)}
                  </dd>
                </div>
              )}
              <div className="flex items-center justify-between gap-3 pt-2.5 border-t border-[#E3E7E4]">
                <dt className="font-medium text-[#111C16]">Hạn sử dụng mới</dt>
                <dd className="font-semibold text-[#0F7B4F] tnum text-right">
                  {newExpiryLabel}
                </dd>
              </div>
            </dl>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-1">
            <Link
              to="/app"
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
            >
              <span>Quay lại cửa hàng</span>
              <ArrowRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            </Link>

            {data.payment_tx_id != null && (
              <button
                type="button"
                disabled={downloadingReceipt}
                onClick={() => void handleDownloadReceipt()}
                className="min-h-[44px] px-5 rounded-[10px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
              >
                {downloadingReceipt ? (
                  <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                ) : (
                  <Download className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                )}
                <span>
                  {downloadingReceipt
                    ? "Đang tải biên nhận..."
                    : "Tải biên nhận thanh toán (PDF)"}
                </span>
              </button>
            )}
          </div>

          <div className="pt-2 border-t border-[#E3E7E4] flex items-center justify-between gap-3 text-xs text-[#6E7B73]">
            <span>Chứng từ xác nhận thanh toán điện tử — không thay thế hóa đơn GTGT.</span>
            <Link
              to="/app/settings?section=billing"
              className="font-semibold text-[#0F7B4F] hover:underline shrink-0"
            >
              Lịch sử thanh toán
            </Link>
          </div>
        </section>
      )}

      {/* STATE 2: AWAITING REVIEW */}
      {data.status === "awaiting_review" && (
        <section className="bg-[#FFFFFF] border border-[#EFE0C4] rounded-[12px] p-6 sm:p-8 space-y-6">
          <div className="flex items-start gap-4">
            <span className="w-12 h-12 rounded-full bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] inline-flex items-center justify-center shrink-0">
              <Clock className="w-6 h-6" strokeWidth={1.9} aria-hidden="true" />
            </span>
            <div className="space-y-1.5 min-w-0">
              <h1 className="text-xl font-semibold tracking-[-0.015em] text-[#111C16]">
                Đã ghi nhận thông báo chuyển khoản — đang chờ đối soát
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                Hệ thống ngân hàng hoặc quản trị viên đang kiểm tra giao dịch của bạn. Ngay khi tiền
                vào tài khoản được xác nhận, gói dịch vụ sẽ tự động kích hoạt và trang này sẽ cập
                nhật ngay lập tức.
              </p>
            </div>
          </div>

          <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-4 py-3 flex items-center gap-2.5 text-xs sm:text-[13px] text-[#7A3B08]">
            <Loader2 className="w-4 h-4 animate-spin shrink-0 text-[#B45309]" strokeWidth={2} aria-hidden="true" />
            <span>Trang này tự động kiểm tra trạng thái giao dịch mỗi 5 giây.</span>
          </div>

          <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 sm:p-5">
            <dl className="space-y-3 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Mã đơn thanh toán</dt>
                <dd className="font-semibold text-[#111C16] tnum text-right">{data.order_code}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Gói dịch vụ</dt>
                <dd className="font-medium text-[#111C16] text-right">{planDisplayName}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Số tiền</dt>
                <dd className="font-semibold text-[#0F7B4F] tnum text-right">
                  {formatVnd(data.amount_vnd)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Nội dung chuyển khoản</dt>
                <dd className="font-medium text-[#111C16] tnum text-right">
                  {data.transfer_content}
                </dd>
              </div>
              {data.customer_note && (
                <div className="pt-2.5 border-t border-[#E3E7E4] space-y-1">
                  <dt className="text-xs font-medium text-[#526058]">Ghi chú bạn đã gửi</dt>
                  <dd className="text-sm text-[#111C16] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[8px] px-3 py-2">
                    {data.customer_note}
                  </dd>
                </div>
              )}
            </dl>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-1">
            <button
              type="button"
              disabled={orderQuery.isFetching}
              onClick={() => void orderQuery.refetch()}
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
            >
              <RefreshCw
                className={`w-4 h-4 ${orderQuery.isFetching ? "animate-spin" : ""}`}
                strokeWidth={1.8}
                aria-hidden="true"
              />
              <span>{orderQuery.isFetching ? "Đang kiểm tra..." : "Kiểm tra lại trạng thái"}</span>
            </button>

            <Link
              to="/app/settings?section=billing"
              className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-sm font-medium inline-flex items-center justify-center transition-colors"
            >
              Về Gói cước & thanh toán
            </Link>
          </div>
        </section>
      )}

      {/* STATE 3: PENDING */}
      {data.status === "pending" && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 sm:p-8 space-y-6">
          <div className="flex items-start gap-4">
            <span className="w-12 h-12 rounded-full bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <QrCode className="w-6 h-6" strokeWidth={1.8} aria-hidden="true" />
            </span>
            <div className="space-y-1.5 min-w-0">
              <h1 className="text-xl font-semibold tracking-[-0.015em] text-[#111C16]">
                Đơn thanh toán đang chờ chuyển khoản
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                Hệ thống chưa ghi nhận giao dịch cho mã đơn{" "}
                <strong className="font-semibold text-[#111C16] tnum">{data.order_code}</strong>.
                Bạn có thể quay lại màn hình VietQR để hoàn tất chuyển khoản hoặc chờ hệ thống tự
                cập nhật trong giây lát.
              </p>
            </div>
          </div>

          <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 sm:p-5">
            <dl className="space-y-2.5 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Gói dịch vụ</dt>
                <dd className="font-medium text-[#111C16] text-right">{planDisplayName}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Số tiền cần chuyển</dt>
                <dd className="font-semibold text-[#0F7B4F] tnum text-right">
                  {formatVnd(data.amount_vnd)}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Nội dung chuyển khoản</dt>
                <dd className="font-semibold text-[#111C16] tnum text-right">
                  {data.transfer_content}
                </dd>
              </div>
            </dl>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-1">
            <Link
              to={`/app/checkout?order=${encodeURIComponent(data.order_code)}`}
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
            >
              <span>Quay lại màn hình thanh toán VietQR</span>
              <ArrowRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            </Link>

            <button
              type="button"
              disabled={orderQuery.isFetching}
              onClick={() => void orderQuery.refetch()}
              className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-60 text-[#111C16] text-sm font-medium inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
            >
              <RefreshCw
                className={`w-4 h-4 ${orderQuery.isFetching ? "animate-spin" : ""}`}
                strokeWidth={1.7}
                aria-hidden="true"
              />
              <span>Kiểm tra lại</span>
            </button>
          </div>
        </section>
      )}

      {/* STATE 4: UNDERPAID / REJECTED / EXPIRED / CANCELLED */}
      {(data.status === "underpaid" ||
        data.status === "rejected" ||
        data.status === "expired" ||
        data.status === "cancelled") && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 sm:p-8 space-y-6">
          <div className="flex items-start gap-4">
            <span
              className={`w-12 h-12 rounded-full border inline-flex items-center justify-center shrink-0 ${
                data.status === "expired" || data.status === "underpaid"
                  ? "bg-[#FFFBF2] border-[#EFE0C4] text-[#B45309]"
                  : "bg-[#FEF2F2] border-[#FECACA] text-[#C0362C]"
              }`}
            >
              {data.status === "expired" || data.status === "underpaid" ? (
                <AlertTriangle className="w-6 h-6" strokeWidth={1.9} aria-hidden="true" />
              ) : (
                <XCircle className="w-6 h-6" strokeWidth={1.9} aria-hidden="true" />
              )}
            </span>

            <div className="space-y-1.5 min-w-0">
              <h1 className="text-xl font-semibold tracking-[-0.015em] text-[#111C16]">
                {data.status === "underpaid"
                  ? "Số tiền chuyển khoản chưa đủ giá trị gói"
                  : data.status === "rejected"
                    ? "Đơn thanh toán chưa được xác nhận"
                    : data.status === "expired"
                      ? "Đơn thanh toán đã hết hạn"
                      : "Đơn thanh toán đã bị hủy"}
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                {data.status === "underpaid"
                  ? "Hệ thống nhận được giao dịch có số tiền thấp hơn giá trị đơn thanh toán nên gói chưa được kích hoạt tự động. Vui lòng không chuyển khoản bổ sung lẻ phần chênh lệch — hãy liên hệ bộ phận hỗ trợ để đối soát giao dịch cũ hoặc tạo một đơn thanh toán mới đúng đủ số tiền."
                  : data.status === "rejected"
                    ? "Đơn thanh toán này không thể xác nhận tự động hoặc đã bị từ chối sau khi đối soát. Bạn vui lòng kiểm tra lại lý do bên dưới và tạo đơn thanh toán mới."
                    : data.status === "expired"
                      ? "Phiên VietQR có hiệu lực 30 phút đã kết thúc trước khi hệ thống ghi nhận chuyển khoản. Bạn có thể tạo đơn thanh toán mới để nhận mã VietQR mới."
                      : "Đơn thanh toán này đã bị hủy và không còn hiệu lực. Bạn có thể tạo đơn thanh toán mới bất cứ lúc nào."}
              </p>
            </div>
          </div>

          {data.status === "rejected" && data.reject_reason && (
            <div className="rounded-[10px] bg-[#FEF2F2] border border-[#FECACA] px-4 py-3.5 space-y-1">
              <p className="text-xs font-semibold text-[#991B1B]">Lý do từ chối</p>
              <p className="text-sm text-[#7F1D1D] leading-relaxed">{data.reject_reason}</p>
            </div>
          )}

          {data.status === "underpaid" && (
            <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-4 py-3.5 text-sm text-[#52432A] leading-relaxed">
              <strong className="font-semibold text-[#9A4A0B]">Lưu ý quan trọng:</strong> Không
              chuyển thêm khoản tiền lẻ cho mã đơn cũ{" "}
              <span className="font-semibold tnum">{data.order_code}</span> vì hệ thống đối soát
              theo từng giao dịch đủ số tiền.
            </div>
          )}

          <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 sm:p-5">
            <dl className="space-y-2.5 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Mã đơn thanh toán</dt>
                <dd className="font-semibold text-[#111C16] tnum text-right">{data.order_code}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Gói đã chọn</dt>
                <dd className="font-medium text-[#111C16] text-right">{planDisplayName}</dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Giá trị đơn</dt>
                <dd className="font-semibold text-[#111C16] tnum text-right">
                  {formatVnd(data.amount_vnd)}
                </dd>
              </div>
            </dl>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-center gap-3 pt-1">
            <Link
              to={`/app/checkout?plan=${encodeURIComponent(safePlanCode)}`}
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
            >
              <span>Tạo đơn thanh toán mới</span>
              <ArrowRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            </Link>

            <Link
              to="/app/settings?section=billing"
              className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-sm font-medium inline-flex items-center justify-center transition-colors"
            >
              Về Gói cước & thanh toán
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
