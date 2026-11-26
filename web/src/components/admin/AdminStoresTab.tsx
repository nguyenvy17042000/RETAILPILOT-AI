import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Crown,
  Link2,
  Lock,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Stethoscope,
  Trash2,
  Unlock,
  X,
  Zap,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import { ApiError, apiRequest, formatVnd, type PricingResponse } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { PASSWORD_POLICY_HINT, validateNewPassword } from "../../lib/passwordPolicy";
import { ConfirmModal } from "../ConfirmModal";
import { AdminStoreDiagnosticsModal } from "./AdminStoreDiagnosticsModal";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatPaymentProviderLabel,
  isLiveServiceStatus,
  type AdminOverviewOut,
  type AdminStoreRowOut,
} from "./types";

type StoreFilter = "all" | "pending" | "vip" | "paid" | "trialing" | "expired" | "locked";

interface PendingLockStore {
  storeId: number;
  storeName: string;
  ownerId: number;
  ownerIdentifier: string;
}

export interface AdminStoresTabProps {
  data: AdminOverviewOut;
  adminKey: string;
  onRefresh: () => void;
  onActionError: (msg: string | null) => void;
}

const PAGE_SIZE = 10;

const REJECT_UPGRADE_QUICK_REASONS = [
  "Chưa nhận được tiền chuyển khoản",
  "Số tiền chưa khớp giá gói",
  "Sai nội dung chuyển khoản",
];

const FALLBACK_MONTHLY_PRICE_VND = 199000;
const FALLBACK_YEARLY_PRICE_VND = 1990000;
const ORDER_CODE_REGEX = /\b(RP[A-Z0-9]{10,16})\b/i;

function extractOrderCodeFromNote(note: string | null | undefined): string | undefined {
  if (!note) return undefined;
  const match = note.match(ORDER_CODE_REGEX);
  return match?.[1] ? match[1].toUpperCase() : undefined;
}

function buildActivationIdempotencyKey(
  storeId: number,
  planCode: string,
  orderCode?: string
): string {
  if (orderCode) {
    return `admin-act-${storeId}-${planCode}-${orderCode}`;
  }
  const suffix =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID().slice(0, 12)
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
  return `admin-act-${storeId}-${planCode}-${suffix}`;
}

function defaultAmountForPlan(
  plan: "starter_monthly" | "starter_yearly" | "vip",
  monthlyPriceVnd: number,
  yearlyPriceVnd: number
): string {
  if (plan === "starter_yearly") return String(yearlyPriceVnd);
  if (plan === "starter_monthly") return String(monthlyPriceVnd);
  return "";
}

export function AdminStoresTab({
  data,
  adminKey,
  onRefresh,
  onActionError,
}: AdminStoresTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const pricingQuery = useQuery<PricingResponse>({
    queryKey: ["pricing"],
    queryFn: () => apiRequest<PricingResponse>("/api/v1/pricing", { method: "GET" }),
    staleTime: 5 * 60 * 1000,
  });

  const monthlyPriceVnd =
    pricingQuery.data?.plans.find((p) => p.plan_code === "starter_monthly")?.price_vnd ??
    FALLBACK_MONTHLY_PRICE_VND;
  const yearlyPriceVnd =
    pricingQuery.data?.plans.find((p) => p.plan_code === "starter_yearly")?.price_vnd ??
    FALLBACK_YEARLY_PRICE_VND;

  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<StoreFilter>("all");
  const [page, setPage] = useState(1);

  const [pendingLockStore, setPendingLockStore] = useState<PendingLockStore | null>(null);
  const [pendingDeleteStore, setPendingDeleteStore] = useState<AdminStoreRowOut | null>(null);
  const [resetTargetUserId, setResetTargetUserId] = useState<number | null>(null);
  const [tempPassword, setTempPassword] = useState("");

  // Manage Plan / VIP / AI Quota modal state
  const [manageStore, setManageStore] = useState<AdminStoreRowOut | null>(null);
  const [modalPlan, setModalPlan] = useState<"starter_monthly" | "starter_yearly" | "vip">("vip");
  const [modalLifetime, setModalLifetime] = useState(true);
  const [modalPeriodDays, setModalPeriodDays] = useState("30");
  const [modalExtend, setModalExtend] = useState(true);
  const [modalRecordPayment, setModalRecordPayment] = useState(false);
  const [modalPaymentAmount, setModalPaymentAmount] = useState("");
  const [modalNote, setModalNote] = useState("");
  const [modalIdempotencyKey, setModalIdempotencyKey] = useState("");
  const [quotaMode, setQuotaMode] = useState<"default" | "unlimited" | "custom">("default");
  const [quotaCustomValue, setQuotaCustomValue] = useState("2000");
  const [revokeTarget, setRevokeTarget] = useState<"expired" | "trial">("expired");
  const [revokeTrialDays, setRevokeTrialDays] = useState("14");
  const [revokeReason, setRevokeReason] = useState("");

  // Reject Upgrade Request modal state
  const [rejectTargetStore, setRejectTargetStore] = useState<AdminStoreRowOut | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  // Read-Only Store Diagnostics modal state
  const [diagnosticsTarget, setDiagnosticsTarget] = useState<{
    storeId: number;
    storeName: string;
  } | null>(null);

  const invalidateAdmin = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-dashboard-analytics"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-transactions"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-payment-orders"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-refund-requests"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
  };

  const openManageModal = (st: AdminStoreRowOut) => {
    setManageStore(st);
    const defaultPlan =
      st.plan_code === "vip"
        ? "vip"
        : st.plan_code === "starter_yearly"
          ? "starter_yearly"
          : "starter_monthly";
    const linkedOrderCode = extractOrderCodeFromNote(st.upgrade_request_note);
    setModalPlan(defaultPlan);
    setModalLifetime(Boolean(st.is_lifetime || defaultPlan === "vip"));
    setModalPeriodDays(defaultPlan === "starter_yearly" ? "365" : "30");
    setModalExtend(true);
    setModalRecordPayment(defaultPlan !== "vip");
    setModalPaymentAmount(defaultAmountForPlan(defaultPlan, monthlyPriceVnd, yearlyPriceVnd));
    setModalNote(st.admin_note || "");
    setModalIdempotencyKey(
      buildActivationIdempotencyKey(st.store_id, defaultPlan, linkedOrderCode)
    );

    if (st.custom_ai_quota_monthly === 0) {
      setQuotaMode("unlimited");
      setQuotaCustomValue("2000");
    } else if (typeof st.custom_ai_quota_monthly === "number" && st.custom_ai_quota_monthly > 0) {
      setQuotaMode("custom");
      setQuotaCustomValue(String(st.custom_ai_quota_monthly));
    } else {
      setQuotaMode("default");
      setQuotaCustomValue("2000");
    }
    setRevokeTarget("expired");
    setRevokeTrialDays("14");
    setRevokeReason("");
  };

  const activateMutation = useMutation<
    unknown,
    ApiError,
    {
      storeId: number;
      planCode: "starter_monthly" | "starter_yearly" | "vip";
      periodDays?: number | null;
      extendExisting?: boolean;
      isLifetime?: boolean | null;
      adminNote?: string;
      recordPayment?: boolean;
      paymentAmountVnd?: number | null;
      orderCode?: string;
      idempotencyKey?: string;
    }
  >({
    mutationFn: ({
      storeId,
      planCode,
      periodDays,
      extendExisting,
      isLifetime,
      adminNote,
      recordPayment,
      paymentAmountVnd,
      orderCode,
      idempotencyKey,
    }) =>
      adminFetch(`/api/v1/admin/subscriptions/${storeId}/activate`, adminKey, "POST", {
        plan_code: planCode,
        ...(periodDays !== undefined && periodDays !== null ? { period_days: periodDays } : {}),
        extend_existing: extendExisting ?? true,
        ...(isLifetime !== undefined && isLifetime !== null ? { is_lifetime: isLifetime } : {}),
        ...(adminNote !== undefined ? { admin_note: adminNote } : {}),
        ...(recordPayment !== undefined ? { record_payment: recordPayment } : {}),
        ...(paymentAmountVnd !== undefined && paymentAmountVnd !== null
          ? { payment_amount_vnd: paymentAmountVnd }
          : {}),
        ...(orderCode ? { order_code: orderCode } : {}),
        ...(idempotencyKey ? { idempotency_key: idempotencyKey } : {}),
      }),
    onSuccess: (_data, vars) => {
      onActionError(null);
      const label =
        vars.planCode === "vip"
          ? "Gói VIP"
          : vars.planCode === "starter_yearly"
            ? "Gói Năm"
            : "Gói Tháng";
      notify.success(`Đã kích hoạt ${label} cho cửa hàng #${vars.storeId}.`);
      setManageStore(null);
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa kích hoạt được gói dịch vụ lúc này.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const rejectUpgradeMutation = useMutation<
    unknown,
    ApiError,
    { storeId: number; reason: string }
  >({
    mutationFn: ({ storeId, reason }) =>
      adminFetch(`/api/v1/admin/subscriptions/${storeId}/reject-upgrade`, adminKey, "POST", {
        reason,
      }),
    onSuccess: (_data, vars) => {
      onActionError(null);
      notify.success(`Đã từ chối yêu cầu nâng cấp của cửa hàng #${vars.storeId}.`);
      setRejectTargetStore(null);
      setRejectReason("");
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa từ chối được yêu cầu nâng cấp lúc này.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const revokeMutation = useMutation<
    unknown,
    ApiError,
    { storeId: number; target: "expired" | "trial"; trialDays: number; reason?: string }
  >({
    mutationFn: ({ storeId, target, trialDays, reason }) =>
      adminFetch(`/api/v1/admin/subscriptions/${storeId}/revoke`, adminKey, "POST", {
        target,
        trial_days: trialDays,
        ...(reason ? { reason } : {}),
      }),
    onSuccess: (_data, vars) => {
      onActionError(null);
      notify.success(
        vars.target === "trial"
          ? `Đã đưa cửa hàng #${vars.storeId} về dùng thử ${vars.trialDays} ngày.`
          : `Đã thu hồi gói và chuyển cửa hàng #${vars.storeId} sang hết hạn.`
      );
      setManageStore(null);
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa thu hồi được gói dịch vụ.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const quotaMutation = useMutation<
    unknown,
    ApiError,
    { storeId: number; customQuota: number | null; adminNote?: string }
  >({
    mutationFn: ({ storeId, customQuota, adminNote }) =>
      adminFetch(`/api/v1/admin/subscriptions/${storeId}/quota`, adminKey, "PATCH", {
        custom_ai_quota_monthly: customQuota,
        ...(adminNote !== undefined ? { admin_note: adminNote } : {}),
      }),
    onSuccess: (_data, vars) => {
      onActionError(null);
      notify.success(`Đã cập nhật hạn mức Trợ lý AI cho cửa hàng #${vars.storeId}.`);
      setManageStore(null);
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa cập nhật được hạn mức AI.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const simulateMutation = useMutation<
    { message: string },
    ApiError,
    { storeId: number; planCode: "starter_monthly" | "starter_yearly" }
  >({
    mutationFn: ({ storeId, planCode }) =>
      adminFetch<{ message: string }>("/api/v1/admin/webhooks/simulate-vietqr", adminKey, "POST", {
        store_id: storeId,
        plan_code: planCode,
      }),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(res.message);
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa mô phỏng được giao dịch VietQR lúc này.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const toggleCustomerStatusMutation = useMutation<
    { is_active: boolean; identifier: string },
    ApiError,
    { userId: number; isActive: boolean }
  >({
    mutationFn: ({ userId, isActive }) =>
      adminFetch<{ is_active: boolean; identifier: string }>(
        `/api/v1/admin/users/${userId}/status`,
        adminKey,
        "PATCH",
        { is_active: isActive }
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(
        res.is_active
          ? `Đã mở khóa tài khoản khách hàng ${res.identifier}.`
          : `Đã tạm khóa tài khoản khách hàng ${res.identifier}.`
      );
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa cập nhật được trạng thái tài khoản khách hàng.";
      onActionError(msg);
      notify.error(msg);
    },
    onSettled: () => {
      setPendingLockStore(null);
    },
  });

  const resetCustomerPasswordMutation = useMutation<
    { identifier: string },
    ApiError,
    { userId: number; newPassword: string }
  >({
    mutationFn: ({ userId, newPassword }) =>
      adminFetch<{ identifier: string }>(
        `/api/v1/admin/users/${userId}/reset-password`,
        adminKey,
        "POST",
        { new_password: newPassword }
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(`Đã đặt lại mật khẩu tạm cho khách hàng ${res.identifier}.`);
      setResetTargetUserId(null);
      setTempPassword("");
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa đặt lại được mật khẩu tạm cho khách hàng.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const deleteStoreMutation = useMutation<{ message: string }, ApiError, number>({
    mutationFn: (storeId) =>
      adminFetch<{ message: string }>(
        `/api/v1/admin/stores/${storeId}?delete_users=true`,
        adminKey,
        "DELETE"
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(res.message);
      setPendingDeleteStore(null);
      invalidateAdmin();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa xóa được cửa hàng.";
      onActionError(msg);
      notify.error(msg);
      setPendingDeleteStore(null);
    },
  });

  const filteredStores = useMemo(() => {
    const q = search.trim().toLowerCase();
    return data.stores.filter((st) => {
      if (filter === "pending" && !(st.upgrade_request_note || "").trim()) return false;
      if (filter === "vip" && !(st.plan_code === "vip" && st.subscription_status === "active")) {
        return false;
      }
      if (filter === "paid" && !(st.subscription_status === "active" && st.plan_code !== "vip")) {
        return false;
      }
      if (filter === "trialing" && st.subscription_status !== "trialing") return false;
      if (filter === "expired" && st.subscription_status !== "expired") return false;
      if (filter === "locked" && st.owner_is_active) return false;
      if (q) {
        const hay = `${st.store_id} ${st.store_name} ${st.owner_name} ${st.owner_identifier} ${st.plan_code} ${st.kiotviet_retailer || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [data.stores, filter, search]);

  const totalPages = Math.max(1, Math.ceil(filteredStores.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageStores = filteredStores.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const filterChips: Array<{ id: StoreFilter; label: string; count?: number }> = [
    { id: "all", label: "Tất cả", count: data.stores.length },
    { id: "pending", label: "Chờ duyệt", count: data.pending_upgrade_requests },
    {
      id: "vip",
      label: "VIP",
      count:
        data.vip_stores ??
        data.stores.filter((s) => s.plan_code === "vip" && s.subscription_status === "active").length,
    },
    { id: "paid", label: "Đang trả phí", count: data.active_paid_stores },
    { id: "trialing", label: "Dùng thử", count: data.trialing_stores },
    { id: "expired", label: "Hết hạn", count: data.expired_stores },
    {
      id: "locked",
      label: "Đang khóa",
      count: data.stores.filter((s) => !s.owner_is_active).length,
    },
  ];

  const handlePlanSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!manageStore) return;

    let parsedPaymentAmount: number | undefined;
    if (modalRecordPayment && modalPaymentAmount.trim() !== "") {
      const num = Number(modalPaymentAmount);
      if (!Number.isFinite(num) || num < 0) {
        onActionError("Số tiền thu cần lớn hơn hoặc bằng 0.");
        return;
      }
      parsedPaymentAmount = Math.round(num);
    }

    const linkedOrderCode = extractOrderCodeFromNote(manageStore.upgrade_request_note);
    const idempotencyKey =
      modalIdempotencyKey ||
      buildActivationIdempotencyKey(manageStore.store_id, modalPlan, linkedOrderCode);

    const parsedDays = Number(modalPeriodDays);
    if (modalPlan === "vip" && modalLifetime) {
      activateMutation.mutate({
        storeId: manageStore.store_id,
        planCode: "vip",
        isLifetime: true,
        adminNote: modalNote,
        recordPayment: modalRecordPayment,
        ...(parsedPaymentAmount !== undefined ? { paymentAmountVnd: parsedPaymentAmount } : {}),
        orderCode: linkedOrderCode,
        idempotencyKey,
      });
      return;
    }
    if (!Number.isFinite(parsedDays) || parsedDays <= 0) {
      onActionError("Số ngày hiệu lực cần lớn hơn 0.");
      return;
    }
    activateMutation.mutate({
      storeId: manageStore.store_id,
      planCode: modalPlan,
      periodDays: Math.round(parsedDays),
      extendExisting: modalExtend,
      isLifetime: false,
      adminNote: modalNote,
      recordPayment: modalRecordPayment,
      ...(parsedPaymentAmount !== undefined ? { paymentAmountVnd: parsedPaymentAmount } : {}),
      orderCode: linkedOrderCode,
      idempotencyKey,
    });
  };

  const handleQuotaSubmit = () => {
    if (!manageStore) return;
    let nextQuota: number | null = null;
    if (quotaMode === "unlimited") {
      nextQuota = 0;
    } else if (quotaMode === "custom") {
      const parsed = Number(quotaCustomValue);
      if (!Number.isFinite(parsed) || parsed <= 0) {
        onActionError("Hạn mức AI tùy chỉnh cần là số nguyên dương.");
        return;
      }
      nextQuota = Math.round(parsed);
    }
    quotaMutation.mutate({
      storeId: manageStore.store_id,
      customQuota: nextQuota,
      adminNote: modalNote,
    });
  };

  return (
    <div className="space-y-6">
      {/* Primary Store & Subscription Plan Management */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
        <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-[#111C16]">
                Quản lý cửa hàng, gói cước &amp; VIP
              </h2>
              <p className="text-xs text-[#526058]">
                Mở gói Tháng/Năm (tự cộng dồn ngày), bật chế độ VIP vĩnh viễn, chỉnh hạn mức AI hoặc thu hồi gói.
              </p>
            </div>
            <button
              type="button"
              onClick={onRefresh}
              className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 transition-colors duration-150 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.5} aria-hidden="true" />
              <span>Làm mới</span>
            </button>
          </div>

          <div className="flex flex-col md:flex-row md:items-center gap-3">
            <div className="relative flex-1 max-w-[380px]">
              <Search
                className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                strokeWidth={1.6}
                aria-hidden="true"
              />
              <input
                type="search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Tìm theo tên cửa hàng, email hoặc mã..."
                className="w-full min-h-[38px] pl-9 pr-3 rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73]"
              />
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {filterChips.map((chip) => {
                const active = filter === chip.id;
                return (
                  <button
                    key={chip.id}
                    type="button"
                    onClick={() => {
                      setFilter(chip.id);
                      setPage(1);
                    }}
                    className={`min-h-[32px] px-2.5 rounded-[8px] border text-xs font-medium inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                      active
                        ? "border-[#0F7B4F] bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                        : "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058] hover:bg-[#F6F7F6]"
                    }`}
                  >
                    <span>{chip.label}</span>
                    {typeof chip.count === "number" && (
                      <span className="tnum opacity-80">({chip.count})</span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <div className="divide-y divide-[#E3E7E4]">
          {pageStores.length === 0 ? (
            <div className="px-6 py-10 text-center text-sm text-[#526058]">
              Không tìm thấy cửa hàng nào khớp với bộ lọc hiện tại.
            </div>
          ) : (
            pageStores.map((st) => {
              const isVipActive = st.plan_code === "vip" && st.subscription_status === "active";
              const isLifetime = Boolean(st.is_lifetime || (isVipActive && st.days_remaining === 0));
              const linkedOrderCode = extractOrderCodeFromNote(st.upgrade_request_note);
              const aiQuotaText =
                st.effective_ai_quota === 0
                  ? "Không giới hạn"
                  : st.effective_ai_quota
                    ? `${st.effective_ai_quota.toLocaleString("vi-VN")} lượt/tháng`
                    : null;
              const kvSyncNorm = (st.kiotviet_last_sync_status || "").toLowerCase();
              const kvConnected = Boolean(st.kiotviet_connected);
              const kvRetailerSuffix = st.kiotviet_retailer ? ` (${st.kiotviet_retailer})` : "";
              const kvBadge = !kvConnected
                ? {
                    label: "KiotViet: Chưa kết nối",
                    cls: "bg-[#F6F7F6] text-[#6E7B73] border border-[#E3E7E4]",
                  }
                : kvSyncNorm === "failed"
                  ? {
                      label: `KiotViet${kvRetailerSuffix}: Lỗi đồng bộ`,
                      cls: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
                    }
                  : kvSyncNorm === "running"
                    ? {
                        label: `KiotViet${kvRetailerSuffix}: Đang đồng bộ`,
                        cls: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
                      }
                    : st.kiotviet_last_synced_at || kvSyncNorm === "ready" || kvSyncNorm === "success"
                      ? {
                          label: `KiotViet${kvRetailerSuffix}: Đã kết nối`,
                          cls: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
                        }
                      : {
                          label: `KiotViet${kvRetailerSuffix}: Chờ đồng bộ`,
                          cls: "bg-[#F1F3F1] text-[#526058] border border-[#D8DED9]",
                        };

              return (
                <article key={st.store_id} className="px-5 sm:px-6 py-4 space-y-3">
                  <div className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[15px] font-semibold text-[#111C16]">
                          #{st.store_id} · {st.store_name}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-[6px] text-xs font-medium tnum inline-flex items-center gap-1 ${
                            isVipActive
                              ? "bg-[#FFFBF2] text-[#9A4A0B] border border-[#E7C78C] font-semibold"
                              : st.subscription_status === "active"
                                ? "bg-[#EBF4EF] text-[#0F7B4F]"
                                : st.subscription_status === "trialing"
                                  ? "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]"
                                  : st.subscription_status === "pending_activation"
                                    ? "bg-[#F1F3F1] text-[#526058] border border-[#D8DED9]"
                                    : "bg-[#FEF2F2] text-[#C0362C]"
                          }`}
                        >
                          {isVipActive && (
                            <Crown className="w-3 h-3 text-[#B45309]" strokeWidth={2} aria-hidden="true" />
                          )}
                          <span>
                            {st.subscription_status === "pending_activation"
                              ? "Chờ kích hoạt"
                              : formatAdminPlanLabel(st.plan_code)}{" "}
                            · {isLifetime ? "Vĩnh viễn" : `còn ${st.days_remaining} ngày`}
                          </span>
                        </span>
                        <span
                          title={
                            st.kiotviet_last_synced_at
                              ? `Đồng bộ gần nhất: ${formatDateTimeVn(st.kiotviet_last_synced_at)}`
                              : undefined
                          }
                          className={`px-2 py-0.5 rounded-[6px] text-xs font-medium inline-flex items-center gap-1 ${kvBadge.cls}`}
                        >
                          <Link2 className="w-3 h-3 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                          <span>{kvBadge.label}</span>
                        </span>
                        {!st.owner_is_active && (
                          <span className="px-2 py-0.5 rounded-[6px] bg-[#FEF2F2] text-[#C0362C] text-xs font-medium">
                            Đang tạm khóa
                          </span>
                        )}
                      </div>
                      <p className="text-xs sm:text-[13px] text-[#526058] tnum">
                        {st.owner_name} ({st.owner_identifier}) · {st.orders_count} đơn nhập hàng ·{" "}
                        {st.ai_calls_this_month} lượt AI/tháng
                        {aiQuotaText ? ` (Hạn mức: ${aiQuotaText})` : ""}
                      </p>
                      {st.upgrade_request_note && (
                        <div className="mt-1.5 rounded-[8px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                            {linkedOrderCode && (
                              <span className="px-1.5 py-0.5 rounded-[5px] bg-[#FFFFFF] border border-[#E7C78C] font-mono text-[11px] font-semibold text-[#9A4A0B] tnum shrink-0">
                                {linkedOrderCode}
                              </span>
                            )}
                            <p className="text-xs font-medium text-[#9A4A0B] min-w-0">
                              Yêu cầu nâng cấp: {st.upgrade_request_note}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => {
                              setRejectTargetStore(st);
                              setRejectReason("");
                            }}
                            className="min-h-[28px] px-2.5 rounded-[7px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-[#C0362C] text-xs font-semibold transition-colors cursor-pointer shrink-0"
                          >
                            Từ chối YC
                          </button>
                        </div>
                      )}
                      {st.admin_note && (
                        <p className="text-xs text-[#6E7B73]">Ghi chú quản trị: {st.admin_note}</p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        disabled={activateMutation.isPending}
                        onClick={() =>
                          activateMutation.mutate({
                            storeId: st.store_id,
                            planCode: "starter_monthly",
                            extendExisting: true,
                            orderCode: linkedOrderCode,
                            idempotencyKey: buildActivationIdempotencyKey(
                              st.store_id,
                              "starter_monthly",
                              linkedOrderCode
                            ),
                          })
                        }
                        className="min-h-[34px] px-2.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-medium transition-colors cursor-pointer"
                      >
                        Mở Gói Tháng
                      </button>
                      <button
                        type="button"
                        disabled={activateMutation.isPending}
                        onClick={() =>
                          activateMutation.mutate({
                            storeId: st.store_id,
                            planCode: "starter_yearly",
                            extendExisting: true,
                            orderCode: linkedOrderCode,
                            idempotencyKey: buildActivationIdempotencyKey(
                              st.store_id,
                              "starter_yearly",
                              linkedOrderCode
                            ),
                          })
                        }
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#D4E6DC] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] text-xs font-medium transition-colors cursor-pointer"
                      >
                        Mở Gói Năm
                      </button>
                      <button
                        type="button"
                        disabled={activateMutation.isPending}
                        onClick={() =>
                          activateMutation.mutate({
                            storeId: st.store_id,
                            planCode: "vip",
                            isLifetime: true,
                            orderCode: linkedOrderCode,
                            idempotencyKey: buildActivationIdempotencyKey(
                              st.store_id,
                              "vip",
                              linkedOrderCode
                            ),
                          })
                        }
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E7C78C] bg-[#FFFBF2] hover:bg-[#FEF3C7] text-[#9A4A0B] text-xs font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
                      >
                        <Crown className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                        <span>{isVipActive ? "Cập nhật VIP" : "Bật VIP"}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => openManageModal(st)}
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#111C16] text-xs font-medium inline-flex items-center gap-1 transition-colors cursor-pointer"
                      >
                        <SlidersHorizontal className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.6} aria-hidden="true" />
                        <span>Gói &amp; AI</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setDiagnosticsTarget({ storeId: st.store_id, storeName: st.store_name })
                        }
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#D4E6DC] bg-[#F6FAF8] hover:bg-[#EBF4EF] text-[#0F7B4F] text-xs font-medium inline-flex items-center gap-1 transition-colors cursor-pointer"
                      >
                        <Stethoscope className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                        <span>Chẩn đoán</span>
                      </button>
                      <span className="hidden sm:inline-block w-px h-5 bg-[#E3E7E4] mx-0.5" aria-hidden="true" />
                      <button
                        type="button"
                        disabled={simulateMutation.isPending}
                        onClick={() =>
                          simulateMutation.mutate({
                            storeId: st.store_id,
                            planCode: "starter_monthly",
                          })
                        }
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#526058] hover:text-[#111C16] text-xs font-medium inline-flex items-center gap-1 transition-colors cursor-pointer"
                      >
                        <Zap className="w-3.5 h-3.5 text-[#B45309]" strokeWidth={1.5} aria-hidden="true" />
                        <span>Mô phỏng VietQR</span>
                      </button>
                      <button
                        type="button"
                        disabled={toggleCustomerStatusMutation.isPending}
                        onClick={() => {
                          if (st.owner_is_active) {
                            setPendingLockStore({
                              storeId: st.store_id,
                              storeName: st.store_name,
                              ownerId: st.owner_id,
                              ownerIdentifier: st.owner_identifier,
                            });
                            return;
                          }
                          onActionError(null);
                          toggleCustomerStatusMutation.mutate({
                            userId: st.owner_id,
                            isActive: true,
                          });
                        }}
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] text-[#526058] hover:text-[#C0362C] text-xs font-medium inline-flex items-center gap-1 transition-colors cursor-pointer"
                      >
                        {st.owner_is_active ? (
                          <>
                            <Lock className="w-3.5 h-3.5" strokeWidth={1.5} aria-hidden="true" />
                            <span>Khóa TK</span>
                          </>
                        ) : (
                          <>
                            <Unlock className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.5} aria-hidden="true" />
                            <span>Mở khóa</span>
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setResetTargetUserId(resetTargetUserId === st.owner_id ? null : st.owner_id);
                          setTempPassword("");
                        }}
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#526058] hover:text-[#111C16] text-xs font-medium transition-colors cursor-pointer"
                      >
                        Cấp lại MK
                      </button>
                      <button
                        type="button"
                        aria-label={`Xóa cửa hàng ${st.store_name}`}
                        onClick={() => setPendingDeleteStore(st)}
                        className="min-h-[34px] px-2 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] text-[#6E7B73] hover:text-[#C0362C] inline-flex items-center justify-center transition-colors cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                      </button>
                    </div>
                  </div>

                  {resetTargetUserId === st.owner_id && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const pwdErr = validateNewPassword(tempPassword, {
                          identifier: st.owner_identifier,
                          fieldLabel: "Mật khẩu tạm mới",
                        });
                        if (pwdErr) {
                          onActionError(pwdErr);
                          return;
                        }
                        resetCustomerPasswordMutation.mutate({
                          userId: st.owner_id,
                          newPassword: tempPassword,
                        });
                      }}
                      className="pt-3 border-t border-[#E3E7E4] space-y-2"
                    >
                      <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                        <input
                          type="text"
                          value={tempPassword}
                          onChange={(e) => setTempPassword(e.target.value)}
                          placeholder={PASSWORD_POLICY_HINT}
                          className="flex-1 min-h-[38px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                        />
                        <button
                          type="submit"
                          disabled={
                            resetCustomerPasswordMutation.isPending ||
                            Boolean(validateNewPassword(tempPassword, { identifier: st.owner_identifier }))
                          }
                          className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-medium cursor-pointer"
                        >
                          Lưu mật khẩu tạm
                        </button>
                      </div>
                      {tempPassword.length > 0 && (
                        (() => {
                          const inlineErr = validateNewPassword(tempPassword, {
                            identifier: st.owner_identifier,
                            fieldLabel: "Mật khẩu tạm mới",
                          });
                          return inlineErr ? (
                            <p className="text-xs text-[#C0362C]">{inlineErr}</p>
                          ) : null;
                        })()
                      )}
                    </form>
                  )}
                </article>
              );
            })
          )}
        </div>

        {totalPages > 1 && (
          <div className="px-5 py-3 border-t border-[#E3E7E4] bg-[#F6F7F6] flex items-center justify-between text-xs text-[#526058]">
            <span className="tnum">
              Trang {safePage} / {totalPages} ({filteredStores.length} cửa hàng)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="min-h-[32px] px-3 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:opacity-40 cursor-pointer"
              >
                Trước
              </button>
              <button
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="min-h-[32px] px-3 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:opacity-40 cursor-pointer"
              >
                Sau
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Secondary Row: Compact Uniform Infrastructure Status + Recent VietQR Transactions */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <section className="lg:col-span-7 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 py-4 border-b border-[#E3E7E4]">
            <h2 className="text-base font-semibold text-[#111C16]">
              Trạng thái dịch vụ hệ thống
            </h2>
          </div>
          <dl className="divide-y divide-[#E3E7E4] text-sm">
            {[
              { label: "Cơ sở dữ liệu", val: data.services.database },
              { label: "Lưu trữ tệp", val: data.services.storage },
              { label: "Trợ lý AI", val: data.services.llm },
              {
                label: "Hạ tầng đám mây (Cloudflare)",
                val: data.services.cloudflare_edge || "Chưa kết nối (Chế độ cục bộ)",
              },
              {
                label: "Tên miền HTTPS",
                val: data.services.public_tunnel || "Chỉ chạy cục bộ (localhost)",
              },
              { label: "Dịch vụ Email", val: data.services.email },
              { label: "Thanh toán tự động VietQR", val: data.services.payment_webhook },
              { label: "Đồng bộ KiotViet tự động", val: data.services.pos_scheduler },
            ].map((item) => {
              const live = isLiveServiceStatus(item.val);
              return (
                <div
                  key={item.label}
                  className="px-5 py-3 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-1 sm:gap-4"
                >
                  <dt className="inline-flex items-center gap-2.5 text-xs sm:text-[13px] text-[#526058] shrink-0">
                    <span
                      className={`w-2 h-2 rounded-full shrink-0 ${
                        live ? "bg-[#0F7B4F]" : "bg-[#B7C0BA]"
                      }`}
                      aria-hidden="true"
                    />
                    <span>{item.label}</span>
                  </dt>
                  <dd className="pl-4.5 sm:pl-0 text-xs sm:text-[13px] font-medium text-[#111C16] sm:text-right min-w-0">
                    {item.val.startsWith("https://") ? (
                      <a
                        href={item.val}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[#0F7B4F] hover:underline break-all"
                      >
                        {item.val}
                      </a>
                    ) : (
                      <span className="break-words">{item.val}</span>
                    )}
                  </dd>
                </div>
              );
            })}
          </dl>
        </section>

        <section className="lg:col-span-5 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
          <div className="px-5 py-4 border-b border-[#E3E7E4]">
            <h2 className="text-base font-semibold text-[#111C16]">
              Giao dịch thanh toán gần đây
            </h2>
          </div>
          <div className="p-5">
            {data.recent_transactions.length === 0 ? (
              <p className="text-sm text-[#526058] leading-relaxed">
                Chưa có giao dịch thanh toán nào. Khi bạn duyệt gói hoặc nhận chuyển khoản tự động VietQR, biên nhận sẽ hiển thị tại đây.
              </p>
            ) : (
              <ul className="divide-y divide-[#E3E7E4] text-sm">
                {data.recent_transactions.slice(0, 8).map((tx) => (
                  <li key={tx.id} className="py-2.5 first:pt-0 last:pb-0 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <span className="font-semibold text-[#111C16] tnum">{tx.external_tx_id}</span>{" "}
                      <span className="text-xs text-[#6E7B73]">
                        ({formatPaymentProviderLabel(tx.provider)})
                      </span>
                      <p className="text-xs text-[#526058] truncate">{tx.transfer_content}</p>
                    </div>
                    <div className="text-right shrink-0">
                      <span className="block font-semibold text-[#0F7B4F] tnum">{formatVnd(tx.amount_vnd)}</span>
                      <span className="text-xs text-[#6E7B73]">{tx.status}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>

      {/* Plan / VIP / Quota / Revoke Management Modal */}
      {manageStore && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setManageStore(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Quản lý gói & hạn mức AI"
            className="w-full max-w-[560px] max-h-[90vh] overflow-y-auto bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)]"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#111C16]">Quản lý gói &amp; hạn mức AI</h3>
                <p className="text-xs text-[#526058]">
                  #{manageStore.store_id} · {manageStore.store_name} ({manageStore.owner_identifier})
                </p>
              </div>
              <button
                type="button"
                onClick={() => setManageStore(null)}
                aria-label="Đóng quản lý gói"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="p-5 space-y-5">
              {/* Section 1: Activate / VIP / Extend */}
              <form onSubmit={handlePlanSubmit} className="space-y-3.5">
                <h4 className="text-sm font-semibold text-[#111C16]">1. Cấp gói trả phí / Bật VIP / Gia hạn</h4>
                {extractOrderCodeFromNote(manageStore.upgrade_request_note) && (
                  <div className="rounded-[9px] bg-[#EBF4EF] border border-[#C6DFD2] px-3 py-2 text-xs text-[#0F7B4F]">
                    Tự động đồng bộ với đơn thanh toán VietQR{" "}
                    <span className="font-mono font-semibold tnum">
                      {extractOrderCodeFromNote(manageStore.upgrade_request_note)}
                    </span>{" "}
                    khi kích hoạt.
                  </div>
                )}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label htmlFor="admin-plan-select" className="block text-xs font-semibold text-[#526058]">
                      Chọn gói áp dụng
                    </label>
                    <select
                      id="admin-plan-select"
                      value={modalPlan}
                      onChange={(e) => {
                        const next = e.target.value as "starter_monthly" | "starter_yearly" | "vip";
                        const linkedOrderCode = extractOrderCodeFromNote(
                          manageStore.upgrade_request_note
                        );
                        setModalPlan(next);
                        setModalIdempotencyKey(
                          buildActivationIdempotencyKey(manageStore.store_id, next, linkedOrderCode)
                        );
                        if (next === "vip") {
                          setModalLifetime(true);
                          setModalRecordPayment(false);
                          setModalPaymentAmount("");
                        } else if (next === "starter_monthly") {
                          setModalPeriodDays("30");
                          setModalRecordPayment(true);
                          setModalPaymentAmount(String(monthlyPriceVnd));
                        } else if (next === "starter_yearly") {
                          setModalPeriodDays("365");
                          setModalRecordPayment(true);
                          setModalPaymentAmount(String(yearlyPriceVnd));
                        }
                      }}
                      className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                    >
                      <option value="vip">Gói VIP (đặc quyền nội bộ)</option>
                      <option value="starter_monthly">
                        Gói Tháng ({formatVnd(monthlyPriceVnd)})
                      </option>
                      <option value="starter_yearly">
                        Gói Năm ({formatVnd(yearlyPriceVnd)})
                      </option>
                    </select>
                  </div>

                  {modalPlan === "vip" ? (
                    <div className="flex items-end pb-2">
                      <label className="inline-flex items-center gap-2 text-sm text-[#111C16] cursor-pointer">
                        <input
                          type="checkbox"
                          checked={modalLifetime}
                          onChange={(e) => setModalLifetime(e.target.checked)}
                          className="w-4 h-4 accent-[#0F7B4F]"
                        />
                        <span>VIP vĩnh viễn (không hết hạn)</span>
                      </label>
                    </div>
                  ) : null}
                </div>

                {!(modalPlan === "vip" && modalLifetime) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
                    <div className="space-y-1">
                      <label htmlFor="admin-period-days" className="block text-xs font-semibold text-[#526058]">
                        Số ngày hiệu lực
                      </label>
                      <input
                        id="admin-period-days"
                        type="number"
                        min={1}
                        max={3660}
                        value={modalPeriodDays}
                        onChange={(e) => setModalPeriodDays(e.target.value)}
                        className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm tnum"
                      />
                    </div>
                    <label className="inline-flex items-center gap-2 text-xs sm:text-sm text-[#111C16] pt-4 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={modalExtend}
                        onChange={(e) => setModalExtend(e.target.checked)}
                        className="w-4 h-4 accent-[#0F7B4F]"
                      />
                      <span>Cộng dồn vào ngày còn lại</span>
                    </label>
                  </div>
                )}

                <div className="rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] p-3 space-y-2.5">
                  <label className="inline-flex items-center gap-2 text-xs sm:text-sm font-medium text-[#111C16] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={modalRecordPayment}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        setModalRecordPayment(checked);
                        if (checked && !modalPaymentAmount.trim()) {
                          setModalPaymentAmount(
                            defaultAmountForPlan(modalPlan, monthlyPriceVnd, yearlyPriceVnd) || "0"
                          );
                        }
                      }}
                      className="w-4 h-4 accent-[#0F7B4F]"
                    />
                    <span>Ghi nhận vào doanh thu &amp; lịch sử thanh toán</span>
                  </label>
                  {modalRecordPayment && (
                    <div className="space-y-1">
                      <label htmlFor="admin-payment-amount" className="block text-xs font-semibold text-[#526058]">
                        Số tiền thu (VNĐ)
                      </label>
                      <input
                        id="admin-payment-amount"
                        type="number"
                        min={0}
                        step={1000}
                        value={modalPaymentAmount}
                        onChange={(e) => setModalPaymentAmount(e.target.value)}
                        placeholder="Để trống để dùng giá niêm yết của gói"
                        className="w-full min-h-[38px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm tnum"
                      />
                    </div>
                  )}
                </div>

                <div className="space-y-1">
                  <label htmlFor="admin-plan-note" className="block text-xs font-semibold text-[#526058]">
                    Ghi chú quản trị (tùy chọn)
                  </label>
                  <input
                    id="admin-plan-note"
                    type="text"
                    value={modalNote}
                    onChange={(e) => setModalNote(e.target.value)}
                    placeholder="Ví dụ: Đối tác thử nghiệm VIP / Đã nhận CK VietQR"
                    className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                  />
                </div>

                <button
                  type="submit"
                  disabled={activateMutation.isPending}
                  className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold cursor-pointer"
                >
                  {activateMutation.isPending ? "Đang lưu..." : "Áp dụng gói"}
                </button>
              </form>

              {/* Section 2: Custom AI Quota */}
              <div className="pt-4 border-t border-[#E3E7E4] space-y-3">
                <h4 className="text-sm font-semibold text-[#111C16]">2. Hạn mức Trợ lý AI riêng cho cửa hàng</h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <select
                    aria-label="Chế độ hạn mức AI"
                    value={quotaMode}
                    onChange={(e) => setQuotaMode(e.target.value as "default" | "unlimited" | "custom")}
                    className="min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                  >
                    <option value="default">Mặc định theo gói (100 / 1.000 / VIP ∞)</option>
                    <option value="unlimited">Không giới hạn lượt AI</option>
                    <option value="custom">Tùy chỉnh số lượt / tháng</option>
                  </select>
                  {quotaMode === "custom" && (
                    <input
                      type="number"
                      aria-label="Số lượt AI tùy chỉnh"
                      min={1}
                      max={1000000}
                      value={quotaCustomValue}
                      onChange={(e) => setQuotaCustomValue(e.target.value)}
                      className="min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm tnum"
                    />
                  )}
                </div>
                <button
                  type="button"
                  disabled={quotaMutation.isPending}
                  onClick={handleQuotaSubmit}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs sm:text-sm font-semibold cursor-pointer"
                >
                  {quotaMutation.isPending ? "Đang lưu..." : "Lưu hạn mức AI"}
                </button>
              </div>

              {/* Section 3: Revoke / Downgrade */}
              <div className="pt-4 border-t border-[#E3E7E4] space-y-3">
                <h4 className="text-sm font-semibold text-[#C0362C]">3. Thu hồi / Hạ gói</h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <select
                    aria-label="Trạng thái sau khi thu hồi"
                    value={revokeTarget}
                    onChange={(e) => setRevokeTarget(e.target.value as "expired" | "trial")}
                    className="min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                  >
                    <option value="expired">Chuyển sang Hết hạn ngay</option>
                    <option value="trial">Đưa về Dùng thử</option>
                  </select>
                  {revokeTarget === "trial" && (
                    <input
                      type="number"
                      aria-label="Số ngày dùng thử"
                      min={1}
                      max={365}
                      value={revokeTrialDays}
                      onChange={(e) => setRevokeTrialDays(e.target.value)}
                      className="min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm tnum"
                    />
                  )}
                </div>
                <input
                  type="text"
                  value={revokeReason}
                  onChange={(e) => setRevokeReason(e.target.value)}
                  placeholder="Lý do thu hồi (tùy chọn)"
                  className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                />
                <button
                  type="button"
                  disabled={revokeMutation.isPending}
                  onClick={() =>
                    revokeMutation.mutate({
                      storeId: manageStore.store_id,
                      target: revokeTarget,
                      trialDays: Math.max(1, Number(revokeTrialDays) || 14),
                      reason: revokeReason.trim() || undefined,
                    })
                  }
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#FECACA] bg-[#FEF2F2] hover:bg-[#FEE2E2] text-[#C0362C] text-xs sm:text-sm font-semibold cursor-pointer"
                >
                  {revokeMutation.isPending ? "Đang xử lý..." : "Thu hồi gói"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Reject Pending Upgrade Request Modal */}
      {rejectTargetStore && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget && !rejectUpgradeMutation.isPending) {
              setRejectTargetStore(null);
            }
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Từ chối yêu cầu nâng cấp"
            className="w-full max-w-[480px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#111C16]">
                  Từ chối yêu cầu nâng cấp
                </h3>
                <p className="text-xs text-[#526058]">
                  #{rejectTargetStore.store_id} · {rejectTargetStore.store_name} ({rejectTargetStore.owner_identifier})
                </p>
              </div>
              <button
                type="button"
                disabled={rejectUpgradeMutation.isPending}
                onClick={() => setRejectTargetStore(null)}
                aria-label="Đóng từ chối yêu cầu"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                const cleaned = rejectReason.trim();
                if (cleaned.length < 2) {
                  onActionError("Vui lòng nhập lý do từ chối (tối thiểu 2 ký tự).");
                  return;
                }
                rejectUpgradeMutation.mutate({
                  storeId: rejectTargetStore.store_id,
                  reason: cleaned,
                });
              }}
              className="p-5 space-y-4"
            >
              {rejectTargetStore.upgrade_request_note && (
                <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 text-xs text-[#9A4A0B]">
                  <span className="font-semibold">Ghi chú khách gửi: </span>
                  {rejectTargetStore.upgrade_request_note}
                </div>
              )}

              <div className="space-y-1.5">
                <span className="block text-xs font-semibold text-[#526058]">Chọn nhanh lý do</span>
                <div className="flex flex-wrap gap-1.5">
                  {REJECT_UPGRADE_QUICK_REASONS.map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      onClick={() => setRejectReason(preset)}
                      className={`min-h-[30px] px-2.5 rounded-[7px] border text-xs transition-colors cursor-pointer ${
                        rejectReason === preset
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
                <label htmlFor="admin-reject-reason" className="block text-xs font-semibold text-[#526058]">
                  Lý do gửi tới khách hàng
                </label>
                <textarea
                  id="admin-reject-reason"
                  rows={3}
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="Nhập lý do từ chối để chủ cửa hàng kiểm tra và gửi lại..."
                  className="w-full px-3 py-2 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73]"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={rejectUpgradeMutation.isPending}
                  onClick={() => setRejectTargetStore(null)}
                  className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-medium text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={rejectUpgradeMutation.isPending || rejectReason.trim().length < 2}
                  className="min-h-[38px] px-4 rounded-[9px] bg-[#C0362C] hover:bg-[#991B1B] disabled:opacity-50 text-[#FFFFFF] text-xs sm:text-sm font-semibold cursor-pointer"
                >
                  {rejectUpgradeMutation.isPending ? "Đang gửi..." : "Xác nhận từ chối"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Confirm Lock Store Owner */}
      <ConfirmModal
        open={pendingLockStore !== null}
        tone="danger"
        title="Tạm khóa tài khoản cửa hàng?"
        description="Chủ quán và nhân viên thuộc cửa hàng này sẽ không thể đăng nhập cho tới khi quản trị viên mở khóa lại."
        details={
          pendingLockStore
            ? [
                {
                  label: "Cửa hàng",
                  value: `#${pendingLockStore.storeId} · ${pendingLockStore.storeName}`,
                },
                {
                  label: "Tài khoản chủ quán",
                  value: pendingLockStore.ownerIdentifier,
                },
              ]
            : undefined
        }
        confirmLabel="Xác nhận khóa tài khoản"
        loadingLabel="Đang tạm khóa..."
        loading={toggleCustomerStatusMutation.isPending}
        onConfirm={() => {
          if (!pendingLockStore) return;
          onActionError(null);
          toggleCustomerStatusMutation.mutate({
            userId: pendingLockStore.ownerId,
            isActive: false,
          });
        }}
        onCancel={() => {
          if (!toggleCustomerStatusMutation.isPending) setPendingLockStore(null);
        }}
      />

      {/* Confirm Delete Store */}
      <ConfirmModal
        open={pendingDeleteStore !== null}
        tone="danger"
        title="Xóa vĩnh viễn cửa hàng?"
        description="Toàn bộ dữ liệu cửa hàng, đơn nhập, lịch sử trò chuyện và tài khoản chủ/nhân viên của cửa hàng này sẽ bị xóa vĩnh viễn."
        details={
          pendingDeleteStore
            ? [
                {
                  label: "Cửa hàng",
                  value: `#${pendingDeleteStore.store_id} · ${pendingDeleteStore.store_name}`,
                },
                {
                  label: "Chủ sở hữu",
                  value: `${pendingDeleteStore.owner_name} (${pendingDeleteStore.owner_identifier})`,
                },
              ]
            : undefined
        }
        confirmLabel="Xóa cửa hàng"
        loadingLabel="Đang xóa..."
        loading={deleteStoreMutation.isPending}
        onConfirm={() => {
          if (!pendingDeleteStore) return;
          deleteStoreMutation.mutate(pendingDeleteStore.store_id);
        }}
        onCancel={() => {
          if (!deleteStoreMutation.isPending) setPendingDeleteStore(null);
        }}
      />

      {/* Read-Only Audited Store Diagnostics Modal */}
      <AdminStoreDiagnosticsModal
        open={diagnosticsTarget !== null}
        storeId={diagnosticsTarget?.storeId ?? null}
        storeName={diagnosticsTarget?.storeName ?? ""}
        adminKey={adminKey}
        onClose={() => setDiagnosticsTarget(null)}
        onActionError={onActionError}
      />
    </div>
  );
}
