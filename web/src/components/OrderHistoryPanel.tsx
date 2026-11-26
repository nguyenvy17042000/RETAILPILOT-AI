import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronRight,
  ClipboardList,
  FileSpreadsheet,
  FileText,
  PackageCheck,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  ApiError,
  apiRequest,
  formatVnd,
  getAccessToken,
  triggerPaywall,
  type KiotVietSupplierOut,
  type OrderPushKiotVietResponse,
  type OrderReconcileKiotVietResponse,
  type PosSyncConfigOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import type { PurchaseOrderOut, SupplierGroupOut } from "../pages/OrdersPage";
import { AlertBanner } from "./AlertBanner";
import { ConfirmModal } from "./ConfirmModal";
import {
  DEFAULT_SUPPLIER_LABEL,
  SupplierSlipCard,
  type SupplierPushFeedback,
} from "./SupplierSlipCard";

export interface OrderHistoryPanelProps {
  onCreateNewOrder: () => void;
  initialExpandedOrderId?: number | null;
  onOrderDeleted?: (orderId: number) => void;
}

function canDeleteSavedOrder(order: PurchaseOrderOut): boolean {
  if ((order.status || "").toLowerCase() === "received") {
    return false;
  }
  const entries = Object.values(order.kiotviet_po_sync || {});
  return !entries.some((e) => e.status === "draft" || e.status === "completed");
}

function formatOrderCode(orderId: number): string {
  return `PO-${String(orderId).padStart(5, "0")}`;
}

function formatDateShortVn(iso: string | null | undefined): string {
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
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }).format(date);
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
      hour: "2-digit",
      minute: "2-digit",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour12: false,
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(date);
  } catch {
    return new Intl.DateTimeFormat("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour12: false,
    }).format(date);
  }
}

function parseContentDispositionFilename(
  headerValue: string | null,
  fallbackFilename: string
): string {
  if (!headerValue) {
    return fallbackFilename;
  }
  const utf8Match = headerValue.match(/filename\*\s*=\s*UTF-8''([^;\r\n]+)/i);
  if (utf8Match?.[1]) {
    try {
      const decoded = decodeURIComponent(utf8Match[1].trim());
      if (decoded) {
        return decoded;
      }
    } catch {
      // Fallback to standard filename parsing.
    }
  }
  const quotedMatch = headerValue.match(/filename\s*=\s*"([^"]+)"/i);
  if (quotedMatch?.[1]?.trim()) {
    return quotedMatch[1].trim();
  }
  const plainMatch = headerValue.match(/filename\s*=\s*([^;\r\n]+)/i);
  if (plainMatch?.[1]?.trim()) {
    return plainMatch[1].trim();
  }
  return fallbackFilename;
}

async function triggerBlobDownload(response: Response, fallbackFilename: string): Promise<void> {
  if (typeof URL.createObjectURL !== "function") {
    return;
  }
  const filename = parseContentDispositionFilename(
    response.headers.get("Content-Disposition"),
    fallbackFilename
  );
  const blob = await response.blob();
  const blobUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = blobUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => {
    URL.revokeObjectURL(blobUrl);
  }, 1000);
}

async function downloadOrderExport(
  orderId: number,
  kind: "kiotviet-excel" | "pdf",
  supplier?: string,
  isMultiSupplierZip = false
): Promise<void> {
  const headers = new Headers();
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const url =
    kind === "pdf"
      ? `/api/v1/orders/${orderId}/export/pdf`
      : `/api/v1/orders/${orderId}/export/kiotviet-excel${
          supplier ? `?supplier=${encodeURIComponent(supplier)}` : ""
        }`;
  const response = await fetch(url, {
    method: "GET",
    headers,
    credentials: "include",
  });
  if (response.status === 402) {
    triggerPaywall("Gói dịch vụ đã hết hạn. Vui lòng nâng cấp để tải tệp đơn nhập.");
    throw new ApiError(402, "Gói dịch vụ đã hết hạn.");
  }
  if (!response.ok) {
    throw new ApiError(response.status, "Chưa tải được tệp phiếu nhập. Vui lòng thử lại.");
  }
  const fallbackName =
    kind === "pdf"
      ? `phieu_nhap_PO_${orderId}.pdf`
      : !supplier && isMultiSupplierZip
        ? `kiotviet_phieu_nhap_PO_${orderId}.zip`
        : `kiotviet_phieu_nhap_PO_${orderId}.xlsx`;
  await triggerBlobDownload(response, fallbackName);
}

interface OrderStatusMeta {
  primaryLabel: string;
  primaryPillClass: string;
  secondaryLabel: string | null;
  secondaryPillClass: string;
  hasDraftPo: boolean;
  isReceived: boolean;
  needsKiotVietPushBanner: boolean;
}

function resolveOrderStatusMeta(
  order: PurchaseOrderOut,
  isKiotVietConnected: boolean
): OrderStatusMeta {
  const totalSuppliers = order.supplier_groups.length;
  const syncMap = order.kiotviet_po_sync || {};
  const entries = order.supplier_groups
    .map((g) => syncMap[g.supplier])
    .filter((entry): entry is NonNullable<typeof entry> => Boolean(entry));

  const completedCount = entries.filter((e) => e.status === "completed").length;
  const draftCount = entries.filter((e) => e.status === "draft").length;
  const cancelledCount = entries.filter((e) => e.status === "cancelled").length;
  const activeCount = completedCount + draftCount;
  const isReceived =
    (order.status || "").toLowerCase() === "received" ||
    Boolean(order.received_at) ||
    (totalSuppliers > 0 && completedCount === totalSuppliers);

  const greenPill = "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]";
  const amberPill = "bg-[#FEF3C7] text-[#92400E] border border-[#FDE68A]";
  const redPill = "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]";
  const neutralPill = "bg-[#F1F3F1] text-[#526058] border border-[#E3E7E4]";

  if (isReceived) {
    return {
      primaryLabel: "Đã nhập kho",
      primaryPillClass: greenPill,
      secondaryLabel:
        totalSuppliers > 0 && completedCount === totalSuppliers
          ? "Đã đồng bộ KiotViet"
          : null,
      secondaryPillClass: greenPill,
      hasDraftPo: false,
      isReceived: true,
      needsKiotVietPushBanner: false,
    };
  }
  if (entries.length > 0 && activeCount === 0 && cancelledCount === entries.length) {
    return {
      primaryLabel: "Đã chốt đơn",
      primaryPillClass: greenPill,
      secondaryLabel: "Phiếu KiotViet đã hủy",
      secondaryPillClass: redPill,
      hasDraftPo: false,
      isReceived: false,
      needsKiotVietPushBanner: false,
    };
  }
  if (activeCount > 0 && totalSuppliers > 1 && activeCount < totalSuppliers) {
    return {
      primaryLabel: "Đã chốt đơn",
      primaryPillClass: greenPill,
      secondaryLabel: `Đã tạo phiếu tạm (${activeCount}/${totalSuppliers} nhà cung cấp)`,
      secondaryPillClass: amberPill,
      hasDraftPo: draftCount > 0,
      isReceived: false,
      needsKiotVietPushBanner: false,
    };
  }
  if (draftCount > 0) {
    return {
      primaryLabel: "Đã chốt đơn",
      primaryPillClass: greenPill,
      secondaryLabel: "Đã tạo phiếu tạm",
      secondaryPillClass: amberPill,
      hasDraftPo: true,
      isReceived: false,
      needsKiotVietPushBanner: false,
    };
  }
  return {
    primaryLabel: "Đã chốt đơn",
    primaryPillClass: greenPill,
    secondaryLabel: isKiotVietConnected ? "Chưa gửi sang KiotViet" : "Chờ nhận hàng",
    secondaryPillClass: neutralPill,
    hasDraftPo: false,
    isReceived: false,
    needsKiotVietPushBanner: isKiotVietConnected,
  };
}

export function OrderHistoryPanel({
  onCreateNewOrder,
  initialExpandedOrderId = null,
  onOrderDeleted,
}: OrderHistoryPanelProps) {
  const { user, store, isExpired, refreshMe } = useAuth();
  const isStaff = (user?.role || "owner").toLowerCase() === "staff";
  const isKiotVietConnected = Boolean(store?.pos_sync_summary?.connected);
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [searchQuery, setSearchQuery] = useState("");
  const [expandedOrderId, setExpandedOrderId] = useState<number | null>(initialExpandedOrderId);
  const [actionError, setActionError] = useState<string | null>(null);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);
  const [pushingKey, setPushingKey] = useState<string | null>(null);
  const [reconcilingOrderId, setReconcilingOrderId] = useState<number | null>(null);
  const [deletingOrderId, setDeletingOrderId] = useState<number | null>(null);
  const [pendingDelete, setPendingDelete] = useState<PurchaseOrderOut | null>(null);
  const [receivingOrderId, setReceivingOrderId] = useState<number | null>(null);
  const [pendingReceive, setPendingReceive] = useState<PurchaseOrderOut | null>(null);

  useEffect(() => {
    if (initialExpandedOrderId !== null) {
      setExpandedOrderId(initialExpandedOrderId);
    }
  }, [initialExpandedOrderId]);
  const [supplierPickState, setSupplierPickState] = useState<
    Record<string, { open: boolean; availableSuppliers?: KiotVietSupplierOut[] }>
  >({});
  const [supplierPushFeedback, setSupplierPushFeedback] = useState<
    Record<string, SupplierPushFeedback>
  >({});

  const ordersQuery = useQuery<PurchaseOrderOut[]>({
    queryKey: ["orders-list"],
    queryFn: () => apiRequest<PurchaseOrderOut[]>("/api/v1/orders", { method: "GET" }),
  });

  const posConfigQuery = useQuery<PosSyncConfigOut>({
    queryKey: ["pos-sync-config"],
    queryFn: () => apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", { method: "GET" }),
    enabled: !isStaff && isKiotVietConnected,
    retry: false,
  });

  const kiotVietSuppliers = posConfigQuery.data?.suppliers ?? [];
  const orders = ordersQuery.data ?? [];

  const executeReceiveOrder = async (order: PurchaseOrderOut) => {
    if (isExpired) {
      triggerPaywall("Gói dịch vụ đã hết hạn. Vui lòng nâng cấp để xác nhận nhận hàng.");
      return;
    }
    setActionError(null);
    setReceivingOrderId(order.id);
    try {
      const resp = await apiRequest<{
        order: PurchaseOrderOut;
        updated_skus_count: number;
        total_units_added: number;
        message: string;
      }>(`/api/v1/orders/${order.id}/receive`, {
        method: "POST",
        json: {},
      });
      setPendingReceive(null);
      notify.success("Đã xác nhận nhận hàng", resp.message, {
        dedupeKey: `receive-order-${order.id}`,
      });
      void queryClient.invalidateQueries({ queryKey: ["orders"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-optimize"] });
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    } catch (err) {
      setPendingReceive(null);
      if (err instanceof ApiError && err.status !== 402) {
        const msg = err.detail || "Chưa xác nhận nhận hàng được. Vui lòng thử lại.";
        setActionError(msg);
        notify.error("Không thể đánh dấu đã nhận hàng", msg, {
          dedupeKey: `receive-order-err-${order.id}`,
        });
      }
    } finally {
      setReceivingOrderId(null);
    }
  };

  const executeDeleteOrder = async (order: PurchaseOrderOut) => {
    setActionError(null);
    setDeletingOrderId(order.id);
    try {
      await apiRequest(`/api/v1/orders/${order.id}`, { method: "DELETE" });
      setPendingDelete(null);
      setExpandedOrderId((prev) => (prev === order.id ? null : prev));
      void queryClient.invalidateQueries({ queryKey: ["orders"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
      onOrderDeleted?.(order.id);
      notify.success(`Đã xóa đơn ${formatOrderCode(order.id)}.`, undefined, {
        dedupeKey: `delete-order-${order.id}`,
      });
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail || "Chưa xóa được đơn nhập này. Vui lòng thử lại."
          : "Chưa xóa được đơn nhập này. Vui lòng thử lại.";
      setActionError(msg);
      notify.error("Không thể xóa đơn nhập", msg, {
        dedupeKey: `delete-order-err-${order.id}`,
      });
    } finally {
      setDeletingOrderId(null);
    }
  };

  const filteredOrders = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) {
      return orders;
    }
    return orders.filter((order) => {
      const code = formatOrderCode(order.id).toLowerCase();
      if (code.includes(q) || String(order.id).includes(q)) {
        return true;
      }
      const matchesSupplier = order.supplier_groups.some((g) =>
        g.supplier.toLowerCase().includes(q)
      );
      if (matchesSupplier) {
        return true;
      }
      const syncEntries = Object.values(order.kiotviet_po_sync || {});
      return syncEntries.some(
        (entry) =>
          entry.po_code.toLowerCase().includes(q) ||
          entry.supplier_name.toLowerCase().includes(q)
      );
    });
  }, [orders, searchQuery]);

  const handleCopyZalo = async (group: SupplierGroupOut): Promise<boolean> => {
    const supplierName = group.supplier?.trim() || DEFAULT_SUPPLIER_LABEL;
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
        notify.error("Chưa sao chép được", "Trình duyệt chưa hỗ trợ sao chép tự động.");
        return false;
      }
      await navigator.clipboard.writeText(group.zalo_text);
      notify.success(`Đã chép tin nhắn gửi ${supplierName}`, undefined, {
        dedupeKey: `history-zalo-${supplierName}`,
      });
      return true;
    } catch {
      notify.error("Chưa sao chép được", "Vui lòng kiểm tra quyền bộ nhớ tạm trên trình duyệt.");
      return false;
    }
  };

  const handleDownload = async (
    order: PurchaseOrderOut,
    kind: "kiotviet-excel" | "pdf",
    supplier?: string
  ) => {
    const key = `${order.id}:${kind}:${supplier || "all"}`;
    if (downloadingKey) {
      return;
    }
    setActionError(null);
    setDownloadingKey(key);
    try {
      await downloadOrderExport(order.id, kind, supplier, order.supplier_groups.length >= 2);
      notify.success(
        kind === "pdf"
          ? `Đã tải phiếu PDF đơn ${formatOrderCode(order.id)}.`
          : supplier
            ? `Đã tải Excel KiotViet cho ${supplier}.`
            : `Đã tải tệp Excel KiotViet đơn ${formatOrderCode(order.id)}.`
      );
    } catch (err) {
      if (err instanceof ApiError && err.status !== 402) {
        setActionError(err.detail);
        notify.error("Chưa tải được tệp", err.detail);
      }
    } finally {
      setDownloadingKey(null);
    }
  };

  const executePush = async (
    orderId: number,
    supplier: string,
    kiotvietSupplierId?: number
  ) => {
    if (isExpired) {
      triggerPaywall("Gói dịch vụ đã hết hạn. Vui lòng nâng cấp để đẩy phiếu tạm lên KiotViet.");
      return;
    }
    const key = `${orderId}:${supplier}`;
    setActionError(null);
    setPushingKey(key);
    setSupplierPushFeedback((prev) => {
      const next = { ...prev };
      delete next[key];
      return next;
    });
    try {
      const resp = await apiRequest<OrderPushKiotVietResponse>(
        `/api/v1/orders/${orderId}/push-kiotviet`,
        {
          method: "POST",
          json: {
            supplier,
            ...(kiotvietSupplierId ? { kiotviet_supplier_id: kiotvietSupplierId } : {}),
            trigger_sync_after: true,
          },
        }
      );
      setSupplierPickState((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      notify.success(`Đã tạo Phiếu tạm ${resp.pushed.po_code}`, resp.message);
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      void refreshMe();
    } catch (err) {
      if (err instanceof ApiError) {
        if (
          err.status === 422 &&
          (err.payload?.code === "SUPPLIER_NOT_MATCHED" || Array.isArray(err.payload?.available_suppliers))
        ) {
          const available = Array.isArray(err.payload?.available_suppliers)
            ? (err.payload.available_suppliers as KiotVietSupplierOut[])
            : undefined;
          setSupplierPickState((prev) => ({
            ...prev,
            [key]: { open: true, availableSuppliers: available },
          }));
          setSupplierPushFeedback((prev) => ({
            ...prev,
            [key]: { tone: "error", text: err.detail },
          }));
          return;
        }
        if (err.status === 409) {
          void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
          notify.info("Phiếu đã tồn tại hoặc đang được xử lý", err.detail);
          return;
        }
        if (err.status !== 402) {
          const isTimeout = err.status === 504 || err.payload?.code === "KIOTVIET_TIMEOUT";
          setSupplierPushFeedback((prev) => ({
            ...prev,
            [key]: { tone: "error", text: err.detail, isTimeout },
          }));
          notify.error("Chưa tạo được Phiếu tạm", err.detail);
        }
      }
    } finally {
      setPushingKey(null);
    }
  };

  const handleRequestPush = (
    order: PurchaseOrderOut,
    group: SupplierGroupOut,
    kiotvietSupplierId?: number
  ) => {
    void executePush(order.id, group.supplier, kiotvietSupplierId);
  };

  const handleReconcile = async (orderId: number) => {
    if (reconcilingOrderId !== null) {
      return;
    }
    setActionError(null);
    setReconcilingOrderId(orderId);
    try {
      const resp = await apiRequest<OrderReconcileKiotVietResponse>(
        `/api/v1/orders/${orderId}/reconcile-kiotviet`,
        { method: "POST" }
      );
      notify.success("Đã đối soát với KiotViet", resp.message);
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
    } catch (err) {
      if (err instanceof ApiError && err.status !== 402) {
        setActionError(err.detail);
        notify.error("Chưa đối soát được với KiotViet", err.detail);
      }
    } finally {
      setReconcilingOrderId(null);
    }
  };

  if (ordersQuery.isLoading) {
    return (
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-6 space-y-3 animate-pulse">
        <div className="h-5 w-44 rounded bg-[#ECEFED]" />
        <div className="h-10 w-full rounded-[10px] bg-[#F6F7F6]" />
        <div className="h-14 w-full rounded-[10px] bg-[#F6F7F6]" />
        <div className="h-14 w-full rounded-[10px] bg-[#F6F7F6]" />
      </section>
    );
  }

  if (ordersQuery.isError) {
    return (
      <AlertBanner
        tone="error"
        title="Không tải được lịch sử đơn nhập"
        description="Không thể tải lịch sử đơn nhập lúc này. Vui lòng thử lại."
        action={
          <button
            type="button"
            onClick={() => void ordersQuery.refetch()}
            className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#111C16] cursor-pointer"
          >
            Thử lại
          </button>
        }
      />
    );
  }

  // Clean Single-CTA Empty State
  if (orders.length === 0) {
    return (
      <section
        aria-label="Chưa có đơn nhập hàng"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] px-6 py-14 text-center flex flex-col items-center justify-center gap-3"
      >
        <div className="w-12 h-12 rounded-[12px] bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058] inline-flex items-center justify-center">
          <ClipboardList className="w-6 h-6" strokeWidth={1.6} aria-hidden="true" />
        </div>
        <div className="space-y-1 max-w-md">
          <h2 className="text-lg font-semibold text-[#111C16]">Chưa có đơn nhập hàng</h2>
          <p className="text-sm text-[#526058] leading-relaxed">
            Lập đơn nhập đầu tiên để theo dõi chi phí, nhà cung cấp và trạng thái phiếu nhập trên
            KiotViet.
          </p>
        </div>
        <button
          type="button"
          onClick={onCreateNewOrder}
          className="mt-2 min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
        >
          <Plus className="w-4 h-4 shrink-0" strokeWidth={2} aria-hidden="true" />
          <span>Lập đơn nhập đầu tiên</span>
        </button>
      </section>
    );
  }

  return (
    <div className="space-y-4">
      {actionError && (
        <AlertBanner
          tone="error"
          description={actionError}
          closable
          onClose={() => setActionError(null)}
        />
      )}

      <section
        aria-label="Danh sách lịch sử đơn nhập hàng"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
      >
        {/* Top bar: Title + Search + Single New Order CTA */}
        <div className="p-4 sm:p-5 border-b border-[#E3E7E4] space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                Lịch sử đơn nhập
              </h2>
              <p className="text-xs text-[#526058] tnum mt-0.5">
                {orders.length} đơn đã lưu · Chọn từng đơn để xem phiếu nhà cung cấp hoặc tạo
                phiếu tạm KiotViet
              </p>
            </div>
            <button
              type="button"
              onClick={onCreateNewOrder}
              className="min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
            >
              <Plus className="w-4 h-4 shrink-0" strokeWidth={2} aria-hidden="true" />
              <span>Lập đơn mới</span>
            </button>
          </div>

          <div className="relative">
            <Search
              className="w-4 h-4 text-[#6E7B73] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
              strokeWidth={1.6}
              aria-hidden="true"
            />
            <input
              type="text"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Tìm mã đơn, nhà cung cấp hoặc mã phiếu KiotViet..."
              aria-label="Tìm mã đơn, nhà cung cấp hoặc mã phiếu KiotViet"
              className="w-full min-h-[42px] pl-10 pr-9 rounded-[10px] border border-[#E3E7E4] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] placeholder:text-[#6E7B73]"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                aria-label="Xóa từ khóa tìm kiếm"
                className="w-7 h-7 rounded-full hover:bg-[#ECEFED] text-[#526058] inline-flex items-center justify-center absolute right-2 top-1/2 -translate-y-1/2 cursor-pointer"
              >
                <X className="w-3.5 h-3.5" strokeWidth={1.7} />
              </button>
            )}
          </div>
        </div>

        {/* Column Header (Desktop) */}
        <div className="hidden sm:grid sm:grid-cols-[minmax(0,1fr)_140px_280px_36px] gap-4 px-5 py-2.5 bg-[#F6F7F6] border-b border-[#E3E7E4] text-xs font-semibold text-[#526058]">
          <span>Mã đơn / Ngày lập</span>
          <span className="text-right">Tổng tiền</span>
          <span>Trạng thái</span>
          <span className="sr-only">Chi tiết</span>
        </div>

        {filteredOrders.length === 0 ? (
          <div className="p-8 text-center space-y-2">
            <p className="text-sm font-medium text-[#111C16]">
              Không tìm thấy đơn nhập khớp với &ldquo;{searchQuery}&rdquo;
            </p>
            <button
              type="button"
              onClick={() => setSearchQuery("")}
              className="text-xs font-semibold text-[#0F7B4F] hover:underline cursor-pointer"
            >
              Xóa bộ lọc tìm kiếm
            </button>
          </div>
        ) : (
          <div className="divide-y divide-[#E3E7E4]">
            {filteredOrders.map((order) => {
              const statusMeta = resolveOrderStatusMeta(order, isKiotVietConnected);
              const isExpanded = expandedOrderId === order.id;
              const poCodes = Object.values(order.kiotviet_po_sync || {})
                .map((e) => e.po_code)
                .filter(Boolean);

              return (
                <div key={order.id}>
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    onClick={() =>
                      setExpandedOrderId((prev) => (prev === order.id ? null : order.id))
                    }
                    className={`w-full text-left px-4 sm:px-5 py-3.5 transition-colors cursor-pointer ${
                      isExpanded ? "bg-[#F6F7F6]/80" : "hover:bg-[#F6F7F6]/60"
                    }`}
                  >
                    {/* Desktop row */}
                    <span className="hidden sm:grid sm:grid-cols-[minmax(0,1fr)_140px_280px_36px] gap-4 items-center">
                      <span className="block min-w-0">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-[#111C16] tnum">
                            {formatOrderCode(order.id)}
                          </span>
                          {poCodes.length > 0 && (
                            <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold tnum">
                              {poCodes.slice(0, 2).join(", ")}
                              {poCodes.length > 2 ? ` +${poCodes.length - 2}` : ""}
                            </span>
                          )}
                        </span>
                        <span className="block text-xs text-[#526058] tnum mt-0.5">
                          {formatDateShortVn(order.created_at)} · {order.supplier_groups.length}{" "}
                          nhà cung cấp · {order.item_count} mặt hàng · {order.horizon_days} ngày
                        </span>
                      </span>

                      <span className="text-sm font-semibold text-[#111C16] text-right tnum">
                        {formatVnd(order.total_cost_vnd)}
                      </span>

                      <span className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${statusMeta.primaryPillClass}`}
                        >
                          {statusMeta.primaryLabel}
                        </span>
                        {statusMeta.secondaryLabel && (
                          <span
                            className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${statusMeta.secondaryPillClass}`}
                          >
                            {statusMeta.secondaryLabel}
                          </span>
                        )}
                      </span>

                      <span className="inline-flex justify-end text-[#6E7B73]">
                        {isExpanded ? (
                          <ChevronDown className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                        ) : (
                          <ChevronRight className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                        )}
                      </span>
                    </span>

                    {/* Mobile row */}
                    <span className="sm:hidden flex items-start justify-between gap-3">
                      <span className="block space-y-1.5 min-w-0">
                        <span className="flex flex-wrap items-center gap-1.5">
                          <span className="text-sm font-semibold text-[#111C16] tnum">
                            {formatOrderCode(order.id)}
                          </span>
                          <span
                            className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${statusMeta.primaryPillClass}`}
                          >
                            {statusMeta.primaryLabel}
                          </span>
                          {statusMeta.secondaryLabel && (
                            <span
                              className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${statusMeta.secondaryPillClass}`}
                            >
                              {statusMeta.secondaryLabel}
                            </span>
                          )}
                        </span>
                        <span className="block text-xs text-[#526058] tnum">
                          {formatDateShortVn(order.created_at)} · {order.supplier_groups.length}{" "}
                          nhà cung cấp · {order.item_count} mặt hàng
                        </span>
                      </span>
                      <span className="text-right shrink-0 flex items-center gap-1.5">
                        <span className="text-sm font-semibold text-[#111C16] tnum">
                          {formatVnd(order.total_cost_vnd)}
                        </span>
                        {isExpanded ? (
                          <ChevronDown className="w-4 h-4 text-[#6E7B73]" strokeWidth={1.7} />
                        ) : (
                          <ChevronRight className="w-4 h-4 text-[#6E7B73]" strokeWidth={1.7} />
                        )}
                      </span>
                    </span>
                  </button>

                  {isExpanded && (
                    <div className="px-4 sm:px-5 pb-5 pt-3 bg-[#F6F7F6]/60 border-t border-[#E3E7E4] space-y-4">
                      {/* Order Metadata + Export / Reconcile / Receive Toolbar */}
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="space-y-0.5">
                          <p className="text-xs text-[#526058] tnum">
                            Lập lúc {formatDateTimeVn(order.created_at)} · Ngân sách áp dụng:{" "}
                            <strong className="text-[#111C16]">{formatVnd(order.budget_vnd)}</strong>
                          </p>
                          {order.received_at && (
                            <p className="text-xs font-medium text-[#0F7B4F] tnum">
                              Đã nhận hàng &amp; cộng kho lúc {formatDateTimeVn(order.received_at)}
                            </p>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          {!isStaff && !statusMeta.isReceived && (
                            <button
                              type="button"
                              disabled={
                                receivingOrderId === order.id ||
                                pushingKey !== null ||
                                deletingOrderId === order.id
                              }
                              onClick={() => setPendingReceive(order)}
                              className="min-h-[36px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-xs font-semibold text-[#FFFFFF] inline-flex items-center gap-1.5 cursor-pointer"
                            >
                              <PackageCheck className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                              <span>
                                {receivingOrderId === order.id
                                  ? "Đang cập nhật..."
                                  : "Đánh dấu đã nhận hàng"}
                              </span>
                            </button>
                          )}

                          {isKiotVietConnected && !isStaff && statusMeta.hasDraftPo && (
                            <button
                              type="button"
                              disabled={reconcilingOrderId === order.id}
                              onClick={() => void handleReconcile(order.id)}
                              className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-xs font-semibold text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                            >
                              <RefreshCw
                                className={`w-3.5 h-3.5 text-[#0F7B4F] ${
                                  reconcilingOrderId === order.id ? "animate-spin" : ""
                                }`}
                                strokeWidth={1.7}
                                aria-hidden="true"
                              />
                              <span>
                                {reconcilingOrderId === order.id
                                  ? "Đang đối soát..."
                                  : "Đối soát KiotViet"}
                              </span>
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={downloadingKey !== null}
                            onClick={() => void handleDownload(order, "kiotviet-excel")}
                            className="min-h-[36px] px-3 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-50 text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 cursor-pointer"
                          >
                            <FileSpreadsheet className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                            <span>
                              {downloadingKey === `${order.id}:kiotviet-excel:all`
                                ? "Đang tải..."
                                : order.supplier_groups.length >= 2
                                  ? `Tải tệp nén Excel (${order.supplier_groups.length} nhà cung cấp)`
                                  : "Tải Excel KiotViet"}
                            </span>
                          </button>

                          <button
                            type="button"
                            disabled={downloadingKey !== null}
                            onClick={() => void handleDownload(order, "pdf")}
                            className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-xs font-semibold text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer"
                          >
                            <FileText className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
                            <span>
                              {downloadingKey === `${order.id}:pdf:all` ? "Đang tải..." : "Tải PDF"}
                            </span>
                          </button>

                          {!isStaff && canDeleteSavedOrder(order) && (
                            <button
                              type="button"
                              disabled={deletingOrderId === order.id || pushingKey !== null}
                              onClick={() => setPendingDelete(order)}
                              className="min-h-[36px] px-3 rounded-[8px] border border-[#EBC6C2] bg-[#FFFFFF] hover:bg-[#FDF2F2] disabled:opacity-50 text-xs font-semibold text-[#C0362C] inline-flex items-center gap-1.5 cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                              <span>
                                {deletingOrderId === order.id ? "Đang xóa..." : "Xóa đơn"}
                              </span>
                            </button>
                          )}
                        </div>
                      </div>

                      {!isStaff && statusMeta.needsKiotVietPushBanner && (
                        <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 text-xs text-[#9A4A0B] leading-relaxed">
                          Đơn này đã chốt trên RetailPilot nhưng{" "}
                          <strong>chưa gửi sang KiotViet</strong>. Bạn có thể bấm{" "}
                          <strong>Tạo phiếu tạm KiotViet</strong> ở từng nhà cung cấp bên dưới, hoặc
                          bấm <strong>Đánh dấu đã nhận hàng</strong> khi hàng về kho.
                        </div>
                      )}

                      {/* Supplier Slips */}
                      <div className="space-y-3">
                        {order.supplier_groups.map((group) => {
                          const key = `${order.id}:${group.supplier}`;
                          const pick = supplierPickState[key];
                          const poSyncEntry = order.kiotviet_po_sync?.[group.supplier] ?? null;
                          return (
                            <SupplierSlipCard
                              key={key}
                              group={group}
                              onRenameSupplier={async () => false}
                              onCopyZalo={handleCopyZalo}
                              disabled={pushingKey !== null}
                              canRename={false}
                              kiotVietConnected={isKiotVietConnected}
                              isStaff={isStaff}
                              kiotVietSuppliers={kiotVietSuppliers}
                              poSyncEntry={poSyncEntry}
                              orderConfirmed
                              orderReceived={statusMeta.isReceived}
                              isPushingKiotViet={pushingKey === key}
                              isReconcilingKiotViet={reconcilingOrderId === order.id}
                              isExportingExcel={
                                downloadingKey === `${order.id}:kiotviet-excel:${group.supplier}`
                              }
                              pushFeedback={supplierPushFeedback[key] ?? null}
                              needsSupplierPick={Boolean(pick?.open)}
                              availableSuppliersOverride={pick?.availableSuppliers}
                              onPushKiotViet={(_supplier, kvId) =>
                                handleRequestPush(order, group, kvId)
                              }
                              onReconcileKiotViet={() => void handleReconcile(order.id)}
                              onExportKiotVietExcel={(supplier) =>
                                void handleDownload(order, "kiotviet-excel", supplier)
                              }
                            />
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      <ConfirmModal
        open={pendingReceive !== null}
        tone="primary"
        title={
          pendingReceive
            ? `Xác nhận đã nhận hàng đơn ${formatOrderCode(pendingReceive.id)}?`
            : "Xác nhận đã nhận hàng?"
        }
        description="Hệ thống sẽ đánh dấu đơn đã nhập kho và tự động cộng số lượng hàng trong đơn vào tồn kho hiện tại."
        details={
          pendingReceive
            ? [
                { label: "Mã đơn", value: formatOrderCode(pendingReceive.id) },
                { label: "Số lượng mặt hàng", value: `${pendingReceive.item_count} mặt hàng` },
                { label: "Tổng tiền nhập", value: formatVnd(pendingReceive.total_cost_vnd) },
              ]
            : undefined
        }
        note={
          isKiotVietConnected
            ? "Nếu có phiếu tạm trên KiotViet, bạn nhớ bấm Hoàn thành phiếu nhập trên KiotViet để đồng bộ sổ kho."
            : undefined
        }
        confirmLabel="Xác nhận đã nhận hàng"
        loadingLabel="Đang cập nhật tồn kho..."
        loading={pendingReceive !== null && receivingOrderId === pendingReceive.id}
        onConfirm={() => {
          if (pendingReceive) {
            void executeReceiveOrder(pendingReceive);
          }
        }}
        onCancel={() => {
          if (!pendingReceive || receivingOrderId !== pendingReceive.id) {
            setPendingReceive(null);
          }
        }}
      />

      <ConfirmModal
        open={pendingDelete !== null}
        tone="danger"
        title={pendingDelete ? `Xóa đơn ${formatOrderCode(pendingDelete.id)}?` : "Xóa đơn nhập?"}
        description="Đơn này chưa tạo phiếu tạm trên KiotViet nên bạn có thể xóa để dọn các đơn lưu trùng. Thao tác này không ảnh hưởng tồn kho hay KiotViet."
        details={
          pendingDelete
            ? [
                { label: "Mã đơn", value: formatOrderCode(pendingDelete.id) },
                { label: "Ngày lập", value: formatDateTimeVn(pendingDelete.created_at) },
                { label: "Số lượng", value: `${pendingDelete.item_count} mặt hàng` },
                { label: "Tổng tiền nhập", value: formatVnd(pendingDelete.total_cost_vnd) },
              ]
            : undefined
        }
        confirmLabel="Xóa đơn này"
        loadingLabel="Đang xóa đơn..."
        loading={pendingDelete !== null && deletingOrderId === pendingDelete.id}
        onConfirm={() => {
          if (pendingDelete) {
            void executeDeleteOrder(pendingDelete);
          }
        }}
        onCancel={() => {
          if (!pendingDelete || deletingOrderId !== pendingDelete.id) {
            setPendingDelete(null);
          }
        }}
      />
    </div>
  );
}
