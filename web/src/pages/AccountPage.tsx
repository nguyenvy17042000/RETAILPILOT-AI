import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowRight,
  Bell,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  CreditCard,
  Download,
  LifeBuoy,
  Link2,
  Loader2,
  Lock,
  Receipt,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Store,
  Trash2,
  User,
} from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";

import { AiUsageAndAuditPanel } from "../components/AiUsageAndAuditPanel";
import { AlertBanner } from "../components/AlertBanner";
import { RefundRequestModal } from "../components/billing/RefundRequestModal";
import { ConfirmModal } from "../components/ConfirmModal";
import { StoreRulesPanel } from "../components/copilot/StoreRulesPanel";
import type { StoreMemoryCategory } from "../components/copilot/types";
import { DataSourceCard } from "../components/DataSourceCard";
import { DatasetVersionHistoryCard } from "../components/DatasetVersionHistoryCard";
import { ExcelDatasetUploadPanel } from "../components/ExcelDatasetUploadPanel";
import { MorningDigestSettingsCard } from "../components/MorningDigestSettingsCard";
import { PosSyncPanel } from "../components/PosSyncPanel";
import { Select } from "../components/Select";
import { AccountDeleteSection } from "../components/settings/AccountDeleteSection";
import { AccountProfileSection } from "../components/settings/AccountProfileSection";
import { AccountSecuritySection } from "../components/settings/AccountSecuritySection";
import { AccountSessionsSection } from "../components/settings/AccountSessionsSection";
import { AccountSupportSection } from "../components/settings/AccountSupportSection";
import { SyncDiagnosticsCard } from "../components/SyncDiagnosticsCard";
import {
  ApiError,
  apiRequest,
  downloadApiFile,
  formatVnd,
  getStoredRiskLevel,
  setStoredRiskLevel,
  type DatasetUploadOut,
  type PaymentOrderOut,
  type PosSyncConfigOut,
  type PosSyncHistoryEntryOut,
  type PricingResponse,
  type RefundRequestOut,
  type StoreOut,
  type StorePaymentTxOut,
  type StoreRiskLevel,
  type SubscriptionOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useOptionalCopilot } from "../lib/copilot";
import { useNotify } from "../lib/notifications";
import { useWorkspace, type HorizonDays } from "../lib/workspace";

export type { DatasetUploadOut };

type AccountSection =
  | "account"
  | "store"
  | "notifications"
  | "kiotviet"
  | "ai"
  | "billing"
  | "support";

const BUSINESS_TYPE_OPTIONS: readonly { value: string; label: string }[] = [
  { value: "grocery", label: "Tạp hóa tổng hợp" },
  { value: "mini_mart", label: "Siêu thị mini" },
  { value: "convenience", label: "Cửa hàng tiện lợi" },
  { value: "beverage", label: "Đại lý đồ uống / sữa" },
  { value: "mom_baby", label: "Cửa hàng mẹ & bé" },
  { value: "other", label: "Cửa hàng bán lẻ khác" },
];

const RISK_LEVEL_OPTIONS: readonly {
  value: StoreRiskLevel;
  label: string;
  hint: string;
}[] = [
  { value: "conservative", label: "An toàn", hint: "Ít ôm tồn kho" },
  { value: "expected", label: "Cân bằng", hint: "Theo sức bán trung bình" },
  { value: "optimistic", label: "Mở rộng", hint: "Tăng dự phòng tránh hụt hàng" },
];

function parseSectionParam(raw: string | null): AccountSection | "redirect_orders_history" {
  const value = (raw || "").trim().toLowerCase();
  if (value === "history" || value === "orders") {
    return "redirect_orders_history";
  }
  if (
    value === "account" ||
    value === "profile" ||
    value === "security" ||
    value === "sessions" ||
    value === "danger" ||
    value === "account-delete"
  ) {
    return "account";
  }
  if (value === "store") {
    return "store";
  }
  if (value === "notifications" || value === "digest") {
    return "notifications";
  }
  if (value === "ai" || value === "settings") {
    return "ai";
  }
  if (value === "billing") {
    return "billing";
  }
  if (value === "support" || value === "help") {
    return "support";
  }
  // Default and legacy ?section=data / ?section=kiotviet / ?section=quality
  return "kiotviet";
}

function getStoreInitials(name: string | null | undefined): string {
  const words = (name || "CH")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) {
    return "CH";
  }
  if (words.length === 1) {
    return words[0].slice(0, 2).toUpperCase();
  }
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

function parsePositiveVnd(raw: string): number | null {
  const digits = raw.replace(/[^\d]/g, "");
  if (!digits) {
    return null;
  }
  const n = Number(digits);
  if (!Number.isFinite(n) || n <= 0) {
    return null;
  }
  return Math.round(n);
}

function formatNumberDots(value: number): string {
  if (!Number.isFinite(value)) {
    return "";
  }
  return Math.round(value)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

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

function formatSyncShortTimeVn(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  const tz = "Asia/Ho_Chi_Minh";
  const fmt = (d: Date, opts: Intl.DateTimeFormatOptions) => {
    try {
      return new Intl.DateTimeFormat("vi-VN", { ...opts, timeZone: tz }).format(d);
    } catch {
      return new Intl.DateTimeFormat("vi-VN", opts).format(d);
    }
  };
  const ddmm = fmt(date, { day: "2-digit", month: "2-digit" }).replace(/-/g, "/");
  const hhmm = fmt(date, { hour: "2-digit", minute: "2-digit", hour12: false });
  return `${ddmm} · ${hhmm}`;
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

function formatSyncTypeLabel(syncType: PosSyncHistoryEntryOut["sync_type"]): string {
  if (syncType === "full_backfill") {
    return "Toàn bộ lịch sử";
  }
  if (syncType === "auto") {
    return "Tự động";
  }
  return "Thủ công";
}

function getPaymentTxReference(tx: StorePaymentTxOut): string {
  if (tx.receipt_number && tx.receipt_number.trim()) {
    return tx.receipt_number.trim();
  }
  const maybeExternal = (tx as StorePaymentTxOut & { external_tx_id?: string | null })
    .external_tx_id;
  if (typeof maybeExternal === "string" && maybeExternal.trim()) {
    return maybeExternal.trim();
  }
  if (tx.order_code && tx.order_code.trim()) {
    return tx.order_code.trim();
  }
  return `Mã giao dịch #${tx.id}`;
}

function isWithinRefundWindow(createdAtIso: string, windowDays = 14): boolean {
  const createdMs = new Date(createdAtIso).getTime();
  if (Number.isNaN(createdMs)) {
    return false;
  }
  return Date.now() - createdMs <= windowDays * 24 * 60 * 60 * 1000;
}

function getPaymentTxStatusBadge(status: string): { label: string; className: string } {
  if (status === "paid" || status === "applied") {
    return {
      label: "Thành công",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
    };
  }
  if (status === "refunded") {
    return {
      label: "Đã hoàn tiền",
      className: "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]",
    };
  }
  if (status === "ignored_underpaid") {
    return {
      label: "Thiếu tiền",
      className: "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]",
    };
  }
  if (status === "needs_review") {
    return {
      label: "Đang đối soát",
      className: "bg-[#FFFBF2] text-[#B45309] border-[#EFE0C4]",
    };
  }
  if (status === "unmatched") {
    return {
      label: "Chờ đối soát",
      className: "bg-[#F6F7F6] text-[#526058] border-[#E3E7E4]",
    };
  }
  return {
    label: "Đang xử lý",
    className: "bg-[#F6F7F6] text-[#526058] border-[#E3E7E4]",
  };
}

function getRefundStatusBadge(status: string): { label: string; className: string } {
  if (status === "open") {
    return {
      label: "Đang xem xét",
      className: "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]",
    };
  }
  if (status === "approved") {
    return {
      label: "Đã duyệt — chờ chuyển",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
    };
  }
  if (status === "refunded") {
    return {
      label: "Đã hoàn tiền",
      className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
    };
  }
  if (status === "rejected") {
    return {
      label: "Từ chối",
      className: "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]",
    };
  }
  return {
    label: "Đang xử lý",
    className: "bg-[#F6F7F6] text-[#526058] border-[#E3E7E4]",
  };
}

export function AccountPage() {
  const { user, store, subscription, isExpired, isPendingActivation, refreshMe } = useAuth();
  const copilot = useOptionalCopilot();
  const { setHorizonDays } = useWorkspace();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const idPrefix = useId();

  const isStaff = (user?.role || "owner").toLowerCase() === "staff";
  const searchParams = useMemo(() => new URLSearchParams(location.search), [location.search]);
  const parsedSection = parseSectionParam(searchParams.get("section"));

  // Redirect Pricing -> Login -> Settings ?plan= deep link straight to Checkout
  useEffect(() => {
    const planFromUrl = searchParams.get("plan");
    if (planFromUrl === "starter_monthly" || planFromUrl === "starter_yearly") {
      navigate(`/app/checkout?plan=${planFromUrl}`, { replace: true });
    }
  }, [searchParams, navigate]);

  const activeSection: AccountSection =
    parsedSection === "redirect_orders_history" ? "kiotviet" : parsedSection;

  const setSection = (next: AccountSection) => {
    navigate(`/app/settings?section=${next}`, { replace: true });
  };

  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  useEffect(() => {
    const activeTabEl = tabRefs.current[activeSection];
    if (activeTabEl && typeof activeTabEl.scrollIntoView === "function") {
      activeTabEl.scrollIntoView({
        behavior: "smooth",
        inline: "center",
        block: "nearest",
      });
    }
  }, [activeSection]);

  const rawSectionParam = (searchParams.get("section") || "").trim().toLowerCase();
  const [dangerOpen, setDangerOpen] = useState(
    () => rawSectionParam === "danger" || rawSectionParam === "account-delete"
  );
  const [advancedStoreOpen, setAdvancedStoreOpen] = useState(false);
  const [advancedDataOpen, setAdvancedDataOpen] = useState(() => rawSectionParam === "quality");
  useEffect(() => {
    if (rawSectionParam === "danger" || rawSectionParam === "account-delete") {
      setDangerOpen(true);
    }
    if (rawSectionParam === "quality") {
      setAdvancedDataOpen(true);
    }
  }, [rawSectionParam]);

  const [riskLevelInput, setRiskLevelInput] = useState<StoreRiskLevel>(() =>
    getStoredRiskLevel(store?.id)
  );
  useEffect(() => {
    setRiskLevelInput(getStoredRiskLevel(store?.id));
  }, [store?.id]);
  const [posResyncKey, setPosResyncKey] = useState(0);

  const cancelBillingOrderMutation = useMutation<PaymentOrderOut, ApiError, string>({
    mutationFn: (orderCode) =>
      apiRequest<PaymentOrderOut>(
        `/api/v1/billing/orders/${encodeURIComponent(orderCode)}/cancel`,
        { method: "POST" }
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["billing-orders"] });
      notify.success("Đã hủy đơn thanh toán", "Bạn có thể tạo lại đơn mới khi sẵn sàng.");
    },
    onError: (err) => {
      notify.error("Không thể hủy đơn thanh toán", err.detail || "Vui lòng thử lại sau.");
    },
  });

  // Queries
  const posConfigQuery = useQuery<PosSyncConfigOut>({
    queryKey: ["pos-sync-config"],
    queryFn: () => apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", { method: "GET" }),
    enabled: !isStaff,
  });

  const subscriptionQuery = useQuery<SubscriptionOut>({
    queryKey: ["subscription-detail"],
    queryFn: () => apiRequest<SubscriptionOut>("/api/v1/subscription", { method: "GET" }),
    enabled: activeSection === "billing",
  });

  const pricingQuery = useQuery<PricingResponse>({
    queryKey: ["pricing"],
    queryFn: () => apiRequest<PricingResponse>("/api/v1/pricing", { method: "GET" }),
    enabled: activeSection === "billing",
    staleTime: 5 * 60 * 1000,
  });

  const paymentsQuery = useQuery<StorePaymentTxOut[]>({
    queryKey: ["subscription-payments"],
    queryFn: () =>
      apiRequest<StorePaymentTxOut[]>("/api/v1/subscription/payments", { method: "GET" }),
    enabled: activeSection === "billing" && !isStaff,
  });

  const ordersQuery = useQuery<PaymentOrderOut[]>({
    queryKey: ["billing-orders"],
    queryFn: () =>
      apiRequest<PaymentOrderOut[]>("/api/v1/billing/orders?limit=10", { method: "GET" }),
    enabled: activeSection === "billing" && !isStaff,
  });

  const refundsQuery = useQuery<RefundRequestOut[]>({
    queryKey: ["billing-refund-requests"],
    queryFn: () =>
      apiRequest<RefundRequestOut[]>("/api/v1/billing/refund-requests", { method: "GET" }),
    enabled: activeSection === "billing" && !isStaff,
  });

  // Billing Receipts & Refund UI State
  const [downloadingReceiptTxId, setDownloadingReceiptTxId] = useState<number | null>(null);
  const [refundModalTx, setRefundModalTx] = useState<StorePaymentTxOut | null>(null);

  const openPaymentOrders = useMemo(() => {
    const rows = (ordersQuery.data ?? []).filter(
      (order) => order.status === "pending" || order.status === "awaiting_review"
    );
    return [...rows].sort(
      (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );
  }, [ordersQuery.data]);

  const latestOpenOrder = openPaymentOrders[0] ?? null;

  const activeRefundTxIds = useMemo(() => {
    const ids = new Set<number>();
    for (const req of refundsQuery.data ?? []) {
      if (req.status === "open" || req.status === "approved" || req.status === "refunded") {
        ids.add(req.payment_tx_id);
      }
    }
    return ids;
  }, [refundsQuery.data]);

  const handleDownloadReceipt = async (tx: StorePaymentTxOut) => {
    setDownloadingReceiptTxId(tx.id);
    try {
      await downloadApiFile(
        `/api/v1/billing/payments/${tx.id}/receipt`,
        `bien-nhan-${tx.receipt_number || tx.id}.pdf`
      );
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Không thể tải biên nhận thanh toán lúc này. Vui lòng thử lại.";
      notify.error("Tải biên nhận thất bại", msg);
    } finally {
      setDownloadingReceiptTxId((current) => (current === tx.id ? null : current));
    }
  };

  // Store Settings Form State
  const [storeNameInput, setStoreNameInput] = useState(store?.name || "");
  const [businessTypeInput, setBusinessTypeInput] = useState(store?.business_type || "grocery");
  const [budgetInput, setBudgetInput] = useState(
    store?.default_budget_vnd ? formatNumberDots(store.default_budget_vnd) : "6.000.000"
  );
  const [horizonInput, setHorizonInput] = useState<HorizonDays>(
    store?.default_horizon_days === 14
      ? 14
      : store?.default_horizon_days === 30
        ? 30
        : 7
  );
  const [storeFormError, setStoreFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!store) {
      return;
    }
    setStoreNameInput(store.name || "");
    setBusinessTypeInput(store.business_type || "grocery");
    setBudgetInput(
      store.default_budget_vnd ? formatNumberDots(store.default_budget_vnd) : "6.000.000"
    );
    setHorizonInput(
      store.default_horizon_days === 14
        ? 14
        : store.default_horizon_days === 30
          ? 30
          : 7
    );
  }, [
    store?.id,
    store?.name,
    store?.business_type,
    store?.default_budget_vnd,
    store?.default_horizon_days,
  ]);

  const parsedBudget = parsePositiveVnd(budgetInput);
  const isStoreFormDirty = useMemo(() => {
    if (!store) {
      return false;
    }
    const nameChanged = storeNameInput.trim() !== (store.name || "").trim();
    const typeChanged = businessTypeInput !== (store.business_type || "grocery");
    const budgetChanged =
      parsedBudget !== null && parsedBudget !== Math.round(store.default_budget_vnd || 0);
    const currentHorizon: HorizonDays =
      store.default_horizon_days === 14
        ? 14
        : store.default_horizon_days === 30
          ? 30
          : 7;
    const horizonChanged = horizonInput !== currentHorizon;
    return nameChanged || typeChanged || budgetChanged || horizonChanged;
  }, [store, storeNameInput, businessTypeInput, parsedBudget, horizonInput]);

  const isStoreFormValid = storeNameInput.trim().length > 0 && parsedBudget !== null && parsedBudget > 0;

  // Store & AI Settings Mutation
  const patchStoreMutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      apiRequest<StoreOut>("/api/v1/store", { method: "PATCH", json: payload }),
    onSuccess: async () => {
      await refreshMe();
      void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-optimize"] });
    },
  });

  // Sync History & Manual Excel Panel UI State
  const [showAllSyncHistory, setShowAllSyncHistory] = useState(false);
  const [excelPanelOpen, setExcelPanelOpen] = useState(false);
  const [kiotvietPanelOpen, setKiotvietPanelOpen] = useState(false);
  const uploadSectionRef = useRef<HTMLElement>(null);

  // AI Privacy Consent Modal State
  const [aiError, setAiError] = useState<string | null>(null);
  const [pendingAiConsent, setPendingAiConsent] = useState<
    "enable_cloud" | "disable_mask" | null
  >(null);

  // Redirect legacy ?section=history / ?section=orders straight into /app/orders?tab=history
  if (parsedSection === "redirect_orders_history") {
    return <Navigate to="/app/orders?tab=history" replace />;
  }

  const posConfig = posConfigQuery.data;
  const diagnostics = posConfig?.last_sync_diagnostics ?? null;
  const missingCostCount = diagnostics?.skipped_missing_cost_count ?? 0;
  const syncHistory = posConfig?.sync_history ?? [];
  const visibleSyncHistory = showAllSyncHistory ? syncHistory : syncHistory.slice(0, 5);
  const isKiotVietConnected = Boolean(
    store?.pos_sync_summary?.connected || (posConfig?.has_credentials && !posConfig?.use_test_mode)
  );
  const hasManualDataset = Boolean(store?.active_upload_id) && !Boolean(store?.is_demo_mode) && !isKiotVietConnected;
  const branchDisplay =
    posConfig?.branch_name || store?.pos_sync_summary?.branch_name || "Chi nhánh trung tâm";
  const roleLabel = isStaff ? "Nhân viên" : "Chủ cửa hàng";

  const activeSub = subscriptionQuery.data ?? subscription;
  const isSubPendingActivation = Boolean(
    activeSub ? activeSub.status === "pending_activation" : isPendingActivation
  );
  const isSubExpired = !isSubPendingActivation && (isExpired || activeSub?.status === "expired");
  const isVipPlan = activeSub?.plan_code === "vip" && activeSub?.status === "active";
  const isLifetimePlan = Boolean(
    activeSub?.is_lifetime || (isVipPlan && !activeSub?.current_period_end)
  );
  const isPaidPlan =
    activeSub?.plan_code === "starter_monthly" ||
    activeSub?.plan_code === "starter_yearly" ||
    isVipPlan;

  const pricingData = pricingQuery.data;
  const pricingTrialDays = pricingData?.trial_days ?? 14;
  const pricingTrialAiQuota = pricingData?.trial_ai_quota ?? 100;
  const activePlanFromPricing = pricingData?.plans.find(
    (p) => p.plan_code === activeSub?.plan_code
  );
  const monthlyPricingPlan = pricingData?.plans.find((p) => p.plan_code === "starter_monthly");
  const yearlyPricingPlan = pricingData?.plans.find((p) => p.plan_code === "starter_yearly");
  const resolvedPaidAiQuota =
    activePlanFromPricing?.ai_quota_monthly ??
    (activeSub?.plan_code === "starter_yearly"
      ? yearlyPricingPlan?.ai_quota_monthly
      : monthlyPricingPlan?.ai_quota_monthly) ??
    1000;

  const aiQuotaBenefitLine = (() => {
    if (activeSub?.custom_ai_quota_monthly === 0) {
      return "Không giới hạn lượt hỏi Trợ lý AI";
    }
    if (typeof activeSub?.custom_ai_quota_monthly === "number") {
      return `${activeSub.custom_ai_quota_monthly.toLocaleString("vi-VN")} lượt hỏi Trợ lý AI mỗi tháng`;
    }
    if (isVipPlan) {
      return "Không giới hạn lượt hỏi Trợ lý AI (Đặc quyền VIP)";
    }
    if (isPaidPlan) {
      return resolvedPaidAiQuota === 0
        ? "Không giới hạn lượt hỏi Trợ lý AI"
        : `${resolvedPaidAiQuota.toLocaleString("vi-VN")} lượt hỏi Trợ lý AI mỗi tháng`;
    }
    return pricingTrialAiQuota === 0
      ? "Không giới hạn lượt hỏi Trợ lý AI"
      : `${pricingTrialAiQuota.toLocaleString("vi-VN")} lượt hỏi Trợ lý AI theo hạn mức dùng thử`;
  })();

  const subscriptionBenefits = (() => {
    const serverFeatures = activePlanFromPricing?.features;
    if (
      Array.isArray(serverFeatures) &&
      serverFeatures.length > 0 &&
      activeSub?.custom_ai_quota_monthly == null &&
      !isVipPlan
    ) {
      const quotaPattern =
        /^(?:\d[\d.,]*\s*lượt hỏi Trợ lý AI|không giới hạn lượt hỏi Trợ lý AI)/i;
      let replacedQuota = false;
      const mapped = serverFeatures.map((line) => {
        if (quotaPattern.test(line.trim())) {
          replacedQuota = true;
          return aiQuotaBenefitLine;
        }
        return line;
      });
      if (!replacedQuota) {
        mapped.push(aiQuotaBenefitLine);
      }
      return mapped;
    }
    return [
      "Kết nối 1 chi nhánh KiotViet và đồng bộ tồn kho mỗi đêm",
      "Dự báo nhu cầu bán hàng và tối ưu vốn nhập hàng",
      "Tạo phiếu nhập tạm trực tiếp lên KiotViet & xuất Excel, PDF",
      aiQuotaBenefitLine,
    ];
  })();

  const subscriptionProgress = useMemo(() => {
    const daysLeft = Math.max(0, activeSub?.days_remaining ?? 0);
    const totalDays =
      activeSub?.plan_code === "starter_yearly"
        ? 365
        : activeSub?.plan_code === "starter_monthly"
          ? 30
          : pricingTrialDays;
    const ratio = Math.max(0, Math.min(1, daysLeft / totalDays));
    const endIso =
      activeSub?.status === "active"
        ? activeSub?.current_period_end || activeSub?.trial_ends_at
        : activeSub?.trial_ends_at || activeSub?.current_period_end;
    let startIso: string | null = store?.created_at || null;
    if (activeSub?.status === "trialing" && activeSub?.trial_started_at) {
      startIso = activeSub.trial_started_at;
    } else if (endIso) {
      const endDate = new Date(endIso);
      if (!Number.isNaN(endDate.getTime())) {
        const inferredStart = new Date(endDate.getTime() - totalDays * 86400 * 1000);
        startIso = inferredStart.toISOString();
      }
    }
    return { daysLeft, totalDays, pct: Math.round(ratio * 100), startIso, endIso };
  }, [activeSub, store?.created_at]);

  const subBadge = (() => {
    if (isSubPendingActivation) {
      return {
        label: "Chờ kích hoạt dùng thử",
        className: "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]",
      };
    }
    if (isSubExpired) {
      return {
        label: "Đã hết hạn",
        className: "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]",
      };
    }
    if (activeSub?.status === "active") {
      return {
        label: "Đang hoạt động",
        className: "bg-[#EBF4EF] text-[#0F7B4F] border-[#C6DFD2]",
      };
    }
    return {
      label: "Đang dùng thử",
      className: "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]",
    };
  })();

  const handleSaveStoreForm = async (event: FormEvent) => {
    event.preventDefault();
    if (isStaff || !isStoreFormDirty || !isStoreFormValid || !parsedBudget) {
      return;
    }
    setStoreFormError(null);
    try {
      await patchStoreMutation.mutateAsync({
        name: storeNameInput.trim(),
        business_type: businessTypeInput,
        default_budget_vnd: parsedBudget,
        default_horizon_days: horizonInput,
      });
      setHorizonDays(horizonInput);
      notify.success("Đã lưu thông tin và cài đặt kế hoạch nhập hàng.");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Không thể lưu thông tin cửa hàng lúc này. Vui lòng thử lại.";
      setStoreFormError(msg);
    }
  };

  const applyAiSetting = async (field: "ai_cloud_enabled" | "ai_mask_cost", nextValue: boolean) => {
    setAiError(null);
    try {
      await patchStoreMutation.mutateAsync({ [field]: nextValue });
      setPendingAiConsent(null);
      notify.success(
        field === "ai_cloud_enabled"
          ? nextValue
            ? "Đã bật Trợ lý AI thông minh cho cửa hàng."
            : "Đã chuyển sang Chế độ cơ bản cho Trợ lý AI."
          : nextValue
            ? "Đã bật chế độ ẩn giá vốn khi hỏi Trợ lý AI."
            : "Đã tắt chế độ ẩn giá vốn."
      );
    } catch (err) {
      setPendingAiConsent(null);
      const msg =
        err instanceof ApiError
          ? err.detail
          : "Chưa cập nhật được cài đặt Trợ lý AI. Vui lòng thử lại.";
      setAiError(msg);
    }
  };

  const aiCloudEnabled = Boolean(store?.ai_cloud_enabled);
  const aiMaskCost = store ? Boolean(store.ai_mask_cost) : true;

  const handleSelectAiMode = (wantCloud: boolean) => {
    if (isStaff || patchStoreMutation.isPending || wantCloud === aiCloudEnabled) {
      return;
    }
    if (wantCloud) {
      setPendingAiConsent("enable_cloud");
    } else {
      void applyAiSetting("ai_cloud_enabled", false);
    }
  };

  const handleToggleMaskCost = () => {
    if (isStaff || patchStoreMutation.isPending) {
      return;
    }
    const nextMask = !aiMaskCost;
    if (!nextMask) {
      setPendingAiConsent("disable_mask");
    } else {
      void applyAiSetting("ai_mask_cost", true);
    }
  };

  const navGroups: Array<{
    groupLabel: string;
    items: Array<{
      id: AccountSection;
      label: string;
      icon: typeof Store;
      badge?: number;
      danger?: boolean;
    }>;
  }> = [
    {
      groupLabel: "CỬA HÀNG & DỮ LIỆU",
      items: [
        {
          id: "kiotviet",
          label: "Dữ liệu cửa hàng",
          icon: Link2,
          badge: missingCostCount > 0 ? missingCostCount : undefined,
        },
        { id: "store", label: "Cửa hàng", icon: Store },
        { id: "notifications", label: "Thông báo", icon: Bell },
        { id: "ai", label: "Trợ lý AI", icon: Sparkles },
      ],
    },
    {
      groupLabel: "TÀI KHOẢN & HỖ TRỢ",
      items: [
        { id: "account", label: "Tài khoản & bảo mật", icon: User },
        { id: "billing", label: "Gói dịch vụ", icon: CreditCard },
        { id: "support", label: "Trợ giúp", icon: LifeBuoy },
      ],
    },
  ];

  const flatNavItems = navGroups.flatMap((g) => g.items);

  return (
    <div className="space-y-5">
      {/* Page Title */}
      <header className="space-y-0.5">
        <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.01em] text-[#111C16] leading-tight">
          Cài đặt
        </h1>
        <p className="text-sm text-[#526058]">
          Dữ liệu cửa hàng, thông tin nhập hàng, thông báo, Trợ lý AI và gói dịch vụ
        </p>
      </header>

      {/* Mobile Horizontal Scrollable Section Tabs (< lg) */}
      <nav
        aria-label="Mục cài đặt tài khoản"
        className="lg:hidden flex items-center gap-1.5 overflow-x-auto pb-1 -mx-1 px-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {flatNavItems.map(({ id, label, icon: Icon, badge, danger }) => {
          const active = activeSection === id;
          return (
            <button
              key={id}
              ref={(el) => {
                tabRefs.current[id] = el;
              }}
              type="button"
              aria-current={active ? "page" : undefined}
              onClick={() => setSection(id)}
              className={`min-h-[40px] px-3.5 rounded-[10px] border text-xs sm:text-sm inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
                active
                  ? danger
                    ? "border-[#FECACA] bg-[#FEF2F2] text-[#C0362C] font-semibold"
                    : "border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : danger
                    ? "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058] hover:border-[#FECACA] hover:bg-[#FEF2F2] hover:text-[#C0362C] font-medium"
                    : "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058] hover:text-[#111C16] font-medium"
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
              <span>{label}</span>
              {badge !== undefined && (
                <span className="px-1.5 py-0.5 rounded-full bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] text-[11px] font-semibold tnum">
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Desktop Settings Layout: Left Sidebar (260px) + Main Content */}
      <div className="grid grid-cols-1 lg:grid-cols-[260px_minmax(0,1fr)] gap-6 items-start">
        {/* Desktop Left Sidebar */}
        <aside
          aria-label="Điều hướng cài đặt tài khoản"
          className="hidden lg:block sticky top-[72px] max-h-[calc(100vh-88px)] overflow-y-auto bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-3.5 space-y-4"
        >
          {/* Store Identity Header */}
          <div className="flex items-center gap-3 px-1.5 py-1">
            <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] text-sm font-bold inline-flex items-center justify-center shrink-0">
              {getStoreInitials(store?.name)}
            </span>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-[#111C16] truncate">
                {store?.name || "Cửa hàng của bạn"}
              </p>
              <p className="text-xs text-[#6E7B73] truncate">{roleLabel}</p>
            </div>
          </div>

          <div className="border-t border-[#E3E7E4] pt-3 space-y-3.5">
            {navGroups.map((group) => (
              <div key={group.groupLabel} className="space-y-1">
                <p className="px-2.5 text-[11px] font-semibold tracking-[0.06em] text-[#6E7B73]">
                  {group.groupLabel}
                </p>
                <div className="space-y-0.5">
                  {group.items.map(({ id, label, icon: Icon, badge, danger }) => {
                    const active = activeSection === id;
                    return (
                      <button
                        key={id}
                        type="button"
                        aria-current={active ? "page" : undefined}
                        onClick={() => setSection(id)}
                        className={`w-full min-h-[38px] px-2.5 rounded-[9px] text-sm flex items-center justify-between gap-2 transition-colors cursor-pointer ${
                          active
                            ? danger
                              ? "bg-[#FEF2F2] text-[#C0362C] font-semibold"
                              : "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                            : danger
                              ? "text-[#526058] hover:bg-[#FEF2F2] hover:text-[#C0362C] font-medium"
                              : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] font-medium"
                        }`}
                      >
                        <span className="inline-flex items-center gap-2.5 min-w-0">
                          <Icon className="w-4 h-4 shrink-0" strokeWidth={1.65} aria-hidden="true" />
                          <span className="truncate">{label}</span>
                        </span>
                        {badge !== undefined && (
                          <span className="px-1.5 py-0.5 rounded-full bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] text-[11px] font-semibold tnum shrink-0">
                            {badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </aside>

        {/* Right Main Content Column */}
        <div className="min-w-0 space-y-4">
          {/* ============================================================== */}
          {/* TAB 1: Tài khoản & bảo mật                                     */}
          {/* ============================================================== */}
          {activeSection === "account" && (
            <div className="space-y-4">
              <AccountProfileSection />
              <AccountSecuritySection />
              <AccountSessionsSection />

              {/* Collapsible Danger Zone */}
              <section
                aria-label="Vùng nguy hiểm xóa tài khoản"
                className="bg-[#FFFFFF] border border-[#FECACA] rounded-[12px] overflow-hidden"
              >
                <button
                  type="button"
                  aria-expanded={dangerOpen}
                  onClick={() => setDangerOpen((prev) => !prev)}
                  className="w-full px-5 py-4 flex items-center justify-between gap-3 text-left hover:bg-[#FEF2F2]/60 transition-colors cursor-pointer"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Trash2 className="w-4 h-4 text-[#C0362C] shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-[#991B1B]">
                        Xóa tài khoản và toàn bộ dữ liệu cửa hàng
                      </p>
                      <p className="text-xs text-[#526058]">
                        Hành động này không thể hoàn tác. Chỉ sử dụng khi bạn muốn ngừng hoàn toàn dịch vụ.
                      </p>
                    </div>
                  </div>
                  {dangerOpen ? (
                    <ChevronUp className="w-4 h-4 text-[#526058] shrink-0" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="w-4 h-4 text-[#526058] shrink-0" aria-hidden="true" />
                  )}
                </button>

                {dangerOpen && (
                  <div className="border-t border-[#FECACA] p-1">
                    <AccountDeleteSection />
                  </div>
                )}
              </section>
            </div>
          )}

          {/* ============================================================== */}
          {/* SECTION 1: Thông tin cửa hàng                                   */}
          {/* ============================================================== */}
          {activeSection === "store" && (
            <div className="space-y-4">
              <form
                onSubmit={(e) => void handleSaveStoreForm(e)}
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
              >
              <div className="space-y-3">
                <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                  Thông tin cửa hàng
                </h2>

                <div className="flex items-center gap-3 rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3.5">
                  <span className="w-10 h-10 rounded-[9px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                    <Store className="w-5 h-5" strokeWidth={1.65} aria-hidden="true" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm sm:text-[15px] font-semibold text-[#111C16] truncate">
                      {store?.name || "Cửa hàng của bạn"}
                    </p>
                    <p className="text-xs text-[#526058] truncate">
                      {branchDisplay} · {roleLabel}
                      {user?.identifier ? ` · ${user.identifier}` : ""}
                    </p>
                  </div>
                </div>
              </div>

              {isStaff && (
                <AlertBanner
                  tone="info"
                  description="Tài khoản nhân viên chỉ xem được thông tin cửa hàng. Liên hệ Chủ cửa hàng khi cần thay đổi."
                />
              )}

              <div className="space-y-4">
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-store-name`}
                    className="block text-sm font-semibold text-[#111C16]"
                  >
                    Tên cửa hàng
                  </label>
                  <input
                    id={`${idPrefix}-store-name`}
                    type="text"
                    required
                    disabled={isStaff}
                    value={storeNameInput}
                    onChange={(event) => setStoreNameInput(event.target.value)}
                    placeholder="Ví dụ: Tạp hóa cô Ba"
                    className="w-full min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="block text-sm font-semibold text-[#111C16]">
                    Loại hình kinh doanh
                  </label>
                  <Select
                    aria-label="Chọn loại hình kinh doanh"
                    value={businessTypeInput}
                    onChange={(event) => setBusinessTypeInput(event.target.value)}
                    disabled={isStaff}
                    className="w-full min-h-[42px] px-3 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] text-sm text-[#111C16]"
                  >
                    {BUSINESS_TYPE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </Select>
                </div>
              </div>

              {/* Purchase Plan Defaults */}
              <div className="pt-5 border-t border-[#E3E7E4] space-y-4">
                <div className="space-y-0.5">
                  <h3 className="text-sm sm:text-base font-semibold text-[#111C16]">
                    Cài đặt kế hoạch nhập hàng
                  </h3>
                  <p className="text-xs text-[#526058]">
                    Áp dụng làm mức vốn và khung ngày mặc định khi xem Trang chủ và tạo đợt nhập
                    hàng mới.
                  </p>
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-default-budget`}
                    className="block text-sm font-semibold text-[#111C16]"
                  >
                    Ngân sách nhập mặc định
                  </label>
                  <div className="relative">
                    <input
                      id={`${idPrefix}-default-budget`}
                      type="text"
                      inputMode="numeric"
                      disabled={isStaff}
                      value={budgetInput}
                      onChange={(event) => {
                        const raw = event.target.value.replace(/[^\d]/g, "");
                        if (!raw) {
                          setBudgetInput("");
                          return;
                        }
                        const num = Number(raw);
                        setBudgetInput(Number.isFinite(num) ? formatNumberDots(num) : raw);
                      }}
                      placeholder="6.000.000"
                      className="w-full min-h-[42px] pl-3.5 pr-14 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] focus:border-[#0F7B4F] focus:outline-none text-sm font-semibold text-[#111C16] tnum"
                    />
                    <span className="absolute right-3.5 top-1/2 -translate-y-1/2 text-xs font-semibold text-[#6E7B73] pointer-events-none">
                      VNĐ
                    </span>
                  </div>
                  <p className="text-xs text-[#526058] leading-relaxed">
                    Dùng làm số tiền vốn gợi ý mặc định trên màn hình Dự báo và Nhập hàng.
                  </p>
                </div>

                <div className="space-y-2">
                  <span className="block text-sm font-semibold text-[#111C16]">
                    Khung kế hoạch mặc định
                  </span>
                  <div
                    role="group"
                    aria-label="Chọn khung kế hoạch mặc định"
                    className="grid grid-cols-3 gap-2"
                  >
                    {([7, 14, 30] as const).map((days) => {
                      const active = horizonInput === days;
                      return (
                        <button
                          key={days}
                          type="button"
                          disabled={isStaff}
                          aria-pressed={active}
                          onClick={() => setHorizonInput(days)}
                          className={`min-h-[42px] px-3 rounded-[10px] border text-sm font-semibold tnum transition-colors cursor-pointer disabled:cursor-not-allowed ${
                            active
                              ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                              : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                          }`}
                        >
                          {days} ngày
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {storeFormError && (
                <AlertBanner
                  tone="error"
                  description={storeFormError}
                  closable
                  onClose={() => setStoreFormError(null)}
                />
              )}

              {!isStaff && (
                <div className="pt-2 flex items-center justify-end gap-3">
                  {!isStoreFormDirty && (
                    <span className="text-xs text-[#6E7B73]">Đã lưu mọi thay đổi</span>
                  )}
                  <button
                    type="submit"
                    disabled={
                      !isStoreFormDirty || !isStoreFormValid || patchStoreMutation.isPending
                    }
                    className="min-h-[42px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-45 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
                  >
                    <Save className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>{patchStoreMutation.isPending ? "Đang lưu..." : "Lưu thay đổi"}</span>
                  </button>
                </div>
              )}
              </form>

              <section
                aria-label="Tùy chọn nâng cao"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
              >
                <button
                  type="button"
                  aria-expanded={advancedStoreOpen}
                  onClick={() => setAdvancedStoreOpen((prev) => !prev)}
                  className="w-full px-5 sm:px-6 py-4 flex items-center justify-between gap-3 text-left hover:bg-[#FAFBF9] transition-colors cursor-pointer"
                >
                  <div className="space-y-0.5 min-w-0">
                    <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
                      Tùy chọn nâng cao (Mức dự phòng sức bán)
                    </h2>
                    <p className="text-xs text-[#526058]">
                      Điều chỉnh độ an toàn tồn kho khi tính gợi ý nhập hàng. Mặc định hệ thống để mức Cân bằng.
                    </p>
                  </div>
                  {advancedStoreOpen ? (
                    <ChevronUp className="w-4 h-4 text-[#526058] shrink-0" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="w-4 h-4 text-[#526058] shrink-0" aria-hidden="true" />
                  )}
                </button>

                {advancedStoreOpen && (
                  <div className="px-5 sm:px-6 pb-5 pt-1 border-t border-[#EEF1EF] space-y-3">
                    <div
                      role="group"
                      aria-label="Chọn mức dự phòng sức bán mặc định"
                      className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-3"
                    >
                      {RISK_LEVEL_OPTIONS.map((opt) => {
                        const active = riskLevelInput === opt.value;
                        return (
                          <button
                            key={opt.value}
                            type="button"
                            aria-pressed={active}
                            onClick={() => {
                              setRiskLevelInput(opt.value);
                              setStoredRiskLevel(store?.id, opt.value);
                              void queryClient.invalidateQueries({ queryKey: ["orders-optimize"] });
                              notify.success(`Đã đặt mức dự phòng mặc định: ${opt.label}`);
                            }}
                            className={`min-h-[48px] px-3.5 py-2.5 rounded-[10px] border text-left transition-colors cursor-pointer flex flex-col gap-0.5 ${
                              active
                                ? "border-[#0F7B4F] bg-[#EBF4EF] ring-1 ring-[#0F7B4F]/20"
                                : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6]"
                            }`}
                          >
                            <span
                              className={`text-sm font-semibold ${
                                active ? "text-[#0F7B4F]" : "text-[#111C16]"
                              }`}
                            >
                              {opt.label}
                            </span>
                            <span className="text-xs text-[#526058]">{opt.hint}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </section>
            </div>
          )}

          {/* ============================================================== */}
          {/* TAB: Thông báo & Bản tin buổi sáng                             */}
          {/* ============================================================== */}
          {activeSection === "notifications" && (
            <div className="space-y-4">
              <MorningDigestSettingsCard isStaff={isStaff} />
            </div>
          )}

          {/* ============================================================== */}
          {/* TAB 2: Nguồn dữ liệu, Excel/CSV & Kết nối KiotViet             */}
          {/* ============================================================== */}
          {activeSection === "kiotviet" && (
            <div className="space-y-4">
              {store?.active_upload_id !== null && (
                <DataSourceCard
                  onOpenUpload={() => {
                    setExcelPanelOpen(true);
                    uploadSectionRef.current?.scrollIntoView?.({ behavior: "smooth" });
                  }}
                />
              )}

              {!isStaff && hasManualDataset ? (
                <>
                  <section
                    ref={uploadSectionRef}
                    aria-label="Cập nhật dữ liệu bằng tệp Excel hoặc CSV"
                    className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
                  >
                    <div className="p-5 sm:px-6 border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-0.5 min-w-0">
                        <h2 className="text-base font-semibold text-[#111C16]">
                          Cập nhật dữ liệu bằng tệp Excel / CSV
                        </h2>
                        <p className="text-xs text-[#526058]">
                          Tải bổ sung hóa đơn mới, tồn kho hôm nay hoặc điều kiện nhập hàng từ
                          Sapo, MISA eShop, Sổ Bán Hàng, iPOS hay bảng tính Excel.
                        </p>
                      </div>
                    </div>
                    <div className="p-5 sm:p-6">
                      <ExcelDatasetUploadPanel compact initialScope="stock_only" />
                    </div>
                  </section>

                  <section
                    aria-label="Kết nối tự động KiotViet"
                    className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
                  >
                    <div className="p-5 sm:px-6 flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-0.5 min-w-0">
                        <h2 className="text-base font-semibold text-[#111C16]">
                          Kết nối tự động KiotViet
                        </h2>
                        <p className="text-xs text-[#526058]">
                          Nếu cửa hàng dùng KiotViet, bạn có thể chuyển sang đồng bộ tự động mỗi
                          đêm qua API.
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setKiotvietPanelOpen((prev) => !prev)}
                        className="min-h-[36px] px-3.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-xs font-semibold cursor-pointer shrink-0"
                      >
                        {kiotvietPanelOpen ? "Thu gọn" : "Thiết lập kết nối KiotViet"}
                      </button>
                    </div>
                    {kiotvietPanelOpen && (
                      <div className="border-t border-[#E3E7E4] p-5 sm:p-6">
                        <PosSyncPanel externalResyncRequestKey={posResyncKey} />
                      </div>
                    )}
                  </section>
                </>
              ) : (
                <>
                  <PosSyncPanel externalResyncRequestKey={posResyncKey} />

                  {!isStaff && (
                    <section
                      ref={uploadSectionRef}
                      aria-label="Cập nhật dữ liệu bằng tệp Excel hoặc CSV"
                      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
                    >
                      <div className="p-5 sm:px-6 border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
                        <div className="space-y-0.5 min-w-0">
                          <h2 className="text-base font-semibold text-[#111C16]">
                            Cập nhật dữ liệu bằng tệp Excel / CSV
                          </h2>
                          <p className="text-xs text-[#526058]">
                            Dành cho cửa hàng dùng Sapo, MISA eShop, Sổ Bán Hàng, iPOS hoặc tự ghi
                            Excel.
                          </p>
                        </div>
                        {isKiotVietConnected && (
                          <button
                            type="button"
                            onClick={() => setExcelPanelOpen((prev) => !prev)}
                            className="min-h-[36px] px-3.5 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer shrink-0"
                          >
                            <span>
                              {excelPanelOpen
                                ? "Thu gọn công cụ Excel / CSV"
                                : "Mở công cụ tải tệp Excel / CSV & file mẫu"}
                            </span>
                          </button>
                        )}
                      </div>
                      {(!isKiotVietConnected || excelPanelOpen) && (
                        <div className="p-5 sm:p-6">
                          <ExcelDatasetUploadPanel compact />
                        </div>
                      )}
                    </section>
                  )}
                </>
              )}

              {/* Progressive Disclosure: Data Quality, Sync History & Version Rollback */}
              <section
                aria-label="Quản lý nâng cao dữ liệu cửa hàng"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
              >
                <button
                  type="button"
                  aria-expanded={advancedDataOpen}
                  onClick={() => setAdvancedDataOpen((prev) => !prev)}
                  className="w-full px-5 sm:px-6 py-4 flex items-center justify-between gap-3 text-left hover:bg-[#FAFBF9] transition-colors cursor-pointer"
                >
                  <div className="space-y-0.5 min-w-0">
                    <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
                      Lịch sử phiên bản, khôi phục &amp; chất lượng dữ liệu
                    </h2>
                    <p className="text-xs text-[#526058]">
                      Xem các phiên bản dữ liệu đã tải lên, khôi phục bản trước hoặc kiểm tra mặt hàng thiếu giá nhập.
                    </p>
                  </div>
                  {advancedDataOpen ? (
                    <ChevronUp className="w-4 h-4 text-[#526058] shrink-0" aria-hidden="true" />
                  ) : (
                    <ChevronDown className="w-4 h-4 text-[#526058] shrink-0" aria-hidden="true" />
                  )}
                </button>

                {advancedDataOpen && (
                  <div className="p-4 sm:p-5 border-t border-[#EEF1EF] bg-[#FAFBF9]/60 space-y-4">
                    {/* Full Data Quality Center inline */}
                    {!isStaff && diagnostics && (
                      <SyncDiagnosticsCard
                        diagnostics={diagnostics}
                        variant="full"
                        onResync12Months={() => setPosResyncKey((k) => k + 1)}
                        canTriggerSync={!isStaff && isKiotVietConnected}
                      />
                    )}

                    {/* Upgraded Sync History Card (separate from analysis snapshots) */}
                    {!isStaff && (syncHistory.length > 0 || isKiotVietConnected) && (
                      <section
                        aria-label="Lịch sử đồng bộ gần đây"
                        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
                      >
                        <div className="p-5 sm:px-6 border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <h3 className="text-base font-semibold text-[#111C16]">
                              Lịch sử đồng bộ KiotViet gần đây
                            </h3>
                            <p className="text-xs text-[#526058] mt-0.5">
                              Theo dõi các lần kéo dữ liệu từ KiotViet (thủ công, tự động hoặc đồng bộ lại
                              lịch sử).
                            </p>
                          </div>
                        </div>

                        {syncHistory.length === 0 ? (
                          <div className="p-6 text-sm text-[#526058]">
                            Chưa ghi nhận lần đồng bộ KiotViet nào.
                          </div>
                        ) : (
                          <>
                            <div className="overflow-x-auto">
                              <table className="w-full text-left text-xs sm:text-sm border-collapse">
                                <thead>
                                  <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                                    <th className="py-2.5 px-5 font-semibold whitespace-nowrap">
                                      Thời gian
                                    </th>
                                    <th className="py-2.5 px-4 font-semibold whitespace-nowrap">
                                      Phương thức
                                    </th>
                                    <th className="py-2.5 px-5 font-semibold whitespace-nowrap">
                                      Kết quả
                                    </th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                                  {visibleSyncHistory.map((entry, idx) => {
                                    const ok = entry.status === "success";
                                    return (
                                      <tr key={`${entry.synced_at}-${idx}`}>
                                        <td className="py-3 px-5 font-medium whitespace-nowrap tnum text-[#111C16]">
                                          {formatSyncShortTimeVn(entry.synced_at)}
                                        </td>
                                        <td className="py-3 px-4 whitespace-nowrap text-[#526058]">
                                          {formatSyncTypeLabel(entry.sync_type)}
                                        </td>
                                        <td className="py-3 px-5">
                                          <div className="space-y-0.5">
                                            <span
                                              className={`inline-flex items-center gap-1.5 font-semibold ${
                                                ok ? "text-[#0F7B4F]" : "text-[#C0362C]"
                                              }`}
                                            >
                                              {ok ? (
                                                <CheckCircle2
                                                  className="w-3.5 h-3.5 shrink-0"
                                                  strokeWidth={2}
                                                  aria-hidden="true"
                                                />
                                              ) : (
                                                <AlertCircle
                                                  className="w-3.5 h-3.5 shrink-0"
                                                  strokeWidth={2}
                                                  aria-hidden="true"
                                                />
                                              )}
                                              <span>{ok ? "Thành công" : "Thất bại"}</span>
                                              {ok && entry.synced_skus > 0 && (
                                                <span className="font-normal text-xs text-[#6E7B73] tnum">
                                                  · {entry.synced_skus} mặt hàng
                                                </span>
                                              )}
                                            </span>
                                            {!ok && entry.message && (
                                              <p className="text-xs text-[#526058] leading-snug">
                                                {entry.message}
                                              </p>
                                            )}
                                          </div>
                                        </td>
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                            </div>

                            {syncHistory.length > 5 && (
                              <div className="px-5 py-3 border-t border-[#E3E7E4] bg-[#F6F7F6]/40">
                                <button
                                  type="button"
                                  onClick={() => setShowAllSyncHistory((prev) => !prev)}
                                  className="text-xs sm:text-sm font-semibold text-[#0F7B4F] hover:text-[#0B613E] inline-flex items-center gap-1 cursor-pointer"
                                >
                                  <span>
                                    {showAllSyncHistory
                                      ? "Thu gọn lịch sử đồng bộ"
                                      : `Xem toàn bộ lịch sử (${syncHistory.length} lần)`}
                                  </span>
                                  <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.8} />
                                </button>
                              </div>
                            )}
                          </>
                        )}
                      </section>
                    )}

                    {/* Dataset Versions & Safe Rollback */}
                    <DatasetVersionHistoryCard />
                  </div>
                )}
              </section>
            </div>
          )}

          {/* ============================================================== */}
          {/* SECTION 4: Gói cước & thanh toán                               */}
          {/* ============================================================== */}
          {activeSection === "billing" && (
            <div className="space-y-4">
              {/* Upgraded Subscription Card */}
              <section
                aria-label="Gói dịch vụ hiện tại"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <p className="text-xs font-medium text-[#6E7B73]">Gói dịch vụ hiện tại</p>
                    <h2 className="text-xl sm:text-2xl font-bold text-[#111C16] tracking-[-0.01em]">
                      {activePlanFromPricing?.name || formatPlanName(activeSub?.plan_code)}
                    </h2>
                  </div>
                  <span
                    className={`px-3 py-1 rounded-full border text-xs font-semibold shrink-0 ${subBadge.className}`}
                  >
                    {subBadge.label}
                  </span>
                </div>

                {/* Pending Activation Banner OR Remaining Time Progress Bar */}
                {isSubPendingActivation ? (
                  <div className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-3.5">
                    <div className="flex items-start gap-2.5">
                      <Clock
                        className="w-4 h-4 text-[#9A4A0B] shrink-0 mt-0.5"
                        strokeWidth={1.8}
                        aria-hidden="true"
                      />
                      <div className="space-y-1 min-w-0">
                        <p className="text-sm font-semibold text-[#111C16]">
                          Sẵn sàng kích hoạt {pricingTrialDays} ngày dùng thử miễn phí
                        </p>
                        <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                          Gói dùng thử miễn phí {pricingTrialDays} ngày sẽ bắt đầu tính ngay sau khi bạn thêm dữ liệu cửa hàng lần đầu.
                        </p>
                        {activeSub?.activation_deadline_at && (
                          <p className="text-xs text-[#9A4A0B] font-medium tnum pt-0.5">
                            Hạn kích hoạt đến ngày {formatDateVn(activeSub.activation_deadline_at)}
                            {subscriptionProgress.daysLeft > 0
                              ? ` (còn ${subscriptionProgress.daysLeft} ngày để bắt đầu)`
                              : ""}
                          </p>
                        )}
                      </div>
                    </div>

                    <div className="pl-6">
                      <Link
                        to="/app/connect"
                        className="min-h-[42px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                      >
                        <span>Thêm dữ liệu ngay</span>
                        <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                      </Link>
                    </div>
                  </div>
                ) : (
                  <>
                    {/* Remaining Time Progress Bar */}
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2 text-sm">
                        <span className="text-[#526058]">Thời gian còn lại</span>
                        <span
                          className={`font-semibold tnum ${
                            isLifetimePlan
                              ? "text-[#0F7B4F]"
                              : isSubExpired
                                ? "text-[#C0362C]"
                                : subscriptionProgress.daysLeft <= 3
                                  ? "text-[#B45309]"
                                  : "text-[#0F7B4F]"
                          }`}
                        >
                          {isLifetimePlan
                            ? "Vĩnh viễn"
                            : isSubExpired
                              ? "0 ngày"
                              : `${subscriptionProgress.daysLeft} ngày`}
                        </span>
                      </div>
                      <div className="h-2 rounded-full bg-[#ECEFED] overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-[width] duration-300 ${
                            isLifetimePlan
                              ? "bg-[#0F7B4F]"
                              : isSubExpired
                                ? "bg-[#C0362C]"
                                : subscriptionProgress.daysLeft <= 3
                                  ? "bg-[#B45309]"
                                  : "bg-[#0F7B4F]"
                          }`}
                          style={{
                            width: `${
                              isLifetimePlan
                                ? 100
                                : isSubExpired
                                  ? 0
                                  : Math.max(4, subscriptionProgress.pct)
                            }%`,
                          }}
                        />
                      </div>
                    </div>

                    {/* Start & End Dates */}
                    <dl className="grid grid-cols-2 gap-4 pt-1">
                      <div>
                        <dt className="text-xs text-[#6E7B73]">Ngày bắt đầu</dt>
                        <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] tnum mt-0.5">
                          {formatDateVn(subscriptionProgress.startIso)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-xs text-[#6E7B73]">Ngày hết hạn</dt>
                        <dd className="text-sm sm:text-[15px] font-semibold text-[#111C16] tnum mt-0.5">
                          {isLifetimePlan
                            ? "Không giới hạn (Vĩnh viễn)"
                            : formatDateVn(subscriptionProgress.endIso)}
                        </dd>
                      </div>
                    </dl>
                  </>
                )}

                {/* Entitlement Checklist */}
                <div className="pt-4 border-t border-[#E3E7E4] space-y-2.5">
                  <p className="text-xs sm:text-sm font-semibold text-[#111C16]">
                    {isSubPendingActivation ? "Quyền lợi gói dùng thử" : "Quyền lợi hiện tại"}
                  </p>
                  <ul className="space-y-2 text-sm text-[#526058]">
                    {subscriptionBenefits.map((benefit) => (
                      <li key={benefit} className="flex items-start gap-2.5">
                        <Check
                          className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                          strokeWidth={2.2}
                          aria-hidden="true"
                        />
                        <span>{benefit}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                {/* Primary Upgrade / Renewal CTA */}
                {isLifetimePlan ? (
                  <div className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-4 py-3 text-xs sm:text-sm text-[#0F7B4F] font-medium">
                    Cửa hàng đang sử dụng gói VIP vĩnh viễn do quản trị viên cấp quyền. Toàn bộ
                    tính năng cao cấp đều đã được mở khóa.
                  </div>
                ) : isVipPlan ? (
                  <div className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-4 py-3 text-xs sm:text-sm text-[#0F7B4F] font-medium">
                    Cửa hàng đang sử dụng gói VIP đang hoạt động
                    {activeSub?.current_period_end
                      ? ` đến ngày ${formatDateVn(activeSub.current_period_end)}`
                      : ""}
                    . Bạn có thể gia hạn sau khi kết thúc chu kỳ VIP hiện tại.
                  </div>
                ) : isStaff ? (
                  <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-4 py-3 text-xs sm:text-sm text-[#526058]">
                    Chỉ Chủ cửa hàng mới có quyền nâng cấp hoặc gia hạn gói dịch vụ.
                  </div>
                ) : (
                  <div className="space-y-2 pt-1">
                    {activeSub?.plan_code === "starter_monthly" &&
                    activeSub?.status === "active" &&
                    !isSubExpired ? (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        <Link
                          to="/app/checkout?plan=starter_yearly"
                          className="w-full min-h-[44px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                        >
                          <span>Chuyển sang Gói năm</span>
                          <ArrowRight
                            className="w-4 h-4 shrink-0"
                            strokeWidth={1.8}
                            aria-hidden="true"
                          />
                        </Link>
                        <Link
                          to="/app/checkout?plan=starter_monthly"
                          className="w-full min-h-[44px] px-4 rounded-[10px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                        >
                          <span>Gia hạn Gói tháng</span>
                        </Link>
                      </div>
                    ) : activeSub?.plan_code === "starter_yearly" &&
                      activeSub?.status === "active" &&
                      !isSubExpired ? (
                      <Link
                        to="/app/checkout?plan=starter_yearly"
                        className="w-full min-h-[44px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors"
                      >
                        <span>Gia hạn Gói năm</span>
                        <ArrowRight
                          className="w-4 h-4 shrink-0"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                      </Link>
                    ) : (
                      <Link
                        to="/app/checkout"
                        className={`w-full min-h-[44px] px-4 rounded-[10px] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors ${
                          isSubPendingActivation
                            ? "border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F]"
                            : "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]"
                        }`}
                      >
                        <span>
                          {isSubExpired ? "Gia hạn gói dịch vụ" : "Nâng cấp gói dịch vụ"}
                        </span>
                        <ArrowRight
                          className="w-4 h-4 shrink-0"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                      </Link>
                    )}
                    <p className="text-xs text-center text-[#6E7B73]">
                      {activeSub?.plan_code === "starter_monthly" &&
                      activeSub?.status === "active" &&
                      !isSubExpired
                        ? "Khi chuyển sang Gói năm, 365 ngày mới sẽ được cộng dồn trực tiếp vào ngày hết hạn hiện tại."
                        : isPaidPlan && !isSubExpired
                          ? "Gói trả phí đang hoạt động · gia hạn chủ động qua VietQR, không tự động trừ tiền."
                          : "Không tự động thu phí khi hết thời gian dùng thử."}
                    </p>
                  </div>
                )}
              </section>

              {/* Pending / Awaiting-Review Payment Order Banner */}
              {!isStaff && latestOpenOrder && (
                <section
                  aria-label="Đơn thanh toán đang mở"
                  className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 sm:px-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <span className="w-9 h-9 rounded-[9px] bg-[#FFFFFF] border border-[#EFE0C4] text-[#9A4A0B] inline-flex items-center justify-center shrink-0 mt-0.5">
                      <Clock className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                    </span>
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-semibold text-[#111C16]">
                          Đơn thanh toán đang mở
                          {openPaymentOrders.length > 1
                            ? ` (+${openPaymentOrders.length - 1} đơn khác)`
                            : ""}
                        </p>
                        <span className="px-2.5 py-0.5 rounded-full bg-[#FFFFFF] border border-[#EFE0C4] text-[#9A4A0B] text-[11px] font-semibold">
                          {latestOpenOrder.status === "awaiting_review"
                            ? "Đang chờ đối soát"
                            : "Chờ chuyển khoản"}
                        </span>
                      </div>
                      <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                        Mã đơn{" "}
                        <span className="font-mono font-semibold text-[#111C16]">
                          {latestOpenOrder.order_code}
                        </span>
                        {" · "}
                        <span>
                          {latestOpenOrder.plan_name ||
                            formatPlanName(latestOpenOrder.plan_code)}
                        </span>
                        {" · "}
                        <span className="font-semibold text-[#111C16] tnum">
                          {formatVnd(latestOpenOrder.amount_vnd)}
                        </span>
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0 self-start sm:self-center">
                    {latestOpenOrder.status === "pending" && (
                      <button
                        type="button"
                        disabled={cancelBillingOrderMutation.isPending}
                        onClick={() =>
                          cancelBillingOrderMutation.mutate(latestOpenOrder.order_code)
                        }
                        className="min-h-[38px] px-3.5 rounded-[9px] border border-[#EFE0C4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] text-[#526058] hover:text-[#C0362C] text-xs font-semibold transition-colors cursor-pointer disabled:opacity-60"
                      >
                        {cancelBillingOrderMutation.isPending ? "Đang hủy..." : "Hủy đơn"}
                      </button>
                    )}

                    <Link
                      to={
                        latestOpenOrder.status === "awaiting_review"
                          ? `/app/payment/result?order=${encodeURIComponent(latestOpenOrder.order_code)}`
                          : `/app/checkout?order=${encodeURIComponent(latestOpenOrder.order_code)}`
                      }
                      className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center justify-center gap-1.5 transition-colors"
                    >
                      <span>Xem đơn thanh toán</span>
                      <ArrowRight
                        className="w-3.5 h-3.5 shrink-0"
                        strokeWidth={1.8}
                        aria-hidden="true"
                      />
                    </Link>
                  </div>
                </section>
              )}

              {/* Payment & Upgrade Request History Card */}
              <section
                aria-label="Lịch sử thanh toán và nâng cấp"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
              >
                <div className="p-5 sm:px-6 border-b border-[#E3E7E4] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Receipt
                      className="w-4 h-4 text-[#526058] shrink-0"
                      strokeWidth={1.7}
                      aria-hidden="true"
                    />
                    <div className="min-w-0">
                      <h3 className="text-base font-semibold text-[#111C16]">
                        Lịch sử thanh toán &amp; nâng cấp
                      </h3>
                      <p className="text-xs text-[#526058]">
                        Theo dõi giao dịch VietQR, tải biên nhận PDF và gửi yêu cầu hoàn tiền khi cần.
                      </p>
                    </div>
                  </div>
                  <Link
                    to="/refund-policy"
                    className="text-xs font-semibold text-[#0F7B4F] hover:underline whitespace-nowrap shrink-0"
                  >
                    Chính sách thanh toán &amp; hoàn tiền →
                  </Link>
                </div>

                <div className="p-5 sm:p-6 space-y-4">
                  {/* Legacy pending manual VietQR Upgrade Request (hidden when already surfaced by open PaymentOrder banner) */}
                  {activeSub?.upgrade_request_note &&
                    !(
                      latestOpenOrder &&
                      activeSub.upgrade_request_note.includes(latestOpenOrder.order_code)
                    ) && (
                      <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                        <div className="space-y-0.5">
                          <p className="text-sm font-semibold text-[#111C16]">
                            Yêu cầu nâng cấp đã gửi (
                            {formatSyncShortTimeVn(activeSub.upgrade_requested_at)})
                          </p>
                          <p className="text-xs text-[#526058]">
                            {activeSub.upgrade_request_note}
                          </p>
                        </div>
                        <span className="px-2.5 py-1 rounded-full bg-[#FFFFFF] border border-[#EFE0C4] text-[#B45309] text-xs font-semibold shrink-0 self-start sm:self-center">
                          Đang chờ xác nhận
                        </span>
                      </div>
                    )}

                  {/* Rejected Upgrade Request Notice */}
                  {!activeSub?.upgrade_request_note && activeSub?.upgrade_rejected_reason && (
                    <div className="rounded-[10px] bg-[#FEF2F2] border border-[#FECACA] p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                      <div className="flex items-start gap-2.5 min-w-0">
                        <AlertCircle
                          className="w-4 h-4 text-[#C0362C] shrink-0 mt-0.5"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                        <div className="space-y-0.5 min-w-0">
                          <p className="text-sm font-semibold text-[#991B1B]">
                            Yêu cầu nâng cấp trước đó bị từ chối
                            {activeSub.upgrade_rejected_at
                              ? ` (${formatSyncShortTimeVn(activeSub.upgrade_rejected_at)})`
                              : ""}
                          </p>
                          <p className="text-xs text-[#7F1D1D] leading-relaxed">
                            Lý do: {activeSub.upgrade_rejected_reason}
                          </p>
                        </div>
                      </div>
                      {!isLifetimePlan && !isVipPlan && !isStaff && (
                        <Link
                          to="/app/checkout"
                          className="min-h-[36px] px-3.5 rounded-[8px] bg-[#FFFFFF] border border-[#FECACA] hover:bg-[#FEE2E2] text-[#B83227] text-xs font-semibold inline-flex items-center justify-center shrink-0 self-start sm:self-center transition-colors"
                        >
                          Tạo đơn thanh toán mới
                        </Link>
                      )}
                    </div>
                  )}

                  {isStaff ? (
                    <p className="text-sm text-[#526058]">
                      Chỉ Chủ cửa hàng mới có quyền xem lịch sử giao dịch và tải biên nhận thanh
                      toán.
                    </p>
                  ) : (paymentsQuery.data?.length ?? 0) > 0 ? (
                    <div className="overflow-x-auto rounded-[10px] border border-[#E3E7E4]">
                      <table className="w-full text-left text-xs sm:text-sm border-collapse">
                        <thead>
                          <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                            <th className="py-2.5 px-4 font-semibold whitespace-nowrap">
                              Ngày / Chứng từ
                            </th>
                            <th className="py-2.5 px-4 font-semibold">Gói dịch vụ</th>
                            <th className="py-2.5 px-4 font-semibold text-right whitespace-nowrap">
                              Số tiền
                            </th>
                            <th className="py-2.5 px-4 font-semibold whitespace-nowrap">
                              Trạng thái
                            </th>
                            <th className="py-2.5 px-4 font-semibold text-right whitespace-nowrap">
                              Thao tác
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                          {paymentsQuery.data!.map((tx) => {
                            const statusMeta = getPaymentTxStatusBadge(tx.status);
                            const txRef = getPaymentTxReference(tx);
                            const showOrderCodeSub =
                              Boolean(tx.order_code) && tx.order_code !== txRef;
                            const hasPeriod = Boolean(tx.period_start || tx.period_end);
                            const canDownloadReceipt =
                              (tx.status === "applied" || tx.status === "refunded") &&
                              tx.amount_vnd > 0;
                            const canRequestRefund =
                              tx.status === "applied" &&
                              tx.amount_vnd > 0 &&
                              isWithinRefundWindow(tx.created_at) &&
                              !activeRefundTxIds.has(tx.id);
                            const isDownloading = downloadingReceiptTxId === tx.id;

                            return (
                              <tr key={tx.id} className="align-top">
                                <td className="py-3 px-4 whitespace-nowrap">
                                  <p className="font-medium text-[#111C16] tnum">
                                    {formatDateVn(tx.created_at)}
                                  </p>
                                  <p className="font-mono text-[11px] text-[#526058] mt-0.5">
                                    {txRef}
                                  </p>
                                  {showOrderCodeSub && (
                                    <p className="font-mono text-[11px] text-[#6E7B73]">
                                      Đơn: {tx.order_code}
                                    </p>
                                  )}
                                </td>
                                <td className="py-3 px-4">
                                  <p className="font-medium text-[#111C16]">
                                    {formatPlanName(tx.plan_code)}
                                  </p>
                                  {hasPeriod && (
                                    <p className="text-[11px] text-[#6E7B73] tnum mt-0.5 whitespace-nowrap">
                                      {formatDateVn(tx.period_start)} –{" "}
                                      {formatDateVn(tx.period_end)}
                                    </p>
                                  )}
                                </td>
                                <td className="py-3 px-4 text-right font-semibold tnum whitespace-nowrap">
                                  {formatVnd(tx.amount_vnd)}
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap">
                                  <span
                                    className={`inline-flex items-center px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${statusMeta.className}`}
                                  >
                                    {statusMeta.label}
                                  </span>
                                </td>
                                <td className="py-3 px-4 whitespace-nowrap text-right">
                                  {canDownloadReceipt || canRequestRefund ? (
                                    <div className="inline-flex items-center justify-end gap-1.5">
                                      {canDownloadReceipt && (
                                        <button
                                          type="button"
                                          disabled={isDownloading}
                                          onClick={() => void handleDownloadReceipt(tx)}
                                          className="min-h-[32px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] disabled:opacity-60 text-[#0F7B4F] text-xs font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                                        >
                                          {isDownloading ? (
                                            <Loader2
                                              className="w-3.5 h-3.5 animate-spin shrink-0"
                                              strokeWidth={2}
                                              aria-hidden="true"
                                            />
                                          ) : (
                                            <Download
                                              className="w-3.5 h-3.5 shrink-0"
                                              strokeWidth={1.8}
                                              aria-hidden="true"
                                            />
                                          )}
                                          <span>
                                            {isDownloading ? "Đang tải..." : "Tải biên nhận"}
                                          </span>
                                        </button>
                                      )}
                                      {canRequestRefund && (
                                        <button
                                          type="button"
                                          onClick={() => setRefundModalTx(tx)}
                                          className="min-h-[32px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FFFBF2] hover:border-[#EFE0C4] hover:text-[#9A4A0B] text-[#526058] text-xs font-medium inline-flex items-center gap-1 transition-colors cursor-pointer"
                                        >
                                          <span>Hoàn tiền</span>
                                        </button>
                                      )}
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
                  ) : !activeSub?.upgrade_request_note && !activeSub?.upgrade_rejected_reason ? (
                    <p className="text-sm text-[#526058]">
                      Chưa có giao dịch thanh toán nào. Khi bạn nâng cấp gói qua chuyển khoản
                      VietQR, thông tin giao dịch sẽ hiển thị tại đây.
                    </p>
                  ) : null}
                </div>
              </section>

              {/* Refund Requests History Card */}
              {!isStaff && (refundsQuery.data?.length ?? 0) > 0 && (
                <section
                  aria-label="Yêu cầu hoàn tiền"
                  className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
                >
                  <div className="p-5 sm:px-6 border-b border-[#E3E7E4] flex items-center gap-2.5">
                    <RotateCcw
                      className="w-4 h-4 text-[#526058] shrink-0"
                      strokeWidth={1.7}
                      aria-hidden="true"
                    />
                    <div>
                      <h3 className="text-base font-semibold text-[#111C16]">
                        Yêu cầu hoàn tiền
                      </h3>
                      <p className="text-xs text-[#526058]">
                        Theo dõi trạng thái xử lý các yêu cầu hoàn tiền đã gửi của cửa hàng.
                      </p>
                    </div>
                  </div>

                  <div className="divide-y divide-[#E3E7E4]">
                    {refundsQuery.data!.map((req) => {
                      const badge = getRefundStatusBadge(req.status);
                      return (
                        <div key={req.id} className="p-5 sm:px-6 space-y-2.5">
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="space-y-0.5 min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-xs sm:text-sm font-semibold text-[#111C16]">
                                  {req.receipt_number || `Giao dịch #${req.payment_tx_id}`}
                                </span>
                                <span className="text-xs sm:text-sm font-semibold text-[#0F7B4F] tnum">
                                  {formatVnd(req.amount_vnd)}
                                </span>
                              </div>
                              <p className="text-xs text-[#6E7B73] tnum">
                                Ngày gửi: {formatDateVn(req.created_at)}
                              </p>
                            </div>
                            <span
                              className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold shrink-0 ${badge.className}`}
                            >
                              {badge.label}
                            </span>
                          </div>

                          <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                            <span className="font-medium text-[#111C16]">Lý do:</span> {req.reason}
                          </p>

                          <p className="text-xs text-[#6E7B73] tnum">
                            Tài khoản nhận: {req.bank_name} · {req.bank_account_no} ·{" "}
                            {req.bank_account_name}
                          </p>

                          {req.admin_note && (
                            <div
                              className={`rounded-[8px] border px-3 py-2 text-xs leading-relaxed ${
                                req.status === "rejected"
                                  ? "bg-[#FEF2F2] border-[#FECACA] text-[#7F1D1D]"
                                  : "bg-[#F6F7F6] border-[#E3E7E4] text-[#526058]"
                              }`}
                            >
                              <span className="font-semibold text-[#111C16]">
                                Ghi chú xử lý
                                {req.resolved_at ? ` (${formatDateVn(req.resolved_at)})` : ""}:
                              </span>{" "}
                              {req.admin_note}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}
            </div>
          )}

          {/* ============================================================== */}
          {/* SECTION: Trợ giúp & Liên hệ hỗ trợ                             */}
          {/* ============================================================== */}
          {activeSection === "support" && (
            <div className="space-y-4">
              <section
                aria-label="Hướng dẫn sử dụng nhanh"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:px-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
              >
                <div className="space-y-0.5">
                  <h2 className="text-base font-semibold text-[#111C16]">
                    Trung tâm trợ giúp &amp; câu hỏi thường gặp
                  </h2>
                  <p className="text-xs sm:text-[13px] text-[#526058]">
                    Xem hướng dẫn thêm dữ liệu bán hàng, lập đơn theo ngân sách và chính sách thanh toán.
                  </p>
                </div>
                <Link
                  to="/help"
                  className="min-h-[40px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs sm:text-sm font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap shrink-0 transition-colors"
                >
                  <span>Mở hướng dẫn</span>
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                </Link>
              </section>

              <AccountSupportSection />
            </div>
          )}

          {/* ============================================================== */}
          {/* SECTION 5: Cài đặt Trợ lý AI                                   */}
          {/* ============================================================== */}
          {activeSection === "ai" && (
            <div className="space-y-4">
              {/* Radio Cards: AI Mode + Financial Masking */}
              <section
                aria-label="Chế độ Trợ lý AI"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
              >
                <div className="space-y-0.5">
                  <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                    Chế độ Trợ lý AI
                  </h2>
                  <p className="text-xs sm:text-sm text-[#526058]">
                    Chọn cách RetailPilot AI xử lý câu hỏi về cửa hàng của bạn.
                  </p>
                </div>

                {isStaff && (
                  <AlertBanner
                    tone="info"
                    description="Chỉ Chủ cửa hàng mới có quyền thay đổi chế độ xử lý và chính sách bảo mật của Trợ lý AI."
                  />
                )}

                {aiError && (
                  <AlertBanner
                    tone="error"
                    description={aiError}
                    closable
                    onClose={() => setAiError(null)}
                  />
                )}

                <div role="radiogroup" aria-label="Chế độ xử lý Trợ lý AI" className="space-y-2.5">
                  {/* Radio Option 1: RetailPilot Internal System */}
                  <button
                    type="button"
                    role="radio"
                    aria-checked={!aiCloudEnabled}
                    disabled={isStaff || patchStoreMutation.isPending}
                    onClick={() => handleSelectAiMode(false)}
                    className={`w-full text-left rounded-[11px] border p-4 flex items-start gap-3 transition-colors cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed ${
                      !aiCloudEnabled
                        ? "border-[#0F7B4F] bg-[#F5FAF7]"
                        : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6]"
                    }`}
                  >
                    <span
                      className={`w-5 h-5 rounded-full border-2 inline-flex items-center justify-center shrink-0 mt-0.5 ${
                        !aiCloudEnabled ? "border-[#0F7B4F]" : "border-[#C5CEC8]"
                      }`}
                    >
                      {!aiCloudEnabled && (
                        <span className="w-2.5 h-2.5 rounded-full bg-[#0F7B4F]" />
                      )}
                    </span>
                    <span className="block space-y-1 min-w-0">
                      <span className="flex items-center gap-2">
                        <ShieldCheck
                          className="w-4 h-4 text-[#0F7B4F] shrink-0"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                        <span className="text-sm sm:text-[15px] font-semibold text-[#111C16]">
                          Chế độ cơ bản
                        </span>
                      </span>
                      <span className="block text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                        Trả lời nhanh theo các mẫu phân tích sẵn có trong phần mềm, không gửi câu
                        hỏi ra bên ngoài.
                      </span>
                    </span>
                  </button>

                  {/* Radio Option 2: Smart AI */}
                  <button
                    type="button"
                    role="radio"
                    aria-checked={aiCloudEnabled}
                    disabled={isStaff || patchStoreMutation.isPending}
                    onClick={() => handleSelectAiMode(true)}
                    className={`w-full text-left rounded-[11px] border p-4 flex items-start gap-3 transition-colors cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed ${
                      aiCloudEnabled
                        ? "border-[#0F7B4F] bg-[#F5FAF7]"
                        : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6]"
                    }`}
                  >
                    <span
                      className={`w-5 h-5 rounded-full border-2 inline-flex items-center justify-center shrink-0 mt-0.5 ${
                        aiCloudEnabled ? "border-[#0F7B4F]" : "border-[#C5CEC8]"
                      }`}
                    >
                      {aiCloudEnabled && (
                        <span className="w-2.5 h-2.5 rounded-full bg-[#0F7B4F]" />
                      )}
                    </span>
                    <span className="block space-y-1 min-w-0">
                      <span className="flex items-center gap-2">
                        <Sparkles
                          className="w-4 h-4 text-[#0F7B4F] shrink-0"
                          strokeWidth={1.8}
                          aria-hidden="true"
                        />
                        <span className="text-sm sm:text-[15px] font-semibold text-[#111C16]">
                          Trợ lý AI thông minh
                        </span>
                      </span>
                      <span className="block text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                        Hiểu câu hỏi tiếng Việt tự nhiên, so sánh hàng hóa, tư vấn bán lẻ và hỗ trợ
                        lên đơn nhập linh hoạt.
                      </span>
                    </span>
                  </button>
                </div>

                {/* Financial Masking Checkbox Row */}
                <div className="pt-4 border-t border-[#E3E7E4] space-y-2.5">
                  <label className="flex items-start gap-3 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={aiMaskCost}
                      disabled={isStaff || patchStoreMutation.isPending}
                      onChange={handleToggleMaskCost}
                      className="mt-0.5 w-4 h-4 rounded border-[#C5CEC8] accent-[#0F7B4F] cursor-pointer shrink-0"
                    />
                    <div className="space-y-0.5 min-w-0">
                      <span className="block text-sm font-semibold text-[#111C16]">
                        Ẩn giá vốn và số tiền khi dùng Trợ lý AI
                      </span>
                      <span className="block text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                        Tự động ẩn giá nhập, giá bán và các con số tiền tệ — chỉ dùng tên hàng, số
                        lượng và số ngày tồn kho để phân tích.
                      </span>
                    </div>
                  </label>

                  <p className="flex items-center gap-1.5 text-xs text-[#6E7B73] pl-7">
                    <Lock className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                    <span>
                      {aiCloudEnabled
                        ? aiMaskCost
                          ? "Đang bật ẩn giá vốn: giá nhập, giá bán và số tiền được bảo vệ tự động."
                          : "Đang tắt ẩn giá vốn: Trợ lý AI đọc đầy đủ giá nhập và doanh thu để phân tích chính xác hơn."
                        : "Tùy chọn ẩn giá vốn được lưu sẵn và tự áp dụng khi bạn bật Trợ lý AI thông minh."}
                    </span>
                  </p>
                </div>
              </section>

              {/* AI Data Processing Transparency Notice */}
              <section
                aria-label="Minh bạch xử lý dữ liệu AI"
                className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-3"
              >
                <div className="flex items-start gap-3">
                  <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0 mt-0.5">
                    <ShieldCheck className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                  </span>
                  <div className="space-y-2 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm sm:text-[15px] font-semibold text-[#111C16]">
                        Minh bạch xử lý dữ liệu &amp; bảo mật giá vốn
                      </h3>
                    </div>

                    <ul className="space-y-1.5 text-xs sm:text-[13px] text-[#526058] leading-relaxed">
                      <li className="flex items-start gap-2">
                        <span
                          className="w-1.5 h-1.5 rounded-full bg-[#0F7B4F] shrink-0 mt-1.5"
                          aria-hidden="true"
                        />
                        <span>
                          Mặc định Trợ lý AI thông minh bật đầy đủ dữ liệu để tư vấn nhập hàng và
                          lợi nhuận sát thực tế nhất; dữ liệu của từng cửa hàng được tách biệt hoàn
                          toàn và{" "}
                          <strong className="font-semibold text-[#111C16]">
                            không chia sẻ ra bên ngoài hay cho cửa hàng khác
                          </strong>
                          .
                        </span>
                      </li>
                      <li className="flex items-start gap-2">
                        <span
                          className="w-1.5 h-1.5 rounded-full bg-[#0F7B4F] shrink-0 mt-1.5"
                          aria-hidden="true"
                        />
                        <span>
                          Chủ cửa hàng luôn có toàn quyền bật tùy chọn{" "}
                          <strong className="font-semibold text-[#111C16]">
                            &ldquo;Ẩn giá vốn và số tiền&rdquo;
                          </strong>{" "}
                          ở trên hoặc chuyển về{" "}
                          <strong className="font-semibold text-[#111C16]">Chế độ cơ bản</strong>{" "}
                          bất kỳ lúc nào.
                        </span>
                      </li>
                    </ul>

                    <div className="pt-0.5">
                      <Link
                        to="/privacy#ai-transparency"
                        className="text-xs font-semibold text-[#0F7B4F] hover:underline inline-flex items-center gap-1"
                      >
                        Xem chi tiết trong Chính sách bảo mật →
                      </Link>
                    </div>
                  </div>
                </div>
              </section>

              {!isStaff && copilot && (
                <StoreRulesPanel
                  embedded={true}
                  defaultBudgetVnd={store?.default_budget_vnd || 6_000_000}
                  defaultHorizonDays={store?.default_horizon_days || 7}
                  memories={copilot.memories}
                  memoriesLoading={copilot.memoriesLoading}
                  activeMemoryCount={copilot.memories.filter((m) => m.is_active).length}
                  onCreateMemory={async (category: StoreMemoryCategory, content: string) => {
                    try {
                      await copilot.createMemory(category, content);
                      notify.success(
                        "Đã lưu quy tắc cửa hàng",
                        "Trợ lý AI sẽ áp dụng quy tắc này khi tư vấn."
                      );
                    } catch (err) {
                      const detail =
                        err instanceof ApiError ? err.detail : "Chưa thể lưu quy tắc cửa hàng.";
                      notify.error("Chưa lưu được quy tắc", detail);
                      throw err;
                    }
                  }}
                  onUpdateMemory={async (memoryId, patch) => {
                    try {
                      await copilot.updateMemory(memoryId, patch);
                    } catch (err) {
                      const detail =
                        err instanceof ApiError ? err.detail : "Chưa thể cập nhật quy tắc.";
                      notify.error("Chưa cập nhật được", detail);
                      throw err;
                    }
                  }}
                  onDeleteMemory={async (memoryId) => {
                    try {
                      await copilot.deleteMemory(memoryId);
                      notify.info("Đã xóa quy tắc cửa hàng", undefined, {
                        dedupeKey: `del-mem-${memoryId}`,
                      });
                    } catch (err) {
                      const detail =
                        err instanceof ApiError ? err.detail : "Chưa thể xóa quy tắc này.";
                      notify.error("Chưa xóa được", detail);
                      throw err;
                    }
                  }}
                />
              )}

              <AiUsageAndAuditPanel aiMaskCost={aiMaskCost} />
            </div>
          )}
        </div>
      </div>

      {/* Explicit Privacy Consent Modal for Cloud AI / Unmasking Financials */}
      <ConfirmModal
        open={pendingAiConsent !== null}
        tone={pendingAiConsent === "disable_mask" ? "warning" : "primary"}
        title={
          pendingAiConsent === "enable_cloud"
            ? "Bật Trợ lý AI thông minh?"
            : "Tắt chế độ ẩn giá vốn?"
        }
        description={
          pendingAiConsent === "enable_cloud"
            ? aiMaskCost
              ? "Trợ lý AI sẽ đọc tên mặt hàng, số lượng và số ngày tồn kho để tư vấn tự nhiên hơn. Giá vốn, giá bán và số tiền vẫn đang được ẩn tự động."
              : "Trợ lý AI sẽ đọc câu hỏi cùng số liệu bán hàng, giá vốn và giá bán để phân tích chi tiết và hỗ trợ lên đơn chính xác hơn."
            : "Khi tắt ẩn giá vốn, Trợ lý AI có thể đọc giá nhập, giá bán và doanh thu của cửa hàng để phân tích và tư vấn đầy đủ hơn."
        }
        note={
          pendingAiConsent === "enable_cloud"
            ? "Bạn có thể chuyển về Chế độ cơ bản bất cứ lúc nào. Lượt hỏi vẫn tính chung vào hạn mức của cửa hàng."
            : "Bạn có thể bật lại chế độ ẩn giá vốn bất cứ lúc nào nếu muốn bảo mật riêng giá nhập và biên lãi."
        }
        confirmLabel={
          pendingAiConsent === "enable_cloud" ? "Xác nhận bật" : "Xác nhận tắt ẩn giá"
        }
        cancelLabel="Giữ nguyên như cũ"
        loadingLabel="Đang lưu..."
        loading={patchStoreMutation.isPending}
        onConfirm={() => {
          if (pendingAiConsent === "enable_cloud") {
            void applyAiSetting("ai_cloud_enabled", true);
          } else if (pendingAiConsent === "disable_mask") {
            void applyAiSetting("ai_mask_cost", false);
          }
        }}
        onCancel={() => {
          if (!patchStoreMutation.isPending) {
            setPendingAiConsent(null);
          }
        }}
      />

      {/* Refund Request Modal */}
      <RefundRequestModal
        open={refundModalTx !== null}
        tx={refundModalTx}
        onClose={() => setRefundModalTx(null)}
      />
    </div>
  );
}
