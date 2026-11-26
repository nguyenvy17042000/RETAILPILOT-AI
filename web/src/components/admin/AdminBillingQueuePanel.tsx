import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RefreshCw, RotateCcw, Search, X } from "lucide-react";
import { useState, type FormEvent } from "react";

import { ApiError, formatVnd } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  type AdminPaymentOrderRowOut,
  type AdminPaymentOrdersResponse,
  type AdminRefundRequestRowOut,
  type AdminRefundRequestsResponse,
} from "./types";

type OrderStatusFilter =
  | "all"
  | "awaiting_review"
  | "pending"
  | "underpaid"
  | "paid"
  | "expired"
  | "rejected";

type RefundStatusFilter = "all" | "open" | "approved" | "refunded" | "rejected";
type RefundDecision = "approved" | "refunded" | "rejected";

export interface AdminBillingQueuePanelProps {
  adminKey: string;
  onUpdated: () => void;
  section?: "all" | "orders" | "refunds";
}

const ORDER_STATUS_PILLS: Array<{ id: OrderStatusFilter; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "awaiting_review", label: "Chờ đối soát" },
  { id: "pending", label: "Đang chờ" },
  { id: "underpaid", label: "Thiếu tiền" },
  { id: "paid", label: "Đã thanh toán" },
  { id: "expired", label: "Hết hạn" },
  { id: "rejected", label: "Từ chối" },
];

const REFUND_STATUS_PILLS: Array<{ id: RefundStatusFilter; label: string }> = [
  { id: "all", label: "Tất cả" },
  { id: "open", label: "Chờ duyệt" },
  { id: "approved", label: "Đã duyệt" },
  { id: "refunded", label: "Đã hoàn tiền" },
  { id: "rejected", label: "Từ chối" },
];

const REJECT_ORDER_QUICK_REASONS = [
  "Chưa nhận được tiền chuyển khoản",
  "Số tiền chuyển khoản chưa khớp giá gói",
  "Sai mã đơn hoặc sai nội dung chuyển khoản",
];

const ACTIONABLE_ORDER_STATUSES = new Set(["pending", "awaiting_review", "underpaid", "expired"]);

function formatOrderTypeLabel(orderType: string): string {
  if (orderType === "upgrade_to_yearly") return "Nâng cấp Năm";
  if (orderType === "renewal") return "Gia hạn";
  return "Đăng ký mới";
}

function getOrderStatusBadge(status: string): { label: string; className: string } {
  switch (status) {
    case "paid":
      return {
        label: "Đã thanh toán",
        className: "bg-[#EBF4EF] text-[#0F7B4F]",
      };
    case "awaiting_review":
      return {
        label: "Chờ đối soát",
        className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
      };
    case "pending":
      return {
        label: "Đang chờ",
        className: "bg-[#F6F7F6] text-[#526058] border border-[#E3E7E4]",
      };
    case "underpaid":
      return {
        label: "Thiếu tiền",
        className: "bg-[#FFF7ED] text-[#C2410C] border border-[#FED7AA]",
      };
    case "rejected":
      return {
        label: "Từ chối",
        className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      };
    case "expired":
      return {
        label: "Hết hạn",
        className: "bg-[#F1F3F1] text-[#6E7B73]",
      };
    case "cancelled":
      return {
        label: "Đã hủy",
        className: "bg-[#F1F3F1] text-[#6E7B73]",
      };
    default:
      return {
        label: status,
        className: "bg-[#F1F3F1] text-[#526058]",
      };
  }
}

function getRefundStatusBadge(status: string): { label: string; className: string } {
  switch (status) {
    case "open":
      return {
        label: "Chờ duyệt",
        className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
      };
    case "approved":
      return {
        label: "Đã duyệt · Chờ hoàn",
        className: "bg-[#EFF6FF] text-[#1D4ED8] border border-[#BFDBFE]",
      };
    case "refunded":
      return {
        label: "Đã hoàn tiền",
        className: "bg-[#EBF4EF] text-[#0F7B4F]",
      };
    case "rejected":
      return {
        label: "Từ chối",
        className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      };
    default:
      return {
        label: status,
        className: "bg-[#F1F3F1] text-[#526058]",
      };
  }
}

export function AdminBillingQueuePanel({
  adminKey,
  onUpdated,
  section = "all",
}: AdminBillingQueuePanelProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const showOrders = section === "all" || section === "orders";
  const showRefunds = section === "all" || section === "refunds";

  // Section A — Payment Orders state
  const [orderStatusFilter, setOrderStatusFilter] = useState<OrderStatusFilter>("all");
  const [orderSearch, setOrderSearch] = useState("");
  const [approvingOrderCode, setApprovingOrderCode] = useState<string | null>(null);
  const [rejectOrderTarget, setRejectOrderTarget] = useState<AdminPaymentOrderRowOut | null>(null);
  const [rejectOrderReason, setRejectOrderReason] = useState("");
  const [rejectOrderError, setRejectOrderError] = useState<string | null>(null);

  // Section B — Refund Requests state
  const [refundStatusFilter, setRefundStatusFilter] = useState<RefundStatusFilter>("all");
  const [refundTarget, setRefundTarget] = useState<AdminRefundRequestRowOut | null>(null);
  const [refundDecision, setRefundDecision] = useState<RefundDecision>("approved");
  const [refundAdminNote, setRefundAdminNote] = useState("");
  const [revokeSubscription, setRevokeSubscription] = useState(false);
  const [refundModalError, setRefundModalError] = useState<string | null>(null);

  const ordersQuery = useQuery<AdminPaymentOrdersResponse, ApiError>({
    queryKey: ["admin-payment-orders", adminKey, orderStatusFilter, orderSearch],
    queryFn: () => {
      const params = new URLSearchParams();
      if (orderStatusFilter !== "all") params.set("status", orderStatusFilter);
      if (orderSearch.trim()) params.set("search", orderSearch.trim());
      params.set("limit", "100");
      return adminFetch<AdminPaymentOrdersResponse>(
        `/api/v1/admin/payment-orders?${params.toString()}`,
        adminKey
      );
    },
    enabled: showOrders,
  });

  const refundsQuery = useQuery<AdminRefundRequestsResponse, ApiError>({
    queryKey: ["admin-refund-requests", adminKey, refundStatusFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (refundStatusFilter !== "all") params.set("status", refundStatusFilter);
      params.set("limit", "100");
      return adminFetch<AdminRefundRequestsResponse>(
        `/api/v1/admin/refund-requests?${params.toString()}`,
        adminKey
      );
    },
    enabled: showRefunds,
  });

  const invalidateBillingQueues = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-payment-orders"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-refund-requests"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-transactions"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    onUpdated();
  };

  const approveOrderMutation = useMutation<unknown, ApiError, { orderCode: string }>({
    mutationFn: ({ orderCode }) =>
      adminFetch(
        `/api/v1/admin/payment-orders/${encodeURIComponent(orderCode)}/approve`,
        adminKey,
        "POST",
        {}
      ),
    onMutate: ({ orderCode }) => {
      setApprovingOrderCode(orderCode);
    },
    onSuccess: (_data, vars) => {
      notify.success(`Đã duyệt đơn thanh toán ${vars.orderCode} và kích hoạt gói dịch vụ.`);
      invalidateBillingQueues();
    },
    onError: (err) => {
      notify.error(err.detail || "Chưa duyệt được đơn thanh toán lúc này.");
    },
    onSettled: () => {
      setApprovingOrderCode(null);
    },
  });

  const rejectOrderMutation = useMutation<unknown, ApiError, { orderCode: string; reason: string }>({
    mutationFn: ({ orderCode, reason }) =>
      adminFetch(
        `/api/v1/admin/payment-orders/${encodeURIComponent(orderCode)}/reject`,
        adminKey,
        "POST",
        { reason }
      ),
    onSuccess: (_data, vars) => {
      notify.success(`Đã từ chối đơn thanh toán ${vars.orderCode}.`);
      setRejectOrderTarget(null);
      setRejectOrderReason("");
      setRejectOrderError(null);
      invalidateBillingQueues();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa từ chối được đơn thanh toán lúc này.";
      setRejectOrderError(msg);
      notify.error(msg);
    },
  });

  const decideRefundMutation = useMutation<
    unknown,
    ApiError,
    {
      requestId: number;
      decision: RefundDecision;
      adminNote: string;
      revokeSub: boolean;
    }
  >({
    mutationFn: ({ requestId, decision, adminNote, revokeSub }) =>
      adminFetch(`/api/v1/admin/refund-requests/${requestId}/decide`, adminKey, "POST", {
        decision,
        admin_note: adminNote,
        revoke_subscription: decision === "refunded" ? revokeSub : false,
      }),
    onSuccess: (_data, vars) => {
      const msgMap: Record<RefundDecision, string> = {
        approved: "Đã duyệt yêu cầu hoàn tiền (chờ chuyển khoản).",
        refunded: "Đã xác nhận hoàn tiền thành công cho khách hàng.",
        rejected: "Đã từ chối yêu cầu hoàn tiền.",
      };
      notify.success(msgMap[vars.decision]);
      setRefundTarget(null);
      setRefundAdminNote("");
      setRevokeSubscription(false);
      setRefundModalError(null);
      invalidateBillingQueues();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa xử lý được yêu cầu hoàn tiền lúc này.";
      setRefundModalError(msg);
      notify.error(msg);
    },
  });

  const openRejectOrderModal = (order: AdminPaymentOrderRowOut) => {
    setRejectOrderTarget(order);
    setRejectOrderReason("");
    setRejectOrderError(null);
  };

  const handleRejectOrderSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!rejectOrderTarget) return;
    const cleaned = rejectOrderReason.trim();
    if (cleaned.length < 3) {
      setRejectOrderError("Vui lòng nhập lý do từ chối tối thiểu 3 ký tự.");
      return;
    }
    setRejectOrderError(null);
    rejectOrderMutation.mutate({
      orderCode: rejectOrderTarget.order_code,
      reason: cleaned,
    });
  };

  const openRefundDecisionModal = (req: AdminRefundRequestRowOut) => {
    setRefundTarget(req);
    setRefundDecision(req.status === "approved" ? "refunded" : "approved");
    setRefundAdminNote(req.admin_note || "");
    setRevokeSubscription(false);
    setRefundModalError(null);
  };

  const handleRefundDecisionSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!refundTarget) return;
    const cleaned = refundAdminNote.trim();
    if (cleaned.length < 3) {
      setRefundModalError("Vui lòng nhập ghi chú xử lý tối thiểu 3 ký tự.");
      return;
    }
    setRefundModalError(null);
    decideRefundMutation.mutate({
      requestId: refundTarget.id,
      decision: refundDecision,
      adminNote: cleaned,
      revokeSub: revokeSubscription,
    });
  };

  const ordersData = ordersQuery.data;
  const refundsData = refundsQuery.data;

  return (
    <div className="space-y-5">
      {/* Section A — VietQR Payment Orders */}
      {showOrders && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-[#111C16]">
                  Đơn thanh toán VietQR
                </h2>
                <p className="text-xs text-[#526058]">
                  Theo dõi và duyệt các mã đơn chuyển khoản VietQR theo phiên thanh toán (kích hoạt gói an toàn một lần).
                </p>
              </div>
              <button
                type="button"
                onClick={() => void ordersQuery.refetch()}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                <span>Làm mới</span>
              </button>
            </div>

            <div className="flex flex-col md:flex-row md:items-center gap-3">
              <div className="relative flex-1 min-w-[220px] max-w-[360px]">
                <Search
                  className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
                <input
                  type="search"
                  value={orderSearch}
                  onChange={(e) => setOrderSearch(e.target.value)}
                  placeholder="Tìm mã đơn RP..., tên cửa hàng, email..."
                  className="w-full min-h-[36px] pl-9 pr-3 rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73]"
                />
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {ORDER_STATUS_PILLS.map((pill) => {
                  const active = orderStatusFilter === pill.id;
                  return (
                    <button
                      key={pill.id}
                      type="button"
                      onClick={() => setOrderStatusFilter(pill.id)}
                      className={`min-h-[32px] px-2.5 rounded-[8px] border text-xs font-medium transition-colors cursor-pointer ${
                        active
                          ? "border-[#0F7B4F] bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                          : "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058] hover:bg-[#F6F7F6]"
                      }`}
                    >
                      {pill.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {ordersQuery.isLoading ? (
            <div className="p-6 text-sm text-[#526058]">Đang tải danh sách đơn thanh toán...</div>
          ) : ordersQuery.isError ? (
            <div className="p-6 text-sm text-[#C0362C]">
              {ordersQuery.error.detail || "Không tải được danh sách đơn thanh toán."}
            </div>
          ) : !ordersData || ordersData.orders.length === 0 ? (
            <div className="p-8 text-center text-sm text-[#526058]">
              Chưa có đơn thanh toán VietQR nào khớp bộ lọc hiện tại.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Mã đơn</th>
                    <th className="py-3 px-4 font-semibold">Cửa hàng &amp; Chủ quán</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Gói</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Số tiền</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Trạng thái</th>
                    <th className="py-3 px-4 font-semibold">Ghi chú khách</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Tạo lúc</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {ordersData.orders.map((order) => {
                    const badge = getOrderStatusBadge(order.status);
                    const canAct = ACTIONABLE_ORDER_STATUSES.has(order.status);
                    const isApprovingThis =
                      approveOrderMutation.isPending && approvingOrderCode === order.order_code;

                    return (
                      <tr key={order.id} className="hover:bg-[#F6F7F6]/60">
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className="font-semibold font-mono text-[#111C16] tnum">
                            {order.order_code}
                          </span>
                          <span className="block text-[11px] text-[#6E7B73]">
                            {formatOrderTypeLabel(order.order_type)}
                          </span>
                        </td>
                        <td className="py-3 px-4 min-w-[180px]">
                          <p className="font-medium text-[#111C16]">
                            #{order.store_id} · {order.store_name}
                          </p>
                          <p className="text-xs text-[#526058] truncate max-w-[240px]">
                            {order.owner_identifier}
                          </p>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className="font-medium text-[#111C16]">
                            {formatAdminPlanLabel(order.plan_code)}
                          </span>
                          <span className="block text-[11px] text-[#6E7B73] tnum">
                            {order.period_days} ngày
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap font-semibold text-[#0F7B4F] tnum">
                          {formatVnd(order.amount_vnd)}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded-[6px] text-xs font-medium inline-block ${badge.className}`}
                          >
                            {badge.label}
                          </span>
                        </td>
                        <td className="py-3 px-4 min-w-[160px] max-w-[260px]">
                          {order.customer_note ? (
                            <p className="text-xs text-[#111C16] break-words">
                              {order.customer_note}
                            </p>
                          ) : (
                            <span className="text-xs text-[#6E7B73]">—</span>
                          )}
                          {order.reject_reason && (
                            <p className="text-[11px] text-[#C0362C] mt-0.5 break-words">
                              Lý do từ chối: {order.reject_reason}
                            </p>
                          )}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap tnum text-[#526058]">
                          <span>{formatDateTimeVn(order.created_at)}</span>
                          {order.paid_at && (
                            <span className="block text-[11px] text-[#0F7B4F]">
                              TT: {formatDateTimeVn(order.paid_at)}
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          {canAct ? (
                            <div className="inline-flex items-center justify-end gap-1.5">
                              <button
                                type="button"
                                disabled={approveOrderMutation.isPending || rejectOrderMutation.isPending}
                                onClick={() =>
                                  approveOrderMutation.mutate({ orderCode: order.order_code })
                                }
                                className="min-h-[30px] px-2.5 rounded-[7px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
                              >
                                <Check className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
                                <span>{isApprovingThis ? "Đang duyệt..." : "Duyệt đơn"}</span>
                              </button>
                              <button
                                type="button"
                                disabled={approveOrderMutation.isPending || rejectOrderMutation.isPending}
                                onClick={() => openRejectOrderModal(order)}
                                className="min-h-[30px] px-2.5 rounded-[7px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] disabled:opacity-50 text-[#C0362C] text-xs font-semibold transition-colors cursor-pointer"
                              >
                                Từ chối
                              </button>
                            </div>
                          ) : (
                            <span className="text-xs text-[#6E7B73]">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Section B — Refund Requests */}
      {showRefunds && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-[#111C16]">
                  Yêu cầu hoàn tiền
                </h2>
                <p className="text-xs text-[#526058]">
                  Xem xét, duyệt hoặc xác nhận đã chuyển hoàn cho khách hàng (tự động cập nhật doanh thu thuần khi hoàn tiền).
                </p>
              </div>
              <button
                type="button"
                onClick={() => void refundsQuery.refetch()}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                <span>Làm mới</span>
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {REFUND_STATUS_PILLS.map((pill) => {
                const active = refundStatusFilter === pill.id;
                return (
                  <button
                    key={pill.id}
                    type="button"
                    onClick={() => setRefundStatusFilter(pill.id)}
                    className={`min-h-[32px] px-2.5 rounded-[8px] border text-xs font-medium transition-colors cursor-pointer ${
                      active
                        ? "border-[#0F7B4F] bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                        : "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058] hover:bg-[#F6F7F6]"
                    }`}
                  >
                    {pill.label}
                  </button>
                );
              })}
            </div>
          </div>

          {refundsQuery.isLoading ? (
            <div className="p-6 text-sm text-[#526058]">Đang tải danh sách yêu cầu hoàn tiền...</div>
          ) : refundsQuery.isError ? (
            <div className="p-6 text-sm text-[#C0362C]">
              {refundsQuery.error.detail || "Không tải được danh sách yêu cầu hoàn tiền."}
            </div>
          ) : !refundsData || refundsData.requests.length === 0 ? (
            <div className="p-8 text-center text-sm text-[#526058]">
              Chưa có yêu cầu hoàn tiền nào khớp bộ lọc hiện tại.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-3 px-4 font-semibold">Cửa hàng &amp; Chủ quán</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Biên nhận / GD</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Số tiền</th>
                    <th className="py-3 px-4 font-semibold">Lý do hoàn tiền</th>
                    <th className="py-3 px-4 font-semibold">Tài khoản nhận hoàn</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Trạng thái</th>
                    <th className="py-3 px-4 font-semibold">Ghi chú quản trị</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {refundsData.requests.map((req) => {
                    const badge = getRefundStatusBadge(req.status);
                    const canDecide = req.status === "open" || req.status === "approved";

                    return (
                      <tr key={req.id} className="hover:bg-[#F6F7F6]/60">
                        <td className="py-3 px-4 min-w-[170px]">
                          <p className="font-medium text-[#111C16]">
                            #{req.store_id} · {req.store_name || `Cửa hàng #${req.store_id}`}
                          </p>
                          <p className="text-xs text-[#526058] truncate max-w-[220px]">
                            {req.owner_identifier || "—"}
                          </p>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className="font-semibold font-mono text-[#111C16] tnum">
                            {req.receipt_number || `GD #${req.payment_tx_id}`}
                          </span>
                          <span className="block text-[11px] text-[#6E7B73] tnum">
                            {formatDateTimeVn(req.created_at)}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap font-semibold text-[#111C16] tnum">
                          {formatVnd(req.amount_vnd)}
                        </td>
                        <td className="py-3 px-4 min-w-[180px] max-w-[260px]">
                          <p className="text-xs text-[#111C16] break-words leading-relaxed">
                            {req.reason}
                          </p>
                        </td>
                        <td className="py-3 px-4 min-w-[190px]">
                          <p className="text-xs font-medium text-[#111C16]">{req.bank_name}</p>
                          <p className="text-xs font-mono text-[#526058] tnum">
                            {req.bank_account_no}
                          </p>
                          <p className="text-[11px] text-[#6E7B73] uppercase">
                            {req.bank_account_name}
                          </p>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded-[6px] text-xs font-medium inline-block ${badge.className}`}
                          >
                            {badge.label}
                          </span>
                        </td>
                        <td className="py-3 px-4 min-w-[150px] max-w-[240px]">
                          <p className="text-xs text-[#526058] break-words">
                            {req.admin_note || "—"}
                          </p>
                          {req.resolved_at && (
                            <span className="block text-[11px] text-[#6E7B73] tnum mt-0.5">
                              {formatDateTimeVn(req.resolved_at)}
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          {canDecide ? (
                            <button
                              type="button"
                              onClick={() => openRefundDecisionModal(req)}
                              className="min-h-[30px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
                            >
                              <RotateCcw className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                              <span>Xử lý</span>
                            </button>
                          ) : (
                            <span className="text-xs text-[#6E7B73]">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Reject Payment Order Modal */}
      {rejectOrderTarget && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !rejectOrderMutation.isPending) {
              setRejectOrderTarget(null);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Từ chối đơn thanh toán VietQR"
            className="w-full max-w-[480px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#111C16]">
                  Từ chối đơn thanh toán {rejectOrderTarget.order_code}
                </h3>
                <p className="text-xs text-[#526058]">
                  #{rejectOrderTarget.store_id} · {rejectOrderTarget.store_name} (
                  {formatVnd(rejectOrderTarget.amount_vnd)})
                </p>
              </div>
              <button
                type="button"
                disabled={rejectOrderMutation.isPending}
                onClick={() => setRejectOrderTarget(null)}
                aria-label="Đóng từ chối đơn thanh toán"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleRejectOrderSubmit} className="p-5 space-y-4">
              {rejectOrderTarget.customer_note && (
                <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 text-xs text-[#9A4A0B]">
                  <span className="font-semibold">Ghi chú khách gửi: </span>
                  {rejectOrderTarget.customer_note}
                </div>
              )}

              <div className="space-y-1.5">
                <span className="block text-xs font-semibold text-[#526058]">Chọn nhanh lý do</span>
                <div className="flex flex-wrap gap-1.5">
                  {REJECT_ORDER_QUICK_REASONS.map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => {
                        setRejectOrderReason(preset);
                        setRejectOrderError(null);
                      }}
                      className={`min-h-[30px] px-2.5 rounded-[7px] border text-xs transition-colors cursor-pointer ${
                        rejectOrderReason === preset
                          ? "border-[#C0362C] bg-[#FEF2F2] text-[#C0362C] font-semibold"
                          : "border-[#E3E7E4] bg-[#F6F7F6] text-[#526058] hover:bg-[#FFFFFF]"
                      }`}
                    >
                      {preset}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-1">
                <label
                  htmlFor="admin-order-reject-reason"
                  className="block text-xs font-semibold text-[#526058]"
                >
                  Lý do từ chối (tối thiểu 3 ký tự)
                </label>
                <textarea
                  id="admin-order-reject-reason"
                  rows={3}
                  value={rejectOrderReason}
                  onChange={(e) => {
                    setRejectOrderReason(e.target.value);
                    if (rejectOrderError) setRejectOrderError(null);
                  }}
                  placeholder="Nhập lý do gửi email thông báo tới chủ cửa hàng..."
                  className="w-full px-3 py-2 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#0F7B4F] focus:outline-none"
                />
              </div>

              {rejectOrderError && (
                <p className="text-xs font-medium text-[#C0362C]">{rejectOrderError}</p>
              )}

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={rejectOrderMutation.isPending}
                  onClick={() => setRejectOrderTarget(null)}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={rejectOrderMutation.isPending || rejectOrderReason.trim().length < 3}
                  className="min-h-[38px] px-4 rounded-[9px] bg-[#C0362C] hover:bg-[#991B1B] disabled:opacity-50 text-[#FFFFFF] text-xs sm:text-sm font-semibold cursor-pointer"
                >
                  {rejectOrderMutation.isPending ? "Đang gửi..." : "Xác nhận từ chối"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Refund Decision Modal */}
      {refundTarget && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !decideRefundMutation.isPending) {
              setRefundTarget(null);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Xử lý yêu cầu hoàn tiền"
            className="w-full max-w-[520px] max-h-[90vh] overflow-y-auto bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)]"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#111C16]">
                  Xử lý yêu cầu hoàn tiền #{refundTarget.id}
                </h3>
                <p className="text-xs text-[#526058]">
                  #{refundTarget.store_id} ·{" "}
                  {refundTarget.store_name || `Cửa hàng #${refundTarget.store_id}`} (
                  {refundTarget.owner_identifier})
                </p>
              </div>
              <button
                type="button"
                disabled={decideRefundMutation.isPending}
                onClick={() => setRefundTarget(null)}
                aria-label="Đóng xử lý hoàn tiền"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleRefundDecisionSubmit} className="p-5 space-y-4">
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-3.5 space-y-1.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[#526058]">Biên nhận / Mã giao dịch:</span>
                  <span className="font-semibold font-mono text-[#111C16] tnum">
                    {refundTarget.receipt_number || `GD #${refundTarget.payment_tx_id}`}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[#526058]">Số tiền hoàn:</span>
                  <span className="font-semibold text-[#0F7B4F] tnum">
                    {formatVnd(refundTarget.amount_vnd)}
                  </span>
                </div>
                <div className="pt-1 border-t border-[#E3E7E4]">
                  <span className="text-[#526058] block">Tài khoản nhận hoàn:</span>
                  <span className="font-medium text-[#111C16]">
                    {refundTarget.bank_name} · {refundTarget.bank_account_no} ·{" "}
                    {refundTarget.bank_account_name}
                  </span>
                </div>
                <div className="pt-1 border-t border-[#E3E7E4]">
                  <span className="text-[#526058] block">Lý do khách gửi:</span>
                  <span className="text-[#111C16] break-words">{refundTarget.reason}</span>
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="admin-refund-decision"
                  className="block text-xs font-semibold text-[#526058]"
                >
                  Quyết định xử lý
                </label>
                <select
                  id="admin-refund-decision"
                  value={refundDecision}
                  onChange={(e) => {
                    const next = e.target.value as RefundDecision;
                    setRefundDecision(next);
                    if (next !== "refunded") setRevokeSubscription(false);
                  }}
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] focus:border-[#0F7B4F] focus:outline-none"
                >
                  {refundTarget.status === "open" && (
                    <option value="approved">Duyệt yêu cầu (approved · chờ chuyển hoàn)</option>
                  )}
                  <option value="refunded">Xác nhận đã hoàn tiền (refunded)</option>
                  <option value="rejected">Từ chối yêu cầu hoàn tiền (rejected)</option>
                </select>
              </div>

              {refundDecision === "refunded" && (
                <label className="flex items-start gap-2.5 rounded-[10px] border border-[#EFE0C4] bg-[#FFFBF2] p-3 text-xs text-[#9A4A0B] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={revokeSubscription}
                    onChange={(e) => setRevokeSubscription(e.target.checked)}
                    className="w-4 h-4 mt-0.5 accent-[#0F7B4F]"
                  />
                  <span>
                    <strong className="font-semibold block">
                      Đồng thời thu hồi gói hiện tại về Hết hạn
                    </strong>
                    Bật tùy chọn này nếu cửa hàng không còn quyền sử dụng gói sau khi đã hoàn tiền.
                  </span>
                </label>
              )}

              <div className="space-y-1">
                <label
                  htmlFor="admin-refund-note"
                  className="block text-xs font-semibold text-[#526058]"
                >
                  Ghi chú quản trị gửi khách hàng (tối thiểu 3 ký tự)
                </label>
                <textarea
                  id="admin-refund-note"
                  rows={3}
                  value={refundAdminNote}
                  onChange={(e) => {
                    setRefundAdminNote(e.target.value);
                    if (refundModalError) setRefundModalError(null);
                  }}
                  placeholder="Ví dụ: Đã chuyển hoàn qua MB Bank mã lệnh FT261125..."
                  className="w-full px-3 py-2 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#0F7B4F] focus:outline-none"
                />
              </div>

              {refundModalError && (
                <p className="text-xs font-medium text-[#C0362C]">{refundModalError}</p>
              )}

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={decideRefundMutation.isPending}
                  onClick={() => setRefundTarget(null)}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={decideRefundMutation.isPending || refundAdminNote.trim().length < 3}
                  className={`min-h-[38px] px-4 rounded-[9px] disabled:opacity-50 text-[#FFFFFF] text-xs sm:text-sm font-semibold cursor-pointer ${
                    refundDecision === "rejected"
                      ? "bg-[#C0362C] hover:bg-[#991B1B]"
                      : "bg-[#0F7B4F] hover:bg-[#0B613E]"
                  }`}
                >
                  {decideRefundMutation.isPending ? "Đang lưu..." : "Xác nhận xử lý"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
