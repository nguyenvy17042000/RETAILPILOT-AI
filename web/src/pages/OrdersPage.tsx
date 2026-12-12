import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  Download,
  FileSpreadsheet,
  FileText,
  Info,
  Lock,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
  Scale,
  Search,
  ShoppingCart,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { Link, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { BudgetComparisonCard } from "../components/BudgetComparisonCard";
import { ConfirmModal } from "../components/ConfirmModal";
import { HorizonSwitcher } from "../components/HorizonSwitcher";
import { NoDatasetCard } from "../components/NoDatasetCard";
import { OrderHistoryPanel } from "../components/OrderHistoryPanel";
import { OrderItemDetailDrawer } from "../components/OrderItemDetailDrawer";
import { OrdersSkeleton } from "../components/PageSkeleton";
import {
  SeasonalTickerBanner,
  type SeasonalAdvisoryOut,
} from "../components/SeasonalTickerBanner";
import { Select } from "../components/Select";
import {
  DEFAULT_SUPPLIER_LABEL,
  SupplierSlipCard,
  type OrderPlanItemOut,
  type SupplierGroupOut,
  type SupplierPushFeedback,
} from "../components/SupplierSlipCard";
import {
  ApiError,
  apiRequest,
  formatVnd,
  getAccessToken,
  getStoredRiskLevel,
  triggerPaywall,
  type KiotVietPoSyncEntryOut,
  type KiotVietSupplierOut,
  type OrderPushKiotVietResponse,
  type OrderReconcileKiotVietResponse,
  type PosSyncConfigOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { useWorkspace, type HorizonDays } from "../lib/workspace";

export type { OrderPlanItemOut, SupplierGroupOut };

export type PresetMode = "saving" | "balanced" | "strong" | "custom";
export type RiskLevel = "conservative" | "expected" | "optimistic";

export interface PresetOptionOut {
  budget_vnd: number;
  label: string;
  description?: string;
}

export interface OrderOptimizeRequest {
  horizon_days: 7 | 14 | 30;
  preset_mode: PresetMode;
  budget_vnd?: number | null;
  risk_level: RiskLevel;
  manual_overrides?: Record<string, number> | null;
  supplier_overrides?: Record<string, string> | null;
  include_skus?: string[] | null;
}

export interface OrderOptimizeResponse {
  horizon_days: number;
  preset_mode: PresetMode;
  effective_budget_vnd: number;
  recommended_full_spend_vnd?: number;
  presets: Record<string, PresetOptionOut>;
  total_cost_vnd: number;
  remaining_budget_vnd: number;
  item_count: number;
  total_units: number;
  projected_revenue_vnd: number;
  projected_gross_profit_vnd: number;
  new_purchase_gross_profit_vnd?: number;
  opening_stock_gross_profit_vnd?: number;
  missing_cost_count?: number;
  items: OrderPlanItemOut[];
  supplier_groups: SupplierGroupOut[];
  warnings: string[];
  seasonal_advisory?: SeasonalAdvisoryOut | null;
}

export interface PurchaseOrderOut {
  id: number;
  store_id: number;
  upload_id: number | null;
  status: string;
  horizon_days: number;
  budget_vnd: number;
  total_cost_vnd: number;
  item_count: number;
  approval_stamp: string;
  supplier_groups: SupplierGroupOut[];
  items: OrderPlanItemOut[];
  warnings: string[];
  received_at?: string | null;
  received_items?: Array<{
    sku: string;
    product_name: string;
    unit: string;
    ordered_qty: number;
    received_qty: number;
  }>;
  receipt_note?: string | null;
  kiotviet_po_sync?: Record<string, KiotVietPoSyncEntryOut>;
  created_at: string;
}

export interface StoreSkuOverrideOut {
  id: number;
  store_id: number;
  sku: string;
  supplier_name: string | null;
  purchase_unit_cost: number | null;
  pack_size: number | null;
  minimum_order_qty: number | null;
  updated_at: string;
}

type ItemFilterTab = "ordering" | "urgent_unselected" | "not_recommended" | "all";

type PendingRecalcAction =
  | { kind: "horizon"; horizon: HorizonDays }
  | { kind: "preset"; mode: "saving" | "balanced" | "strong" }
  | { kind: "custom_budget"; budgetVnd: number; saveDefault: boolean };

const PAGE_SIZE_STEP = 30;

const QUICK_BUDGET_PICKS: readonly { label: string; amountVnd: number }[] = [
  { label: "3 triệu", amountVnd: 3_000_000 },
  { label: "5 triệu", amountVnd: 5_000_000 },
  { label: "10 triệu", amountVnd: 10_000_000 },
];

function readLastOrderBudget(storeId?: number | null): number | null {
  if (!storeId || typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.localStorage.getItem(`rp_last_order_budget_${storeId}`);
    if (!raw) {
      return null;
    }
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? Math.round(parsed) : null;
  } catch {
    return null;
  }
}

function writeLastOrderBudget(storeId: number | null | undefined, amountVnd: number): void {
  if (!storeId || !Number.isFinite(amountVnd) || amountVnd <= 0 || typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(`rp_last_order_budget_${storeId}`, String(Math.round(amountVnd)));
  } catch {
    // Ignore storage quota / privacy mode errors
  }
}

function formatApprovalStamp(stamp?: string | null): string {
  const cleaned = (stamp || "").trim();
  if (!cleaned) {
    return "Đã chốt đơn";
  }
  if (/chỉnh tay|manual/i.test(cleaned)) {
    return "Đã chốt đơn (có điều chỉnh số lượng)";
  }
  if (/đã phê duyệt|approved/i.test(cleaned)) {
    return "Đã chốt đơn theo gợi ý hệ thống";
  }
  return cleaned;
}

function parseBudgetInput(raw: string): number | null {
  const digits = raw.replace(/[^\d]/g, "");
  if (!digits) {
    return null;
  }
  const value = Number(digits);
  if (!Number.isFinite(value) || value <= 0) {
    return null;
  }
  return Math.round(value);
}

function formatQty(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Math.abs(value - Math.round(value)) < 1e-6) {
    return String(Math.round(value));
  }
  return value.toFixed(1).replace(".", ",");
}

function formatDaysShort(days: number): string {
  if (!Number.isFinite(days)) {
    return "0 ngày";
  }
  if (days >= 90) {
    return "> 90 ngày";
  }
  if (Math.abs(days - Math.round(days)) < 1e-6) {
    return `${Math.round(days)} ngày`;
  }
  return `${days.toFixed(1).replace(".", ",")} ngày`;
}

function formatApproxVnd(value: number): string {
  if (!Number.isFinite(value)) {
    return "0đ";
  }
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 1_000_000_000) {
    return `${sign}${(abs / 1_000_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")} tỷ`;
  }
  if (abs >= 1_000_000) {
    return `${sign}${(abs / 1_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")} triệu`;
  }
  if (abs >= 1_000) {
    return `${sign}${Math.round(abs / 1_000)} nghìn`;
  }
  return formatVnd(value);
}

function formatOrderCode(orderId: number): string {
  return `PO-${String(orderId).padStart(5, "0")}`;
}

function isUrgentItem(item: OrderPlanItemOut): boolean {
  if (item.inventory_status === "low") {
    return true;
  }
  return item.demand > 0 && item.days_of_cover < 5;
}

function buildFallbackZaloText(
  storeName: string,
  horizonDays: number,
  supplier: string,
  items: OrderPlanItemOut[],
  totalVnd: number
): string {
  const today = new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  }).format(new Date());
  const lines = [
    `ĐƠN NHẬP HÀNG — ${storeName} (${today}, dự kiến ${horizonDays} ngày)`,
    `Nhà cung cấp: ${supplier}`,
    ...items.map(
      (it) => `- ${it.product_name}: ${it.order_qty} ${it.unit} (${formatVnd(it.subtotal_vnd)})`
    ),
    `Tổng tạm tính: ${formatVnd(totalVnd)}`,
  ];
  return lines.join("\n");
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

async function triggerAuthenticatedKiotVietExcelDownload(
  orderId: number,
  supplier?: string,
  multiSupplierFallback = false
): Promise<void> {
  const query = supplier ? `?supplier=${encodeURIComponent(supplier)}` : "";
  const url = `/api/v1/orders/${orderId}/export/kiotviet-excel${query}`;
  const isZipFallback = !supplier && multiSupplierFallback;
  const fallbackFilename = isZipFallback
    ? `nhap_hang_kiotviet_${formatOrderCode(orderId)}_theo_nha_cung_cap.zip`
    : `nhap_hang_kiotviet_${formatOrderCode(orderId)}.xlsx`;

  const headers = new Headers();
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(url, {
    method: "GET",
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let detail = "Không thể tải tệp Excel nhập KiotViet. Vui lòng thử lại.";
    try {
      const parsed = (await response.json()) as { detail?: unknown };
      if (typeof parsed?.detail === "string" && parsed.detail.trim()) {
        detail = parsed.detail.trim();
      }
    } catch {
      // Ignore non-JSON error bodies.
    }
    if (response.status === 402) {
      triggerPaywall(detail);
    }
    throw new ApiError(response.status, detail);
  }

  await triggerBlobDownload(response, fallbackFilename);
}

async function triggerDraftPreviewDownload(
  format: "kiotviet-excel" | "pdf",
  payload: OrderOptimizeRequest,
  supplier?: string,
  multiSupplierFallback = false
): Promise<void> {
  const url = `/api/v1/orders/preview-export/${format}`;
  const headers = new Headers({ "Content-Type": "application/json" });
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(url, {
    method: "POST",
    headers,
    credentials: "include",
    body: JSON.stringify(supplier ? { ...payload, supplier } : payload),
  });

  if (!response.ok) {
    let detail =
      format === "pdf"
        ? "Không thể tải bản nháp PDF. Vui lòng thử lại."
        : "Không thể tải bản nháp Excel KiotViet. Vui lòng thử lại.";
    try {
      const parsed = (await response.json()) as { detail?: unknown };
      if (typeof parsed?.detail === "string" && parsed.detail.trim()) {
        detail = parsed.detail.trim();
      }
    } catch {
      // Ignore non-JSON error bodies.
    }
    if (response.status === 402) {
      triggerPaywall(detail);
    }
    throw new ApiError(response.status, detail);
  }

  const fallbackFilename =
    format === "pdf"
      ? "ban_nhap_don_nhap_hang.pdf"
      : !supplier && multiSupplierFallback
        ? "ban_nhap_kiotviet_theo_nha_cung_cap.zip"
        : "ban_nhap_kiotviet.xlsx";
  await triggerBlobDownload(response, fallbackFilename);
}

async function triggerAuthenticatedExportDownload(
  orderId: number,
  format: "excel" | "pdf"
): Promise<void> {
  const url = `/api/v1/orders/${orderId}/export/${format}`;
  const ext = format === "excel" ? "xlsx" : "pdf";
  const filename = `don_nhap_${formatOrderCode(orderId)}.${ext}`;

  const headers = new Headers();
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(url, {
    method: "GET",
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError(response.status, `Không thể tải phiếu ${format.toUpperCase()}.`);
  }
  await triggerBlobDownload(response, filename);
}

interface QtyEditorProps {
  item: OrderPlanItemOut;
  onStep: (item: OrderPlanItemOut, direction: -1 | 1) => void;
  onCommitDirect: (item: OrderPlanItemOut, nextQty: number) => void;
  onRestore: (sku: string) => void;
  onExclude?: (item: OrderPlanItemOut) => void;
  compact?: boolean;
}

function QuantityControl({
  item,
  onStep,
  onCommitDirect,
  onRestore,
  onExclude,
  compact = false,
}: QtyEditorProps) {
  const [draftText, setDraftText] = useState(String(item.order_qty));
  const [focused, setFocused] = useState(false);

  useEffect(() => {
    if (!focused) {
      setDraftText(String(item.order_qty));
    }
  }, [item.order_qty, focused]);

  if (item.is_negative_margin) {
    return (
      <div
        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] text-xs font-medium text-[#6E7B73] select-none"
        title="Mặt hàng bị khóa do giá nhập cao hơn hoặc bằng giá bán"
      >
        <Lock className="w-3.5 h-3.5 text-[#B45309] shrink-0" strokeWidth={1.7} aria-hidden="true" />
        <span className="tnum">0 {item.unit}</span>
      </div>
    );
  }

  const commit = () => {
    setFocused(false);
    const cleaned = draftText.replace(/[^\d]/g, "");
    if (!cleaned) {
      setDraftText(String(item.order_qty));
      return;
    }
    const parsed = Math.max(0, Math.min(999_999, Number.parseInt(cleaned, 10)));
    if (!Number.isFinite(parsed)) {
      setDraftText(String(item.order_qty));
      return;
    }
    setDraftText(String(parsed));
    if (parsed !== item.order_qty) {
      onCommitDirect(item, parsed);
    }
  };

  const isManual = item.order_qty !== item.recommended_qty;
  const btnSize = "min-w-[44px] min-h-[44px] w-11 h-11";

  return (
    <div className="inline-flex flex-col items-end gap-1">
      <div className="inline-flex items-center gap-1">
        <button
          type="button"
          disabled={item.order_qty <= 0}
          onClick={() => onStep(item, -1)}
          aria-label={`Giảm số lượng ${item.product_name}`}
          className={`${btnSize} rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-35 disabled:cursor-not-allowed text-[#111C16] inline-flex items-center justify-center transition-colors cursor-pointer`}
        >
          <Minus className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
        </button>

        <div className="relative inline-flex items-center">
          <input
            type="text"
            inputMode="numeric"
            aria-label={`Số lượng nhập ${item.product_name}`}
            value={draftText}
            onFocus={(event) => {
              setFocused(true);
              event.currentTarget.select();
            }}
            onChange={(event) => setDraftText(event.target.value.replace(/[^\d]/g, ""))}
            onBlur={commit}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.currentTarget.blur();
              } else if (event.key === "Escape") {
                setDraftText(String(item.order_qty));
                setFocused(false);
                event.currentTarget.blur();
              }
            }}
            className={`${
              compact ? "w-[64px] h-11" : "w-[72px] h-11"
            } px-2 rounded-[8px] border text-center text-sm font-semibold tnum focus:outline-none focus:ring-2 focus:ring-[#0F7B4F]/20 ${
              item.order_qty > 0
                ? "border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F] focus:border-[#0F7B4F]"
                : "border-[#E3E7E4] bg-[#FFFFFF] text-[#111C16] focus:border-[#0F7B4F]"
            }`}
          />
        </div>

        <button
          type="button"
          onClick={() => onStep(item, 1)}
          aria-label={`Tăng số lượng ${item.product_name}`}
          className={`${btnSize} rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] inline-flex items-center justify-center transition-colors cursor-pointer`}
        >
          <Plus className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
        </button>
      </div>

      {(isManual || (onExclude && item.order_qty > 0)) && (
        <div className="inline-flex items-center gap-2.5">
          {isManual && (
            <button
              type="button"
              onClick={() => onRestore(item.sku)}
              title={`Khôi phục gợi ý ban đầu (${item.recommended_qty} ${item.unit})`}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-[#526058] hover:text-[#0F7B4F] transition-colors cursor-pointer tnum"
            >
              <RotateCcw className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
              <span>Gợi ý: {item.recommended_qty}</span>
            </button>
          )}
          {onExclude && item.order_qty > 0 && (
            <button
              type="button"
              onClick={() => onExclude(item)}
              aria-label={`Bỏ chọn ${item.product_name} khỏi đợt nhập này`}
              className="text-[11px] font-medium text-[#6E7B73] hover:text-[#C0362C] transition-colors cursor-pointer"
            >
              Bỏ chọn
            </button>
          )}
        </div>
      )}
    </div>
  );
}

interface GrossProfitInfoPopoverProps {
  horizonDays: number;
  projectedRevenueVnd: number;
  projectedGrossProfitVnd: number;
  newPurchaseGrossProfitVnd: number;
  openingStockGrossProfitVnd: number;
  align?: "top" | "bottom";
}

function GrossProfitInfoPopover({
  horizonDays,
  projectedRevenueVnd,
  projectedGrossProfitVnd,
  newPurchaseGrossProfitVnd,
  openingStockGrossProfitVnd,
  align = "top",
}: GrossProfitInfoPopoverProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative inline-flex items-center">
      <button
        type="button"
        aria-label="Xem cách tính lãi gộp dự kiến"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="w-5 h-5 rounded-full text-[#6E7B73] hover:text-[#0F7B4F] hover:bg-[#EBF4EF] inline-flex items-center justify-center transition-colors cursor-pointer"
      >
        <Info className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Cách tính lãi gộp dự kiến"
          className={`absolute z-40 w-[300px] sm:w-[330px] rounded-[12px] bg-[#FFFFFF] border border-[#D6DDD8] shadow-[0_12px_32px_rgba(17,28,22,0.14)] p-4 text-left space-y-2.5 right-0 ${
            align === "top" ? "bottom-full mb-2" : "top-full mt-2"
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <p className="text-xs font-semibold text-[#111C16]">
              Phạm vi lãi gộp dự kiến ({horizonDays} ngày)
            </p>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Đóng giải thích lãi gộp"
              className="text-[#6E7B73] hover:text-[#111C16] cursor-pointer"
            >
              <X className="w-3.5 h-3.5" strokeWidth={1.7} />
            </button>
          </div>
          <p className="text-xs text-[#526058] leading-relaxed">
            Ước tính trên <strong>toàn bộ hàng dự kiến bán trong {horizonDays} ngày tới</strong>{" "}
            (bán tồn kho hiện có trước theo giá vốn tồn, sau đó bán hàng nhập mới theo giá nhập).
          </p>
          <dl className="pt-2 border-t border-[#E3E7E4] space-y-1.5 text-xs tnum">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#526058]">Doanh thu dự kiến ({horizonDays} ngày)</dt>
              <dd className="font-semibold text-[#111C16]">{formatVnd(projectedRevenueVnd)}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#526058]">Tổng lãi gộp dự kiến</dt>
              <dd className="font-semibold text-[#0F7B4F]">
                {formatVnd(projectedGrossProfitVnd)}
              </dd>
            </div>
            {newPurchaseGrossProfitVnd > 0 && (
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[#526058]">Riêng từ hàng nhập mới</dt>
                <dd className="font-medium text-[#111C16]">
                  {formatVnd(newPurchaseGrossProfitVnd)}
                </dd>
              </div>
            )}
            {openingStockGrossProfitVnd > 0 && (
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[#526058]">Từ tồn kho hiện có</dt>
                <dd className="font-medium text-[#111C16]">
                  {formatVnd(openingStockGrossProfitVnd)}
                </dd>
              </div>
            )}
          </dl>
        </div>
      )}
    </div>
  );
}

function normalizeSourceNote(note?: string | null): string | null {
  const trimmed = note?.trim();
  return trimmed ? trimmed : null;
}

export function OrdersPage() {
  const { user, store, loading: authLoading, isExpired, isPublicSandbox, refreshMe } = useAuth();
  const isStaff = user?.role === "staff";
  const isKiotVietConnected = Boolean(store?.pos_sync_summary?.connected);
  const {
    horizonDays,
    setHorizonDays,
    preselectedSkus,
    setPreselectedSkus,
    draftOverrides,
    setDraftOverrides,
    draftBudgetVnd,
    setDraftBudgetVnd,
    draftPlanHandoff,
    setDraftPlanHandoff,
    setActiveBudgetVnd,
    setSelectedProduct,
  } = useWorkspace();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab: "new" | "history" = searchParams.get("tab") === "history" ? "history" : "new";
  const rawOrderIdParam = Number(searchParams.get("orderId") || "");
  const focusedOrderId =
    Number.isInteger(rawOrderIdParam) && rawOrderIdParam > 0 ? rawOrderIdParam : null;

  const setActiveTab = (nextTab: "new" | "history", nextOrderId?: number | null) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (nextTab === "history") {
          next.set("tab", "history");
        } else {
          next.delete("tab");
        }
        if (nextOrderId !== undefined) {
          if (nextOrderId !== null) {
            next.set("orderId", String(nextOrderId));
          } else {
            next.delete("orderId");
          }
        }
        return next;
      },
      { replace: true }
    );
  };

  const openOrderInHistory = (orderId: number) => {
    setActiveTab("history", orderId);
  };

  const clearOrderIdParam = () => {
    setSearchParams(
      (prev) => {
        if (!prev.has("orderId")) {
          return prev;
        }
        const next = new URLSearchParams(prev);
        next.delete("orderId");
        return next;
      },
      { replace: true }
    );
  };

  const ordersCountQuery = useQuery<PurchaseOrderOut[]>({
    queryKey: ["orders-list"],
    queryFn: () => apiRequest<PurchaseOrderOut[]>("/api/v1/orders", { method: "GET" }),
  });
  const savedOrdersCount = ordersCountQuery.data?.length ?? 0;

  const unpushedSavedOrders = useMemo(() => {
    const list = ordersCountQuery.data ?? [];
    return list.filter((order) => {
      if ((order.status || "").toLowerCase() === "received") {
        return false;
      }
      const syncEntries = Object.values(order.kiotviet_po_sync || {});
      return !syncEntries.some((entry) => entry.status === "draft" || entry.status === "completed");
    });
  }, [ordersCountQuery.data]);

  const initialHandoffBudget =
    draftPlanHandoff &&
    Number.isFinite(draftPlanHandoff.budgetVnd) &&
    draftPlanHandoff.budgetVnd > 0
      ? Math.round(draftPlanHandoff.budgetVnd)
      : draftBudgetVnd !== null && draftBudgetVnd > 0
        ? Math.round(draftBudgetVnd)
        : null;

  const rememberedHabitBudget = useMemo(
    () => readLastOrderBudget(store?.id) ?? (store?.default_budget_vnd && store.default_budget_vnd > 0 ? Math.round(store.default_budget_vnd) : null),
    [store?.id, store?.default_budget_vnd]
  );

  const initialSeedBudget = initialHandoffBudget ?? rememberedHabitBudget;

  const [step, setStep] = useState<1 | 2>(1);
  const [presetMode, setPresetMode] = useState<PresetMode>(() =>
    initialSeedBudget !== null ? "custom" : "balanced"
  );
  const [customBudgetVnd, setCustomBudgetVnd] = useState<number | null>(() => initialSeedBudget);
  const [budgetInput, setBudgetInput] = useState<string>(() =>
    initialSeedBudget !== null ? initialSeedBudget.toLocaleString("vi-VN") : ""
  );
  const [budgetError, setBudgetError] = useState<string | null>(null);
  const [copilotBudgetAppliedVnd, setCopilotBudgetAppliedVnd] = useState<number | null>(
    () => initialHandoffBudget
  );
  const [handoffSourceNote, setHandoffSourceNote] = useState<string | null>(() =>
    normalizeSourceNote(draftPlanHandoff?.sourceNote)
  );
  const [riskLevel, setRiskLevel] = useState<RiskLevel>(() => getStoredRiskLevel(store?.id));
  const [compareModalOpen, setCompareModalOpen] = useState(false);
  const [showExtraFilters, setShowExtraFilters] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const exportMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!exportMenuOpen) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      if (exportMenuRef.current && !exportMenuRef.current.contains(event.target as Node)) {
        setExportMenuOpen(false);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setExportMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleKey);
    };
  }, [exportMenuOpen]);

  useEffect(() => {
    setRiskLevel(getStoredRiskLevel(store?.id));
  }, [store?.id]);

  useEffect(() => {
    if (!compareModalOpen) {
      return;
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setCompareModalOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [compareModalOpen]);

  const [manualOverrides, setManualOverrides] = useState<Record<string, number>>(() =>
    draftPlanHandoff ? { ...draftPlanHandoff.itemOverrides } : { ...draftOverrides }
  );
  const [supplierOverrides, setSupplierOverrides] = useState<Record<string, string>>({});
  const [includeSkus, setIncludeSkus] = useState<string[] | null>(() =>
    draftPlanHandoff ? null : preselectedSkus.length > 0 ? [...preselectedSkus] : null
  );

  const [searchQuery, setSearchQuery] = useState("");
  const [itemFilter, setItemFilter] = useState<ItemFilterTab>("ordering");
  const [selectedSupplierFilter, setSelectedSupplierFilter] = useState("");
  const [visibleLimit, setVisibleLimit] = useState(PAGE_SIZE_STEP);
  const [inspectItemSku, setInspectItemSku] = useState<string | null>(null);

  const [confirmedOrder, setConfirmedOrder] = useState<PurchaseOrderOut | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [exportingFormat, setExportingFormat] = useState<"kiotviet-excel" | "pdf" | null>(null);
  const [exportingSupplierExcel, setExportingSupplierExcel] = useState<string | null>(null);
  const [pushingSupplier, setPushingSupplier] = useState<string | null>(null);
  const [reconcilingKiotViet, setReconcilingKiotViet] = useState(false);
  const [pendingPushConfirm, setPendingPushConfirm] = useState<{
    supplier: string;
    itemCount: number;
    totalUnits: number;
    totalVnd: number;
    willAutoConfirm: boolean;
  } | null>(null);
  const [pendingRecalcConfirm, setPendingRecalcConfirm] = useState<PendingRecalcAction | null>(null);
  const [pendingLeaveLockedConfirm, setPendingLeaveLockedConfirm] = useState(false);
  const [supplierPickState, setSupplierPickState] = useState<
    Record<string, { open: boolean; availableSuppliers?: KiotVietSupplierOut[] }>
  >({});
  const [supplierPushFeedback, setSupplierPushFeedback] = useState<
    Record<string, SupplierPushFeedback>
  >({});

  const prevHorizonRef = useRef<HorizonDays>(horizonDays);
  const pendingHandoffHorizonRef = useRef<HorizonDays | null>(null);
  const consumedHandoffNonceRef = useRef<string | null>(null);
  const hydratedOrderIdRef = useRef<number | null>(null);

  const resetKiotVietPushUiState = () => {
    setSupplierPickState({});
    setSupplierPushFeedback({});
    setPendingPushConfirm(null);
  };

  // Consume atomic draftPlanHandoff from Copilot (simulate_scenario / propose_order_draft)
  useEffect(() => {
    if (!draftPlanHandoff) {
      return;
    }
    if (consumedHandoffNonceRef.current === draftPlanHandoff.nonce) {
      setDraftPlanHandoff(null);
      return;
    }
    consumedHandoffNonceRef.current = draftPlanHandoff.nonce;

    const handoff = draftPlanHandoff;
    const roundedBudget = Math.round(handoff.budgetVnd);

    // Guard against horizon-reset effect wiping handed-off overrides (including StrictMode mount)
    pendingHandoffHorizonRef.current =
      handoff.horizonDays !== horizonDays ? handoff.horizonDays : null;
    prevHorizonRef.current = handoff.horizonDays;
    setHorizonDays(handoff.horizonDays);

    if (Number.isFinite(roundedBudget) && roundedBudget > 0) {
      setPresetMode("custom");
      setCustomBudgetVnd(roundedBudget);
      setBudgetInput(roundedBudget.toLocaleString("vi-VN"));
      setCopilotBudgetAppliedVnd(roundedBudget);
    }
    setManualOverrides({ ...handoff.itemOverrides });
    setHandoffSourceNote(normalizeSourceNote(handoff.sourceNote));
    setIncludeSkus(null);
    setConfirmedOrder(null);
    setBudgetError(null);
    setActionError(null);
    resetKiotVietPushUiState();
    setStep(1);
    if (activeTab !== "new") {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.delete("tab");
          return next;
        },
        { replace: true }
      );
    }
    setDraftPlanHandoff(null);
  }, [
    draftPlanHandoff,
    horizonDays,
    activeTab,
    setHorizonDays,
    setDraftPlanHandoff,
    setSearchParams,
  ]);

  // Consume draftBudgetVnd handed over from CopilotDrawer / HomePage
  useEffect(() => {
    if (draftBudgetVnd !== null && draftBudgetVnd > 0) {
      const rounded = Math.round(draftBudgetVnd);
      if (presetMode !== "custom" || customBudgetVnd !== rounded) {
        setPresetMode("custom");
        setCustomBudgetVnd(rounded);
        setBudgetInput(rounded.toLocaleString("vi-VN"));
        setBudgetError(null);
        setManualOverrides({});
        setHandoffSourceNote(null);
        setConfirmedOrder(null);
      }
      setCopilotBudgetAppliedVnd(rounded);
      setDraftBudgetVnd(null);
    }
  }, [draftBudgetVnd, presetMode, customBudgetVnd, setDraftBudgetVnd]);

  // Consume draftOverrides handed over from Inventory / Forecast
  useEffect(() => {
    const keys = Object.keys(draftOverrides);
    if (keys.length > 0) {
      setManualOverrides((prev) => ({ ...prev, ...draftOverrides }));
      setConfirmedOrder(null);
      setDraftOverrides({});
    }
  }, [draftOverrides, setDraftOverrides]);

  // Consume preselectedSkus handed over from Home / Inventory
  useEffect(() => {
    if (preselectedSkus.length > 0) {
      setIncludeSkus((prev) =>
        prev ? Array.from(new Set([...prev, ...preselectedSkus])) : [...preselectedSkus]
      );
      setConfirmedOrder(null);
      setPreselectedSkus([]);
    }
  }, [preselectedSkus, setPreselectedSkus]);

  // Reset manual edits and confirmation when horizon switches externally
  useEffect(() => {
    if (pendingHandoffHorizonRef.current !== null) {
      if (horizonDays === pendingHandoffHorizonRef.current) {
        pendingHandoffHorizonRef.current = null;
        prevHorizonRef.current = horizonDays;
      }
      return;
    }
    if (prevHorizonRef.current !== horizonDays) {
      prevHorizonRef.current = horizonDays;
      setManualOverrides({});
      setHandoffSourceNote(null);
      setConfirmedOrder(null);
      resetKiotVietPushUiState();
      setActionError(null);
    }
  }, [horizonDays]);

  // Hydrate confirmed order once when loading /app/orders?orderId=<id> (survives page reload without trapping Back-to-Step-1)
  useEffect(() => {
    if (activeTab !== "new" || focusedOrderId === null || !ordersCountQuery.data) {
      return;
    }
    if (hydratedOrderIdRef.current === focusedOrderId) {
      return;
    }
    const matched = ordersCountQuery.data.find((o) => o.id === focusedOrderId);
    if (matched) {
      hydratedOrderIdRef.current = focusedOrderId;
      setConfirmedOrder(matched);
      setStep(2);
    }
  }, [activeTab, focusedOrderId, ordersCountQuery.data]);

  // Reset pagination whenever filters/search change
  useEffect(() => {
    setVisibleLimit(PAGE_SIZE_STEP);
  }, [itemFilter, searchQuery, selectedSupplierFilter, horizonDays, presetMode]);

  const posSyncConfigQuery = useQuery<PosSyncConfigOut, ApiError>({
    queryKey: ["pos-sync-config", store?.id],
    queryFn: () =>
      apiRequest<PosSyncConfigOut>("/api/v1/pos-sync/config", {
        method: "GET",
      }),
    enabled: Boolean(store?.id && store?.pos_sync_summary?.connected && !isStaff),
    staleTime: 60_000,
    retry: false,
  });

  const kiotVietSuppliers = useMemo<KiotVietSupplierOut[]>(
    () => posSyncConfigQuery.data?.suppliers ?? [],
    [posSyncConfigQuery.data?.suppliers]
  );

  const optimizePayload = useMemo<OrderOptimizeRequest>(() => {
    const req: OrderOptimizeRequest = {
      horizon_days: horizonDays,
      preset_mode: presetMode,
      risk_level: riskLevel,
    };
    if (presetMode === "custom" && customBudgetVnd !== null && customBudgetVnd > 0) {
      req.budget_vnd = customBudgetVnd;
    }
    if (Object.keys(manualOverrides).length > 0) {
      req.manual_overrides = manualOverrides;
    }
    if (Object.keys(supplierOverrides).length > 0) {
      req.supplier_overrides = supplierOverrides;
    }
    if (includeSkus && includeSkus.length > 0) {
      req.include_skus = includeSkus;
    }
    return req;
  }, [
    horizonDays,
    presetMode,
    customBudgetVnd,
    riskLevel,
    manualOverrides,
    supplierOverrides,
    includeSkus,
  ]);

  const payloadKey = useMemo(() => JSON.stringify(optimizePayload), [optimizePayload]);
  const hasDataset = store ? store.active_upload_id !== null : true;

  const optimizeQuery = useQuery<OrderOptimizeResponse, ApiError>({
    queryKey: ["orders-optimize", payloadKey],
    queryFn: () =>
      apiRequest<OrderOptimizeResponse>("/api/v1/orders/optimize", {
        method: "POST",
        json: optimizePayload,
      }),
    enabled:
      hasDataset &&
      !authLoading &&
      !draftPlanHandoff &&
      (presetMode !== "custom" || (customBudgetVnd !== null && customBudgetVnd > 0)),
    placeholderData: keepPreviousData,
    retry: (failureCount, error) => {
      if (
        error instanceof ApiError &&
        (error.status === 401 || error.status === 402 || error.status === 422)
      ) {
        return false;
      }
      return failureCount < 1;
    },
  });

  const confirmMutation = useMutation<PurchaseOrderOut, ApiError, OrderOptimizeRequest>({
    mutationFn: (payload) =>
      apiRequest<PurchaseOrderOut>("/api/v1/orders", {
        method: "POST",
        json: payload,
      }),
    onSuccess: (order) => {
      hydratedOrderIdRef.current = order.id;
      setConfirmedOrder(order);
      setActionError(null);
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.set("orderId", String(order.id));
          return next;
        },
        { replace: true }
      );
      void queryClient.invalidateQueries({ queryKey: ["orders"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
    },
    onError: (err) => {
      if (err.status !== 402) {
        const message = err.detail || "Chưa lưu được đơn nhập hàng. Vui lòng thử lại.";
        setActionError(message);
        notify.error("Chưa chốt được đơn nhập", message, {
          dedupeKey: "orders-action-error",
        });
      }
    },
  });

  const renameSupplierMutation = useMutation<
    StoreSkuOverrideOut[],
    ApiError,
    { skus: string[]; supplierName: string }
  >({
    mutationFn: ({ skus, supplierName }) =>
      apiRequest<StoreSkuOverrideOut[]>("/api/v1/store/sku-overrides", {
        method: "PATCH",
        json: {
          overrides: skus.map((sku) => ({
            sku,
            supplier_name: supplierName,
          })),
        },
      }),
  });

  const plan = optimizeQuery.data;
  const storeName = store?.name || "Cửa hàng của bạn";

  // Merge in-flight manual/supplier overrides for instant feedback while backend recalculates
  const resolvedItems = useMemo<OrderPlanItemOut[]>(() => {
    if (!plan) {
      return [];
    }
    return plan.items.map((item) => {
      const overriddenQty = manualOverrides[item.sku];
      const nextQty = overriddenQty !== undefined ? overriddenQty : item.order_qty;
      const nextSupplier =
        supplierOverrides[item.sku]?.trim() ||
        item.supplier?.trim() ||
        DEFAULT_SUPPLIER_LABEL;
      const nextSubtotal =
        nextQty === item.order_qty
          ? item.subtotal_vnd
          : Math.round(nextQty * item.purchase_unit_cost);
      return {
        ...item,
        supplier: nextSupplier,
        order_qty: nextQty,
        subtotal_vnd: nextSubtotal,
      };
    });
  }, [plan, manualOverrides, supplierOverrides]);

  const manualEditCount = useMemo(() => {
    if (!plan) {
      return Object.keys(manualOverrides).length;
    }
    let count = 0;
    for (const item of resolvedItems) {
      if (item.order_qty !== item.recommended_qty) {
        count += 1;
      }
    }
    return count;
  }, [plan, resolvedItems, manualOverrides]);

  const effectiveBudgetVnd =
    presetMode === "custom" && customBudgetVnd !== null
      ? customBudgetVnd
      : (plan?.effective_budget_vnd ?? store?.default_budget_vnd ?? 0);

  useEffect(() => {
    if (effectiveBudgetVnd > 0) {
      setActiveBudgetVnd(Math.round(effectiveBudgetVnd));
    }
  }, [effectiveBudgetVnd, setActiveBudgetVnd]);

  useEffect(() => {
    const matched = inspectItemSku
      ? resolvedItems.find((it) => it.sku === inspectItemSku) ?? null
      : null;
    if (matched) {
      setSelectedProduct({ sku: matched.sku, productName: matched.product_name });
    } else {
      setSelectedProduct(null);
    }
    return () => setSelectedProduct(null);
  }, [inspectItemSku, resolvedItems, setSelectedProduct]);

  const selectedItemCount = useMemo(
    () => resolvedItems.filter((item) => item.order_qty > 0).length,
    [resolvedItems]
  );

  const totalCostVnd = useMemo(() => {
    if (!plan) {
      return 0;
    }
    const allMatchServer = resolvedItems.every((item, idx) => {
      const serverItem = plan.items[idx];
      return serverItem && serverItem.order_qty === item.order_qty;
    });
    if (allMatchServer) {
      return plan.total_cost_vnd;
    }
    return resolvedItems.reduce((sum, item) => sum + item.subtotal_vnd, 0);
  }, [plan, resolvedItems]);

  const remainingBudgetVnd = effectiveBudgetVnd - totalCostVnd;
  const budgetUsedPct =
    effectiveBudgetVnd > 0 ? Math.min(999, (totalCostVnd / effectiveBudgetVnd) * 100) : 0;
  const budgetRemainingPct =
    effectiveBudgetVnd > 0 && remainingBudgetVnd > 0
      ? Math.min(100, (remainingBudgetVnd / effectiveBudgetVnd) * 100)
      : 0;

  const {
    projectedRevenueVnd,
    projectedGrossProfitVnd,
    newPurchaseGrossProfitVnd,
    openingStockGrossProfitVnd,
  } = useMemo(() => {
    if (!plan) {
      return {
        projectedRevenueVnd: 0,
        projectedGrossProfitVnd: 0,
        newPurchaseGrossProfitVnd: 0,
        openingStockGrossProfitVnd: 0,
      };
    }
    const allMatchServer = resolvedItems.every((item, idx) => {
      const serverItem = plan.items[idx];
      return serverItem && serverItem.order_qty === item.order_qty;
    });
    if (allMatchServer) {
      return {
        projectedRevenueVnd: plan.projected_revenue_vnd,
        projectedGrossProfitVnd: plan.projected_gross_profit_vnd,
        newPurchaseGrossProfitVnd: plan.new_purchase_gross_profit_vnd ?? 0,
        openingStockGrossProfitVnd: plan.opening_stock_gross_profit_vnd ?? 0,
      };
    }
    let rev = 0;
    let gp = 0;
    let newBuyGp = 0;
    let stockGp = 0;
    for (const item of resolvedItems) {
      const available = Math.max(0, Math.round(item.opening_stock) + item.incoming_stock);
      const sold = Math.min(item.demand, available + item.order_qty);
      const fromStock = Math.min(sold, available);
      const fromBuy = Math.max(0, sold - fromStock);
      const unitMargin = item.ref_price - item.purchase_unit_cost;
      rev += Math.round(sold * item.ref_price);
      const itemStockGp = Math.round(fromStock * unitMargin);
      const itemBuyGp = Math.round(fromBuy * unitMargin);
      stockGp += itemStockGp;
      newBuyGp += itemBuyGp;
      gp += itemStockGp + itemBuyGp;
    }
    return {
      projectedRevenueVnd: rev,
      projectedGrossProfitVnd: gp,
      newPurchaseGrossProfitVnd: newBuyGp,
      openingStockGrossProfitVnd: stockGp,
    };
  }, [plan, resolvedItems]);

  // Tab counts
  const tabCounts = useMemo(() => {
    let ordering = 0;
    let urgentUnselected = 0;
    let notRecommended = 0;
    let negativeMargin = 0;
    for (const item of resolvedItems) {
      if (item.is_negative_margin) {
        negativeMargin += 1;
      }
      if (item.order_qty > 0) {
        ordering += 1;
      } else if (isUrgentItem(item)) {
        urgentUnselected += 1;
      } else {
        notRecommended += 1;
      }
    }
    return {
      ordering,
      urgentUnselected,
      notRecommended,
      all: resolvedItems.length,
      negativeMargin,
    };
  }, [resolvedItems]);

  // If current default tab ("ordering") is empty because budget is 0 or no need, auto-show "all"
  const effectiveItemFilter: ItemFilterTab =
    itemFilter === "ordering" && tabCounts.ordering === 0 && tabCounts.all > 0 && !searchQuery
      ? "all"
      : itemFilter;

  // Build effective Step 2 supplier groups (preserving exact Step 1 state & server Zalo text)
  const effectiveSupplierGroups = useMemo<SupplierGroupOut[]>(() => {
    if (confirmedOrder) {
      return confirmedOrder.supplier_groups.map((grp) => ({
        ...grp,
        supplier: grp.supplier?.trim() || DEFAULT_SUPPLIER_LABEL,
      }));
    }
    if (!plan) {
      return [];
    }

    const serverMatchesOverrides = plan.items.every((item) => {
      const manualQty = manualOverrides[item.sku];
      const supOverride = supplierOverrides[item.sku];
      const qtyMatches = manualQty === undefined || manualQty === item.order_qty;
      const supMatches =
        !supOverride ||
        (item.supplier?.trim() || DEFAULT_SUPPLIER_LABEL) === supOverride.trim();
      return qtyMatches && supMatches;
    });

    if (serverMatchesOverrides && plan.supplier_groups.length > 0) {
      return plan.supplier_groups.map((grp) => ({
        ...grp,
        supplier: grp.supplier?.trim() || DEFAULT_SUPPLIER_LABEL,
      }));
    }

    const grouped = new Map<string, OrderPlanItemOut[]>();
    for (const item of resolvedItems) {
      if (item.order_qty <= 0) {
        continue;
      }
      const sup = item.supplier?.trim() || DEFAULT_SUPPLIER_LABEL;
      const list = grouped.get(sup) ?? [];
      list.push(item);
      grouped.set(sup, list);
    }

    return Array.from(grouped.entries())
      .map(([supplier, items]) => {
        const sorted = [...items].sort(
          (a, b) => b.subtotal_vnd - a.subtotal_vnd || a.sku.localeCompare(b.sku)
        );
        const totalVnd = sorted.reduce((sum, it) => sum + it.subtotal_vnd, 0);
        const totalUnits = sorted.reduce((sum, it) => sum + it.order_qty, 0);
        return {
          supplier,
          item_count: sorted.length,
          total_units: totalUnits,
          total_vnd: totalVnd,
          items: sorted,
          zalo_text: buildFallbackZaloText(storeName, horizonDays, supplier, sorted, totalVnd),
        };
      })
      .sort((a, b) => b.total_vnd - a.total_vnd || a.supplier.localeCompare(b.supplier));
  }, [
    confirmedOrder,
    plan,
    manualOverrides,
    supplierOverrides,
    resolvedItems,
    storeName,
    horizonDays,
  ]);

  const availableSuppliers = useMemo(() => {
    const unique = new Set<string>();
    for (const item of resolvedItems) {
      unique.add(item.supplier?.trim() || DEFAULT_SUPPLIER_LABEL);
    }
    return Array.from(unique).sort((a, b) => a.localeCompare(b, "vi"));
  }, [resolvedItems]);

  const filteredItems = useMemo(() => {
    const needle = searchQuery.trim().toLowerCase();
    return resolvedItems.filter((item) => {
      if (effectiveItemFilter === "ordering" && item.order_qty <= 0) {
        return false;
      }
      if (
        effectiveItemFilter === "urgent_unselected" &&
        !(item.order_qty <= 0 && isUrgentItem(item))
      ) {
        return false;
      }
      if (
        effectiveItemFilter === "not_recommended" &&
        (item.order_qty > 0 || isUrgentItem(item))
      ) {
        return false;
      }
      if (selectedSupplierFilter && item.supplier !== selectedSupplierFilter) {
        return false;
      }
      if (needle) {
        const hay =
          `${item.product_name} ${item.sku} ${item.supplier} ${item.decision_reason ?? ""} ${item.reason}`.toLowerCase();
        if (!hay.includes(needle)) {
          return false;
        }
      }
      return true;
    });
  }, [resolvedItems, effectiveItemFilter, selectedSupplierFilter, searchQuery]);

  const visibleItems = useMemo(
    () => filteredItems.slice(0, visibleLimit),
    [filteredItems, visibleLimit]
  );

  const filteredSummary = useMemo(() => {
    let total = 0;
    let activeCount = 0;
    for (const it of filteredItems) {
      if (it.order_qty > 0) {
        activeCount += 1;
        total += it.subtotal_vnd;
      }
    }
    return { activeCount, total };
  }, [filteredItems]);

  const inspectedItem = useMemo(
    () => (inspectItemSku ? resolvedItems.find((it) => it.sku === inspectItemSku) ?? null : null),
    [inspectItemSku, resolvedItems]
  );

  const hasAnyPushedPo = useMemo(() => {
    if (!confirmedOrder?.kiotviet_po_sync) {
      return false;
    }
    return Object.values(confirmedOrder.kiotviet_po_sync).some(
      (entry) => entry.status === "draft" || entry.status === "completed"
    );
  }, [confirmedOrder]);

  const pushedPoCount = useMemo(() => {
    if (!confirmedOrder?.kiotviet_po_sync) {
      return 0;
    }
    return Object.values(confirmedOrder.kiotviet_po_sync).filter(
      (entry) => entry.status === "draft" || entry.status === "completed"
    ).length;
  }, [confirmedOrder]);

  const hasTimeoutError = useMemo(
    () => Object.values(supplierPushFeedback).some((fb) => fb.tone === "error" && fb.isTimeout),
    [supplierPushFeedback]
  );

  // Separate negative-margin warning from operational warnings so banner stays clean
  const nonNegativeWarnings = useMemo(() => {
    const raw = confirmedOrder ? confirmedOrder.warnings : (plan?.warnings ?? []);
    return raw.filter((w) => !w.includes("giá nhập cao hơn giá bán"));
  }, [confirmedOrder, plan]);

  const executeRecalcAction = async (action: PendingRecalcAction) => {
    if (action.kind === "horizon") {
      pendingHandoffHorizonRef.current = null;
      setManualOverrides({});
      setHandoffSourceNote(null);
      setConfirmedOrder(null);
      resetKiotVietPushUiState();
      setActionError(null);
      setHorizonDays(action.horizon);
      return;
    }
    if (action.kind === "preset") {
      setPresetMode(action.mode);
      setCustomBudgetVnd(null);
      setBudgetInput("");
      setBudgetError(null);
      setCopilotBudgetAppliedVnd(null);
      setManualOverrides({});
      setHandoffSourceNote(null);
      setConfirmedOrder(null);
      resetKiotVietPushUiState();
      setActionError(null);
      return;
    }
    if (action.kind === "custom_budget") {
      setBudgetError(null);
      setPresetMode("custom");
      setCustomBudgetVnd(action.budgetVnd);
      setBudgetInput(Math.round(action.budgetVnd).toLocaleString("vi-VN"));
      writeLastOrderBudget(store?.id, action.budgetVnd);
      setCopilotBudgetAppliedVnd(null);
      setManualOverrides({});
      setHandoffSourceNote(null);
      setConfirmedOrder(null);
      resetKiotVietPushUiState();
      setActionError(null);
      if (action.saveDefault) {
        try {
          await apiRequest("/api/v1/store", {
            method: "PATCH",
            json: { default_budget_vnd: action.budgetVnd },
          });
          await refreshMe();
          void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
          notify.success(`Đã áp dụng và lưu ngân sách mặc định ${formatVnd(action.budgetVnd)}.`);
        } catch {
          // Keep custom budget applied even if default save fails.
        }
      }
    }
  };

  const requestRecalc = (action: PendingRecalcAction) => {
    if (manualEditCount > 0) {
      setPendingRecalcConfirm(action);
      return;
    }
    void executeRecalcAction(action);
  };

  const handleRequestHorizonChange = (nextDays: HorizonDays) => {
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để đổi khung kế hoạch.");
      return;
    }
    requestRecalc({ kind: "horizon", horizon: nextDays });
  };

  const handleQuickPickBudget = (amountVnd: number) => {
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tính lại đơn nhập hàng.");
      return;
    }
    setBudgetInput(amountVnd.toLocaleString("vi-VN"));
    setBudgetError(null);
    requestRecalc({
      kind: "custom_budget",
      budgetVnd: amountVnd,
      saveDefault: false,
    });
  };

  const handleCustomBudgetSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tính lại đơn nhập hàng.");
      return;
    }
    const parsed = parseBudgetInput(budgetInput);
    if (parsed === null) {
      setBudgetError("Vui lòng nhập số tiền vốn lớn hơn 0.");
      return;
    }
    requestRecalc({
      kind: "custom_budget",
      budgetVnd: parsed,
      saveDefault: false,
    });
  };

  const applySkuQuantity = (item: OrderPlanItemOut, nextQty: number) => {
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để chỉnh số lượng đơn nhập.");
      return;
    }
    if (item.is_negative_margin) {
      notify.warning(
        "Mặt hàng bị khóa nhập",
        `${item.product_name} đang có giá nhập cao hơn hoặc bằng giá bán.`
      );
      return;
    }
    const clamped = Math.max(0, Math.round(nextQty));
    setManualOverrides((prev) => {
      const next = { ...prev };
      if (clamped === item.recommended_qty) {
        delete next[item.sku];
      } else {
        next[item.sku] = clamped;
      }
      return next;
    });
    setConfirmedOrder(null);
    resetKiotVietPushUiState();
    setActionError(null);
  };

  const notifyExcludedWithUndo = (item: OrderPlanItemOut, previousQty: number) => {
    if (previousQty <= 0) {
      return;
    }
    notify.info(`Đã bỏ chọn ${item.product_name}`, `Số lượng đã đặt về 0 ${item.unit}.`, {
      dedupeKey: `exclude-item-${item.sku}`,
      durationMs: 6000,
      action: {
        label: "Hoàn tác",
        onClick: () => {
          applySkuQuantity(item, previousQty);
        },
      },
    });
  };

  const handleExcludeItem = (item: OrderPlanItemOut) => {
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để chỉnh số lượng đơn nhập.");
      return;
    }
    if (item.is_negative_margin || item.order_qty <= 0) {
      return;
    }
    const prevQty = item.order_qty;
    applySkuQuantity(item, 0);
    notifyExcludedWithUndo(item, prevQty);
  };

  const handleCommitQtyDirect = (item: OrderPlanItemOut, nextQty: number) => {
    const prevQty = item.order_qty;
    applySkuQuantity(item, nextQty);
    if (nextQty === 0 && prevQty > 0) {
      notifyExcludedWithUndo(item, prevQty);
    }
  };

  const handleStepItemQty = (item: OrderPlanItemOut, direction: -1 | 1) => {
    if (item.is_negative_margin) {
      return;
    }
    const packSize = Math.max(1, item.pack_size || 1);
    const moq = Math.max(1, item.minimum_order_qty || 1);
    const currentQty = manualOverrides[item.sku] ?? item.order_qty;

    let nextQty: number;
    if (direction > 0) {
      if (currentQty === 0) {
        nextQty = Math.max(moq, packSize);
        if (nextQty % packSize !== 0) {
          nextQty = Math.ceil(nextQty / packSize) * packSize;
        }
      } else {
        nextQty = currentQty + packSize;
      }
    } else {
      const reduced = currentQty - packSize;
      nextQty = reduced < moq ? 0 : reduced;
    }
    applySkuQuantity(item, nextQty);
    if (nextQty === 0 && currentQty > 0) {
      notifyExcludedWithUndo(item, currentQty);
    }
  };

  const handleRestoreSingleItem = (sku: string) => {
    setManualOverrides((prev) => {
      if (!(sku in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[sku];
      return next;
    });
    setConfirmedOrder(null);
    resetKiotVietPushUiState();
  };

  const handleRestoreAllSuggestions = () => {
    setManualOverrides({});
    setHandoffSourceNote(null);
    setConfirmedOrder(null);
    resetKiotVietPushUiState();
    setActionError(null);
    notify.success("Đã khôi phục toàn bộ số lượng theo gợi ý ban đầu.");
  };

  const handleGoToStep2 = () => {
    if (selectedItemCount === 0 && !confirmedOrder) {
      return;
    }
    setActionError(null);
    setStep(2);
    if (
      typeof window !== "undefined" &&
      typeof window.scrollTo === "function" &&
      !/jsdom/i.test(window.navigator?.userAgent ?? "")
    ) {
      window.scrollTo({ top: 0 });
    }
  };

  const handleBackToStep1 = () => {
    if (confirmedOrder && hasAnyPushedPo) {
      setPendingLeaveLockedConfirm(true);
      return;
    }
    setStep(1);
  };

  const handleStartNewBatch = () => {
    hydratedOrderIdRef.current = null;
    setConfirmedOrder(null);
    resetKiotVietPushUiState();
    setActionError(null);
    clearOrderIdParam();
    setStep(1);
  };

  const handleRenameSupplier = async (
    group: SupplierGroupOut,
    nextSupplierName: string
  ): Promise<boolean> => {
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để đổi nhà cung cấp.");
      return false;
    }
    const skus = group.items.map((item) => item.sku);
    setActionError(null);
    try {
      await renameSupplierMutation.mutateAsync({ skus, supplierName: nextSupplierName });
      setSupplierOverrides((prev) => {
        const next = { ...prev };
        for (const sku of skus) {
          next[sku] = nextSupplierName;
        }
        return next;
      });
      setConfirmedOrder(null);
      resetKiotVietPushUiState();
      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      notify.success(`Đã đổi nhà cung cấp sang ${nextSupplierName}.`);
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status !== 402) {
        const message = err.detail || "Không lưu được nhà cung cấp. Vui lòng thử lại.";
        setActionError(message);
        notify.error("Chưa thực hiện được thao tác", message, {
          dedupeKey: "orders-action-error",
        });
      }
      return false;
    }
  };

  const handleCopyZalo = async (group: SupplierGroupOut): Promise<boolean> => {
    if (isExpired && !confirmedOrder) {
      triggerPaywall(
        "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để sao chép tin nhắn gửi nhà cung cấp qua Zalo."
      );
      return false;
    }
    const supplierName = group.supplier?.trim() || DEFAULT_SUPPLIER_LABEL;
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
        const message = "Trình duyệt chưa hỗ trợ sao chép tự động. Vui lòng thử lại.";
        setActionError(message);
        notify.error("Chưa sao chép được", message, { dedupeKey: "orders-action-error" });
        return false;
      }
      await navigator.clipboard.writeText(group.zalo_text);
      setActionError(null);
      notify.success(`Đã chép tin nhắn gửi ${supplierName}`, undefined, {
        dedupeKey: `copy-zalo-${supplierName}`,
      });
      return true;
    } catch {
      const message = "Không sao chép được vào bộ nhớ tạm. Vui lòng kiểm tra quyền trình duyệt.";
      setActionError(message);
      notify.error("Chưa sao chép được", message, { dedupeKey: "orders-action-error" });
      return false;
    }
  };

  const handleConfirmOrder = async () => {
    if (isExpired) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để chốt và lưu đơn nhập hàng.");
      return;
    }
    setActionError(null);
    try {
      const saved = await confirmMutation.mutateAsync(optimizePayload);
      notify.success(`Đã chốt và lưu đơn nhập ${formatOrderCode(saved.id)}.`);
    } catch {
      // Handled in confirmMutation.onError or 402 paywall listener.
    }
  };

  // Export KiotViet Excel: if already confirmed -> official PO file; if NOT confirmed -> DRAFT preview WITHOUT silent confirmation!
  const handleExportKiotVietExcel = async (supplier?: string) => {
    if (isExpired && !confirmedOrder) {
      triggerPaywall(
        "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tải tệp Excel nhập KiotViet."
      );
      return;
    }
    setActionError(null);
    if (supplier) {
      setExportingSupplierExcel(supplier);
    } else {
      setExportingFormat("kiotviet-excel");
    }
    try {
      const groupCount = effectiveSupplierGroups.length;
      if (confirmedOrder) {
        await triggerAuthenticatedKiotVietExcelDownload(
          confirmedOrder.id,
          supplier,
          confirmedOrder.supplier_groups.length >= 2
        );
        notify.success(
          supplier
            ? `Đã tải Excel KiotViet cho ${supplier} (${formatOrderCode(confirmedOrder.id)}).`
            : `Đã tải tệp Excel KiotViet cho đơn ${formatOrderCode(confirmedOrder.id)}.`
        );
      } else {
        await triggerDraftPreviewDownload(
          "kiotviet-excel",
          optimizePayload,
          supplier,
          groupCount >= 2
        );
        notify.success(
          supplier
            ? `Đã tải bản nháp Excel cho ${supplier} (chưa chốt đơn).`
            : "Đã tải bản nháp Excel KiotViet (trạng thái đơn vẫn giữ Chưa chốt)."
        );
      }
    } catch (err) {
      if (err instanceof ApiError && err.status !== 402) {
        const message =
          err.detail || "Chưa tải được tệp Excel nhập KiotViet. Vui lòng thử lại.";
        setActionError(message);
        notify.error("Chưa tải được tệp Excel", message, {
          dedupeKey: "orders-action-error",
        });
      }
    } finally {
      setExportingSupplierExcel(null);
      setExportingFormat(null);
    }
  };

  // Export PDF: official if confirmed, draft preview if unconfirmed (never silently confirms!)
  const handleExportPdf = async () => {
    if (isExpired && !confirmedOrder) {
      triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tải phiếu PDF.");
      return;
    }
    setActionError(null);
    setExportingFormat("pdf");
    try {
      if (confirmedOrder) {
        await triggerAuthenticatedExportDownload(confirmedOrder.id, "pdf");
        notify.success(`Đã tải phiếu PDF đơn ${formatOrderCode(confirmedOrder.id)}.`);
      } else {
        await triggerDraftPreviewDownload("pdf", optimizePayload);
        notify.success("Đã tải bản nháp PDF tham khảo (đơn hàng vẫn ở trạng thái Chưa chốt).");
      }
    } catch (err) {
      if (err instanceof ApiError && err.status !== 402) {
        const message = err.detail || "Chưa tải được phiếu PDF. Vui lòng thử lại.";
        setActionError(message);
        notify.error("Chưa tải được phiếu PDF", message, { dedupeKey: "orders-action-error" });
      }
    } finally {
      setExportingFormat(null);
    }
  };

  const handleReconcileKiotViet = async () => {
    if (!confirmedOrder || reconcilingKiotViet) {
      return;
    }
    setReconcilingKiotViet(true);
    setActionError(null);
    try {
      const resp = await apiRequest<OrderReconcileKiotVietResponse>(
        `/api/v1/orders/${confirmedOrder.id}/reconcile-kiotviet`,
        { method: "POST" }
      );
      if (resp.order && typeof resp.order === "object") {
        setConfirmedOrder(resp.order as PurchaseOrderOut);
      }
      if (resp.reconciled_suppliers.length > 0) {
        setSupplierPushFeedback((prev) => {
          const next = { ...prev };
          for (const sup of resp.reconciled_suppliers) {
            delete next[sup];
          }
          return next;
        });
      }
      notify.success("Đã đối soát với KiotViet", resp.message);
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.detail || "Không đối soát được trạng thái phiếu trên KiotViet."
          : "Không đối soát được trạng thái phiếu trên KiotViet.";
      notify.error("Đối soát KiotViet chưa thành công", msg);
    } finally {
      setReconcilingKiotViet(false);
    }
  };

  const executePushSupplierToKiotViet = async (
    supplier: string,
    kiotvietSupplierId?: number
  ) => {
    if (isExpired) {
      triggerPaywall(
        "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tạo phiếu nhập tạm trên KiotViet."
      );
      setPendingPushConfirm(null);
      return;
    }
    setActionError(null);
    setPushingSupplier(supplier);
    setSupplierPushFeedback((prev) => {
      if (!(supplier in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[supplier];
      return next;
    });

    try {
      const targetOrder =
        confirmedOrder ?? (await confirmMutation.mutateAsync(optimizePayload));

      const body: {
        supplier: string;
        kiotviet_supplier_id?: number;
        trigger_sync_after: boolean;
      } = {
        supplier,
        trigger_sync_after: true,
      };
      if (typeof kiotvietSupplierId === "number") {
        body.kiotviet_supplier_id = kiotvietSupplierId;
      }

      const response = await apiRequest<OrderPushKiotVietResponse>(
        `/api/v1/orders/${targetOrder.id}/push-kiotviet`,
        {
          method: "POST",
          json: body,
        }
      );

      if (response.order && typeof response.order === "object") {
        setConfirmedOrder(response.order as PurchaseOrderOut);
      } else if (response.pushed) {
        setConfirmedOrder({
          ...targetOrder,
          kiotviet_po_sync: {
            ...(targetOrder.kiotviet_po_sync ?? {}),
            [supplier]: response.pushed,
          },
        });
      }

      setSupplierPickState((prev) => {
        if (!(supplier in prev)) {
          return prev;
        }
        const next = { ...prev };
        delete next[supplier];
        return next;
      });

      const pushedCode = response.pushed?.po_code;
      const pushedSupplierName = response.pushed?.supplier_name || supplier;
      notify.success(
        response.reconciled_existing
          ? "Đã khôi phục phiếu sẵn có trên KiotViet"
          : "Đã tạo phiếu tạm trên KiotViet",
        pushedCode ? `Mã phiếu ${pushedCode} · ${pushedSupplierName}` : response.message,
        { dedupeKey: `push-kiotviet-${supplier}` }
      );

      void queryClient.invalidateQueries({ queryKey: ["inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-list"] });
      void queryClient.invalidateQueries({ queryKey: ["orders-optimize"] });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 402) {
          return;
        }
        if (err.status === 422 && Array.isArray(err.payload?.available_suppliers)) {
          const available = err.payload.available_suppliers as KiotVietSupplierOut[];
          const warnMessage =
            err.detail ||
            "Vui lòng chọn nhà cung cấp KiotViet tương ứng trước khi tạo phiếu tạm.";
          setSupplierPickState((prev) => ({
            ...prev,
            [supplier]: {
              open: true,
              availableSuppliers: available,
            },
          }));
          setSupplierPushFeedback((prev) => ({
            ...prev,
            [supplier]: { tone: "error", text: warnMessage },
          }));
          notify.warning("Cần chọn nhà cung cấp KiotViet", warnMessage, {
            dedupeKey: `push-kiotviet-${supplier}`,
          });
          return;
        }
        const isTimeout = err.status === 504 || /hết thời gian|timeout/i.test(err.detail || "");
        const errMessage =
          err.detail || "Chưa tạo được phiếu tạm trên KiotViet. Vui lòng thử lại.";
        setSupplierPushFeedback((prev) => ({
          ...prev,
          [supplier]: { tone: "error", text: errMessage, isTimeout },
        }));
        notify.error(
          isTimeout ? "KiotViet hết thời gian phản hồi" : "Chưa tạo được phiếu tạm KiotViet",
          errMessage,
          { dedupeKey: `push-kiotviet-${supplier}` }
        );
      } else {
        const errMessage =
          "Kết nối KiotViet bị gián đoạn. Hãy bấm 'Đối soát KiotViet' để kiểm tra trước khi gửi lại.";
        setSupplierPushFeedback((prev) => ({
          ...prev,
          [supplier]: { tone: "error", text: errMessage, isTimeout: true },
        }));
        notify.error("Kết nối KiotViet bị gián đoạn", errMessage, {
          dedupeKey: `push-kiotviet-${supplier}`,
        });
      }
    } finally {
      setPushingSupplier(null);
      setPendingPushConfirm(null);
    }
  };

  const handlePushKiotViet = async (supplier: string, kiotvietSupplierId?: number) => {
    if (isExpired) {
      triggerPaywall(
        "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tạo phiếu nhập tạm trên KiotViet."
      );
      return;
    }

    const pickEntry = supplierPickState[supplier];
    if (
      typeof kiotvietSupplierId !== "number" &&
      supplier !== DEFAULT_SUPPLIER_LABEL &&
      !pickEntry?.open
    ) {
      const matchedGroup = effectiveSupplierGroups.find(
        (grp) => (grp.supplier?.trim() || DEFAULT_SUPPLIER_LABEL) === supplier
      );
      if (matchedGroup) {
        setPendingPushConfirm({
          supplier,
          itemCount: matchedGroup.item_count,
          totalUnits: matchedGroup.total_units,
          totalVnd: matchedGroup.total_vnd,
          willAutoConfirm: !confirmedOrder,
        });
        return;
      }
    }

    await executePushSupplierToKiotViet(supplier, kiotvietSupplierId);
  };

  const is402Error = optimizeQuery.isError && optimizeQuery.error.status === 402;
  const hasStep1StickyBar =
    activeTab === "new" && hasDataset && step === 1 && Boolean(plan) && !is402Error;
  const isMultiSupplierExport = effectiveSupplierGroups.length >= 2;
  const isStep2Busy =
    confirmMutation.isPending ||
    exportingFormat !== null ||
    exportingSupplierExcel !== null ||
    pushingSupplier !== null ||
    reconcilingKiotViet;

  const displayBudgetVnd = confirmedOrder ? confirmedOrder.budget_vnd : effectiveBudgetVnd;
  const displayTotalCostVnd = confirmedOrder ? confirmedOrder.total_cost_vnd : totalCostVnd;
  const displayItemCount = confirmedOrder ? confirmedOrder.item_count : selectedItemCount;

  const renderMobileProductCard = (item: OrderPlanItemOut) => {
    const urgent = isUrgentItem(item);
    const isExcluded = item.order_qty <= 0;
    const explanation = item.decision_reason?.trim() || item.reason;

    return (
      <article
        key={item.sku}
        className={`bg-[#FFFFFF] border rounded-[12px] p-4 space-y-3 ${
          isExcluded ? "border-[#E3E7E4]" : "border-[#E3E7E4]"
        }`}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <button
              type="button"
              onClick={() => setInspectItemSku(item.sku)}
              className="text-left text-sm font-semibold text-[#111C16] hover:text-[#0F7B4F] transition-colors leading-snug cursor-pointer"
            >
              {item.product_name}
            </button>
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-[#526058] tnum">
              <span>{item.supplier}</span>
              <span aria-hidden="true">·</span>
              <span>
                Tồn {formatQty(item.opening_stock)} {item.unit}
              </span>
              {item.incoming_stock > 0 && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="text-[#0F7B4F] font-medium">
                    Đang về +{item.incoming_stock}
                  </span>
                </>
              )}
            </div>
          </div>

          <span
            className={`text-xs font-semibold tnum whitespace-nowrap shrink-0 ${
              urgent
                ? "text-[#C0362C]"
                : item.days_of_cover > 45
                  ? "text-[#B45309]"
                  : "text-[#526058]"
            }`}
          >
            Đủ bán {formatDaysShort(item.days_of_cover)}
          </span>
        </div>

        {/* Status vs Decision badges + Explainable Reason */}
        {(isExcluded || item.is_negative_margin) && (
          <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 space-y-1">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
              {urgent && (
                <span className="px-1.5 py-0.5 rounded bg-[#FEF2F2] text-[#C0362C]">Sắp hết</span>
              )}
              {item.is_negative_margin ? (
                <span className="px-1.5 py-0.5 rounded bg-[#FFFBF2] text-[#B45309]">
                  Giá nhập cao hơn giá bán
                </span>
              ) : (
                <span className="px-1.5 py-0.5 rounded bg-[#FFFFFF] text-[#526058] border border-[#E3E7E4]">
                  Chưa chọn nhập
                </span>
              )}
            </div>
            <p className="text-xs text-[#526058] leading-snug">{explanation}</p>
            <button
              type="button"
              onClick={() => setInspectItemSku(item.sku)}
              className="text-xs font-semibold text-[#0F7B4F] hover:text-[#0B613E] cursor-pointer"
            >
              Xem chi tiết đề xuất
            </button>
          </div>
        )}

        <div className="flex items-center justify-between gap-3 pt-2 border-t border-[#EEF1EF]">
          <div className="text-xs text-[#526058] tnum">
            <span>Giá nhập {formatVnd(item.purchase_unit_cost)}</span>
            <span className="block text-sm font-semibold text-[#111C16] mt-0.5">
              {formatVnd(item.subtotal_vnd)}
            </span>
          </div>

          <QuantityControl
            item={item}
            onStep={handleStepItemQty}
            onCommitDirect={handleCommitQtyDirect}
            onRestore={handleRestoreSingleItem}
            onExclude={handleExcludeItem}
            compact
          />
        </div>
      </article>
    );
  };

  return (
    <div
      className={`space-y-4 ${
        hasStep1StickyBar ? "pb-32 lg:pb-4" : step === 2 ? "pb-24 lg:pb-12" : ""
      }`}
    >
      {/* Workspace Header + Horizon Switcher + 2-Step Segmented Bar */}
      <section className="space-y-3.5">
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
          <div className="space-y-0.5">
            <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.01em] text-[#111C16] leading-tight">
              Nhập hàng
            </h1>
            <p className="text-sm text-[#526058]">
              {activeTab === "history"
                ? "Theo dõi đơn nhập đã lưu và xuất phiếu gửi nhà cung cấp"
                : "Nhập số vốn bạn có, kiểm tra hàng cần nhập và gửi đơn cho nhà cung cấp"}
            </p>
          </div>
          {activeTab === "new" && hasDataset && step === 2 && (
            <div className="shrink-0">
              <HorizonSwitcher variant="light" onSelectHorizon={handleRequestHorizonChange} />
            </div>
          )}
        </div>

        {/* Seasonal Calendar Ticker Banner on OrdersPage (highlights seasonal items to prioritize) */}
        {activeTab === "new" && optimizeQuery.data?.seasonal_advisory && (
          <SeasonalTickerBanner
            advisory={optimizeQuery.data.seasonal_advisory}
            mode="orders"
          />
        )}

        {/* Workspace Sub-tabs: Lập đơn mới | Lịch sử đơn nhập */}
        <div
          role="tablist"
          aria-label="Khu vực quản lý nhập hàng"
          className="flex items-center gap-1 border-b border-[#E3E7E4]"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "new"}
            onClick={() => setActiveTab("new", confirmedOrder ? confirmedOrder.id : null)}
            className={`min-h-[42px] px-4 -mb-px border-b-2 text-sm transition-colors cursor-pointer whitespace-nowrap ${
              activeTab === "new"
                ? "border-[#0F7B4F] text-[#0F7B4F] font-semibold"
                : "border-transparent text-[#526058] hover:text-[#111C16] font-medium"
            }`}
          >
            <span>Lập đơn mới</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "history"}
            onClick={() => setActiveTab("history")}
            className={`min-h-[42px] px-4 -mb-px border-b-2 text-sm inline-flex items-center gap-2 transition-colors cursor-pointer whitespace-nowrap ${
              activeTab === "history"
                ? "border-[#0F7B4F] text-[#0F7B4F] font-semibold"
                : "border-transparent text-[#526058] hover:text-[#111C16] font-medium"
            }`}
          >
            <span>Lịch sử đơn nhập</span>
            {savedOrdersCount > 0 && (
              <span
                className={`px-1.5 py-0.5 rounded-full text-[11px] font-semibold tnum ${
                  activeTab === "history"
                    ? "bg-[#EBF4EF] text-[#0F7B4F]"
                    : "bg-[#ECEFED] text-[#526058]"
                }`}
              >
                {savedOrdersCount}
              </span>
            )}
          </button>
        </div>
      </section>

      {activeTab === "history" ? (
        <OrderHistoryPanel
          initialExpandedOrderId={focusedOrderId}
          onCreateNewOrder={() => {
            setConfirmedOrder(null);
            resetKiotVietPushUiState();
            setActiveTab("new", null);
            setStep(1);
          }}
          onOrderDeleted={(deletedId) => {
            if (confirmedOrder?.id === deletedId) {
              setConfirmedOrder(null);
              resetKiotVietPushUiState();
            }
            if (focusedOrderId === deletedId) {
              clearOrderIdParam();
            }
          }}
        />
      ) : (
        <>

      {/* Unpushed Saved PO Reminder Banner — prevents duplicate PO creation */}
      {hasDataset &&
        plan &&
        isKiotVietConnected &&
        !isStaff &&
        !confirmedOrder &&
        unpushedSavedOrders.length > 0 && (
          <div
            role="status"
            aria-label="Đơn nhập đã lưu chưa tạo phiếu KiotViet"
            className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] border-l-[3.5px] border-l-[#D97706] px-4 py-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-[#9A4A0B]"
          >
            <div className="flex items-start gap-2.5 min-w-0 flex-1">
              <AlertTriangle
                className="w-[18px] h-[18px] text-[#B45309] shrink-0 mt-0.5"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <div className="min-w-0 flex-1 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-semibold leading-snug text-[#9A4A0B] tnum">
                    Bạn đang có đơn {formatOrderCode(unpushedSavedOrders[0].id)} (
                    {formatVnd(unpushedSavedOrders[0].total_cost_vnd)} ·{" "}
                    {unpushedSavedOrders[0].item_count} mặt hàng) đã lưu nhưng chưa tạo phiếu KiotViet
                  </p>
                  {unpushedSavedOrders.length > 1 && (
                    <span className="px-2 py-0.5 rounded-full bg-[#FEF3C7] border border-[#F5D08A] text-[11px] font-semibold text-[#9A4A0B] tnum">
                      +{unpushedSavedOrders.length - 1} đơn khác chưa tạo phiếu
                    </span>
                  )}
                </div>
                <p className="text-xs leading-relaxed text-[#9A4A0B]/90">
                  Các mặt hàng trong đơn chưa đẩy KiotViet chưa được cộng vào Hàng chờ nhập nên vẫn
                  hiện lại ở phương án mới. Hãy mở đơn đã lưu để tạo phiếu tạm KiotViet (hoặc xóa đơn
                  trùng) thay vì chốt thêm lần nữa.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => openOrderInHistory(unpushedSavedOrders[0].id)}
              className="min-h-[38px] px-3.5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer shrink-0 whitespace-nowrap"
            >
              <span>Mở {formatOrderCode(unpushedSavedOrders[0].id)} để tạo phiếu</span>
              <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
            </button>
          </div>
        )}

      {/* Global Action Error */}
      {actionError && (
        <AlertBanner
          tone="error"
          description={actionError}
          closable
          onClose={() => setActionError(null)}
          closeLabel="Đóng cảnh báo lỗi"
        />
      )}

      {/* Empty Dataset / Initial Loading / Expired 402 / Generic Error */}
      {!hasDataset ? (
        <NoDatasetCard
          title="Thêm dữ liệu cửa hàng để tự động lập đơn nhập hàng"
          description="Kết nối KiotViet tự động hoặc tải tệp từ Sapo, MISA, Sổ Bán Hàng, Excel để tính lượng cần nhập và chia phiếu theo nhà cung cấp."
        />
      ) : optimizeQuery.isLoading && !plan ? (
        <OrdersSkeleton />
      ) : is402Error && !plan ? (
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] p-6 sm:p-8 text-center space-y-4">
          <span className="w-12 h-12 rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] inline-flex items-center justify-center mx-auto">
            <Lock className="w-6 h-6" strokeWidth={1.5} aria-hidden="true" />
          </span>
          <div className="space-y-1 max-w-md mx-auto">
            <h2 className="text-lg font-bold text-[#111C16]">
              Gói dùng thử của cửa hàng đã hết hạn
            </h2>
            <p className="text-sm text-[#526058] leading-relaxed">
              Vui lòng nâng cấp gói để tiếp tục lập phương án nhập hàng, tạo phiếu tạm KiotViet và
              xuất Excel, PDF.
            </p>
          </div>
          <button
            type="button"
            onClick={() =>
              triggerPaywall(
                "Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tiếp tục lên đơn nhập hàng."
              )
            }
            className="min-h-[44px] px-5 rounded-[12px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer"
          >
            Nâng cấp gói ngay
          </button>
        </section>
      ) : optimizeQuery.isError && !plan ? (
        <AlertBanner
          tone="error"
          description={
            optimizeQuery.error.detail || "Chưa tính được đơn nhập hàng lúc này. Vui lòng thử lại."
          }
          action={
            <button
              type="button"
              onClick={() => void optimizeQuery.refetch()}
              className="min-h-[40px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold cursor-pointer shrink-0 transition-colors"
            >
              Thử lại
            </button>
          }
        />
      ) : plan && step === 1 ? (
        <>
          {/* Consolidated Handoff Banner (merged into at most 1 strip) */}
          {(handoffSourceNote ||
            copilotBudgetAppliedVnd !== null ||
            (includeSkus && includeSkus.length > 0)) && (
            <div
              role="note"
              className="rounded-[12px] bg-[#FAFBF9] border border-[#DCE5DF] px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5"
            >
              <div className="flex items-start gap-2.5 min-w-0 flex-1 text-sm text-[#111C16]">
                <Info
                  className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                <div className="min-w-0 space-y-0.5">
                  {handoffSourceNote ? (
                    <p className="text-sm text-[#111C16]">{handoffSourceNote}</p>
                  ) : copilotBudgetAppliedVnd !== null ? (
                    <p className="text-sm text-[#111C16]">
                      Đang áp dụng mức vốn{" "}
                      <strong className="tnum font-semibold text-[#0F7B4F]">
                        {formatVnd(copilotBudgetAppliedVnd)}
                      </strong>{" "}
                      từ Trợ lý AI.
                    </p>
                  ) : null}
                  {includeSkus && includeSkus.length > 0 && (
                    <p className="text-xs text-[#526058] tnum">
                      Đang lọc riêng <strong>{includeSkus.length} mặt hàng</strong> bạn đã chọn.
                    </p>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {includeSkus && includeSkus.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setIncludeSkus(null);
                      setConfirmedOrder(null);
                    }}
                    className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#0F7B4F] transition-colors cursor-pointer"
                  >
                    Xem toàn bộ mặt hàng
                  </button>
                )}
                {(handoffSourceNote || copilotBudgetAppliedVnd !== null) && (
                  <button
                    type="button"
                    onClick={() => {
                      setHandoffSourceNote(null);
                      setCopilotBudgetAppliedVnd(null);
                    }}
                    aria-label="Đóng ghi chú đơn nháp"
                    className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#EBF0EC] transition-colors cursor-pointer"
                  >
                    <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Simplified Capital-First Input Card (Wireframe 5.1) */}
          <section
            aria-label="Ngân sách nhập hàng"
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-4 sm:p-5 space-y-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-2.5">
              <div className="space-y-0.5">
                <h2 className="text-base sm:text-[17px] font-semibold text-[#111C16]">
                  Bạn muốn nhập hàng với bao nhiêu vốn?
                </h2>
                <p className="text-xs sm:text-[13px] text-[#526058]">
                  RetailPilot sẽ gợi ý những mặt hàng cần ưu tiên dựa trên số vốn bạn có.
                </p>
              </div>

              <button
                type="button"
                onClick={() => setCompareModalOpen(true)}
                className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FAFBF9] hover:bg-[#EBF4EF] hover:border-[#C6DFD2] text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 transition-colors cursor-pointer whitespace-nowrap"
              >
                <Scale className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>So sánh với phương án khác</span>
              </button>
            </div>

            <form onSubmit={handleCustomBudgetSubmit} className="space-y-3">
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-end">
                <div className="lg:col-span-5 space-y-1.5">
                  <label
                    htmlFor="orders-custom-budget"
                    className="block text-xs font-medium text-[#526058]"
                  >
                    Số tiền bạn có thể chi
                  </label>
                  <div className="relative">
                    <input
                      id="orders-custom-budget"
                      type="text"
                      inputMode="numeric"
                      aria-label="Số tiền bạn có thể chi (VNĐ)"
                      value={budgetInput}
                      onChange={(event) => {
                        setBudgetInput(event.target.value);
                        if (budgetError) {
                          setBudgetError(null);
                        }
                      }}
                      placeholder={
                        effectiveBudgetVnd > 0
                          ? Math.round(effectiveBudgetVnd).toLocaleString("vi-VN")
                          : "Ví dụ: 5.000.000"
                      }
                      className="w-full min-h-[44px] pl-3.5 pr-9 rounded-[10px] border border-[#DCE2DE] bg-[#FFFFFF] text-sm sm:text-base font-semibold text-[#111C16] placeholder:text-[#8A968E] tnum focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none"
                    />
                    <span className="absolute right-3.5 top-1/2 -translate-y-1/2 text-xs font-semibold text-[#6E7B73] pointer-events-none">
                      đ
                    </span>
                  </div>
                </div>

                <div className="lg:col-span-4 space-y-1.5">
                  <span className="block text-xs font-medium text-[#526058]">
                    Bạn muốn nhập đủ bán trong bao lâu?
                  </span>
                  <HorizonSwitcher variant="light" onSelectHorizon={handleRequestHorizonChange} />
                </div>

                <div className="lg:col-span-3">
                  <button
                    type="submit"
                    className="w-full min-h-[44px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer whitespace-nowrap"
                  >
                    <span>Gợi ý hàng cần nhập</span>
                    <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                  </button>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2.5 pt-0.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs text-[#6E7B73] mr-0.5">Chọn nhanh:</span>
                  {QUICK_BUDGET_PICKS.map((pick) => {
                    const isSelected =
                      effectiveBudgetVnd > 0 &&
                      Math.abs(effectiveBudgetVnd - pick.amountVnd) < 50_000;
                    return (
                      <button
                        key={pick.amountVnd}
                        type="button"
                        onClick={() => handleQuickPickBudget(pick.amountVnd)}
                        className={`min-h-[32px] px-3 rounded-full border text-xs font-semibold tnum transition-colors cursor-pointer ${
                          isSelected
                            ? "border-[#0F7B4F] bg-[#EBF4EF] text-[#0F7B4F]"
                            : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16]"
                        }`}
                      >
                        {pick.label}
                      </button>
                    );
                  })}
                </div>
                <p className="text-xs text-[#6E7B73]">
                  Bạn có thể thay đổi số lượng trước khi đặt hàng.
                </p>
              </div>
            </form>
            {budgetError && <p className="text-xs font-medium text-[#C0362C]">{budgetError}</p>}
          </section>

          {/* Compact Combined Operational Alert Strip (Negative Margin & Missing Cost) */}
          {(tabCounts.negativeMargin > 0 ||
            ((plan.missing_cost_count ?? 0) > 0 && !store?.is_demo_mode)) && (
            <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] border-l-[3px] border-l-[#D97706] px-4 py-2.5 flex flex-col md:flex-row md:items-center md:justify-between gap-2 text-xs sm:text-[13px]">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[#111C16]">
                <AlertTriangle
                  className="w-4 h-4 text-[#B45309] shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                {tabCounts.negativeMargin > 0 && (
                  <span>
                    <strong className="tnum">{tabCounts.negativeMargin} mặt hàng</strong> bị khóa do
                    giá nhập cao hơn hoặc bằng giá bán
                  </span>
                )}
                {tabCounts.negativeMargin > 0 &&
                  (plan.missing_cost_count ?? 0) > 0 &&
                  !store?.is_demo_mode && (
                    <span className="text-[#B45309]/50" aria-hidden="true">
                      ·
                    </span>
                  )}
                {(plan.missing_cost_count ?? 0) > 0 && !store?.is_demo_mode && (
                  <span className="text-[#526058]">
                    <strong className="text-[#111C16] tnum">
                      {plan.missing_cost_count} mặt hàng
                    </strong>{" "}
                    chưa có giá nhập
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3 shrink-0">
                {tabCounts.negativeMargin > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setItemFilter("not_recommended");
                      setSelectedSupplierFilter("");
                      setSearchQuery("");
                    }}
                    className="font-semibold text-[#B45309] hover:text-[#92400E] inline-flex items-center gap-1 whitespace-nowrap cursor-pointer"
                  >
                    <span>Xem mặt hàng bị khóa</span>
                    <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                  </button>
                )}
                {(plan.missing_cost_count ?? 0) > 0 && !store?.is_demo_mode && (
                  <Link
                    to="/app/settings?section=quality"
                    className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] whitespace-nowrap"
                  >
                    Bổ sung giá vốn →
                  </Link>
                )}
              </div>
            </div>
          )}

          {nonNegativeWarnings.length > 0 && (
            <AlertBanner tone="warning">
              <div className="space-y-1">
                {nonNegativeWarnings.map((warning) => (
                  <p key={warning} className="leading-relaxed">
                    {warning}
                  </p>
                ))}
              </div>
            </AlertBanner>
          )}

          {/* Product Review Workspace Card (Desktop Data Table + Mobile Cards) */}
          <section
            aria-label="Rà soát hàng nhập"
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
          >
            {/* Card Header + Progressive Disclosure Controls */}
            <div className="p-4 sm:p-5 border-b border-[#E3E7E4] space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2.5">
                <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                  <h2 className="text-base font-semibold text-[#111C16]">
                    Danh sách hàng cần nhập
                  </h2>
                  <span className="text-xs text-[#526058] tnum">
                    {selectedItemCount} mặt hàng được đề xuất
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {manualEditCount > 0 && (
                    <button
                      type="button"
                      onClick={handleRestoreAllSuggestions}
                      className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      <span>Khôi phục gợi ý ({manualEditCount})</span>
                    </button>
                  )}

                  {!showExtraFilters && tabCounts.urgentUnselected > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setShowExtraFilters(true);
                        setItemFilter("urgent_unselected");
                      }}
                      className="min-h-[34px] px-3 rounded-[8px] bg-[#FEF2F2] border border-[#FECACA] hover:bg-[#FDE6E6] text-xs font-semibold text-[#C0362C] transition-colors cursor-pointer tnum"
                    >
                      Sắp hết chưa chọn ({tabCounts.urgentUnselected})
                    </button>
                  )}

                  {tabCounts.all > tabCounts.ordering && (
                    <button
                      type="button"
                      onClick={() => {
                        if (showExtraFilters) {
                          setShowExtraFilters(false);
                          setItemFilter("ordering");
                          setSearchQuery("");
                          setSelectedSupplierFilter("");
                        } else {
                          setShowExtraFilters(true);
                        }
                      }}
                      className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] hover:text-[#111C16] transition-colors cursor-pointer tnum"
                    >
                      {showExtraFilters
                        ? "Chỉ xem hàng cần nhập"
                        : `Tìm & xem thêm mặt hàng khác (${tabCounts.all - tabCounts.ordering})`}
                    </button>
                  )}
                </div>
              </div>

              {/* Expanded Filter Tabs + Search & Supplier Select (Progressive Disclosure) */}
              {(showExtraFilters || effectiveItemFilter !== "ordering" || Boolean(searchQuery) || Boolean(selectedSupplierFilter)) && (
                <div className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-3 pt-1">
                  <div
                    role="tablist"
                    aria-label="Nhóm trạng thái mặt hàng"
                    className="flex flex-wrap items-center gap-1.5"
                  >
                    {(
                      [
                        {
                          value: "ordering",
                          label: `Cần nhập (${tabCounts.ordering})`,
                          highlight: false,
                        },
                        {
                          value: "urgent_unselected",
                          label: `Sắp hết chưa chọn (${tabCounts.urgentUnselected})`,
                          highlight: tabCounts.urgentUnselected > 0,
                        },
                        {
                          value: "not_recommended",
                          label: `Chưa cần nhập (${tabCounts.notRecommended})`,
                          highlight: false,
                        },
                        {
                          value: "all",
                          label: `Tất cả (${tabCounts.all})`,
                          highlight: false,
                        },
                      ] as const
                    ).map((tab) => {
                      const active = effectiveItemFilter === tab.value;
                      return (
                        <button
                          key={tab.value}
                          type="button"
                          role="tab"
                          aria-selected={active}
                          onClick={() => setItemFilter(tab.value)}
                          className={`min-h-[36px] px-3 rounded-[9px] text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap tnum ${
                            active
                              ? "bg-[#0F7B4F] text-[#FFFFFF] border border-[#0F7B4F]"
                              : tab.highlight
                                ? "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA] hover:bg-[#FDE6E6]"
                                : "bg-[#FFFFFF] text-[#526058] border border-[#E3E7E4] hover:text-[#111C16] hover:bg-[#F6F7F6]"
                          }`}
                        >
                          {tab.label}
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 shrink-0">
                    <div className="relative flex-1 sm:w-[220px]">
                      <Search
                        className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                        strokeWidth={1.6}
                        aria-hidden="true"
                      />
                      <input
                        type="search"
                        value={searchQuery}
                        onChange={(event) => setSearchQuery(event.target.value)}
                        aria-label="Tìm tên hàng hoặc mã hàng"
                        placeholder="Tìm tên hoặc mã hàng..."
                        className="w-full h-[36px] pl-9 pr-8 rounded-[9px] bg-[#FFFFFF] text-[13px] text-[#111C16] placeholder:text-[#6E7B73] border border-[#E3E7E4] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none"
                      />
                      {searchQuery && (
                        <button
                          type="button"
                          onClick={() => setSearchQuery("")}
                          aria-label="Xóa từ khóa tìm kiếm"
                          className="w-8 h-8 absolute right-0.5 top-1/2 -translate-y-1/2 inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] cursor-pointer"
                        >
                          <X className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                        </button>
                      )}
                    </div>

                    <Select
                      id="orders-supplier-filter"
                      aria-label="Lọc theo nhà cung cấp"
                      value={selectedSupplierFilter}
                      onChange={(event) => setSelectedSupplierFilter(event.target.value)}
                      wrapperClassName="w-full sm:w-[195px]"
                    >
                      <option value="">Tất cả nhà cung cấp</option>
                      {availableSuppliers.map((sup) => (
                        <option key={sup} value={sup}>
                          {sup}
                        </option>
                      ))}
                    </Select>
                  </div>
                </div>
              )}

              {/* Contextual hint when inspecting "Sắp hết chưa chọn" */}
              {effectiveItemFilter === "urgent_unselected" && filteredItems.length > 0 && (
                <p className="text-xs text-[#526058] bg-[#FAFBF9] border border-[#E3E7E4] rounded-[8px] px-3 py-2">
                  Đây là các mặt hàng còn ít ngày đủ bán nhưng chưa có số lượng nhập trong ngân
                  sách hiện tại. Xem lý do ngay dưới từng mặt hàng hoặc bấm vào tên hàng để xem chi
                  tiết.
                </p>
              )}
            </div>

            {/* Empty Filter State */}
            {filteredItems.length === 0 ? (
              <div className="p-8 text-center space-y-3">
                <p className="text-sm sm:text-base font-semibold text-[#111C16]">
                  {effectiveItemFilter === "urgent_unselected"
                    ? "Không có mặt hàng sắp hết nào bị bỏ sót"
                    : "Không tìm thấy mặt hàng phù hợp"}
                </p>
                <p className="text-xs sm:text-sm text-[#526058]">
                  {effectiveItemFilter === "urgent_unselected"
                    ? "Toàn bộ mặt hàng sắp hết đủ điều kiện đã được phân bổ trong phương án này."
                    : "Thử đổi nhóm lọc, nhà cung cấp hoặc xóa từ khóa tìm kiếm."}
                </p>
                {(searchQuery || selectedSupplierFilter || effectiveItemFilter !== "all") && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchQuery("");
                      setSelectedSupplierFilter("");
                      setItemFilter("all");
                    }}
                    className="min-h-[38px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-semibold text-[#0F7B4F] cursor-pointer"
                  >
                    Xem tất cả mặt hàng
                  </button>
                )}
              </div>
            ) : (
              <>
                {/* Desktop Data Table */}
                <div className="hidden lg:block overflow-x-auto">
                  <table className="w-full text-sm border-collapse">
                    <thead>
                      <tr className="bg-[#FAFBF9] border-b border-[#E3E7E4] text-xs text-[#6E7B73]">
                        <th className="py-2.5 pl-5 pr-3 text-left font-medium">Mặt hàng</th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Tồn kho
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Đang về
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Đủ bán
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Giá nhập
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Số lượng nhập
                        </th>
                        <th className="py-2.5 pl-3 pr-5 text-right font-medium whitespace-nowrap">
                          Thành tiền
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EEF1EF]">
                      {visibleItems.map((item) => {
                        const urgent = isUrgentItem(item);
                        const isExcluded = item.order_qty <= 0;
                        const explanation = item.decision_reason?.trim() || item.reason;
                        const showExplainInline =
                          isExcluded ||
                          item.is_negative_margin ||
                          item.over_order_qty > 0 ||
                          item.pack_violation;

                        return (
                          <tr
                            key={item.sku}
                            className={`transition-colors hover:bg-[#FAFBF9] ${
                              isExcluded ? "bg-[#FFFFFF]" : "bg-[#FFFFFF]"
                            }`}
                          >
                            <td className="py-3 pl-5 pr-3 align-top">
                              <div className="space-y-1 max-w-[380px]">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => setInspectItemSku(item.sku)}
                                    className="text-left font-semibold text-[#111C16] hover:text-[#0F7B4F] transition-colors leading-snug cursor-pointer"
                                  >
                                    {item.product_name}
                                  </button>
                                  {urgent && isExcluded && (
                                    <span className="px-1.5 py-0.5 rounded bg-[#FEF2F2] text-[#C0362C] text-[11px] font-semibold">
                                      Sắp hết
                                    </span>
                                  )}
                                  {item.is_negative_margin && (
                                    <span className="px-1.5 py-0.5 rounded bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] text-[11px] font-semibold">
                                      Giá nhập &ge; giá bán
                                    </span>
                                  )}
                                </div>

                                <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-[#6E7B73]">
                                  <span>{item.supplier}</span>
                                  {!showExplainInline && explanation && (
                                    <>
                                      <span aria-hidden="true">·</span>
                                      <span className="truncate max-w-[230px]" title={explanation}>
                                        {explanation}
                                      </span>
                                    </>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => setInspectItemSku(item.sku)}
                                    className="font-medium text-[#0F7B4F] hover:underline cursor-pointer"
                                  >
                                    Tại sao?
                                  </button>
                                </div>

                                {showExplainInline && (
                                  <div className="pt-0.5 flex items-start gap-1.5 text-xs text-[#526058] leading-snug">
                                    <Info
                                      className="w-3.5 h-3.5 text-[#6E7B73] shrink-0 mt-0.5"
                                      strokeWidth={1.7}
                                      aria-hidden="true"
                                    />
                                    <span>
                                      {explanation}{" "}
                                      <button
                                        type="button"
                                        onClick={() => setInspectItemSku(item.sku)}
                                        className="font-semibold text-[#0F7B4F] hover:text-[#0B613E] cursor-pointer"
                                      >
                                        Xem chi tiết
                                      </button>
                                    </span>
                                  </div>
                                )}
                              </div>
                            </td>

                            <td className="py-3 px-3 text-right align-top tnum whitespace-nowrap text-[#111C16]">
                              {formatQty(item.opening_stock)} {item.unit}
                            </td>

                            <td className="py-3 px-3 text-right align-top tnum whitespace-nowrap">
                              {item.incoming_stock > 0 ? (
                                <span className="font-medium text-[#0F7B4F]">
                                  +{item.incoming_stock}
                                </span>
                              ) : (
                                <span className="text-[#94A199]">—</span>
                              )}
                            </td>

                            <td className="py-3 px-3 text-right align-top tnum whitespace-nowrap">
                              <span
                                className={`font-medium ${
                                  urgent
                                    ? "text-[#C0362C]"
                                    : item.days_of_cover > 45
                                      ? "text-[#B45309]"
                                      : "text-[#526058]"
                                }`}
                              >
                                {formatDaysShort(item.days_of_cover)}
                              </span>
                            </td>

                            <td className="py-3 px-3 text-right align-top tnum whitespace-nowrap text-[#526058]">
                              {formatVnd(item.purchase_unit_cost)}
                            </td>

                            <td className="py-3 px-3 text-right align-top whitespace-nowrap">
                              <QuantityControl
                                item={item}
                                onStep={handleStepItemQty}
                                onCommitDirect={handleCommitQtyDirect}
                                onRestore={handleRestoreSingleItem}
                                onExclude={handleExcludeItem}
                                compact
                              />
                            </td>

                            <td className="py-3 pl-3 pr-5 text-right align-top tnum whitespace-nowrap">
                              <span
                                className={`font-semibold ${
                                  item.order_qty > 0 ? "text-[#111C16]" : "text-[#94A199]"
                                }`}
                              >
                                {formatVnd(item.subtotal_vnd)}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Mobile Product Cards */}
                <div className="lg:hidden p-3.5 space-y-2.5 bg-[#F6F7F6]">
                  {visibleItems.map(renderMobileProductCard)}
                </div>

                {/* Pagination Load More for Large SKU Catalogs */}
                {filteredItems.length > visibleLimit && (
                  <div className="px-5 py-3 border-t border-[#E3E7E4] bg-[#FAFBF9] flex items-center justify-between gap-3 text-xs text-[#526058]">
                    <span className="tnum">
                      Đang hiển thị {visibleItems.length} / {filteredItems.length} mặt hàng
                    </span>
                    <button
                      type="button"
                      onClick={() => setVisibleLimit((prev) => prev + PAGE_SIZE_STEP)}
                      className="min-h-[34px] px-3.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs font-semibold text-[#0F7B4F] cursor-pointer"
                    >
                      Xem thêm {Math.min(PAGE_SIZE_STEP, filteredItems.length - visibleLimit)} mặt
                      hàng
                    </button>
                  </div>
                )}

                {/* Table Footer Subtotal */}
                <div className="px-5 py-3 border-t border-[#E3E7E4] bg-[#FFFFFF] flex items-center justify-between gap-4 text-sm">
                  <span className="text-[#526058] tnum">
                    {filteredSummary.activeCount > 0
                      ? `${filteredSummary.activeCount} mặt hàng đang nhập trong danh sách này`
                      : `${filteredItems.length} mặt hàng hiển thị`}
                  </span>
                  <span className="font-bold text-[#111C16] tnum">
                    {formatVnd(filteredSummary.total)}
                  </span>
                </div>
              </>
            )}
          </section>

          {/* Upgraded Sleek Sticky Bottom Summary Bar */}
          <section
            aria-label="Tổng kết phương án nhập hàng"
            className="fixed bottom-[58px] inset-x-0 z-20 bg-[#FFFFFF]/95 backdrop-blur-sm border-t border-[#D6DDD8] shadow-[0_-6px_24px_rgba(17,28,22,0.08)] lg:sticky lg:bottom-3 lg:inset-x-auto lg:border lg:border-[#D6DDD8] lg:rounded-[12px] lg:shadow-[0_8px_28px_rgba(17,28,22,0.10)]"
          >
            {/* Top 3px Budget Utilization Accent Bar */}
            <div className="h-[3px] w-full bg-[#ECEFED] lg:rounded-t-[12px] overflow-hidden">
              <div
                className={`h-full transition-all duration-200 ${
                  remainingBudgetVnd < 0 ? "bg-[#D97706]" : "bg-[#0F7B4F]"
                }`}
                style={{ width: `${Math.min(100, Math.max(0, budgetUsedPct))}%` }}
              />
            </div>

            <div className="max-w-[1200px] mx-auto px-3.5 py-2 lg:px-5 lg:py-3 flex items-center justify-between gap-3 lg:gap-4">
              <div className="min-w-0 flex-1 lg:grid lg:grid-cols-3 lg:items-center lg:gap-x-6">
                <div className="min-w-0">
                  <span className="hidden lg:block text-[11px] font-medium text-[#6E7B73] tnum">
                    Tổng tiền nhập · {selectedItemCount} mặt hàng
                  </span>
                  <span className="block text-base sm:text-[17px] font-bold text-[#111C16] tnum whitespace-nowrap leading-snug">
                    {formatVnd(totalCostVnd)}
                  </span>
                  <span className="block lg:hidden text-[11px] text-[#526058] tnum truncate">
                    {selectedItemCount} mặt hàng ·{" "}
                    {remainingBudgetVnd >= 0
                      ? `Còn ${formatVnd(remainingBudgetVnd)}`
                      : `Vượt ${formatVnd(Math.abs(remainingBudgetVnd))}`}
                  </span>
                </div>

                <div className="hidden lg:block">
                  <span className="block text-[11px] font-medium text-[#6E7B73] tnum">
                    {remainingBudgetVnd >= 0
                      ? `Ngân sách còn lại (${budgetRemainingPct.toFixed(1).replace(".", ",")}%)`
                      : "Vượt ngân sách"}
                  </span>
                  <span
                    className={`block text-[17px] font-bold tnum whitespace-nowrap leading-snug ${
                      remainingBudgetVnd >= 0 ? "text-[#0F7B4F]" : "text-[#B45309]"
                    }`}
                  >
                    {formatVnd(Math.abs(remainingBudgetVnd))}
                  </span>
                </div>

                <div className="hidden lg:block">
                  <div className="flex items-center gap-1 text-[11px] font-medium text-[#6E7B73]">
                    <span>Lãi gộp dự kiến ({horizonDays} ngày)</span>
                    <GrossProfitInfoPopover
                      horizonDays={horizonDays}
                      projectedRevenueVnd={projectedRevenueVnd}
                      projectedGrossProfitVnd={projectedGrossProfitVnd}
                      newPurchaseGrossProfitVnd={newPurchaseGrossProfitVnd}
                      openingStockGrossProfitVnd={openingStockGrossProfitVnd}
                      align="top"
                    />
                  </div>
                  <span className="block text-[17px] font-bold text-[#0F7B4F] tnum whitespace-nowrap leading-snug">
                    {formatApproxVnd(projectedGrossProfitVnd)}
                  </span>
                </div>
              </div>

              <button
                type="button"
                disabled={selectedItemCount === 0}
                onClick={handleGoToStep2}
                className="min-h-[42px] px-4 lg:px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-colors cursor-pointer shrink-0"
              >
                <span>Xem đơn theo nhà cung cấp</span>
                <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              </button>
            </div>
          </section>
        </>
      ) : plan && step === 2 ? (
        <>
          {/* Step 2 Top Order Overview Card (Wireframe #5 & #8) */}
          <section
            aria-label="Rà soát đơn nhập hàng"
            className={`rounded-[12px] border p-5 sm:p-6 space-y-4 ${
              confirmedOrder
                ? "bg-[#F5FAF7] border-[#0F7B4F]/45"
                : "bg-[#FFFFFF] border-[#E3E7E4]"
            }`}
          >
            <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold text-[#111C16]">Rà soát đơn nhập hàng</h2>
                  {confirmedOrder ? (
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#0F7B4F] text-[#FFFFFF] text-xs font-semibold tnum">
                      <CheckCircle2 className="w-3.5 h-3.5" strokeWidth={1.9} aria-hidden="true" />
                      <span>Đã chốt đơn · {formatOrderCode(confirmedOrder.id)}</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-[#F1F3F1] border border-[#E3E7E4] text-[#526058] text-xs font-medium">
                      Đang chỉnh sửa · Chưa chốt đơn
                    </span>
                  )}
                </div>
                <p className="text-xs sm:text-sm text-[#526058] tnum">
                  Kế hoạch {confirmedOrder ? confirmedOrder.horizon_days : horizonDays} ngày ·{" "}
                  {effectiveSupplierGroups.length} nhà cung cấp · {displayItemCount} mặt hàng
                </p>
                {confirmedOrder && (
                  <p className="text-xs text-[#0F7B4F] font-medium pt-0.5">
                    {formatApprovalStamp(confirmedOrder.approval_stamp)}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={handleBackToStep1}
                  className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-semibold text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                >
                  <ArrowLeft className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                  <span>Quay lại chỉnh số lượng</span>
                </button>

                {confirmedOrder && (
                  <>
                    <button
                      type="button"
                      onClick={() => openOrderInHistory(confirmedOrder.id)}
                      className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-semibold text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                    >
                      <span>Xem lịch sử đơn</span>
                    </button>
                    <button
                      type="button"
                      onClick={handleStartNewBatch}
                      className="min-h-[38px] px-3.5 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-xs sm:text-sm font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                    >
                      <span>Lên đợt nhập mới</span>
                    </button>
                  </>
                )}
              </div>
            </div>

            {/* 3 Financial Metrics */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-3 border-t border-[#E3E7E4]">
              <div>
                <span className="block text-xs text-[#6E7B73]">Ngân sách</span>
                <span className="block text-xl font-bold text-[#111C16] tnum">
                  {formatVnd(displayBudgetVnd)}
                </span>
              </div>

              <div>
                <span className="block text-xs text-[#6E7B73]">Tổng tiền nhập</span>
                <span className="block text-xl font-bold text-[#111C16] tnum">
                  {formatVnd(displayTotalCostVnd)}
                </span>
              </div>

              <div>
                <div className="flex items-center gap-1 text-xs text-[#6E7B73]">
                  <span>Lãi gộp dự kiến ({horizonDays} ngày)</span>
                  <GrossProfitInfoPopover
                    horizonDays={horizonDays}
                    projectedRevenueVnd={projectedRevenueVnd}
                    projectedGrossProfitVnd={projectedGrossProfitVnd}
                    newPurchaseGrossProfitVnd={newPurchaseGrossProfitVnd}
                    openingStockGrossProfitVnd={openingStockGrossProfitVnd}
                    align="bottom"
                  />
                </div>
                <span className="block text-xl font-bold text-[#0F7B4F] tnum">
                  {formatApproxVnd(projectedGrossProfitVnd)}
                </span>
              </div>
            </div>

            {/* Consolidated Confirmation & Export/Send Menu (Mục 5.3) */}
            {effectiveSupplierGroups.length > 0 && (
              <div className="pt-3.5 border-t border-[#E3E7E4] space-y-2.5">
                <div className="flex flex-col sm:flex-row flex-wrap items-stretch sm:items-center gap-2.5">
                  {!confirmedOrder &&
                    (isPublicSandbox ? (
                      <Link
                        to="/register"
                        className="min-h-[42px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors whitespace-nowrap"
                      >
                        <ShoppingCart className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                        <span>Tạo tài khoản miễn phí để lưu đơn</span>
                      </Link>
                    ) : (
                      <button
                        type="button"
                        disabled={isStep2Busy}
                        onClick={() => void handleConfirmOrder()}
                        className="min-h-[42px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer whitespace-nowrap"
                      >
                        <ShoppingCart className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                        <span>
                          {confirmMutation.isPending
                            ? "Đang chốt & lưu đơn..."
                            : "Xác nhận & lưu đơn nhập"}
                        </span>
                      </button>
                    ))}

                  <div ref={exportMenuRef} className="relative">
                    <button
                      type="button"
                      disabled={isStep2Busy}
                      aria-haspopup="menu"
                      aria-expanded={exportMenuOpen}
                      onClick={() => setExportMenuOpen((prev) => !prev)}
                      className={`w-full sm:w-auto min-h-[42px] px-4 rounded-[9px] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer whitespace-nowrap disabled:opacity-50 ${
                        confirmedOrder
                          ? "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]"
                          : "border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                      }`}
                    >
                      <Download className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                      <span>
                        {exportingFormat
                          ? "Đang tạo tệp..."
                          : confirmedOrder
                            ? "Xuất & gửi đơn"
                            : "Xuất bản nháp"}
                      </span>
                      <ChevronDown
                        className={`w-4 h-4 shrink-0 transition-transform ${
                          exportMenuOpen ? "rotate-180" : ""
                        }`}
                        strokeWidth={1.8}
                        aria-hidden="true"
                      />
                    </button>

                    {exportMenuOpen && (
                      <div
                        role="menu"
                        aria-label="Tùy chọn xuất và gửi đơn nhập"
                        className="absolute left-0 sm:right-0 sm:left-auto mt-2 w-[260px] rounded-[11px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_14px_34px_rgba(17,28,22,0.14)] p-1.5 z-40 space-y-0.5"
                      >
                        <button
                          type="button"
                          role="menuitem"
                          onClick={() => {
                            setExportMenuOpen(false);
                            void handleExportKiotVietExcel();
                          }}
                          className="w-full min-h-[38px] px-3 rounded-[8px] hover:bg-[#F6F7F6] text-left text-xs sm:text-[13px] font-medium text-[#111C16] flex items-center gap-2.5 cursor-pointer"
                        >
                          <FileSpreadsheet className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                          <span>
                            {isMultiSupplierExport
                              ? `Tải tệp nén Excel (${effectiveSupplierGroups.length} nhà cung cấp)`
                              : "Tải tệp Excel đơn nhập"}
                          </span>
                        </button>

                        <button
                          type="button"
                          role="menuitem"
                          onClick={() => {
                            setExportMenuOpen(false);
                            void handleExportPdf();
                          }}
                          className="w-full min-h-[38px] px-3 rounded-[8px] hover:bg-[#F6F7F6] text-left text-xs sm:text-[13px] font-medium text-[#111C16] flex items-center gap-2.5 cursor-pointer"
                        >
                          <FileText className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                          <span>Tải PDF phiếu nhập hàng</span>
                        </button>

                        {confirmedOrder && isKiotVietConnected && !isStaff && (hasAnyPushedPo || hasTimeoutError) && (
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => {
                              setExportMenuOpen(false);
                              void handleReconcileKiotViet();
                            }}
                            className="w-full min-h-[38px] px-3 rounded-[8px] hover:bg-[#F6F7F6] text-left text-xs sm:text-[13px] font-medium text-[#111C16] flex items-center gap-2.5 cursor-pointer"
                          >
                            <RefreshCw
                              className={`w-4 h-4 text-[#0F7B4F] shrink-0 ${
                                reconcilingKiotViet ? "animate-spin" : ""
                              }`}
                              strokeWidth={1.7}
                              aria-hidden="true"
                            />
                            <span>Đối soát trạng thái KiotViet</span>
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {!confirmedOrder ? (
                  <p className="text-xs text-[#6E7B73]">
                    Tải bản nháp Excel/PDF chỉ để kiểm tra và không làm thay đổi trạng thái đơn.
                    Bấm <strong>Chốt &amp; lưu đơn nhập</strong> để lưu mã đơn cố định trước khi
                    nhập kho.
                  </p>
                ) : hasAnyPushedPo ? (
                  <p className="text-xs text-[#526058]">
                    Đã đẩy phiếu tạm KiotViet cho{" "}
                    <strong className="tnum">
                      {pushedPoCount}/{effectiveSupplierGroups.length}
                    </strong>{" "}
                    nhà cung cấp. Các dòng đã chốt được giữ cố định để tránh tạo trùng phiếu.
                  </p>
                ) : isKiotVietConnected && !isStaff ? (
                  <p className="text-xs text-[#526058]">
                    Đơn <strong className="tnum">{formatOrderCode(confirmedOrder.id)}</strong> đã được
                    lưu vào Lịch sử. Bạn có thể bấm <strong>Tạo phiếu KiotViet</strong> ở từng nhà
                    cung cấp bên dưới.
                  </p>
                ) : (
                  <p className="text-xs text-[#526058]">
                    Đơn <strong className="tnum">{formatOrderCode(confirmedOrder.id)}</strong> đã
                    được lưu cố định vào Lịch sử đơn nhập. Bạn có thể tải Excel/PDF hoặc sao chép
                    tin nhắn Zalo gửi từng nhà cung cấp bên dưới.
                  </p>
                )}
              </div>
            )}
          </section>

          {/* Operational Warnings in Step 2 */}
          {nonNegativeWarnings.length > 0 && (
            <AlertBanner tone="warning">
              <div className="space-y-1">
                {nonNegativeWarnings.map((warning) => (
                  <p key={warning} className="leading-relaxed">
                    {warning}
                  </p>
                ))}
              </div>
            </AlertBanner>
          )}

          {/* Supplier Slip Cards */}
          {effectiveSupplierGroups.length === 0 ? (
            <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-8 text-center space-y-3">
              <p className="text-base font-semibold text-[#111C16]">
                Chưa có mặt hàng nào được chọn để tạo phiếu gửi nhà cung cấp
              </p>
              <p className="text-sm text-[#526058]">
                Quay lại Bước 1 để tăng số lượng ít nhất 1 mặt hàng cần nhập.
              </p>
              <button
                type="button"
                onClick={() => setStep(1)}
                className="min-h-[42px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 cursor-pointer"
              >
                <ArrowLeft className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
                <span>Quay lại Bước 1</span>
              </button>
            </section>
          ) : (
            <section aria-label="Danh sách phiếu theo nhà cung cấp" className="space-y-4">
              {effectiveSupplierGroups.map((group) => {
                const pickEntry = supplierPickState[group.supplier];
                const poSyncEntry = confirmedOrder?.kiotviet_po_sync?.[group.supplier] ?? null;
                return (
                  <SupplierSlipCard
                    key={group.supplier}
                    group={group}
                    onRenameSupplier={handleRenameSupplier}
                    onCopyZalo={handleCopyZalo}
                    disabled={isStep2Busy}
                    canRename={!confirmedOrder}
                    kiotVietConnected={isKiotVietConnected}
                    isStaff={isStaff}
                    kiotVietSuppliers={kiotVietSuppliers}
                    poSyncEntry={poSyncEntry}
                    isPushingKiotViet={pushingSupplier === group.supplier}
                    isReconcilingKiotViet={reconcilingKiotViet}
                    isExportingExcel={exportingSupplierExcel === group.supplier}
                    pushFeedback={supplierPushFeedback[group.supplier] ?? null}
                    needsSupplierPick={Boolean(pickEntry?.open)}
                    availableSuppliersOverride={pickEntry?.availableSuppliers}
                    onPushKiotViet={(supplier, kiotvietSupplierId) =>
                      void handlePushKiotViet(supplier, kiotvietSupplierId)
                    }
                    onReconcileKiotViet={
                      confirmedOrder ? () => void handleReconcileKiotViet() : undefined
                    }
                    onExportKiotVietExcel={(supplier) => void handleExportKiotVietExcel(supplier)}
                  />
                );
              })}
            </section>
          )}
        </>
      ) : null}
        </>
      )}

      {/* Explainable Product Detail Drawer */}
      <OrderItemDetailDrawer
        item={inspectedItem}
        horizonDays={horizonDays}
        onClose={() => setInspectItemSku(null)}
        onRestoreRecommended={handleRestoreSingleItem}
        onSetQuantity={handleCommitQtyDirect}
        onChangeOrderQty={(newQty) => {
          if (inspectedItem) {
            handleCommitQtyDirect(inspectedItem, newQty);
          }
        }}
        kiotVietConnected={isKiotVietConnected}
        canEditBuyingTerms={!isStaff && !isExpired}
        onSaveBuyingTerms={async (sku, terms) => {
          try {
            await apiRequest("/api/v1/store/sku-overrides", {
              method: "PATCH",
              json: {
                overrides: [
                  {
                    sku,
                    pack_size: terms.pack_size,
                    minimum_order_qty: terms.minimum_order_qty,
                  },
                ],
              },
            });
            setManualOverrides((prev) => {
              if (!(sku in prev)) {
                return prev;
              }
              const next = { ...prev };
              delete next[sku];
              return next;
            });
            await Promise.all([
              queryClient.invalidateQueries({ queryKey: ["orders-optimize"] }),
              queryClient.invalidateQueries({ queryKey: ["orders-compare-budgets"] }),
              queryClient.invalidateQueries({ queryKey: ["inventory"] }),
              queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] }),
            ]);
            notify.success(
              "Đã lưu quy cách nhập hàng",
              `Áp dụng quy cách ${terms.pack_size} · tối thiểu ${terms.minimum_order_qty} và cập nhật lại phương án.`
            );
            return null;
          } catch (err) {
            const msg =
              err instanceof ApiError
                ? err.detail
                : "Không thể lưu quy cách nhập lúc này. Vui lòng thử lại.";
            notify.error("Lưu quy cách thất bại", msg);
            return msg;
          }
        }}
      />

      {/* Confirm Modal: Push Draft PO to KiotViet (explicitly warns if order will auto-confirm!) */}
      <ConfirmModal
        open={pendingPushConfirm !== null}
        tone="primary"
        title="Tạo phiếu tạm trên KiotViet?"
        description={
          pendingPushConfirm?.willAutoConfirm
            ? "Đơn nhập này chưa chốt. Khi xác nhận, hệ thống sẽ tự động chốt & lưu đơn cố định và tạo Phiếu nhập tạm trên KiotViet cho nhà cung cấp bên dưới."
            : "Kiểm tra nhanh thông tin phiếu nhập trước khi tạo Phiếu tạm trên gian hàng KiotViet của bạn."
        }
        details={
          pendingPushConfirm
            ? [
                { label: "Nhà cung cấp", value: pendingPushConfirm.supplier },
                {
                  label: "Số lượng mặt hàng",
                  value: `${pendingPushConfirm.itemCount} mặt hàng`,
                },
                {
                  label: "Tổng tiền dự chi",
                  value: formatVnd(pendingPushConfirm.totalVnd),
                },
              ]
            : undefined
        }
        note="Phiếu được tạo ở trạng thái Phiếu tạm trên KiotViet và chưa cộng tồn kho thực tế cho đến khi bạn xác nhận nhập kho trên KiotViet."
        confirmLabel={
          pendingPushConfirm?.willAutoConfirm
            ? "Chốt đơn & tạo phiếu tạm"
            : "Xác nhận tạo phiếu tạm"
        }
        loadingLabel="Đang tạo phiếu tạm..."
        loading={
          pendingPushConfirm !== null && pushingSupplier === pendingPushConfirm.supplier
        }
        onConfirm={() => {
          if (pendingPushConfirm) {
            void executePushSupplierToKiotViet(pendingPushConfirm.supplier);
          }
        }}
        onCancel={() => {
          if (pushingSupplier === null) {
            setPendingPushConfirm(null);
          }
        }}
      />

      {/* Confirm Modal: Changing Budget / Horizon / Risk after Manual Edits */}
      <ConfirmModal
        open={pendingRecalcConfirm !== null}
        tone="warning"
        title="Tính lại đơn và ghi đè chỉnh sửa thủ công?"
        description={`Bạn đang có ${manualEditCount} mặt hàng đã chỉnh số lượng thủ công. Khi thay đổi ngân sách hoặc khung kế hoạch, hệ thống sẽ tính lại phương án mới theo dữ liệu tối ưu.`}
        confirmLabel="Tính lại phương án mới"
        cancelLabel="Giữ số lượng đang chỉnh"
        onConfirm={() => {
          const action = pendingRecalcConfirm;
          setPendingRecalcConfirm(null);
          if (action) {
            void executeRecalcAction(action);
          }
        }}
        onCancel={() => setPendingRecalcConfirm(null)}
      />

      {/* Confirm Modal: Going Back to Step 1 after Partial KiotViet Push */}
      <ConfirmModal
        open={pendingLeaveLockedConfirm}
        tone="warning"
        title="Đơn này đã tạo phiếu tạm trên KiotViet"
        description={
          confirmedOrder
            ? `Đơn ${formatOrderCode(confirmedOrder.id)} đã có phiếu tạm đẩy sang KiotViet nên các dòng đã chốt được khóa để tránh tạo phiếu trùng. Quay lại Bước 1 sẽ tách sang một phương án nháp mới (giữ nguyên đơn ${formatOrderCode(confirmedOrder.id)} trong lịch sử).`
            : "Quay lại Bước 1 sẽ bắt đầu phương án nháp mới."
        }
        confirmLabel="Tạo phương án nháp mới"
        cancelLabel="Ở lại đơn hiện tại"
        onConfirm={() => {
          setPendingLeaveLockedConfirm(false);
          handleStartNewBatch();
        }}
        onCancel={() => setPendingLeaveLockedConfirm(false)}
      />

      {/* Compare Budgets Modal */}
      {compareModalOpen &&
        plan &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            role="dialog"
            aria-modal="true"
            aria-label="So sánh phương án vốn nhập hàng"
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#111C16]/45 backdrop-blur-[1px]"
            onClick={(event) => {
              if (event.target === event.currentTarget) {
                setCompareModalOpen(false);
              }
            }}
          >
            <div className="w-full max-w-[780px] max-h-[90vh] overflow-y-auto rounded-[16px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-xl p-4 sm:p-5 space-y-3">
              <div className="flex items-center justify-between gap-3 pb-2 border-b border-[#EEF1EF]">
                <div>
                  <h3 className="text-base font-semibold text-[#111C16]">
                    So sánh các mức vốn nhập hàng
                  </h3>
                  <p className="text-xs text-[#526058]">
                    Xem sự đánh đổi giữa tiền vốn bỏ ra, nguy cơ hết hàng và lãi gộp dự kiến.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setCompareModalOpen(false)}
                  aria-label="Đóng so sánh các mức vốn"
                  className="w-9 h-9 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
                >
                  <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                </button>
              </div>

              <BudgetComparisonCard
                horizonDays={horizonDays}
                riskLevel={riskLevel}
                currentBudgetVnd={plan.effective_budget_vnd}
                enabled={hasDataset && !isExpired && compareModalOpen}
                isInsideModal
                onApplyBudget={(nextBudgetVnd) => {
                  if (isExpired) {
                    setCompareModalOpen(false);
                    triggerPaywall("Gói dùng thử đã hết hạn. Vui lòng nâng cấp để tính lại đơn nhập hàng.");
                    return;
                  }
                  const rounded = Math.round(nextBudgetVnd);
                  setBudgetInput(rounded.toLocaleString("vi-VN"));
                  requestRecalc({
                    kind: "custom_budget",
                    budgetVnd: rounded,
                    saveDefault: false,
                  });
                  setCompareModalOpen(false);
                }}
              />
            </div>
          </div>,
          document.body
        )}
    </div>
  );
}
