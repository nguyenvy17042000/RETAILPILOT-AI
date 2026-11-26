import { AlertTriangle, Check, Info, Loader2, Lock, Minus, Pencil, Plus, RotateCcw, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import { formatVnd } from "../lib/api";
import type { OrderPlanItemOut } from "./SupplierSlipCard";

export interface OrderItemDetailDrawerProps {
  item: OrderPlanItemOut | null;
  horizonDays: number;
  onClose: () => void;
  onRestoreRecommended?: (sku: string) => void;
  onSetQuantity?: (item: OrderPlanItemOut, nextQty: number) => void;
  onChangeOrderQty?: (newQty: number) => void;
  kiotVietConnected?: boolean;
  canEditBuyingTerms?: boolean;
  onSaveBuyingTerms?: (
    sku: string,
    terms: { pack_size: number; minimum_order_qty: number }
  ) => Promise<string | null>;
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

function formatDaysCover(days: number): string {
  if (!Number.isFinite(days)) {
    return "0 ngày";
  }
  if (days >= 90) {
    return "trên 90 ngày";
  }
  if (Math.abs(days - Math.round(days)) < 1e-6) {
    return `${Math.round(days)} ngày`;
  }
  return `${days.toFixed(1).replace(".", ",")} ngày`;
}

function resolveInventoryBadge(item: OrderPlanItemOut): { label: string; className: string } {
  const status =
    item.inventory_status ??
    (item.demand > 0 && item.days_of_cover < 5
      ? "low"
      : item.days_of_cover > 45
        ? "overstock"
        : "healthy");
  if (status === "low") {
    return {
      label: "Sắp hết",
      className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
    };
  }
  if (status === "overstock") {
    return {
      label: "Tồn nhiều",
      className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
    };
  }
  return {
    label: "Tồn ổn định",
    className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
  };
}

export function OrderItemDetailDrawer({
  item,
  horizonDays,
  onClose,
  onRestoreRecommended,
  onSetQuantity,
  onChangeOrderQty,
  kiotVietConnected = false,
  canEditBuyingTerms = false,
  onSaveBuyingTerms,
}: OrderItemDetailDrawerProps) {
  const [editingTerms, setEditingTerms] = useState(false);
  const [packInput, setPackInput] = useState("1");
  const [moqInput, setMoqInput] = useState("1");
  const [termsError, setTermsError] = useState<string | null>(null);
  const [savingTerms, setSavingTerms] = useState(false);
  const [qtyDraft, setQtyDraft] = useState("0");
  const [qtyFocused, setQtyFocused] = useState(false);

  useEffect(() => {
    setEditingTerms(false);
    setTermsError(null);
    setSavingTerms(false);
    if (item) {
      setPackInput(String(Math.max(1, item.pack_size || 1)));
      setMoqInput(String(Math.max(1, item.minimum_order_qty || 1)));
      setQtyDraft(String(item.order_qty));
      setQtyFocused(false);
    }
  }, [item?.sku, item?.pack_size, item?.minimum_order_qty]);

  useEffect(() => {
    if (item && !qtyFocused) {
      setQtyDraft(String(item.order_qty));
    }
  }, [item?.order_qty, qtyFocused]);

  useEffect(() => {
    if (!item) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [item, onClose]);

  if (!item) {
    return null;
  }

  const handleSaveTermsSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!onSaveBuyingTerms) {
      return;
    }
    const parsedPack = Number.parseInt(packInput.trim(), 10);
    const parsedMoq = Number.parseInt(moqInput.trim(), 10);
    if (!Number.isFinite(parsedPack) || parsedPack < 1 || parsedPack > 100_000) {
      setTermsError("Quy cách đóng kiện phải là số nguyên từ 1 trở lên.");
      return;
    }
    if (!Number.isFinite(parsedMoq) || parsedMoq < 1 || parsedMoq > 100_000) {
      setTermsError("Số lượng đặt tối thiểu phải là số nguyên từ 1 trở lên.");
      return;
    }
    setTermsError(null);
    setSavingTerms(true);
    try {
      const errMsg = await onSaveBuyingTerms(item.sku, {
        pack_size: parsedPack,
        minimum_order_qty: parsedMoq,
      });
      if (errMsg) {
        setTermsError(errMsg);
      } else {
        setEditingTerms(false);
      }
    } finally {
      setSavingTerms(false);
    }
  };

  const stockBadge = resolveInventoryBadge(item);
  const unitMargin = item.ref_price - item.purchase_unit_cost;
  const marginPct = item.ref_price > 0 ? (unitMargin / item.ref_price) * 100 : 0;
  const explanationText = item.decision_reason?.trim() || item.reason;
  const isManual = item.order_qty !== item.recommended_qty;
  const isDefaultBuyingTerms =
    (item.pack_size || 1) === 1 && (item.minimum_order_qty || 1) === 1;
  const minQuickQty = Math.max(item.minimum_order_qty || 1, item.pack_size || 1);
  const suggestedQuickAdd = Math.max(
    minQuickQty,
    Math.ceil(Math.max(item.unmet_need, minQuickQty) / Math.max(1, item.pack_size || 1)) *
      Math.max(1, item.pack_size || 1)
  );
  const canEditOrderQty = Boolean(!item.is_negative_margin && (onChangeOrderQty || onSetQuantity));

  const updateOrderQty = (nextQty: number) => {
    const clamped = Math.max(0, Math.min(999_999, Math.round(nextQty)));
    setQtyDraft(String(clamped));
    if (onChangeOrderQty) {
      onChangeOrderQty(clamped);
    } else if (onSetQuantity) {
      onSetQuantity(item, clamped);
    }
  };

  const handleStepOrderQty = (direction: -1 | 1) => {
    if (!canEditOrderQty) {
      return;
    }
    const packSize = Math.max(1, item.pack_size || 1);
    const moq = Math.max(1, item.minimum_order_qty || 1);
    let nextQty: number;
    if (direction > 0) {
      if (item.order_qty === 0) {
        nextQty = Math.max(moq, packSize);
        if (nextQty % packSize !== 0) {
          nextQty = Math.ceil(nextQty / packSize) * packSize;
        }
      } else {
        nextQty = item.order_qty + packSize;
      }
    } else {
      const reduced = item.order_qty - packSize;
      nextQty = reduced < moq ? 0 : reduced;
    }
    updateOrderQty(nextQty);
  };

  const commitQtyDraft = () => {
    setQtyFocused(false);
    const cleaned = qtyDraft.replace(/[^\d]/g, "");
    if (!cleaned) {
      setQtyDraft(String(item.order_qty));
      return;
    }
    const parsed = Math.max(0, Math.min(999_999, Number.parseInt(cleaned, 10)));
    if (!Number.isFinite(parsed)) {
      setQtyDraft(String(item.order_qty));
      return;
    }
    setQtyDraft(String(parsed));
    if (parsed !== item.order_qty) {
      updateOrderQty(parsed);
    }
  };

  const drawerNode = (
    <div
      className="fixed inset-0 z-[60] bg-[#111C16]/50 flex justify-end"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Chi tiết đề xuất ${item.product_name}`}
        className="w-full max-w-[480px] bg-[#FFFFFF] h-full shadow-2xl border-l border-[#E3E7E4] flex flex-col"
      >
        <div className="p-5 sm:p-6 border-b border-[#E3E7E4] flex items-start justify-between gap-4">
          <div className="space-y-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <span
                className={`inline-block px-2.5 py-0.5 rounded-[6px] text-xs font-semibold ${stockBadge.className}`}
              >
                {stockBadge.label}
              </span>
              {item.is_negative_margin ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-[6px] text-xs font-semibold bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]">
                  <Lock className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                  <span>Bị khóa · giá nhập cao hơn giá bán</span>
                </span>
              ) : item.order_qty > 0 ? (
                <span className="inline-block px-2.5 py-0.5 rounded-[6px] text-xs font-semibold bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]">
                  Đang chọn nhập {item.order_qty} {item.unit}
                </span>
              ) : (
                <span className="inline-block px-2.5 py-0.5 rounded-[6px] text-xs font-semibold bg-[#F1F3F1] text-[#526058] border border-[#E3E7E4]">
                  Chưa chọn nhập
                </span>
              )}
            </div>
            <h2 className="text-lg font-bold text-[#111C16] leading-snug">{item.product_name}</h2>
            <p className="text-xs sm:text-sm text-[#526058]">
              Mã hàng: <span className="font-medium text-[#111C16]">{item.sku}</span> ·{" "}
              {item.supplier}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng chi tiết đề xuất"
            className="min-w-[40px] min-h-[40px] rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center shrink-0 cursor-pointer"
          >
            <X className="w-5 h-5" strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 sm:p-6 space-y-5">
          {/* Interactive Order Quantity Stepper */}
          {canEditOrderQty && (
            <div className="rounded-[12px] border border-[#C6DFD2] bg-[#F5FAF7] p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <span className="block text-xs font-semibold text-[#111C16]">
                    Số lượng đặt nhập
                  </span>
                  <span className="block text-[11px] text-[#526058] tnum">
                    Thành tiền:{" "}
                    <strong className="text-[#0F7B4F] font-semibold">
                      {formatVnd(item.subtotal_vnd)}
                    </strong>
                  </span>
                </div>
                {item.order_qty > 0 && (
                  <button
                    type="button"
                    onClick={() => updateOrderQty(0)}
                    className="min-h-[30px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] hover:text-[#C0362C] text-xs font-medium text-[#526058] inline-flex items-center gap-1 transition-colors cursor-pointer"
                  >
                    <X className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                    <span>Bỏ chọn</span>
                  </button>
                )}
              </div>

              <div className="flex items-center justify-between gap-2">
                <div className="inline-flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={item.order_qty <= 0}
                    onClick={() => handleStepOrderQty(-1)}
                    aria-label={`Giảm số lượng đặt nhập ${item.product_name}`}
                    className="min-w-[42px] min-h-[42px] rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-35 disabled:cursor-not-allowed text-[#111C16] inline-flex items-center justify-center transition-colors cursor-pointer"
                  >
                    <Minus className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                  </button>
                  <input
                    type="text"
                    inputMode="numeric"
                    aria-label={`Số lượng đặt nhập ${item.product_name}`}
                    value={qtyDraft}
                    onFocus={(event) => {
                      setQtyFocused(true);
                      event.currentTarget.select();
                    }}
                    onChange={(event) => setQtyDraft(event.target.value.replace(/[^\d]/g, ""))}
                    onBlur={commitQtyDraft}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.currentTarget.blur();
                      } else if (event.key === "Escape") {
                        setQtyDraft(String(item.order_qty));
                        setQtyFocused(false);
                        event.currentTarget.blur();
                      }
                    }}
                    className="w-[84px] h-[42px] px-2 rounded-[9px] border border-[#C6DFD2] bg-[#FFFFFF] text-center text-sm font-bold text-[#111C16] tnum focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/20 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => handleStepOrderQty(1)}
                    aria-label={`Tăng số lượng đặt nhập ${item.product_name}`}
                    className="min-w-[42px] min-h-[42px] rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] inline-flex items-center justify-center transition-colors cursor-pointer"
                  >
                    <Plus className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
                  </button>
                  <span className="text-xs font-medium text-[#526058] pl-1">{item.unit}</span>
                </div>

                {item.pack_size > 1 && (
                  <span className="text-[11px] text-[#526058] tnum text-right">
                    Mỗi lần tăng {item.pack_size} {item.unit}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Explainable Decision Box */}
          <div
            className={`rounded-[12px] border p-4 space-y-1.5 ${
              item.is_negative_margin
                ? "bg-[#FFFBF2] border-[#EFE0C4]"
                : item.order_qty === 0 && item.days_of_cover < 5
                  ? "bg-[#FEF9F2] border-[#F3DEC0]"
                  : "bg-[#F6F7F6] border-[#E3E7E4]"
            }`}
          >
            <div className="flex items-center gap-1.5 text-xs font-semibold text-[#111C16]">
              {item.is_negative_margin ? (
                <AlertTriangle className="w-4 h-4 text-[#B45309] shrink-0" strokeWidth={1.6} />
              ) : (
                <Info className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.6} />
              )}
              <span>
                {item.order_qty > 0
                  ? "Lý do chọn nhập mặt hàng này"
                  : "Tại sao hệ thống chưa đề xuất nhập?"}
              </span>
            </div>
            <p className="text-sm text-[#111C16] leading-relaxed">{explanationText}</p>
            {item.reason && item.reason !== explanationText && (
              <p className="text-xs text-[#526058] leading-relaxed">{item.reason}</p>
            )}
          </div>

          {/* Demand & Stock Balance */}
          <div className="space-y-2.5">
            <h3 className="text-sm font-semibold text-[#111C16]">
              Cân đối tồn kho &amp; nhu cầu {horizonDays} ngày
            </h3>
            <dl className="divide-y divide-[#E3E7E4] border border-[#E3E7E4] rounded-[12px] px-4 text-sm">
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Tồn kho hiện tại</dt>
                <dd className="font-semibold text-[#111C16] tnum">
                  {formatQty(item.opening_stock)} {item.unit}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <div>
                  <dt className="text-[#526058]">
                    {kiotVietConnected ? "Hàng đang chờ nhập (KiotViet)" : "Hàng đang chờ nhập"}
                  </dt>
                  {item.incoming_stock > 0 && (
                    <p className="text-[11px] text-[#6E7B73] mt-0.5">
                      {kiotVietConnected
                        ? "Từ phiếu tạm KiotViet · dự kiến giao sau ~2 ngày"
                        : "Từ phiếu đang chờ giao · dự kiến về kho sau ~2 ngày"}
                    </p>
                  )}
                </div>
                <dd className="font-semibold text-[#111C16] tnum shrink-0">
                  {item.incoming_stock > 0 ? `+${item.incoming_stock} ${item.unit}` : "Không có"}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Dự kiến đủ bán</dt>
                <dd
                  className={`font-semibold tnum ${
                    item.days_of_cover < 5
                      ? "text-[#C0362C]"
                      : item.days_of_cover > 45
                        ? "text-[#B45309]"
                        : "text-[#111C16]"
                  }`}
                >
                  {formatDaysCover(item.days_of_cover)}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058] tnum">Nhu cầu bán dự kiến ({horizonDays} ngày)</dt>
                <dd className="font-semibold text-[#111C16] tnum">
                  {item.demand} {item.unit}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Lượng còn thiếu cần bù</dt>
                <dd className="font-semibold text-[#111C16] tnum">
                  {item.unmet_need} {item.unit}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Gợi ý ban đầu của hệ thống</dt>
                <dd className="font-semibold text-[#0F7B4F] tnum">
                  {item.recommended_qty} {item.unit}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Số lượng đang chọn nhập</dt>
                <dd className="font-semibold text-[#111C16] tnum">
                  {item.order_qty} {item.unit} ({formatVnd(item.subtotal_vnd)})
                </dd>
              </div>
            </dl>
          </div>

          {/* Pricing & Buying Constraints */}
          <div className="space-y-2.5">
            <h3 className="text-sm font-semibold text-[#111C16]">Giá nhập, biên lãi &amp; điều kiện</h3>
            <dl className="divide-y divide-[#E3E7E4] border border-[#E3E7E4] rounded-[12px] px-4 text-sm">
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Giá nhập tham khảo</dt>
                <dd className="font-semibold text-[#111C16] tnum">
                  {formatVnd(item.purchase_unit_cost)} / {item.unit}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Giá bán tham khảo</dt>
                <dd className="font-semibold text-[#111C16] tnum">
                  {formatVnd(item.ref_price)} / {item.unit}
                </dd>
              </div>
              <div className="py-2.5 flex items-center justify-between gap-4">
                <dt className="text-[#526058]">Lãi gộp mỗi {item.unit}</dt>
                <dd
                  className={`font-semibold tnum ${
                    unitMargin <= 0 ? "text-[#C0362C]" : "text-[#0F7B4F]"
                  }`}
                >
                  {formatVnd(unitMargin)} ({marginPct.toFixed(1).replace(".", ",")}%)
                </dd>
              </div>
              <div className="py-2.5 space-y-2">
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-[#526058] inline-flex items-center gap-1.5 flex-wrap">
                    <span>Quy cách / đặt tối thiểu</span>
                    <span
                      className={`px-1.5 py-0.5 rounded-[5px] text-[10.5px] font-semibold ${
                        isDefaultBuyingTerms
                          ? "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]"
                          : "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]"
                      }`}
                    >
                      {isDefaultBuyingTerms ? "Mặc định hệ thống" : "Đã tùy chỉnh"}
                    </span>
                  </dt>
                  <dd className="inline-flex items-center gap-2 shrink-0">
                    <span className="font-semibold text-[#111C16] tnum">
                      {item.pack_size} {item.unit}/kiện · tối thiểu {item.minimum_order_qty} {item.unit}
                    </span>
                    {canEditBuyingTerms && onSaveBuyingTerms && !editingTerms && (
                      <button
                        type="button"
                        onClick={() => {
                          setPackInput(String(Math.max(1, item.pack_size || 1)));
                          setMoqInput(String(Math.max(1, item.minimum_order_qty || 1)));
                          setTermsError(null);
                          setEditingTerms(true);
                        }}
                        className="min-h-[28px] px-2 rounded-[6px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCECE3] text-[#0F7B4F] text-[11px] font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer"
                      >
                        <Pencil className="w-3 h-3" strokeWidth={1.8} aria-hidden="true" />
                        <span>Chỉnh sửa</span>
                      </button>
                    )}
                  </dd>
                </div>

                {editingTerms && canEditBuyingTerms && onSaveBuyingTerms ? (
                  <form
                    onSubmit={(event) => void handleSaveTermsSubmit(event)}
                    className="rounded-[10px] border border-[#DCE4DF] bg-[#FAFBF9] p-3 space-y-2.5"
                  >
                    <div className="grid grid-cols-2 gap-2.5">
                      <label className="space-y-1 text-xs">
                        <span className="block font-medium text-[#111C16]">
                          Quy cách ({item.unit}/kiện)
                        </span>
                        <input
                          type="number"
                          min={1}
                          step={1}
                          aria-label="Quy cách đóng kiện"
                          value={packInput}
                          onChange={(e) => setPackInput(e.target.value)}
                          className="w-full h-9 px-2.5 rounded-[8px] border border-[#D6DDD8] bg-[#FFFFFF] text-sm font-semibold text-[#111C16] tnum focus:border-[#0F7B4F] focus:outline-none"
                        />
                      </label>
                      <label className="space-y-1 text-xs">
                        <span className="block font-medium text-[#111C16]">
                          Đặt tối thiểu ({item.unit})
                        </span>
                        <input
                          type="number"
                          min={1}
                          step={1}
                          aria-label="Số lượng đặt tối thiểu"
                          value={moqInput}
                          onChange={(e) => setMoqInput(e.target.value)}
                          className="w-full h-9 px-2.5 rounded-[8px] border border-[#D6DDD8] bg-[#FFFFFF] text-sm font-semibold text-[#111C16] tnum focus:border-[#0F7B4F] focus:outline-none"
                        />
                      </label>
                    </div>
                    <p className="text-[11px] text-[#6E7B73] leading-snug">
                      Thay đổi sẽ được lưu riêng cho cửa hàng và áp dụng ngay khi tính lại phương án
                      nhập hàng.
                    </p>
                    {termsError && (
                      <p className="text-xs font-medium text-[#C0362C]">{termsError}</p>
                    )}
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={savingTerms}
                        onClick={() => {
                          setEditingTerms(false);
                          setTermsError(null);
                        }}
                        className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] cursor-pointer"
                      >
                        Hủy
                      </button>
                      <button
                        type="submit"
                        disabled={savingTerms}
                        className="min-h-[34px] px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        {savingTerms ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                        ) : (
                          <Check className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
                        )}
                        <span>{savingTerms ? "Đang lưu..." : "Lưu quy cách"}</span>
                      </button>
                    </div>
                  </form>
                ) : isDefaultBuyingTerms ? (
                  <p className="text-[11px] text-[#6E7B73] leading-relaxed">
                    {kiotVietConnected
                      ? "Chưa có thông tin quy cách đóng kiện và số lượng đặt tối thiểu từ KiotViet — hệ thống tạm áp dụng quy cách 1, tối thiểu 1 và thời gian giao 2 ngày. Bạn có thể bấm «Chỉnh sửa» ngay tại đây nếu mặt hàng này nhập theo thùng/lốc."
                      : "Chưa có thông tin quy cách đóng kiện và số lượng đặt tối thiểu — hệ thống tạm áp dụng quy cách 1, tối thiểu 1 và thời gian giao 2 ngày. Bạn có thể bấm «Chỉnh sửa» ngay tại đây nếu mặt hàng này nhập theo thùng/lốc."}
                  </p>
                ) : null}
              </div>
              {(item.new_purchase_gross_profit_vnd ?? 0) > 0 && (
                <div className="py-2.5 flex items-center justify-between gap-4">
                  <dt className="text-[#526058]">Lãi gộp ước tính từ lượng nhập mới</dt>
                  <dd className="font-semibold text-[#0F7B4F] tnum">
                    {formatVnd(item.new_purchase_gross_profit_vnd ?? 0)}
                  </dd>
                </div>
              )}
            </dl>
          </div>
        </div>

        <div className="p-5 sm:p-6 border-t border-[#E3E7E4] bg-[#FFFFFF] flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
          {isManual && onRestoreRecommended && (
            <button
              type="button"
              onClick={() => {
                onRestoreRecommended(item.sku);
                onClose();
              }}
              className="flex-1 min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] text-sm font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              <RotateCcw className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.6} aria-hidden="true" />
              <span>Khôi phục gợi ý ({item.recommended_qty})</span>
            </button>
          )}
          {canEditOrderQty && item.order_qty === 0 && (
            <button
              type="button"
              onClick={() => {
                updateOrderQty(suggestedQuickAdd);
                onClose();
              }}
              className="flex-1 min-h-[42px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer"
            >
              Thêm vào đơn ({suggestedQuickAdd} {item.unit})
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className={`${
              (!isManual && (item.is_negative_margin || item.order_qty > 0)) ? "w-full" : "sm:w-auto"
            } min-h-[42px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] text-sm font-semibold transition-colors cursor-pointer`}
          >
            Đóng
          </button>
        </div>
      </aside>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(drawerNode, document.body) : drawerNode;
}
