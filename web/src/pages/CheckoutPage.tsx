import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  CalendarClock,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Crown,
  Loader2,
  QrCode,
  RefreshCw,
  Send,
  ShieldCheck,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { SkeletonBar } from "../components/PageSkeleton";
import {
  ApiError,
  apiRequest,
  formatVnd,
  type PaymentOrderDetailOut,
  type PaymentOrderOut,
  type PricingPlanOut,
  type PricingResponse,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import {
  clearPreferredPlan,
  getPreferredPlan,
  parsePlanCode,
  setPreferredPlan,
  type PaidPlanCode,
} from "../lib/planIntent";

interface CreateOrderPayload {
  plan_code: PaidPlanCode;
  force_new?: boolean;
}

interface MarkTransferredPayload {
  orderCode: string;
  note?: string;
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

function formatPlanLabel(planCode: string | null | undefined): string {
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

function computeRemainingSeconds(expiresAt: string | null | undefined, nowMs: number): number {
  if (!expiresAt) {
    return 0;
  }
  const targetMs = Date.parse(expiresAt);
  if (!Number.isFinite(targetMs)) {
    return 0;
  }
  return Math.max(0, Math.floor((targetMs - nowMs) / 1000));
}

function formatCountdown(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function normalizeCheckoutFeatureCopy(line: string): string {
  return line
    .replace(/cho\s+1\s+chi\s+nhánh\s+KiotViet/gi, "cho 1 cửa hàng (KiotViet hoặc Excel / CSV)")
    .replace(/Đồng bộ dữ liệu KiotViet tự động mỗi đêm/gi, "Hỗ trợ đồng bộ KiotViet tự động & nhập tệp Excel / CSV")
    .replace(/Hỗ trợ thiết lập kết nối KiotViet ban đầu/gi, "Hỗ trợ thiết lập dữ liệu cửa hàng ban đầu");
}

function getOrderTypeSummary(order: PaymentOrderOut): {
  badge: string;
  explanation: string;
} {
  if (order.order_type === "upgrade_to_yearly") {
    return {
      badge: "Nâng cấp Gói năm · +365 ngày cộng dồn",
      explanation:
        "Giữ nguyên toàn bộ số ngày còn lại của Gói tháng hiện tại và cộng dồn thêm +365 ngày sử dụng.",
    };
  }
  if (order.order_type === "renewal") {
    return {
      badge: `Gia hạn gói · +${order.period_days} ngày`,
      explanation: `Thời hạn sử dụng sẽ được cộng thêm ${order.period_days} ngày ngay sau khi giao dịch được xác nhận.`,
    };
  }
  return {
    badge: `Kích hoạt gói · ${order.period_days} ngày`,
    explanation: `Cửa hàng sẽ có trọn vẹn ${order.period_days} ngày sử dụng đầy đủ tính năng ngay sau khi thanh toán.`,
  };
}

export function CheckoutPage() {
  const { user, store, subscription, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const isOwner = (user?.role || "owner").toLowerCase() === "owner";
  const isActiveVip =
    subscription?.status === "active" && subscription?.plan_code === "vip";
  const isActiveYearly =
    subscription?.status === "active" && subscription?.plan_code === "starter_yearly";

  const orderParam = (searchParams.get("order") || "").trim().toUpperCase();
  const planParam = parsePlanCode(searchParams.get("plan"));

  const [selectedPlan, setSelectedPlan] = useState<PaidPlanCode>(() => {
    if (isActiveYearly) {
      return "starter_yearly";
    }
    return planParam ?? getPreferredPlan() ?? "starter_monthly";
  });

  const effectivePlan: PaidPlanCode = isActiveYearly ? "starter_yearly" : selectedPlan;

  const [activeOrderCode, setActiveOrderCode] = useState<string | null>(() =>
    orderParam ? orderParam : null
  );
  const [createdOrder, setCreatedOrder] = useState<PaymentOrderOut | null>(null);
  const [transferNote, setTransferNote] = useState("");
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [showExpiredManualForm, setShowExpiredManualForm] = useState(false);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const latestDesiredPlanRef = useRef<PaidPlanCode>(effectivePlan);
  const handledPaidOrderRef = useRef<string | null>(null);
  const expiredRefetchedOrderRef = useRef<string | null>(null);
  const prevOrderParamRef = useRef<string>(orderParam);

  latestDesiredPlanRef.current = effectivePlan;

  // Enforce starter_yearly if subscription resolves to active starter_yearly
  useEffect(() => {
    if (isActiveYearly && selectedPlan !== "starter_yearly") {
      setSelectedPlan("starter_yearly");
      setPreferredPlan("starter_yearly");
    }
  }, [isActiveYearly, selectedPlan]);

  // Sync URL ?order= changes (e.g., navigating from Settings active orders banner)
  useEffect(() => {
    if (orderParam && orderParam !== prevOrderParamRef.current) {
      setActiveOrderCode(orderParam);
      setCreatedOrder(null);
      setShowExpiredManualForm(false);
    }
    prevOrderParamRef.current = orderParam;
  }, [orderParam]);

  const pricingQuery = useQuery<PricingResponse>({
    queryKey: ["pricing"],
    queryFn: () => apiRequest<PricingResponse>("/api/v1/pricing", { method: "GET" }),
    enabled: isOwner && !isActiveVip,
    staleTime: 5 * 60 * 1000,
  });

  const createOrderMutation = useMutation<PaymentOrderOut, ApiError, CreateOrderPayload>({
    mutationFn: (payload) =>
      apiRequest<PaymentOrderOut>("/api/v1/billing/orders", {
        method: "POST",
        json: {
          plan_code: payload.plan_code,
          force_new: Boolean(payload.force_new),
        },
      }),
    onSuccess: (data, variables) => {
      if (!variables.force_new && variables.plan_code !== latestDesiredPlanRef.current) {
        return;
      }
      setCreatedOrder(data);
      setActiveOrderCode(data.order_code);
      setNowMs(Date.now());
      setShowExpiredManualForm(false);
      setTransferNote(data.customer_note ?? "");
      void queryClient.invalidateQueries({ queryKey: ["billing-orders"] });
      void queryClient.invalidateQueries({ queryKey: ["billing-order", data.order_code] });
    },
  });

  const cancelOrderMutation = useMutation<PaymentOrderOut, ApiError, string>({
    mutationFn: (orderCode) =>
      apiRequest<PaymentOrderOut>(
        `/api/v1/billing/orders/${encodeURIComponent(orderCode)}/cancel`,
        { method: "POST" }
      ),
    onSuccess: (data) => {
      setCreatedOrder(null);
      setActiveOrderCode(null);
      setShowExpiredManualForm(false);
      setTransferNote("");
      setSearchParams({ plan: effectivePlan }, { replace: true });
      void queryClient.invalidateQueries({ queryKey: ["billing-orders"] });
      void queryClient.invalidateQueries({ queryKey: ["billing-order", data.order_code] });
      notify.success("Đã hủy đơn chờ thanh toán", "Bạn có thể chọn lại gói phù hợp và tạo mã mới.");
    },
    onError: (err) => {
      notify.error("Không thể hủy đơn thanh toán", err.detail || "Vui lòng thử lại sau.");
    },
  });

  // Live order detail + 5-second auto-polling
  const orderDetailQuery = useQuery<PaymentOrderDetailOut, ApiError>({
    queryKey: ["billing-order", activeOrderCode],
    queryFn: () =>
      apiRequest<PaymentOrderDetailOut>(
        `/api/v1/billing/orders/${encodeURIComponent(activeOrderCode!)}`,
        { method: "GET" }
      ),
    enabled: Boolean(activeOrderCode) && isOwner && !isActiveVip,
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
      if (status === "pending" || status === "awaiting_review") {
        return 5000;
      }
      return false;
    },
  });

  const displayOrder: PaymentOrderOut | PaymentOrderDetailOut | null = useMemo(() => {
    if (orderDetailQuery.data && orderDetailQuery.data.order_code === activeOrderCode) {
      return orderDetailQuery.data;
    }
    if (createdOrder && createdOrder.order_code === activeOrderCode) {
      return createdOrder;
    }
    return null;
  }, [orderDetailQuery.data, createdOrder, activeOrderCode]);

  // When resuming via ?order=RP..., sync left-column selection to the resumed order's plan
  useEffect(() => {
    if (!orderParam || !orderDetailQuery.data) {
      return;
    }
    const resumedPlan = parsePlanCode(orderDetailQuery.data.plan_code);
    if (resumedPlan && !isActiveYearly && resumedPlan !== selectedPlan) {
      setSelectedPlan(resumedPlan);
    }
  }, [orderParam, orderDetailQuery.data, isActiveYearly, selectedPlan]);

  // Redirect immediately when polled order transitions to "paid"
  useEffect(() => {
    if (!displayOrder || displayOrder.status !== "paid") {
      return;
    }
    if (handledPaidOrderRef.current === displayOrder.order_code) {
      return;
    }
    handledPaidOrderRef.current = displayOrder.order_code;
    clearPreferredPlan();
    void (async () => {
      await Promise.allSettled([
        refreshMe(),
        queryClient.invalidateQueries({ queryKey: ["subscription-detail"] }),
        queryClient.invalidateQueries({ queryKey: ["subscription-payments"] }),
        queryClient.invalidateQueries({ queryKey: ["billing-orders"] }),
      ]);
      navigate(`/app/payment/result?order=${encodeURIComponent(displayOrder.order_code)}`, {
        replace: true,
      });
    })();
  }, [displayOrder, navigate, queryClient, refreshMe]);

  // 1-second live countdown derived from expires_at
  useEffect(() => {
    if (!displayOrder || displayOrder.status !== "pending") {
      return;
    }
    setNowMs(Date.now());
    const intervalId = window.setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => window.clearInterval(intervalId);
  }, [displayOrder?.order_code, displayOrder?.status, displayOrder?.expires_at]);

  const remainingSeconds = useMemo(() => {
    if (!displayOrder) {
      return 0;
    }
    return computeRemainingSeconds(displayOrder.expires_at, nowMs);
  }, [displayOrder, nowMs]);

  // Refetch once when local countdown reaches 0 to sync final backend state
  useEffect(() => {
    if (
      !displayOrder ||
      displayOrder.status !== "pending" ||
      remainingSeconds > 0 ||
      expiredRefetchedOrderRef.current === displayOrder.order_code
    ) {
      return;
    }
    expiredRefetchedOrderRef.current = displayOrder.order_code;
    void orderDetailQuery.refetch();
  }, [displayOrder, remainingSeconds, orderDetailQuery.refetch]);

  const markTransferredMutation = useMutation<PaymentOrderOut, ApiError, MarkTransferredPayload>({
    mutationFn: ({ orderCode, note }) =>
      apiRequest<PaymentOrderOut>(
        `/api/v1/billing/orders/${encodeURIComponent(orderCode)}/mark-transferred`,
        {
          method: "POST",
          json: note ? { note } : {},
        }
      ),
    onSuccess: (data) => {
      setCreatedOrder(data);
      void queryClient.invalidateQueries({ queryKey: ["billing-order", data.order_code] });
      void queryClient.invalidateQueries({ queryKey: ["billing-orders"] });
      void queryClient.invalidateQueries({ queryKey: ["subscription-detail"] });
      void refreshMe();
      navigate(`/app/payment/result?order=${encodeURIComponent(data.order_code)}`, {
        replace: true,
      });
    },
    onError: (err) => {
      notify.error(
        "Chưa ghi nhận được thông báo chuyển khoản",
        err.detail || "Vui lòng thử lại sau ít giây."
      );
    },
  });

  const handleSelectPlan = useCallback(
    (nextPlan: PaidPlanCode) => {
      if (isActiveYearly && nextPlan === "starter_monthly") {
        return;
      }
      if (createOrderMutation.isPending || cancelOrderMutation.isPending) {
        return;
      }
      setSelectedPlan(nextPlan);
      setPreferredPlan(nextPlan);
      latestDesiredPlanRef.current = nextPlan;
      if (displayOrder && displayOrder.plan_code !== nextPlan) {
        setActiveOrderCode(null);
        setCreatedOrder(null);
        setShowExpiredManualForm(false);
        setSearchParams({ plan: nextPlan }, { replace: true });
      } else if (!activeOrderCode) {
        setSearchParams({ plan: nextPlan }, { replace: true });
      }
    },
    [
      isActiveYearly,
      createOrderMutation.isPending,
      cancelOrderMutation.isPending,
      displayOrder,
      activeOrderCode,
      setSearchParams,
    ]
  );

  const handleForceNewOrder = useCallback(() => {
    if (createOrderMutation.isPending) {
      return;
    }
    latestDesiredPlanRef.current = effectivePlan;
    setSearchParams({ plan: effectivePlan }, { replace: true });
    createOrderMutation.mutate({ plan_code: effectivePlan, force_new: true });
  }, [createOrderMutation, effectivePlan, setSearchParams]);

  const handleCopy = useCallback(
    async (field: string, value: string, label: string) => {
      try {
        await navigator.clipboard.writeText(value);
        setCopiedField(field);
        notify.success(`Đã sao chép ${label}`, value, {
          dedupeKey: `checkout-copy-${field}`,
          durationMs: 2500,
        });
        window.setTimeout(() => {
          setCopiedField((prev) => (prev === field ? null : prev));
        }, 2000);
      } catch {
        notify.warning(
          "Không tự động sao chép được",
          "Vui lòng bôi đen và sao chép thủ công thông tin trên màn hình."
        );
      }
    },
    [notify]
  );

  const handleMarkTransferred = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!displayOrder || markTransferredMutation.isPending) {
      return;
    }
    const cleaned = transferNote.trim();
    markTransferredMutation.mutate({
      orderCode: displayOrder.order_code,
      ...(cleaned ? { note: cleaned } : {}),
    });
  };

  // Owner-only guard
  if (!isOwner) {
    return (
      <div className="max-w-[760px] mx-auto space-y-5">
        <Link
          to="/app/settings?section=billing"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
        >
          <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Quay lại Gói cước & thanh toán</span>
        </Link>

        <AlertBanner
          tone="warning"
          title="Chỉ Chủ cửa hàng mới có quyền thanh toán gói dịch vụ"
          description="Tài khoản nhân viên không thể mua mới, nâng cấp hoặc gia hạn gói dịch vụ. Vui lòng liên hệ Chủ cửa hàng để thực hiện thanh toán."
          action={
            <Link
              to="/app"
              className="min-h-[40px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center transition-colors"
            >
              Về Dự báo
            </Link>
          }
        />
      </div>
    );
  }

  // Active VIP higher-tier guard
  if (isActiveVip) {
    return (
      <div className="max-w-[760px] mx-auto space-y-5">
        <Link
          to="/app/settings?section=billing"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
        >
          <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          <span>Quay lại Gói cước & thanh toán</span>
        </Link>

        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 sm:p-8 space-y-5">
          <div className="flex items-start gap-3.5">
            <span className="w-11 h-11 rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] inline-flex items-center justify-center shrink-0">
              <Crown className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-1.5 min-w-0">
              <h1 className="text-xl font-semibold text-[#111C16] tracking-[-0.01em]">
                Cửa hàng đang sử dụng Gói VIP
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                {subscription?.is_lifetime
                  ? "Cửa hàng của bạn đang dùng gói VIP không giới hạn thời hạn nên không cần thanh toán hoặc gia hạn tự phục vụ."
                  : `Gói VIP của cửa hàng vẫn đang hoạt động${
                      subscription?.current_period_end
                        ? ` đến ngày ${formatDateVn(subscription.current_period_end)}`
                        : ""
                    }. Bạn không cần thanh toán tự phục vụ trong khi gói VIP còn hiệu lực.`}
              </p>
            </div>
          </div>

          <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
            <div>
              <p className="text-xs text-[#6E7B73]">Cửa hàng</p>
              <p className="font-semibold text-[#111C16] mt-0.5">{store?.name || "—"}</p>
            </div>
            <div>
              <p className="text-xs text-[#6E7B73]">Thời hạn VIP</p>
              <p className="font-semibold text-[#0F7B4F] mt-0.5 tnum">
                {subscription?.is_lifetime
                  ? "Vĩnh viễn"
                  : formatDateVn(subscription?.current_period_end)}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <Link
              to="/app/settings?section=billing"
              className="min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors"
            >
              <span>Xem thông tin gói cước</span>
              <ArrowRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            </Link>
            <Link
              to="/app"
              className="min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-sm font-medium inline-flex items-center transition-colors"
            >
              Quay lại cửa hàng
            </Link>
          </div>
        </section>
      </div>
    );
  }

  const plans: PricingPlanOut[] = (pricingQuery.data?.plans ?? []).filter(
    (p) => p.plan_code === "starter_monthly" || p.plan_code === "starter_yearly"
  );
  const monthlyPlan = plans.find((p) => p.plan_code === "starter_monthly");

  const isOrderPaid = displayOrder?.status === "paid";
  const isOrderExpired =
    displayOrder !== null &&
    (displayOrder.status === "expired" ||
      (displayOrder.status === "pending" && remainingSeconds <= 0));
  const isOrderTerminalNonPaid =
    displayOrder !== null &&
    (isOrderExpired ||
      displayOrder.status === "cancelled" ||
      displayOrder.status === "rejected" ||
      displayOrder.status === "underpaid");
  const isAwaitingReview = displayOrder?.status === "awaiting_review";
  const isPollingLive =
    displayOrder !== null &&
    ((displayOrder.status === "pending" && !isOrderExpired) ||
      displayOrder.status === "awaiting_review");

  const isLoadingOrder =
    createOrderMutation.isPending ||
    (Boolean(activeOrderCode) && !displayOrder && orderDetailQuery.isLoading);

  const orderFetchError =
    !displayOrder && orderDetailQuery.isError ? orderDetailQuery.error : null;

  const orderTypeSummary = displayOrder ? getOrderTypeSummary(displayOrder) : null;

  const currentExpiryIso =
    subscription?.status === "active"
      ? subscription.current_period_end
      : subscription?.status === "trialing"
        ? subscription.trial_ends_at
        : subscription?.current_period_end ?? subscription?.trial_ends_at;

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div className="space-y-1.5">
          <Link
            to="/app/settings?section=billing"
            className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors"
          >
            <ArrowLeft className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            <span>Gói dịch vụ</span>
          </Link>
          <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.02em] text-[#111C16] leading-tight">
            Thanh toán gói dịch vụ
          </h1>
          <p className="text-sm text-[#526058]">
            {store?.name ? `Cửa hàng ${store.name} · ` : ""}
            Chuyển khoản VietQR theo mã đơn riêng — tự động kích hoạt và không tự động thu phí.
          </p>
        </div>

        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#0F7B4F] bg-[#EBF4EF] border border-[#C6DFD2] rounded-[8px] px-3 py-1.5 self-start sm:self-auto">
          <ShieldCheck className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
          <span>Không lưu thẻ · Không tự động gia hạn</span>
        </span>
      </div>

      {/* Main Two-Column Responsive Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)] gap-6 items-start">
        {/* LEFT COLUMN: Plan Selection & Projected Period Summary */}
        <div className="space-y-4">
          <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
            <div className="space-y-0.5">
              <h2 className="text-base font-semibold text-[#111C16]">1. Chọn gói dịch vụ</h2>
              <p className="text-xs sm:text-sm text-[#526058]">
                Mỗi gói bao gồm đầy đủ tính năng dự báo bán hàng, gợi ý nhập hàng theo vốn và Trợ
                lý AI cho 1 cửa hàng (KiotViet hoặc Excel / CSV).
              </p>
            </div>

            {pricingQuery.isLoading ? (
              <div className="space-y-3" aria-busy="true" aria-label="Đang tải danh sách gói">
                <div className="rounded-[12px] border border-[#E3E7E4] p-4 space-y-2.5">
                  <SkeletonBar className="h-4 w-28" />
                  <SkeletonBar className="h-7 w-40" />
                  <SkeletonBar className="h-3.5 w-3/4" />
                </div>
                <div className="rounded-[12px] border border-[#E3E7E4] p-4 space-y-2.5">
                  <SkeletonBar className="h-4 w-28" />
                  <SkeletonBar className="h-7 w-40" />
                  <SkeletonBar className="h-3.5 w-3/4" />
                </div>
              </div>
            ) : pricingQuery.isError ? (
              <AlertBanner
                tone="error"
                title="Chưa tải được bảng giá"
                description="Không thể tải thông tin gói dịch vụ lúc này. Vui lòng thử lại."
                action={
                  <button
                    type="button"
                    onClick={() => void pricingQuery.refetch()}
                    className="min-h-[38px] px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                  >
                    Thử lại
                  </button>
                }
              />
            ) : (
              <div className="space-y-3" role="radiogroup" aria-label="Chọn gói dịch vụ">
                {plans.map((plan) => {
                  const code: PaidPlanCode =
                    plan.plan_code === "starter_yearly" ? "starter_yearly" : "starter_monthly";
                  const isSelected = effectivePlan === code;
                  const isMonthlyBlockedByYearly = isActiveYearly && code === "starter_monthly";
                  const yearlySavingsVnd =
                    code === "starter_yearly" && monthlyPlan
                      ? Math.max(0, monthlyPlan.price_vnd * 12 - plan.price_vnd)
                      : 0;

                  return (
                    <button
                      key={plan.plan_code}
                      type="button"
                      role="radio"
                      aria-checked={isSelected}
                      disabled={isMonthlyBlockedByYearly || createOrderMutation.isPending}
                      onClick={() => handleSelectPlan(code)}
                      className={`w-full text-left rounded-[12px] border p-4 sm:p-5 transition-colors ${
                        isMonthlyBlockedByYearly
                          ? "border-[#E3E7E4] bg-[#F6F7F6] opacity-70 cursor-not-allowed"
                          : isSelected
                            ? "border-[#0F7B4F] bg-[#EBF4EF]/70 ring-1 ring-[#0F7B4F]/20 cursor-pointer"
                            : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] cursor-pointer"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-start gap-3 min-w-0">
                          <span
                            className={`w-5 h-5 rounded-full border-2 inline-flex items-center justify-center shrink-0 mt-0.5 ${
                              isSelected
                                ? "border-[#0F7B4F]"
                                : "border-[#C5CEC8]"
                            }`}
                          >
                            {isSelected && (
                              <span className="w-2.5 h-2.5 rounded-full bg-[#0F7B4F]" />
                            )}
                          </span>
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-[15px] font-semibold text-[#111C16]">
                                {plan.name}
                              </span>
                              {plan.savings_pct > 0 && (
                                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-[6px] bg-[#0F7B4F] text-[#FFFFFF] tnum">
                                  Tiết kiệm {plan.savings_pct}%
                                </span>
                              )}
                            </div>
                            <p className="text-xl font-semibold text-[#0F7B4F] tnum leading-snug">
                              {formatVnd(plan.price_vnd)}
                              <span className="text-xs font-normal text-[#526058]">
                                {" "}
                                / {plan.billing_cycle === "yearly" ? "năm (365 ngày)" : "tháng (30 ngày)"}
                              </span>
                            </p>
                            {yearlySavingsVnd > 0 && (
                              <p className="text-xs text-[#0F7B4F] font-medium tnum">
                                Tiết kiệm {formatVnd(yearlySavingsVnd)} so với gia hạn từng tháng
                              </p>
                            )}
                          </div>
                        </div>
                      </div>

                      {isMonthlyBlockedByYearly ? (
                        <p className="mt-3 pt-3 border-t border-[#E3E7E4] text-xs text-[#9A4A0B] leading-relaxed">
                          Bạn đang dùng Gói năm còn hạn — chỉ áp dụng gia hạn Gói năm trong chu kỳ
                          hiện tại.
                        </p>
                      ) : plan.features.length > 0 ? (
                        <ul className="mt-3 pt-3 border-t border-[#E3E7E4]/80 space-y-1.5">
                          {plan.features
                            .filter((feat) => !(yearlySavingsVnd > 0 && /tiết kiệm/i.test(feat)))
                            .slice(0, 4)
                            .map((feat) => (
                            <li
                              key={feat}
                              className="flex items-start gap-2 text-xs text-[#526058]"
                            >
                              <Check
                                className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0 mt-0.5"
                                strokeWidth={1.9}
                                aria-hidden="true"
                              />
                              <span>{normalizeCheckoutFeatureCopy(feat)}</span>
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          {/* Order Summary & Projected Expiry */}
          <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[#111C16]">Tóm tắt thời hạn sử dụng</h2>
              {orderTypeSummary && (
                <span className="text-[11px] font-semibold px-2.5 py-1 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F]">
                  {orderTypeSummary.badge}
                </span>
              )}
            </div>

            {displayOrder?.order_type === "upgrade_to_yearly" && (
              <div className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-3.5 py-3 text-xs sm:text-[13px] text-[#1F3A2C] leading-relaxed">
                <strong className="font-semibold text-[#0F7B4F]">
                  Cộng dồn +365 ngày khi nâng cấp:
                </strong>{" "}
                Toàn bộ số ngày còn lại của Gói tháng hiện tại được giữ nguyên và cộng nối tiếp thêm
                365 ngày sử dụng.
              </div>
            )}

            <dl className="space-y-2.5 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Gói hiện tại</dt>
                <dd className="font-medium text-[#111C16] text-right">
                  {formatPlanLabel(subscription?.plan_code)}
                  {currentExpiryIso && subscription?.status !== "pending_activation"
                    ? ` (đến ${formatDateVn(currentExpiryIso)})`
                    : ""}
                </dd>
              </div>

              <div className="flex items-center justify-between gap-3">
                <dt className="text-[#526058]">Gói đang chọn</dt>
                <dd className="font-semibold text-[#111C16] text-right">
                  {displayOrder?.plan_name || formatPlanLabel(effectivePlan)}
                </dd>
              </div>

              {displayOrder?.projected_period_end && (
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#526058] inline-flex items-center gap-1.5">
                    <CalendarClock className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.6} aria-hidden="true" />
                    <span>Hạn sử dụng dự kiến</span>
                  </dt>
                  <dd className="font-semibold text-[#0F7B4F] tnum text-right">
                    {formatDateVn(displayOrder.projected_period_end)}
                  </dd>
                </div>
              )}

              <div className="pt-3 border-t border-[#E3E7E4] flex items-center justify-between gap-3">
                <dt className="font-semibold text-[#111C16]">Tổng thanh toán</dt>
                <dd className="text-lg font-semibold text-[#0F7B4F] tnum">
                  {displayOrder
                    ? formatVnd(displayOrder.amount_vnd)
                    : plans.find((p) => p.plan_code === effectivePlan)
                      ? formatVnd(plans.find((p) => p.plan_code === effectivePlan)!.price_vnd)
                      : "—"}
                </dd>
              </div>
            </dl>

            {orderTypeSummary && displayOrder?.order_type !== "upgrade_to_yearly" && (
              <p className="text-xs text-[#6E7B73] leading-relaxed">
                {orderTypeSummary.explanation}
              </p>
            )}
          </section>
        </div>

        {/* RIGHT COLUMN: Dynamic VietQR Payment Order Card */}
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-[#E3E7E4]">
            <div className="space-y-0.5">
              <div className="flex items-center gap-2">
                <QrCode className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                <h2 className="text-base font-semibold text-[#111C16]">
                  2. Quét mã VietQR để thanh toán
                </h2>
              </div>
              {displayOrder && (
                <p className="text-xs text-[#526058] tnum">
                  Mã đơn: <strong className="font-semibold text-[#111C16]">{displayOrder.order_code}</strong>
                </p>
              )}
            </div>

            {displayOrder && (
              <div>
                {isOrderPaid ? (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F] text-xs font-semibold">
                    <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    <span>Đã thanh toán</span>
                  </span>
                ) : displayOrder.status === "pending" && !isOrderExpired ? (
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border text-xs font-semibold tnum ${
                      remainingSeconds <= 300
                        ? "bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B]"
                        : "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                    }`}
                  >
                    <Clock className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    <span>Còn {formatCountdown(remainingSeconds)}</span>
                  </span>
                ) : isAwaitingReview ? (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B] text-xs font-semibold">
                    <Clock className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    <span>Đang chờ đối soát</span>
                  </span>
                ) : isOrderExpired ? (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border bg-[#FEF2F2] border-[#FECACA] text-[#C0362C] text-xs font-semibold">
                    <span>Đã hết hạn</span>
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] border bg-[#FEF2F2] border-[#FECACA] text-[#C0362C] text-xs font-semibold">
                    <span>
                      {displayOrder.status === "underpaid"
                        ? "Thiếu số tiền"
                        : displayOrder.status === "rejected"
                          ? "Bị từ chối"
                          : "Đã hủy"}
                    </span>
                  </span>
                )}
              </div>
            )}
          </div>

          {/* Loading state while creating or fetching order */}
          {isLoadingOrder ? (
            <div className="space-y-4 py-2" aria-busy="true" aria-label="Đang tạo mã thanh toán VietQR">
              <div className="flex flex-col items-center gap-3 py-4">
                <SkeletonBar className="w-[180px] h-[180px] rounded-[12px]" />
                <SkeletonBar className="h-3.5 w-52" />
              </div>
              <div className="space-y-2.5">
                <SkeletonBar className="h-10 w-full rounded-[8px]" />
                <SkeletonBar className="h-10 w-full rounded-[8px]" />
                <SkeletonBar className="h-10 w-full rounded-[8px]" />
              </div>
            </div>
          ) : createOrderMutation.isError ? (
            <AlertBanner
              tone="error"
              title="Không tạo được mã thanh toán VietQR"
              description={createOrderMutation.error.detail}
              action={
                <button
                  type="button"
                  onClick={handleForceNewOrder}
                  className="min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                >
                  Thử lại
                </button>
              }
            />
          ) : orderFetchError ? (
            <AlertBanner
              tone="error"
              title="Không tìm thấy đơn thanh toán"
              description={
                orderFetchError.status === 404
                  ? "Đơn thanh toán này không tồn tại hoặc không thuộc cửa hàng của bạn."
                  : orderFetchError.detail
              }
              action={
                <button
                  type="button"
                  onClick={handleForceNewOrder}
                  className="min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                >
                  Tạo mã thanh toán mới
                </button>
              }
            />
          ) : displayOrder && isOrderPaid ? (
            <div className="rounded-[12px] bg-[#EBF4EF] border border-[#C6DFD2] p-5 flex items-center gap-3">
              <Loader2
                className="w-5 h-5 text-[#0F7B4F] animate-spin shrink-0"
                strokeWidth={2}
                aria-hidden="true"
              />
              <div className="space-y-0.5">
                <p className="text-sm font-semibold text-[#0F7B4F]">
                  Thanh toán đã được xác nhận!
                </p>
                <p className="text-xs sm:text-sm text-[#1F3A2C]">
                  Đang chuyển sang trang biên nhận thanh toán...
                </p>
              </div>
            </div>
          ) : displayOrder ? (
            <>
              {/* Live 5-second auto-polling indicator */}
              {isPollingLive && (
                <div className="rounded-[10px] bg-[#F6F8F7] border border-[#D7E1DC] px-3.5 py-2.5 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-xs sm:text-[13px] text-[#1F3A2C] min-w-0">
                    <Loader2
                      className="w-3.5 h-3.5 text-[#0F7B4F] animate-spin shrink-0"
                      strokeWidth={2}
                      aria-hidden="true"
                    />
                    <span>Hệ thống tự động kiểm tra giao dịch mỗi 5 giây</span>
                  </div>
                  <button
                    type="button"
                    disabled={orderDetailQuery.isFetching}
                    onClick={() => void orderDetailQuery.refetch()}
                    className="text-xs font-semibold text-[#0F7B4F] hover:underline inline-flex items-center gap-1 shrink-0 cursor-pointer disabled:opacity-60"
                  >
                    <RefreshCw
                      className={`w-3.5 h-3.5 ${orderDetailQuery.isFetching ? "animate-spin" : ""}`}
                      strokeWidth={1.8}
                      aria-hidden="true"
                    />
                    <span>Kiểm tra</span>
                  </button>
                </div>
              )}

              {/* Awaiting review banner */}
              {isAwaitingReview && (
                <AlertBanner
                  tone="warning"
                  title="Đã ghi nhận thông báo chuyển khoản — đang chờ đối soát"
                  description="Gói dịch vụ sẽ tự động kích hoạt ngay khi hệ thống hoặc quản trị viên xác nhận tiền đã vào tài khoản."
                  action={
                    <Link
                      to={`/app/payment/result?order=${encodeURIComponent(displayOrder.order_code)}`}
                      className="min-h-[36px] px-3 rounded-[8px] bg-[#FFFFFF] border border-[#EFE0C4] hover:bg-[#FFF8EA] text-[#9A4A0B] text-xs font-semibold inline-flex items-center whitespace-nowrap"
                    >
                      Xem kết quả
                    </Link>
                  }
                />
              )}

              {/* Terminal / Expired state inside Checkout */}
              {isOrderTerminalNonPaid ? (
                <div className="space-y-4">
                  <AlertBanner
                    tone={isOrderExpired ? "warning" : "error"}
                    title={
                      isOrderExpired
                        ? "Mã thanh toán đã hết hạn"
                        : displayOrder.status === "underpaid"
                          ? "Giao dịch chưa đủ số tiền yêu cầu"
                          : displayOrder.status === "rejected"
                            ? "Đơn thanh toán chưa được xác nhận"
                            : "Đơn thanh toán đã bị hủy"
                    }
                    description={
                      isOrderExpired
                        ? "Phiên VietQR có hiệu lực 30 phút đã kết thúc. Vui lòng tạo mã thanh toán mới để tiếp tục chuyển khoản."
                        : displayOrder.status === "underpaid"
                          ? "Hệ thống nhận được số tiền thấp hơn giá gói. Vui lòng không chuyển khoản bổ sung lẻ — hãy tạo đơn mới đúng số tiền hoặc liên hệ hỗ trợ để đối soát."
                          : displayOrder.status === "rejected"
                            ? displayOrder.reject_reason
                              ? `Lý do: ${displayOrder.reject_reason}`
                              : "Đơn thanh toán trước đó chưa được xác nhận. Bạn có thể tạo đơn thanh toán mới."
                            : "Đơn thanh toán này đã bị hủy. Vui lòng tạo mã thanh toán mới để tiếp tục."
                    }
                  />

                  <button
                    type="button"
                    disabled={createOrderMutation.isPending}
                    onClick={handleForceNewOrder}
                    className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                  >
                    {createOrderMutation.isPending ? (
                      <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                    ) : (
                      <RefreshCw className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                    )}
                    <span>Tạo mã thanh toán mới</span>
                  </button>

                  {isOrderExpired && (
                    <div className="pt-2 border-t border-[#E3E7E4]">
                      {!showExpiredManualForm ? (
                        <button
                          type="button"
                          onClick={() => setShowExpiredManualForm(true)}
                          className="text-xs font-medium text-[#526058] hover:text-[#0F7B4F] underline cursor-pointer"
                        >
                          Bạn đã chuyển khoản cho mã {displayOrder.order_code} trước khi hết hạn?
                        </button>
                      ) : (
                        <form onSubmit={handleMarkTransferred} className="space-y-3 pt-1">
                          <div className="space-y-1.5">
                            <label
                              htmlFor="checkout-expired-note"
                              className="block text-xs font-semibold text-[#111C16]"
                            >
                              Ghi chú chuyển khoản cho đơn {displayOrder.order_code} (không bắt buộc)
                            </label>
                            <input
                              id="checkout-expired-note"
                              type="text"
                              maxLength={500}
                              value={transferNote}
                              onChange={(e) => setTransferNote(e.target.value)}
                              placeholder="Ví dụ: Đã chuyển lúc 14:25 từ MB Bank"
                              className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73]"
                            />
                          </div>
                          <p className="text-xs text-[#6E7B73] leading-relaxed">
                            Hệ thống sẽ chuyển đơn sang trạng thái chờ đối soát và kiểm tra giao dịch
                            ngân hàng trước khi kích hoạt gói.
                          </p>
                          <button
                            type="submit"
                            disabled={markTransferredMutation.isPending}
                            className="w-full min-h-[44px] px-4 rounded-[10px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                          >
                            {markTransferredMutation.isPending ? (
                              <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                            ) : (
                              <Send className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                            )}
                            <span>Tôi đã chuyển khoản</span>
                          </button>
                        </form>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <>
                  {/* Active VietQR Block */}
                  <div className="rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] p-4 sm:p-5 space-y-4">
                    <div className="flex flex-col xl:flex-row xl:items-center gap-5">
                      {displayOrder.qr_svg_data_uri && (
                        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-3 flex flex-col items-center gap-2 shrink-0 self-center xl:self-auto">
                          <img
                            src={displayOrder.qr_svg_data_uri}
                            alt={`Mã VietQR cho đơn ${displayOrder.order_code}`}
                            width={180}
                            height={180}
                            className="w-[180px] h-[180px] rounded-[6px] block"
                          />
                          <span className="text-[11px] font-medium text-[#526058] text-center leading-tight max-w-[180px]">
                            Quét bằng ứng dụng ngân hàng bất kỳ (VietQR)
                          </span>
                        </div>
                      )}

                      <div className="flex-1 min-w-0 space-y-2.5 text-sm">
                        <div className="flex items-center gap-1.5 text-xs font-semibold text-[#111C16] pb-1">
                          <Building2
                            className="w-4 h-4 text-[#0F7B4F] shrink-0"
                            strokeWidth={1.6}
                            aria-hidden="true"
                          />
                          <span>Thông tin chuyển khoản</span>
                        </div>

                        <div className="flex items-start justify-between gap-3">
                          <span className="text-[#526058] shrink-0">Ngân hàng</span>
                          <span className="font-medium text-[#111C16] text-right">
                            {displayOrder.bank_name}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[#526058] shrink-0">Số tài khoản</span>
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="font-semibold text-[#111C16] tnum font-mono whitespace-nowrap select-all">
                              {displayOrder.account_no}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                void handleCopy("account_no", displayOrder.account_no, "số tài khoản")
                              }
                              className="min-h-[32px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-xs font-medium text-[#0F7B4F] inline-flex items-center gap-1 shrink-0 transition-colors cursor-pointer"
                            >
                              {copiedField === "account_no" ? (
                                <>
                                  <Check className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                                  <span>Đã chép</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                                  <span>Chép</span>
                                </>
                              )}
                            </button>
                          </div>
                        </div>

                        <div className="flex items-start justify-between gap-3">
                          <span className="text-[#526058] shrink-0">Chủ tài khoản</span>
                          <span className="font-medium text-[#111C16] text-right">
                            {displayOrder.account_name}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#E3E7E4]">
                          <span className="text-[#526058] shrink-0">Số tiền</span>
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="font-semibold text-[#0F7B4F] tnum whitespace-nowrap">
                              {formatVnd(displayOrder.amount_vnd)}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                void handleCopy(
                                  "amount",
                                  String(displayOrder.amount_vnd),
                                  "số tiền"
                                )
                              }
                              className="min-h-[32px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-xs font-medium text-[#0F7B4F] inline-flex items-center gap-1 shrink-0 transition-colors cursor-pointer"
                            >
                              {copiedField === "amount" ? (
                                <>
                                  <Check className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                                  <span>Đã chép</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                                  <span>Chép</span>
                                </>
                              )}
                            </button>
                          </div>
                        </div>

                        <div className="pt-2 border-t border-[#E3E7E4] space-y-1.5">
                          <span className="block text-xs text-[#526058]">Nội dung chuyển khoản</span>
                          <div className="rounded-[9px] bg-[#FFFFFF] border border-[#D4E6DC] px-3 py-2 flex items-center justify-between gap-2">
                            <span className="font-semibold text-[#0F7B4F] tnum font-mono text-[13px] whitespace-nowrap overflow-x-auto select-all">
                              {displayOrder.transfer_content}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                void handleCopy(
                                  "memo",
                                  displayOrder.transfer_content,
                                  "nội dung chuyển khoản"
                                )
                              }
                              className="min-h-[30px] px-2.5 rounded-[7px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1 shrink-0 transition-colors cursor-pointer"
                            >
                              {copiedField === "memo" ? (
                                <>
                                  <Check className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                                  <span>Đã chép</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                                  <span>Chép</span>
                                </>
                              )}
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>

                    <p className="text-xs text-[#526058] leading-relaxed pt-2 border-t border-[#E3E7E4]">
                      Giữ nguyên chính xác <strong className="font-semibold text-[#111C16]">số tiền</strong>{" "}
                      và <strong className="font-semibold text-[#111C16]">nội dung chuyển khoản</strong>{" "}
                      để hệ thống tự động đối soát và chuyển sang trang biên nhận ngay khi tiền vào
                      tài khoản.
                    </p>
                  </div>

                  {/* Manual Transfer Confirmation Fallback (only when pending) */}
                  {!isAwaitingReview && (
                    <form
                      onSubmit={handleMarkTransferred}
                      className="pt-4 border-t border-[#E3E7E4] space-y-3"
                    >
                      <div className="space-y-1">
                        <label
                          htmlFor="checkout-transfer-note"
                          className="block text-sm font-semibold text-[#111C16]"
                        >
                          Đã chuyển khoản nhưng chưa thấy tự động cập nhật?
                        </label>
                        <p className="text-xs text-[#6E7B73] leading-relaxed">
                          Gửi thông báo để hệ thống / quản trị viên ưu tiên đối soát giao dịch ngân
                          hàng. Gói dịch vụ sẽ được kích hoạt ngay sau khi xác minh thành công.
                        </p>
                      </div>

                      <input
                        id="checkout-transfer-note"
                        type="text"
                        maxLength={500}
                        value={transferNote}
                        onChange={(e) => setTransferNote(e.target.value)}
                        placeholder="Ghi chú chuyển khoản (không bắt buộc, ví dụ: Chuyển từ Vietcombank lúc 10:15)"
                        className="w-full min-h-[44px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73]"
                      />

                      {markTransferredMutation.isError && (
                        <AlertBanner
                          tone="error"
                          description={markTransferredMutation.error.detail}
                        />
                      )}

                      <button
                        type="submit"
                        disabled={markTransferredMutation.isPending}
                        className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                      >
                        {markTransferredMutation.isPending ? (
                          <Loader2 className="w-4 h-4 animate-spin" strokeWidth={2} aria-hidden="true" />
                        ) : (
                          <CheckCircle2 className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                        )}
                        <span>
                          {markTransferredMutation.isPending
                            ? "Đang gửi thông báo..."
                            : "Tôi đã chuyển khoản"}
                        </span>
                      </button>

                      <button
                        type="button"
                        disabled={cancelOrderMutation.isPending || markTransferredMutation.isPending}
                        onClick={() => cancelOrderMutation.mutate(displayOrder.order_code)}
                        className="w-full min-h-[40px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-60 text-[#526058] hover:text-[#C0362C] text-xs font-medium inline-flex items-center justify-center transition-colors cursor-pointer"
                      >
                        {cancelOrderMutation.isPending
                          ? "Đang hủy đơn..."
                          : "Hủy đơn & chọn gói khác"}
                      </button>
                    </form>
                  )}
                </>
              )}
            </>
          ) : (
            <div className="rounded-[12px] bg-[#F8FAF9] border border-[#E3E7E4] p-5 sm:p-6 space-y-4">
              <div className="space-y-1.5">
                <p className="text-sm font-semibold text-[#111C16]">
                  Xác nhận gói {formatPlanLabel(effectivePlan)} để lấy mã VietQR
                </p>
                <p className="text-xs sm:text-sm text-[#526058] leading-relaxed">
                  Mã QR chuyển khoản chỉ được tạo khi bạn sẵn sàng thanh toán và có hiệu lực trong
                  30 phút để hệ thống tự động đối soát chính xác.
                </p>
              </div>
              <button
                type="button"
                disabled={createOrderMutation.isPending}
                onClick={() => {
                  latestDesiredPlanRef.current = effectivePlan;
                  setSearchParams({ plan: effectivePlan }, { replace: true });
                  createOrderMutation.mutate({ plan_code: effectivePlan, force_new: false });
                }}
                className="w-full min-h-[46px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
              >
                <QrCode className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span>Tạo mã thanh toán VietQR</span>
              </button>
            </div>
          )}
        </section>
      </div>

      {/* Compact Trust & Policy Footer */}
      <div className="pt-3 border-t border-[#E3E7E4] flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-xs text-[#526058]">
        <span>
          Thanh toán minh bạch, không tự động gia hạn ·{" "}
          <Link to="/refund-policy" className="font-semibold text-[#0F7B4F] hover:underline">
            Chính sách thanh toán &amp; hoàn tiền 14 ngày
          </Link>
        </span>
        <Link to="/help" className="font-semibold text-[#0F7B4F] hover:underline">
          Trung tâm trợ giúp
        </Link>
      </div>
    </div>
  );
}
