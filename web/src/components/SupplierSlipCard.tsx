import {
  AlertCircle,
  Check,
  Copy,
  FileSpreadsheet,
  Loader2,
  Pencil,
  RefreshCw,
  RotateCcw,
  Send,
  Store,
  X,
} from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";

import {
  formatVnd,
  type KiotVietPoSyncEntryOut,
  type KiotVietSupplierOut,
} from "../lib/api";
import { AlertBanner } from "./AlertBanner";

export const DEFAULT_SUPPLIER_LABEL = "Nhà cung cấp chung";

export interface OrderPlanItemOut {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  reason: string;
  inventory_status?: "low" | "overstock" | "healthy";
  reason_codes?: string[];
  decision_reason?: string;
  opening_stock: number;
  incoming_stock: number;
  days_of_cover: number;
  demand: number;
  unmet_need: number;
  recommended_qty: number;
  order_qty: number;
  over_order_qty: number;
  purchase_unit_cost: number;
  ref_price: number;
  subtotal_vnd: number;
  projected_gross_profit_vnd: number;
  new_purchase_gross_profit_vnd?: number;
  sold_from_stock?: number;
  sold_from_buy?: number;
  pack_size: number;
  minimum_order_qty: number;
  is_negative_margin: boolean;
  pack_violation: boolean;
  delivery_violation?: boolean;
}

export interface SupplierGroupOut {
  supplier: string;
  item_count: number;
  total_units: number;
  total_vnd: number;
  items: OrderPlanItemOut[];
  zalo_text: string;
}

export interface SupplierPushFeedback {
  tone: "success" | "error";
  text: string;
  isTimeout?: boolean;
}

export interface SupplierSlipCardProps {
  group: SupplierGroupOut;
  onRenameSupplier: (
    group: SupplierGroupOut,
    nextSupplierName: string
  ) => Promise<boolean> | boolean;
  onCopyZalo: (group: SupplierGroupOut) => Promise<boolean> | boolean;
  disabled?: boolean;
  canRename?: boolean;
  kiotVietConnected?: boolean;
  isStaff?: boolean;
  kiotVietSuppliers?: KiotVietSupplierOut[];
  poSyncEntry?: KiotVietPoSyncEntryOut | null;
  isPushingKiotViet?: boolean;
  isReconcilingKiotViet?: boolean;
  isExportingExcel?: boolean;
  pushFeedback?: SupplierPushFeedback | null;
  needsSupplierPick?: boolean;
  availableSuppliersOverride?: KiotVietSupplierOut[];
  onPushKiotViet?: (supplier: string, kiotvietSupplierId?: number) => void;
  onReconcileKiotViet?: () => void;
  onExportKiotVietExcel?: (supplier: string) => void;
  orderConfirmed?: boolean;
  orderReceived?: boolean;
}

function foldVietnamese(text: string): string {
  return text
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

export function SupplierSlipCard({
  group,
  onRenameSupplier,
  onCopyZalo,
  disabled = false,
  canRename = true,
  kiotVietConnected,
  isStaff = false,
  kiotVietSuppliers,
  poSyncEntry = null,
  isPushingKiotViet = false,
  isReconcilingKiotViet = false,
  isExportingExcel = false,
  pushFeedback = null,
  needsSupplierPick = false,
  availableSuppliersOverride,
  onPushKiotViet,
  onReconcileKiotViet,
  onExportKiotVietExcel,
  orderConfirmed = false,
  orderReceived = false,
}: SupplierSlipCardProps) {
  const inputId = useId();
  const renameDatalistId = useId();
  const pickerSelectId = useId();
  const supplierName = group.supplier?.trim() || DEFAULT_SUPPLIER_LABEL;
  const [editing, setEditing] = useState(false);
  const [draftName, setDraftName] = useState(supplierName);
  const [renameError, setRenameError] = useState<string | null>(null);
  const [savingRename, setSavingRename] = useState(false);
  const [copied, setCopied] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(Boolean(needsSupplierPick));
  const [selectedKiotVietSupplierId, setSelectedKiotVietSupplierId] = useState("");
  const [pickerError, setPickerError] = useState<string | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  const isDefaultSupplier = supplierName === DEFAULT_SUPPLIER_LABEL;

  const effectiveKiotVietSuppliers = useMemo<KiotVietSupplierOut[]>(() => {
    if (availableSuppliersOverride && availableSuppliersOverride.length > 0) {
      return availableSuppliersOverride;
    }
    return kiotVietSuppliers ?? [];
  }, [availableSuppliersOverride, kiotVietSuppliers]);

  const renameSuggestions = useMemo<string[]>(() => {
    const seen = new Set<string>();
    const names: string[] = [];
    for (const sup of effectiveKiotVietSuppliers) {
      const clean = sup.name?.trim();
      if (clean && !seen.has(clean)) {
        seen.add(clean);
        names.push(clean);
      }
    }
    return names;
  }, [effectiveKiotVietSuppliers]);

  const matchedKiotVietSupplier = useMemo<KiotVietSupplierOut | null>(() => {
    if (isDefaultSupplier || effectiveKiotVietSuppliers.length === 0) {
      return null;
    }
    const target = foldVietnamese(supplierName);
    return (
      effectiveKiotVietSuppliers.find((sup) => {
        if (foldVietnamese(sup.name) === target) {
          return true;
        }
        if (sup.code && foldVietnamese(sup.code) === target) {
          return true;
        }
        return false;
      }) ?? null
    );
  }, [effectiveKiotVietSuppliers, isDefaultSupplier, supplierName]);

  const requiresSupplierPick =
    Boolean(needsSupplierPick) ||
    (effectiveKiotVietSuppliers.length > 0 &&
      (isDefaultSupplier || matchedKiotVietSupplier === null));

  useEffect(() => {
    setDraftName(supplierName);
    setCopied(false);
    setSelectedKiotVietSupplierId("");
    setPickerError(null);
  }, [supplierName]);

  useEffect(() => {
    if (needsSupplierPick) {
      setPickerOpen(true);
      setPickerError(null);
    } else {
      setPickerOpen(false);
    }
  }, [needsSupplierPick, availableSuppliersOverride]);

  useEffect(() => {
    if (poSyncEntry && (poSyncEntry.status === "draft" || poSyncEntry.status === "completed")) {
      setPickerOpen(false);
      setPickerError(null);
    }
  }, [poSyncEntry]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const handleStartEdit = () => {
    if (disabled || !canRename) {
      return;
    }
    setDraftName(supplierName === DEFAULT_SUPPLIER_LABEL ? "" : supplierName);
    setRenameError(null);
    setEditing(true);
  };

  const handleCancelEdit = () => {
    setEditing(false);
    setRenameError(null);
    setDraftName(supplierName);
  };

  const handleRenameSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = draftName.trim();
    if (!cleaned) {
      setRenameError("Vui lòng nhập hoặc chọn nhà cung cấp.");
      return;
    }
    if (cleaned === supplierName) {
      setEditing(false);
      setRenameError(null);
      return;
    }
    setSavingRename(true);
    setRenameError(null);
    try {
      const ok = await onRenameSupplier(group, cleaned);
      if (ok) {
        setEditing(false);
      }
    } finally {
      setSavingRename(false);
    }
  };

  const handleCopyClick = async () => {
    if (disabled) {
      return;
    }
    const ok = await onCopyZalo(group);
    if (!ok) {
      return;
    }
    setCopied(true);
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = window.setTimeout(() => {
      setCopied(false);
      copyTimerRef.current = null;
    }, 2500);
  };

  const handlePushButtonClick = () => {
    if (disabled || isPushingKiotViet || !kiotVietConnected || !onPushKiotViet) {
      return;
    }
    if (requiresSupplierPick) {
      setPickerError(null);
      setPickerOpen((prev) => !prev);
      return;
    }
    onPushKiotViet(supplierName);
  };

  const handleConfirmPickerPush = () => {
    if (disabled || isPushingKiotViet || !onPushKiotViet) {
      return;
    }
    const parsedId = Number(selectedKiotVietSupplierId);
    if (!selectedKiotVietSupplierId || !Number.isFinite(parsedId) || parsedId <= 0) {
      setPickerError("Vui lòng chọn một nhà cung cấp trên KiotViet.");
      return;
    }
    setPickerError(null);
    onPushKiotViet(supplierName, parsedId);
  };

  const showKiotVietControl =
    !isStaff && (kiotVietConnected !== undefined || Boolean(poSyncEntry) || Boolean(onPushKiotViet));
  const showBadge = showKiotVietControl || Boolean(orderReceived);
  const hasPrimaryPushAction =
    !orderReceived &&
    showKiotVietControl &&
    Boolean(kiotVietConnected) &&
    (!poSyncEntry || poSyncEntry.status === "cancelled");
  const showInlinePicker =
    pickerOpen &&
    !orderReceived &&
    !isStaff &&
    Boolean(kiotVietConnected) &&
    (!poSyncEntry || poSyncEntry.status === "cancelled");

  // Resolve lifecycle status badge
  const lifecycleBadge = (() => {
    if (isPushingKiotViet) {
      return {
        label: "Đang tạo phiếu...",
        className: "bg-[#FEF3C7] text-[#92400E] border border-[#FDE68A]",
      };
    }
    if (poSyncEntry?.status === "completed") {
      return {
        label: poSyncEntry.po_code ? `Đã nhập kho · ${poSyncEntry.po_code}` : "Đã nhập kho",
        className: "bg-[#0F7B4F] text-[#FFFFFF] border border-[#0F7B4F]",
      };
    }
    if (poSyncEntry?.status === "draft") {
      return {
        label: poSyncEntry.po_code
          ? `Đã tạo phiếu tạm · ${poSyncEntry.po_code}`
          : "Đã tạo phiếu tạm",
        className: "bg-[#FEF3C7] text-[#92400E] border border-[#FDE68A]",
      };
    }
    if (poSyncEntry?.status === "cancelled") {
      return {
        label: poSyncEntry.po_code ? `Phiếu đã hủy · ${poSyncEntry.po_code}` : "Phiếu đã hủy",
        className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      };
    }
    if (orderReceived) {
      return {
        label: "Đã nhận hàng",
        className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
      };
    }
    if (pushFeedback?.tone === "error") {
      return {
        label: pushFeedback.isTimeout ? "Cần đối soát" : "Lỗi tạo phiếu",
        className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      };
    }
    return {
      label: orderConfirmed ? "Chưa gửi sang KiotViet" : "Chưa tạo phiếu KiotViet",
      className: "bg-[#F1F3F1] text-[#526058] border border-[#E3E7E4]",
    };
  })();

  const supplierSubtitle = (() => {
    const base = `${group.item_count} mặt hàng`;
    if (!kiotVietConnected) {
      return base;
    }
    if (matchedKiotVietSupplier) {
      return `${base} · Nhà cung cấp KiotViet`;
    }
    return `${base} · Chưa liên kết nhà cung cấp KiotViet`;
  })();

  return (
    <article className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4">
      {/* Supplier Header */}
      <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          <span
            className="w-9 h-9 rounded-[10px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0 mt-0.5"
            aria-hidden="true"
          >
            <Store className="w-4 h-4" strokeWidth={1.7} />
          </span>
          <div className="min-w-0 space-y-0.5">
            <h3 className="text-base sm:text-[17px] font-semibold text-[#111C16] leading-snug">
              {supplierName}
            </h3>
            <p className="text-xs text-[#526058] tnum">{supplierSubtitle}</p>
            {requiresSupplierPick && !showInlinePicker && hasPrimaryPushAction && (
              <p className="text-[11px] text-[#6E7B73] leading-snug">
                Bấm «Tạo phiếu tạm KiotViet» để chọn nhà cung cấp tương ứng 1 lần — hệ thống sẽ
                lưu cho các đợt nhập sau.
              </p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between sm:justify-end gap-3 shrink-0">
          <div className="flex flex-col items-start sm:items-end gap-1">
            {showBadge && (
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ${lifecycleBadge.className}`}
              >
                {isPushingKiotViet && (
                  <Loader2 className="w-3 h-3 animate-spin" strokeWidth={2} aria-hidden="true" />
                )}
                <span>{lifecycleBadge.label}</span>
              </span>
            )}
            <span className="text-base sm:text-lg font-semibold text-[#0F7B4F] tnum whitespace-nowrap">
              {formatVnd(group.total_vnd)}
            </span>
          </div>

          {canRename && !editing && (
            <button
              type="button"
              disabled={disabled}
              onClick={handleStartEdit}
              aria-label={`Đổi nhà cung cấp ${supplierName}`}
              className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 disabled:cursor-not-allowed text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 transition-colors duration-150 cursor-pointer whitespace-nowrap"
            >
              <Pencil className="w-3.5 h-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
              <span>{isDefaultSupplier ? "Gán nhà cung cấp" : "Đổi nhà cung cấp"}</span>
            </button>
          )}
        </div>
      </div>

      {/* Inline Change Supplier Form */}
      {editing && (
        <form
          onSubmit={(e) => void handleRenameSubmit(e)}
          className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3.5 space-y-2"
        >
          <label htmlFor={inputId} className="block text-xs font-semibold text-[#111C16]">
            Chọn hoặc nhập nhà cung cấp mới cho {group.item_count} mặt hàng này
          </label>
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            <input
              id={inputId}
              type="text"
              list={renameSuggestions.length > 0 ? renameDatalistId : undefined}
              value={draftName}
              onChange={(event) => {
                setDraftName(event.target.value);
                if (renameError) {
                  setRenameError(null);
                }
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  handleCancelEdit();
                }
              }}
              placeholder="Ví dụ: Cửa hàng Đại Việt"
              className="flex-1 min-h-[42px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none"
            />
            {renameSuggestions.length > 0 && (
              <datalist id={renameDatalistId}>
                {renameSuggestions.map((name) => (
                  <option key={name} value={name} />
                ))}
              </datalist>
            )}
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="submit"
                disabled={savingRename || disabled}
                className="flex-1 sm:flex-initial min-h-[42px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer whitespace-nowrap"
              >
                <span>{savingRename ? "Đang lưu..." : "Lưu"}</span>
              </button>
              <button
                type="button"
                disabled={savingRename}
                onClick={handleCancelEdit}
                aria-label="Hủy đổi nhà cung cấp"
                className="min-w-[42px] min-h-[42px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-medium text-[#526058] inline-flex items-center justify-center gap-1 transition-colors cursor-pointer"
              >
                <X className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
                <span>Hủy</span>
              </button>
            </div>
          </div>
          {renameError && <p className="text-xs font-medium text-[#C0362C]">{renameError}</p>}
        </form>
      )}

      {/* Clean 3-Column Item Table */}
      <div className="border-t border-[#E3E7E4] overflow-x-auto">
        <table className="w-full text-sm border-collapse">
          <thead>
            <tr className="border-b border-[#E3E7E4] text-xs text-[#6E7B73] font-medium">
              <th className="py-2.5 pr-3 text-left font-medium">Mặt hàng</th>
              <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                Số lượng nhập
              </th>
              <th className="py-2.5 pl-3 text-right font-medium whitespace-nowrap">Thành tiền</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#EEF1EF]">
            {group.items.map((item) => (
              <tr key={item.sku}>
                <td className="py-2.5 pr-3 text-[#111C16] font-medium leading-snug">
                  {item.product_name}
                </td>
                <td className="py-2.5 px-3 text-right text-[#111C16] font-semibold tnum whitespace-nowrap">
                  {item.order_qty} {item.unit}
                </td>
                <td className="py-2.5 pl-3 text-right text-[#526058] font-medium tnum whitespace-nowrap">
                  {formatVnd(item.subtotal_vnd)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Concise 1-line KiotViet PO lifecycle note (replaces redundant nested status box) */}
      {poSyncEntry?.status === "draft" && (
        <p className="text-xs text-[#92400E] bg-[#FFFBEB] border border-[#FDE68A] rounded-[8px] px-3 py-2 leading-relaxed">
          {poSyncEntry.branch_name ? `Chi nhánh ${poSyncEntry.branch_name} · ` : ""}
          Hoàn tất nhập kho trên KiotViet khi hàng được giao đến cửa hàng.
        </p>
      )}

      {poSyncEntry?.status === "cancelled" && (
        <p className="flex items-center gap-2 text-xs text-[#C0362C] bg-[#FEF2F2] border border-[#FECACA] rounded-[8px] px-3 py-2 leading-relaxed">
          <AlertCircle className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
          <span>
            Phiếu <strong className="tnum">{poSyncEntry.po_code}</strong> đã bị hủy trên KiotViet.
            Bạn có thể tạo lại phiếu tạm mới.
          </span>
        </p>
      )}

      {/* Inline KiotViet supplier selector when supplier is generic or unmatched */}
      {showInlinePicker && (
        <div className="rounded-[10px] bg-[#F6F7F6] border border-[#C6DFD2] p-3.5 space-y-2.5">
          <label htmlFor={pickerSelectId} className="block text-xs font-semibold text-[#111C16]">
            Chọn nhà cung cấp tương ứng trên KiotViet:
          </label>

          {effectiveKiotVietSuppliers.length > 0 ? (
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
              <select
                id={pickerSelectId}
                value={selectedKiotVietSupplierId}
                disabled={disabled || isPushingKiotViet}
                onChange={(event) => {
                  setSelectedKiotVietSupplierId(event.target.value);
                  if (pickerError) {
                    setPickerError(null);
                  }
                }}
                className="flex-1 min-h-[40px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm text-[#111C16] cursor-pointer disabled:opacity-50 focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none"
              >
                <option value="">Chọn nhà cung cấp trên KiotViet...</option>
                {effectiveKiotVietSuppliers.map((sup) => (
                  <option key={sup.id} value={String(sup.id)}>
                    {sup.code ? `${sup.name} (${sup.code})` : sup.name}
                  </option>
                ))}
              </select>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  disabled={disabled || isPushingKiotViet || !selectedKiotVietSupplierId}
                  onClick={handleConfirmPickerPush}
                  className="flex-1 sm:flex-initial min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer whitespace-nowrap"
                >
                  <span>
                    {isPushingKiotViet ? "Đang tạo phiếu..." : "Xác nhận tạo phiếu tạm"}
                  </span>
                </button>
                <button
                  type="button"
                  disabled={isPushingKiotViet}
                  onClick={() => {
                    setPickerOpen(false);
                    setPickerError(null);
                  }}
                  className="min-h-[40px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-medium text-[#526058] transition-colors cursor-pointer whitespace-nowrap"
                >
                  <span>Hủy</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <p className="text-xs text-[#526058] leading-relaxed">
                Chưa tìm thấy danh sách nhà cung cấp từ KiotViet. Vui lòng tạo nhà cung cấp trên
                KiotViet rồi đồng bộ lại.
              </p>
              <button
                type="button"
                onClick={() => {
                  setPickerOpen(false);
                  setPickerError(null);
                }}
                className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] cursor-pointer self-start sm:self-auto whitespace-nowrap"
              >
                <span>Đóng</span>
              </button>
            </div>
          )}

          {pickerError && <p className="text-xs font-medium text-[#C0362C]">{pickerError}</p>}
        </div>
      )}

      {/* Per-card KiotViet push error / timeout reconciliation feedback */}
      {pushFeedback && pushFeedback.tone === "error" && (
        <AlertBanner
          tone={pushFeedback.isTimeout ? "warning" : "error"}
          description={pushFeedback.text}
          className="py-2.5 px-3.5"
          action={
            pushFeedback.isTimeout && onReconcileKiotViet ? (
              <button
                type="button"
                disabled={disabled || isReconcilingKiotViet}
                onClick={onReconcileKiotViet}
                className="min-h-[34px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer whitespace-nowrap shrink-0"
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 ${isReconcilingKiotViet ? "animate-spin" : ""}`}
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>{isReconcilingKiotViet ? "Đang đối soát..." : "Đối soát KiotViet"}</span>
              </button>
            ) : undefined
          }
        />
      )}

      {/* Action Buttons Row */}
      <div className="space-y-2 pt-1">
        <div className="flex flex-wrap items-center gap-2">
          {showKiotVietControl && !orderReceived && (
            <>
              {poSyncEntry?.status === "cancelled" && kiotVietConnected && onPushKiotViet ? (
                <button
                  type="button"
                  disabled={disabled || isPushingKiotViet}
                  onClick={handlePushButtonClick}
                  className="w-full sm:w-auto min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer shrink-0 whitespace-nowrap"
                >
                  <RotateCcw className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>
                    {isPushingKiotViet ? "Đang tạo phiếu tạm..." : "Tạo lại phiếu tạm KiotViet"}
                  </span>
                </button>
              ) : !poSyncEntry && kiotVietConnected ? (
                <button
                  type="button"
                  disabled={disabled || isPushingKiotViet}
                  onClick={handlePushButtonClick}
                  className="w-full sm:w-auto min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer shrink-0 whitespace-nowrap"
                >
                  {isPushingKiotViet ? (
                    <Loader2 className="w-4 h-4 animate-spin shrink-0" strokeWidth={1.8} />
                  ) : (
                    <Send className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  )}
                  <span>
                    {isPushingKiotViet ? "Đang tạo phiếu tạm..." : "Tạo phiếu tạm KiotViet"}
                  </span>
                </button>
              ) : !poSyncEntry ? (
                <button
                  type="button"
                  disabled
                  title="Kết nối KiotViet để tạo phiếu tạm trực tiếp"
                  className="w-full sm:w-auto min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] text-[#6E7B73] text-sm font-medium inline-flex items-center justify-center gap-2 opacity-75 cursor-not-allowed shrink-0 whitespace-nowrap"
                >
                  <Send className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>Tạo phiếu tạm KiotViet</span>
                </button>
              ) : null}
            </>
          )}

          {onExportKiotVietExcel && (
            <button
              type="button"
              disabled={disabled || isExportingExcel}
              onClick={() => onExportKiotVietExcel(supplierName)}
              aria-label={`Tải Excel nhập KiotViet cho ${supplierName}`}
              className="w-full sm:w-auto min-h-[40px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 disabled:cursor-not-allowed text-[#111C16] text-sm font-medium inline-flex items-center justify-center gap-1.5 transition-colors duration-150 cursor-pointer shrink-0 whitespace-nowrap"
            >
              <FileSpreadsheet
                className="w-4 h-4 text-[#0F7B4F] shrink-0"
                strokeWidth={1.6}
                aria-hidden="true"
              />
              <span>{isExportingExcel ? "Đang tạo Excel..." : "Excel"}</span>
            </button>
          )}

          <button
            type="button"
            disabled={disabled}
            onClick={() => void handleCopyClick()}
            className={`w-full sm:w-auto min-h-[40px] px-3.5 rounded-[9px] text-sm font-medium inline-flex items-center justify-center gap-1.5 transition-colors duration-150 cursor-pointer shrink-0 whitespace-nowrap disabled:opacity-50 disabled:cursor-not-allowed ${
              copied
                ? "bg-[#EBF4EF] text-[#0F7B4F] border border-[#0F7B4F]"
                : hasPrimaryPushAction
                  ? "border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                  : "border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
            }`}
          >
            {copied ? (
              <>
                <Check className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Đã chép gửi {supplierName}</span>
              </>
            ) : (
              <>
                <Copy className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.6} aria-hidden="true" />
                <span>Sao chép Zalo</span>
              </>
            )}
          </button>
        </div>

        {hasPrimaryPushAction && (
          <p className="text-xs text-[#6E7B73]">
            Phiếu tạm chưa làm tăng tồn kho thực tế trên KiotViet.
          </p>
        )}
      </div>
    </article>
  );
}
