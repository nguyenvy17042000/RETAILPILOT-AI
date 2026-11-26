import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitCompareArrows, RefreshCw, Search, X } from "lucide-react";
import { useState, type FormEvent } from "react";

import { ApiError, formatVnd } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { AdminBillingQueuePanel } from "./AdminBillingQueuePanel";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatPaymentProviderLabel,
  type AdminOverviewOut,
  type AdminStoreRowOut,
  type AdminTransactionRowOut,
  type AdminTransactionsResponse,
} from "./types";

type TxStatusFilter =
  | "all"
  | "applied"
  | "unmatched"
  | "ignored_underpaid"
  | "needs_review"
  | "refunded";

type BillingSubTab = "ledger" | "orders" | "refunds";

export interface AdminTransactionsTabProps {
  adminKey: string;
}

const RECONCILABLE_TX_STATUSES = new Set(["unmatched", "ignored_underpaid", "needs_review"]);
const ORDER_CODE_REGEX = /\b(RP[A-Z0-9]{10,16})\b/i;

function extractOrderCode(text: string | null | undefined): string {
  if (!text) return "";
  const match = text.match(ORDER_CODE_REGEX);
  return match?.[1] ? match[1].toUpperCase() : "";
}

function getTxStatusBadge(status: string): { label: string; className: string } {
  switch (status) {
    case "applied":
      return {
        label: "Đã kích hoạt",
        className: "bg-[#EBF4EF] text-[#0F7B4F]",
      };
    case "unmatched":
      return {
        label: "Chưa khớp",
        className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
      };
    case "ignored_underpaid":
      return {
        label: "Thiếu tiền",
        className: "bg-[#FFF7ED] text-[#C2410C] border border-[#FED7AA]",
      };
    case "needs_review":
      return {
        label: "Cần kiểm tra",
        className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      };
    case "refunded":
      return {
        label: "Đã hoàn tiền",
        className: "bg-[#F1F3F1] text-[#526058] border border-[#D8DED9]",
      };
    default:
      return {
        label: status,
        className: "bg-[#F1F3F1] text-[#526058]",
      };
  }
}

export function AdminTransactionsTab({ adminKey }: AdminTransactionsTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [subTab, setSubTab] = useState<BillingSubTab>("ledger");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<TxStatusFilter>("all");

  // Reconcile modal state
  const [reconcileTx, setReconcileTx] = useState<AdminTransactionRowOut | null>(null);
  const [reconcileStoreId, setReconcileStoreId] = useState("");
  const [reconcilePlanCode, setReconcilePlanCode] = useState<"starter_monthly" | "starter_yearly">(
    "starter_monthly"
  );
  const [reconcileOrderCode, setReconcileOrderCode] = useState("");
  const [reconcileExtraTxIds, setReconcileExtraTxIds] = useState("");
  const [reconcileNote, setReconcileNote] = useState("");
  const [reconcileError, setReconcileError] = useState<string | null>(null);

  const txQuery = useQuery<AdminTransactionsResponse, ApiError>({
    queryKey: ["admin-transactions", adminKey, search, statusFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (search.trim()) params.set("q", search.trim());
      if (statusFilter !== "all") params.set("status", statusFilter);
      params.set("limit", "150");
      return adminFetch<AdminTransactionsResponse>(
        `/api/v1/admin/transactions?${params.toString()}`,
        adminKey
      );
    },
  });

  // Reuse already-fetched admin overview stores list when available for convenient store picker
  const cachedOverviewEntries = queryClient.getQueriesData<AdminOverviewOut>({
    queryKey: ["admin-overview"],
  });
  const overviewStores: AdminStoreRowOut[] =
    cachedOverviewEntries.find(([, val]) => Array.isArray(val?.stores))?.[1]?.stores ?? [];

  const handleBillingUpdated = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-transactions"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-payment-orders"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-refund-requests"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
  };

  const reconcileMutation = useMutation<
    unknown,
    ApiError,
    {
      txId: number;
      storeId: number;
      planCode: "starter_monthly" | "starter_yearly";
      orderCode?: string;
      extraTxIds?: number[];
      note?: string;
    }
  >({
    mutationFn: ({ txId, storeId, planCode, orderCode, extraTxIds, note }) =>
      adminFetch(`/api/v1/admin/transactions/${txId}/reconcile`, adminKey, "POST", {
        store_id: storeId,
        plan_code: planCode,
        ...(orderCode ? { order_code: orderCode } : {}),
        ...(extraTxIds && extraTxIds.length > 0 ? { extra_tx_ids: extraTxIds } : {}),
        ...(note ? { note } : {}),
      }),
    onSuccess: (_data, vars) => {
      notify.success(
        `Đã đối soát giao dịch #${vars.txId} và kích hoạt ${formatAdminPlanLabel(vars.planCode)} cho cửa hàng #${vars.storeId}.`
      );
      setReconcileTx(null);
      setReconcileError(null);
      handleBillingUpdated();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa đối soát được giao dịch lúc này.";
      setReconcileError(msg);
      notify.error(msg);
    },
  });

  const openReconcileModal = (tx: AdminTransactionRowOut) => {
    setReconcileTx(tx);
    setReconcileStoreId(tx.store_id ? String(tx.store_id) : "");
    setReconcilePlanCode(
      tx.plan_code === "starter_yearly" ? "starter_yearly" : "starter_monthly"
    );
    setReconcileOrderCode(tx.order_code || extractOrderCode(tx.transfer_content));
    setReconcileExtraTxIds("");
    setReconcileNote("");
    setReconcileError(null);
  };

  const handleReconcileSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!reconcileTx) return;

    const parsedStoreId = Number.parseInt(reconcileStoreId.trim(), 10);
    if (!Number.isFinite(parsedStoreId) || parsedStoreId <= 0) {
      setReconcileError("Vui lòng chọn cửa hàng hoặc nhập mã cửa hàng hợp lệ.");
      return;
    }

    const parsedExtraIds: number[] = [];
    const rawExtra = reconcileExtraTxIds.trim();
    if (rawExtra) {
      const parts = rawExtra
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      for (const part of parts) {
        if (!/^\d+$/.test(part)) {
          setReconcileError(
            "Danh sách mã giao dịch gộp (extra_tx_ids) chỉ được chứa số nguyên dương, ngăn cách bằng dấu phẩy."
          );
          return;
        }
        const idNum = Number.parseInt(part, 10);
        if (idNum > 0 && idNum !== reconcileTx.id && !parsedExtraIds.includes(idNum)) {
          parsedExtraIds.push(idNum);
        }
      }
    }

    setReconcileError(null);
    reconcileMutation.mutate({
      txId: reconcileTx.id,
      storeId: parsedStoreId,
      planCode: reconcilePlanCode,
      orderCode: reconcileOrderCode.trim() ? reconcileOrderCode.trim().toUpperCase() : undefined,
      extraTxIds: parsedExtraIds.length > 0 ? parsedExtraIds : undefined,
      note: reconcileNote.trim() || undefined,
    });
  };

  const data = txQuery.data;

  const subTabs: Array<{ id: BillingSubTab; label: string }> = [
    { id: "ledger", label: "Sổ giao dịch" },
    { id: "orders", label: "Đơn thanh toán" },
    { id: "refunds", label: "Hoàn tiền" },
  ];

  return (
    <div className="space-y-5">
      {/* Revenue KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-1">
          <span className="text-xs font-medium text-[#526058]">Tổng doanh thu VietQR</span>
          <p className="text-2xl font-semibold text-[#0F7B4F] tnum">
            {formatVnd(data?.total_revenue_vnd ?? 0)}
          </p>
        </div>
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-1">
          <span className="text-xs font-medium text-[#526058]">Doanh thu tháng này</span>
          <p className="text-2xl font-semibold text-[#111C16] tnum">
            {formatVnd(data?.revenue_this_month_vnd ?? 0)}
          </p>
        </div>
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-1">
          <span className="text-xs font-medium text-[#526058]">Giao dịch hiển thị</span>
          <p className="text-2xl font-semibold text-[#111C16] tnum">{data?.total ?? 0}</p>
        </div>
      </div>

      {/* Billing Sub-Tab Switcher */}
      <div
        role="tablist"
        aria-label="Phân mục thanh toán và đối soát"
        className="inline-flex items-center gap-1 p-1 rounded-[10px] bg-[#FFFFFF] border border-[#E3E7E4]"
      >
        {subTabs.map((tab) => {
          const active = subTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setSubTab(tab.id)}
              className={`min-h-[34px] px-3.5 rounded-[8px] text-xs sm:text-sm transition-colors cursor-pointer ${
                active
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:text-[#111C16] hover:bg-[#F6F7F6] font-medium"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Sub-Tab 1: Transactions Ledger */}
      {subTab === "ledger" && (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-[#111C16]">
                  Sổ giao dịch thanh toán VietQR
                </h2>
                <p className="text-xs text-[#526058]">
                  Lịch sử toàn bộ chuyển khoản tự động, duyệt thủ công và đối soát giao dịch cần kiểm tra.
                </p>
              </div>
              <button
                type="button"
                onClick={() => void txQuery.refetch()}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                <span>Làm mới</span>
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative flex-1 min-w-[220px] max-w-[380px]">
                <Search
                  className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Tìm mã giao dịch, mã đơn, biên nhận, nội dung CK..."
                  className="w-full min-h-[38px] pl-9 pr-3 rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm"
                />
              </div>
              <select
                aria-label="Lọc trạng thái giao dịch"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as TxStatusFilter)}
                className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs sm:text-sm"
              >
                <option value="all">Mọi trạng thái</option>
                <option value="applied">Đã kích hoạt</option>
                <option value="unmatched">Chưa khớp cửa hàng</option>
                <option value="ignored_underpaid">Chuyển thiếu tiền</option>
                <option value="needs_review">Cần kiểm tra</option>
                <option value="refunded">Đã hoàn tiền</option>
              </select>
            </div>
          </div>

          {txQuery.isLoading ? (
            <div className="p-6 text-sm text-[#526058]">Đang tải giao dịch...</div>
          ) : !data || data.transactions.length === 0 ? (
            <div className="p-8 text-center text-sm text-[#526058]">
              Chưa có giao dịch nào khớp bộ lọc hiện tại.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                <thead>
                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Thời gian</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">
                      Mã GD &amp; Biên nhận
                    </th>
                    <th className="py-3 px-4 font-semibold">Cửa hàng &amp; Nội dung CK</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Gói</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Số tiền</th>
                    <th className="py-3 px-4 font-semibold whitespace-nowrap">Trạng thái</th>
                    <th className="py-3 px-4 font-semibold text-right whitespace-nowrap">Thao tác</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                  {data.transactions.map((tx) => {
                    const badge = getTxStatusBadge(tx.status);
                    const canReconcile = RECONCILABLE_TX_STATUSES.has(tx.status);

                    return (
                      <tr key={tx.id} className="hover:bg-[#F6F7F6]/60">
                        <td className="py-3 px-4 whitespace-nowrap tnum text-[#526058]">
                          {formatDateTimeVn(tx.created_at)}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className="font-semibold tnum text-[#111C16]">
                            {tx.external_tx_id}
                          </span>
                          <span className="block text-[11px] text-[#6E7B73]">
                            #{tx.id} · {formatPaymentProviderLabel(tx.provider)}
                          </span>
                          {tx.receipt_number && (
                            <span className="block text-[11px] font-mono text-[#0F7B4F] tnum">
                              {tx.receipt_number}
                            </span>
                          )}
                          {tx.order_code && (
                            <span className="block text-[11px] font-mono text-[#526058] tnum">
                              Đơn: {tx.order_code}
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 min-w-[200px]">
                          <p className="font-medium text-[#111C16]">
                            {tx.store_name
                              ? `#${tx.store_id} · ${tx.store_name}`
                              : tx.store_id
                                ? `Cửa hàng #${tx.store_id}`
                                : "Chưa gắn cửa hàng"}
                          </p>
                          <p className="text-xs text-[#526058] truncate max-w-[320px]">
                            {tx.transfer_content}
                          </p>
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span>{formatAdminPlanLabel(tx.plan_code)}</span>
                          {tx.period_end && (
                            <span className="block text-[11px] text-[#6E7B73] tnum">
                              Đến {formatDateTimeVn(tx.period_end)}
                            </span>
                          )}
                        </td>
                        <td
                          className={`py-3 px-4 text-right whitespace-nowrap font-semibold tnum ${
                            tx.status === "applied" ? "text-[#0F7B4F]" : "text-[#526058]"
                          }`}
                        >
                          {formatVnd(tx.amount_vnd)}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded-[6px] text-xs font-medium inline-block ${badge.className}`}
                          >
                            {badge.label}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          {canReconcile ? (
                            <button
                              type="button"
                              onClick={() => openReconcileModal(tx)}
                              className="min-h-[30px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
                            >
                              <GitCompareArrows
                                className="w-3.5 h-3.5"
                                strokeWidth={1.8}
                                aria-hidden="true"
                              />
                              <span>Đối soát</span>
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

      {/* Sub-Tab 2: VietQR Payment Orders Queue */}
      {subTab === "orders" && (
        <AdminBillingQueuePanel
          adminKey={adminKey}
          onUpdated={handleBillingUpdated}
          section="orders"
        />
      )}

      {/* Sub-Tab 3: Refund Requests Queue */}
      {subTab === "refunds" && (
        <AdminBillingQueuePanel
          adminKey={adminKey}
          onUpdated={handleBillingUpdated}
          section="refunds"
        />
      )}

      {/* Reconcile Transaction Modal */}
      {reconcileTx && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !reconcileMutation.isPending) {
              setReconcileTx(null);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Đối soát giao dịch chuyển khoản"
            className="w-full max-w-[500px] max-h-[90vh] overflow-y-auto bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)]"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#111C16]">
                  Đối soát giao dịch #{reconcileTx.id}
                </h3>
                <p className="text-xs text-[#526058] tnum">
                  {reconcileTx.external_tx_id} · {formatVnd(reconcileTx.amount_vnd)}
                </p>
              </div>
              <button
                type="button"
                disabled={reconcileMutation.isPending}
                onClick={() => setReconcileTx(null)}
                aria-label="Đóng đối soát giao dịch"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleReconcileSubmit} className="p-5 space-y-4">
              <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-3 text-xs space-y-1">
                <span className="text-[#526058] block">Nội dung chuyển khoản:</span>
                <p className="font-medium text-[#111C16] break-words">
                  {reconcileTx.transfer_content || "—"}
                </p>
              </div>

              {overviewStores.length > 0 && (
                <div className="space-y-1">
                  <label
                    htmlFor="reconcile-store-select"
                    className="block text-xs font-semibold text-[#526058]"
                  >
                    Chọn cửa hàng áp dụng
                  </label>
                  <select
                    id="reconcile-store-select"
                    value={
                      overviewStores.some((s) => String(s.store_id) === reconcileStoreId)
                        ? reconcileStoreId
                        : ""
                    }
                    onChange={(e) => {
                      setReconcileStoreId(e.target.value);
                      if (reconcileError) setReconcileError(null);
                    }}
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] focus:border-[#0F7B4F] focus:outline-none"
                  >
                    <option value="">-- Chọn cửa hàng hoặc nhập mã bên dưới --</option>
                    {overviewStores.map((st) => (
                      <option key={st.store_id} value={String(st.store_id)}>
                        #{st.store_id} · {st.store_name} ({st.owner_identifier})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label
                    htmlFor="reconcile-store-id"
                    className="block text-xs font-semibold text-[#526058]"
                  >
                    Mã cửa hàng
                  </label>
                  <input
                    id="reconcile-store-id"
                    type="number"
                    min={1}
                    required
                    value={reconcileStoreId}
                    onChange={(e) => {
                      setReconcileStoreId(e.target.value);
                      if (reconcileError) setReconcileError(null);
                    }}
                    placeholder="Ví dụ: 12"
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm tnum focus:border-[#0F7B4F] focus:outline-none"
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="reconcile-plan-code"
                    className="block text-xs font-semibold text-[#526058]"
                  >
                    Gói kích hoạt
                  </label>
                  <select
                    id="reconcile-plan-code"
                    value={reconcilePlanCode}
                    onChange={(e) =>
                      setReconcilePlanCode(
                        e.target.value as "starter_monthly" | "starter_yearly"
                      )
                    }
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] focus:border-[#0F7B4F] focus:outline-none"
                  >
                    <option value="starter_monthly">Gói Tháng (starter_monthly)</option>
                    <option value="starter_yearly">Gói Năm (starter_yearly)</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label
                    htmlFor="reconcile-order-code"
                    className="block text-xs font-semibold text-[#526058]"
                  >
                    Mã đơn VietQR (tùy chọn)
                  </label>
                  <input
                    id="reconcile-order-code"
                    type="text"
                    value={reconcileOrderCode}
                    onChange={(e) => setReconcileOrderCode(e.target.value)}
                    placeholder="Ví dụ: RP261125K9X2A4"
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm font-mono uppercase focus:border-[#0F7B4F] focus:outline-none"
                  />
                </div>

                <div className="space-y-1">
                  <label
                    htmlFor="reconcile-extra-tx-ids"
                    className="block text-xs font-semibold text-[#526058]"
                  >
                    ID giao dịch gộp thêm (tùy chọn)
                  </label>
                  <input
                    id="reconcile-extra-tx-ids"
                    type="text"
                    value={reconcileExtraTxIds}
                    onChange={(e) => {
                      setReconcileExtraTxIds(e.target.value);
                      if (reconcileError) setReconcileError(null);
                    }}
                    placeholder="Ví dụ: 102, 105"
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm tnum focus:border-[#0F7B4F] focus:outline-none"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label
                  htmlFor="reconcile-note"
                  className="block text-xs font-semibold text-[#526058]"
                >
                  Ghi chú đối soát (tùy chọn)
                </label>
                <input
                  id="reconcile-note"
                  type="text"
                  value={reconcileNote}
                  onChange={(e) => setReconcileNote(e.target.value)}
                  placeholder="Ví dụ: Khách chuyển thiếu lần 1, đã bù thêm giao dịch #105"
                  className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm focus:border-[#0F7B4F] focus:outline-none"
                />
              </div>

              {reconcileError && (
                <p className="text-xs font-medium text-[#C0362C]">{reconcileError}</p>
              )}

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={reconcileMutation.isPending}
                  onClick={() => setReconcileTx(null)}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={reconcileMutation.isPending || !reconcileStoreId.trim()}
                  className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs sm:text-sm font-semibold cursor-pointer"
                >
                  {reconcileMutation.isPending ? "Đang đối soát..." : "Xác nhận đối soát"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
