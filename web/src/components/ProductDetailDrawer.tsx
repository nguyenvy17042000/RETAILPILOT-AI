import { AlertTriangle, ArrowRight, Loader2, Lock, Sparkles, Truck, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { formatVnd } from "../lib/api";
import { OverstockReleasePanel } from "./OverstockReleasePanel";
import type { InventoryItemOut } from "../pages/InventoryPage";

export interface ProductDetailDrawerProps {
  item: InventoryItemOut | null;
  loading?: boolean;
  horizonDays: number;
  fallbackTitle?: string;
  focusSection?: "default" | "incoming";
  onClose: () => void;
  onAddToOrder: (item: InventoryItemOut) => void;
  onAskAi?: (item: InventoryItemOut) => void;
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

function getStatusBadge(status: InventoryItemOut["status"]): {
  label: string;
  className: string;
  barClassName: string;
  textClassName: string;
} {
  if (status === "low") {
    return {
      label: "Sắp hết",
      className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
      barClassName: "bg-[#DC2626]",
      textClassName: "text-[#C0362C]",
    };
  }
  if (status === "overstock") {
    return {
      label: "Tồn nhiều",
      className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
      barClassName: "bg-[#D97706]",
      textClassName: "text-[#B45309]",
    };
  }
  return {
    label: "Ổn định",
    className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
    barClassName: "bg-[#0F7B4F]",
    textClassName: "text-[#0F7B4F]",
  };
}

export function ProductDetailDrawer({
  item,
  loading = false,
  horizonDays,
  fallbackTitle,
  focusSection = "default",
  onClose,
  onAddToOrder,
  onAskAi,
}: ProductDetailDrawerProps) {
  const isOpen = Boolean(item || loading);
  const [confirmOverstockAdd, setConfirmOverstockAdd] = useState(false);
  const incomingRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setConfirmOverstockAdd(false);
  }, [item?.sku, isOpen]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [isOpen, onClose]);

  useEffect(() => {
    if (isOpen && item && focusSection === "incoming" && incomingRef.current) {
      incomingRef.current.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }, [isOpen, item, focusSection]);

  if (!isOpen) {
    return null;
  }

  const badge = item ? getStatusBadge(item.status) : null;
  const isNegMargin = Boolean(
    item &&
      (item.is_negative_margin ||
        (item.purchase_unit_cost > 0 && item.ref_price > 0 && item.purchase_unit_cost >= item.ref_price))
  );
  const suggestedQty = item?.suggested_order_qty ?? 0;
  const suggestedCost =
    item && (item.suggested_order_cost_vnd ?? 0) > 0
      ? item.suggested_order_cost_vnd!
      : item && suggestedQty > 0
        ? Math.round(suggestedQty * item.purchase_unit_cost)
        : 0;
  const onHandQty = item ? Math.max(0, item.opening_stock) : 0;

  return (
    <div
      className="fixed inset-0 z-50 bg-[#111C16]/45 flex justify-end overflow-hidden"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Chi tiết ${item?.product_name || fallbackTitle || "mặt hàng"}`}
        className="w-full max-w-[460px] bg-[#FFFFFF] h-dvh max-h-dvh overflow-hidden shadow-2xl border-l border-[#E3E7E4] flex flex-col"
      >
        {/* Quiet White Header */}
        <div className="px-5 sm:px-6 py-4 sm:py-5 border-b border-[#E3E7E4] flex items-start justify-between gap-4 shrink-0">
          <div className="space-y-1.5 min-w-0">
            <p className="text-xs font-medium text-[#6E7B73]">Chi tiết mặt hàng</p>
            <h2 className="text-lg font-bold text-[#111C16] leading-snug">
              {item?.product_name || fallbackTitle || "Chi tiết mặt hàng"}
            </h2>
            {item && (
              <p className="text-xs text-[#526058] tnum">
                {item.sku} · {item.supplier}
              </p>
            )}
            {item && badge && (
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                <span
                  className={`inline-block px-2.5 py-0.5 rounded-[6px] text-xs font-semibold ${badge.className}`}
                >
                  {badge.label}
                </span>
                <span className="text-xs text-[#6E7B73] tnum">Kế hoạch {horizonDays} ngày</span>
                {isNegMargin && (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] text-xs font-semibold">
                    <Lock className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                    <span>Giá nhập &ge; giá bán</span>
                  </span>
                )}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng chi tiết mặt hàng"
            className="min-w-[40px] min-h-[40px] rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center shrink-0 cursor-pointer"
          >
            <X className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
          </button>
        </div>

        {loading && !item ? (
          <div className="flex-1 flex items-center justify-center p-6 text-sm text-[#526058] gap-2">
            <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" strokeWidth={1.8} />
            <span>Đang tải chi tiết mặt hàng...</span>
          </div>
        ) : item && badge ? (
          <>
            <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-5 sm:px-6 py-5 space-y-5">
              {/* 2x2 Integrated Inventory + Forecast Metrics Grid */}
              <div className="grid grid-cols-2 gap-2.5">
                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3">
                  <span className="block text-xs text-[#526058]">Tồn hiện tại</span>
                  <span className="block text-base font-bold text-[#111C16] tnum mt-0.5">
                    {formatQty(item.opening_stock)} {item.unit}
                  </span>
                </div>
                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3">
                  <span className="block text-xs text-[#526058]">Chờ nhập</span>
                  <span
                    className={`block text-base font-bold tnum mt-0.5 ${
                      item.incoming_stock > 0 ? "text-[#0F7B4F]" : "text-[#6E7B73]"
                    }`}
                  >
                    {item.incoming_stock > 0
                      ? `${formatQty(item.incoming_stock)} ${item.unit}`
                      : "—"}
                  </span>
                </div>
                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3">
                  <span className="block text-xs text-[#526058] tnum">
                    Nhu cầu {horizonDays} ngày
                  </span>
                  <span className="block text-base font-bold text-[#111C16] tnum mt-0.5">
                    {formatQty(item.scaled_demand)} {item.unit}
                  </span>
                </div>
                <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-3">
                  <span className="block text-xs text-[#526058]">Dự kiến đủ bán</span>
                  <span className={`block text-base font-bold tnum mt-0.5 ${badge.textClassName}`}>
                    {formatDaysCover(item.days_of_cover)}
                  </span>
                </div>
              </div>

              {/* Pending Incoming POs (only when incoming stock exists) */}
              {item.incoming_stock > 0 && (
                <div
                  ref={incomingRef}
                  className={`rounded-[12px] border p-4 space-y-2.5 ${
                    focusSection === "incoming"
                      ? "bg-[#EBF4EF]/70 border-[#0F7B4F]/45"
                      : "bg-[#F6F7F6] border-[#E3E7E4]"
                  }`}
                >
                  <div className="flex items-start gap-2 text-xs text-[#526058] leading-relaxed">
                    <Truck className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5" strokeWidth={1.7} aria-hidden="true" />
                    <span>
                      Đang có <strong className="text-[#111C16] tnum">{formatQty(item.incoming_stock)} {item.unit}</strong>{" "}
                      trong phiếu nhập tạm trên KiotViet (chưa hoàn tất nên chưa cộng vào tồn thực tế).
                    </span>
                  </div>

                  {item.pending_pos && item.pending_pos.length > 0 && (
                    <ul className="space-y-1.5 pt-1 border-t border-[#DDE4DF]">
                      {item.pending_pos.map((po, idx) => (
                        <li
                          key={`${po.po_code}-${idx}`}
                          className="flex items-center justify-between gap-2 text-xs text-[#111C16] tnum"
                        >
                          <span className="font-semibold text-[#0F7B4F]">{po.po_code}</span>
                          <span className="text-[#526058] truncate">{po.supplier_name}</span>
                          <span className="font-semibold shrink-0">
                            +{po.qty} {item.unit}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}

                  <Link
                    to="/app/orders?tab=history"
                    onClick={onClose}
                    className="min-h-[40px] inline-flex items-center gap-1 text-xs font-semibold text-[#0F7B4F] hover:text-[#0B613E]"
                  >
                    <span>Xem phiếu nhập KiotViet liên quan</span>
                    <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                  </Link>
                </div>
              )}

              {/* Plain-Language Assessment */}
              <div className="space-y-1">
                <h3 className="text-xs font-semibold text-[#111C16]">Nhận định</h3>
                <p className="text-sm text-[#526058] leading-relaxed">{item.reason}</p>
              </div>

              {/* Replenishment Suggestion or Risk Block (Wireframe #7) */}
              {isNegMargin ? (
                <div className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-1.5">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[#B45309]">
                    <AlertTriangle className="w-4 h-4 shrink-0" strokeWidth={1.7} />
                    <span>Khóa nhập do giá nhập cao hơn hoặc bằng giá bán</span>
                  </div>
                  <p className="text-xs text-[#526058] leading-relaxed">
                    Giá nhập ({formatVnd(item.purchase_unit_cost)}) hiện không thấp hơn giá bán (
                    {formatVnd(item.ref_price)}). Vui lòng kiểm tra lại giá vốn hoặc giá bán trên
                    KiotViet trước khi nhập thêm.
                  </p>
                </div>
              ) : item.status === "overstock" ? (
                <OverstockReleasePanel
                  productName={item.product_name}
                  unit={item.unit}
                  onHandQty={onHandQty}
                  daysOfCoverText={formatDaysCover(item.days_of_cover)}
                  capitalVnd={item.capital_vnd}
                  unitCost={item.purchase_unit_cost}
                  refPrice={item.ref_price}
                />
              ) : suggestedQty > 0 ? (
                <div className="rounded-[12px] bg-[#EBF4EF] border border-[#C6DFD2] p-4 space-y-1.5">
                  <span className="block text-xs font-semibold text-[#0F7B4F]">Gợi ý nhập hàng</span>
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-xl font-bold text-[#111C16] tnum">
                      {suggestedQty} {item.unit}
                    </span>
                    {suggestedCost > 0 && (
                      <span className="text-base font-bold text-[#0F7B4F] tnum">
                        {formatVnd(suggestedCost)}
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-[#526058] leading-snug">
                    Số lượng thực tế phụ thuộc ngân sách và phương án tối ưu được chọn ở trang Nhập
                    hàng.
                  </p>
                </div>
              ) : null}

              {/* Capital & Buying Terms Details */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold text-[#111C16]">Giá trị tồn &amp; điều kiện nhập</h3>
                <dl className="divide-y divide-[#EEF1EF] border border-[#E3E7E4] rounded-[10px] px-3.5 text-xs sm:text-[13px]">
                  <div className="py-2.5 flex items-center justify-between gap-4">
                    <dt className="text-[#526058]">Giá trị tồn kho</dt>
                    <dd className="font-semibold text-[#111C16] tnum">
                      {item.capital_vnd > 0 ? formatVnd(item.capital_vnd) : "—"}
                    </dd>
                  </div>
                  <div className="py-2.5 flex items-center justify-between gap-4">
                    <dt className="text-[#526058]">Giá nhập</dt>
                    <dd className="font-semibold text-[#111C16] tnum">
                      {item.purchase_unit_cost > 0 ? `${formatVnd(item.purchase_unit_cost)} / ${item.unit}` : "—"}
                    </dd>
                  </div>
                  <div className="py-2.5 flex items-center justify-between gap-4">
                    <dt className="text-[#526058]">Giá bán tham khảo</dt>
                    <dd className="font-semibold text-[#111C16] tnum">
                      {item.ref_price > 0 ? `${formatVnd(item.ref_price)} / ${item.unit}` : "—"}
                    </dd>
                  </div>
                  <div className="py-2.5 flex items-center justify-between gap-4">
                    <dt className="text-[#526058]">Quy cách đóng gói</dt>
                    <dd className="font-semibold text-[#111C16] tnum">
                      {item.pack_size} {item.unit} / kiện
                    </dd>
                  </div>
                  <div className="py-2.5 flex items-center justify-between gap-4">
                    <dt className="text-[#526058]">Đặt tối thiểu mỗi lần</dt>
                    <dd className="font-semibold text-[#111C16] tnum">
                      {item.minimum_order_qty} {item.unit}
                    </dd>
                  </div>
                </dl>
              </div>
            </div>

            {/* Status-Aware Footer CTA + Ask AI Action */}
            <div className="px-5 sm:px-6 py-4 border-t border-[#E3E7E4] bg-[#FFFFFF] space-y-2.5 shrink-0">
              {onAskAi && (
                <button
                  type="button"
                  onClick={() => onAskAi(item)}
                  className="w-full min-h-[40px] px-4 rounded-[10px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
                >
                  <Sparkles className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                  <span>Hỏi AI về mặt hàng này</span>
                </button>
              )}
              {isNegMargin ? (
                <button
                  type="button"
                  disabled
                  className="w-full min-h-[42px] px-4 rounded-[10px] bg-[#F1F3F1] border border-[#E3E7E4] text-[#6E7B73] text-sm font-semibold inline-flex items-center justify-center gap-2 cursor-not-allowed"
                >
                  <Lock className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Không thể thêm vào đơn nhập</span>
                </button>
              ) : item.status === "overstock" ? (
                confirmOverstockAdd ? (
                  <div className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] p-3 space-y-2.5">
                    <p className="text-xs text-[#111C16] leading-relaxed">
                      Mặt hàng này hiện đủ bán{" "}
                      <strong>{formatDaysCover(item.days_of_cover)}</strong>. Bạn chắc chắn vẫn muốn
                      thêm vào đơn nhập (ví dụ cho đợt khuyến mãi)?
                    </p>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          onAddToOrder(item);
                          onClose();
                        }}
                        className="flex-1 min-h-[40px] px-3 rounded-[8px] bg-[#B45309] hover:bg-[#92400E] text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                      >
                        Xác nhận vẫn thêm
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmOverstockAdd(false)}
                        className="min-h-[40px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] cursor-pointer"
                      >
                        Hủy
                      </button>
                    </div>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmOverstockAdd(true)}
                    className="w-full min-h-[42px] px-4 rounded-[10px] border border-[#EFE0C4] bg-[#FFFBF2] hover:bg-[#FEF3DC] text-[#B45309] text-sm font-semibold transition-colors cursor-pointer"
                  >
                    Vẫn thêm vào đơn nhập (tồn đang cao)
                  </button>
                )
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    onAddToOrder(item);
                    onClose();
                  }}
                  className="w-full min-h-[42px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors cursor-pointer"
                >
                  {suggestedQty > 0
                    ? `+ Thêm vào đơn nhập (${suggestedQty} ${item.unit})`
                    : "+ Thêm vào đơn nhập"}
                </button>
              )}
            </div>
          </>
        ) : null}
      </aside>
    </div>
  );
}
