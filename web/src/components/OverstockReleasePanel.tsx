import { AlertTriangle, ChevronDown, Tag } from "lucide-react";
import { useState } from "react";

import { formatCompactVnd, formatVnd } from "../lib/api";

const DISCOUNT_PRESETS = [0, 5, 10, 15, 20] as const;

interface OverstockReleasePanelProps {
  productName: string;
  unit: string;
  onHandQty: number;
  daysOfCoverText: string;
  capitalVnd: number;
  unitCost: number;
  refPrice: number;
}

function formatQty(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Math.abs(value - Math.round(value)) < 1e-6) {
    return Math.round(value).toLocaleString("vi-VN");
  }
  return value.toLocaleString("vi-VN", { maximumFractionDigits: 1 });
}

export function OverstockReleasePanel({
  productName,
  unit,
  onHandQty,
  daysOfCoverText,
  capitalVnd,
  unitCost,
  refPrice,
}: OverstockReleasePanelProps) {
  const [discountPct, setDiscountPct] = useState<number>(10);
  const [showSimulator, setShowSimulator] = useState(false);

  const canSimulatePrice = refPrice > 0 && unitCost > 0;
  const clampedPct = Math.max(0, Math.min(50, Number.isFinite(discountPct) ? discountPct : 0));
  const simulatedPrice = Math.round(refPrice * (1 - clampedPct / 100));
  const unitProfit = simulatedPrice - unitCost;
  const marginPct = simulatedPrice > 0 ? (unitProfit / simulatedPrice) * 100 : 0;
  const breakEvenDiscountPct =
    refPrice > 0 && unitCost < refPrice
      ? Math.floor(((1 - unitCost / refPrice) * 1000) + 1e-9) / 10
      : 0;
  const breakEvenLabel = breakEvenDiscountPct.toFixed(1).replace(/\.0$/, "").replace(".", ",");

  return (
    <section
      aria-label="Kế hoạch giải phóng vốn tồn kho"
      className="rounded-[12px] bg-[#FFFBF2] border border-[#EFE0C4] p-4 space-y-3.5"
    >
      <div className="space-y-2.5">
        <div>
          <p className="text-xs font-semibold text-[#B45309]">Phân tích hàng tồn nhiều</p>
          <p className="text-sm font-bold text-[#111C16] mt-0.5">{productName}</p>
        </div>

        <div className="grid grid-cols-2 gap-3 pb-3 border-b border-[#EFE0C4] tnum">
          <div>
            <span className="block text-[11px] text-[#526058]">Tồn hiện tại</span>
            <span className="block text-base font-bold text-[#111C16]">
              {formatQty(onHandQty)} {unit}
            </span>
            <span className="block text-[11px] text-[#6E7B73]">Đủ bán ~{daysOfCoverText}</span>
          </div>
          <div>
            <span className="block text-[11px] text-[#526058]">Vốn trong hàng tồn</span>
            <span className="block text-base font-bold text-[#B45309]">
              {formatCompactVnd(capitalVnd)}
            </span>
            <span className="block text-[11px] text-[#6E7B73]">Cần ưu tiên giải phóng</span>
          </div>
        </div>
      </div>

      {/* Concise 1-line recommendation */}
      <p className="text-xs text-[#111C16] leading-relaxed tnum">
        <strong className="text-[#0F7B4F]">Khuyến nghị:</strong> Tạm dừng nhập thêm mặt hàng này
        {canSimulatePrice && breakEvenDiscountPct > 0
          ? ` — giảm tối đa ${breakEvenLabel}% để hòa vốn gộp (hoặc ghép bán theo combo).`
          : " và ưu tiên đẩy bán lượng hàng tồn hiện tại."}
      </p>

      {/* Collapsible Price Clearance Simulator */}
      {canSimulatePrice && (
        <div className="space-y-2.5">
          <button
            type="button"
            aria-expanded={showSimulator}
            onClick={() => setShowSimulator((prev) => !prev)}
            className="w-full min-h-[40px] px-3.5 rounded-[9px] border border-[#E7DEC8] bg-[#FFFFFF] hover:bg-[#FAF6EC] text-xs font-semibold text-[#111C16] inline-flex items-center justify-between gap-2 transition-colors cursor-pointer"
          >
            <span className="inline-flex items-center gap-1.5">
              <Tag className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.8} aria-hidden="true" />
              <span>Tính giá xả hàng</span>
            </span>
            <ChevronDown
              className={`w-4 h-4 text-[#526058] transition-transform duration-150 ${
                showSimulator ? "rotate-180" : ""
              }`}
              strokeWidth={1.8}
              aria-hidden="true"
            />
          </button>

          {showSimulator && (
            <div className="rounded-[10px] bg-[#FFFFFF] border border-[#E7DEC8] p-3 space-y-2.5">
              <div className="flex flex-wrap items-center gap-1.5">
                {DISCOUNT_PRESETS.map((pct) => {
                  const active = Math.abs(clampedPct - pct) < 1e-6;
                  return (
                    <button
                      key={pct}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setDiscountPct(pct)}
                      className={`min-h-[40px] px-3 rounded-[8px] border text-xs font-semibold tnum transition-colors cursor-pointer ${
                        active
                          ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                          : "border-[#E3E7E4] bg-[#FAFBF9] hover:bg-[#F1F4F2] text-[#111C16]"
                      }`}
                    >
                      {pct === 0 ? "Giữ giá" : `−${pct}%`}
                    </button>
                  );
                })}
                <label className="inline-flex items-center gap-1 ml-auto text-xs text-[#526058]">
                  <span>Khác:</span>
                  <input
                    type="number"
                    min={0}
                    max={50}
                    step={1}
                    aria-label="Phần trăm giảm giá mô phỏng"
                    value={clampedPct}
                    onChange={(e) => {
                      const parsed = Number(e.target.value);
                      setDiscountPct(Number.isFinite(parsed) ? Math.max(0, Math.min(50, parsed)) : 0);
                    }}
                    className="w-14 h-10 px-2 rounded-[8px] border border-[#E3E7E4] text-right font-semibold text-[#111C16] tnum focus:border-[#0F7B4F] focus:outline-none"
                  />
                  <span>%</span>
                </label>
              </div>

              <dl className="grid grid-cols-3 gap-2 pt-1 text-[11px] tnum">
                <div className="rounded-[7px] bg-[#F8FAF9] p-2">
                  <dt className="text-[#526058]">Giá bán mới</dt>
                  <dd className="font-bold text-[#111C16] mt-0.5">{formatVnd(simulatedPrice)}</dd>
                </div>
                <div className="rounded-[7px] bg-[#F8FAF9] p-2">
                  <dt className="text-[#526058]">
                    {unitProfit < 0 ? `Lỗ gộp / ${unit}` : `Lãi gộp / ${unit}`}
                  </dt>
                  <dd
                    className={`font-bold mt-0.5 ${
                      unitProfit > 0
                        ? "text-[#0F7B4F]"
                        : unitProfit === 0
                          ? "text-[#B45309]"
                          : "text-[#C0362C]"
                    }`}
                  >
                    {unitProfit < 0
                      ? `−${formatVnd(Math.abs(unitProfit))}`
                      : unitProfit === 0
                        ? "Hòa vốn gộp"
                        : formatVnd(unitProfit)}
                  </dd>
                </div>
                <div className="rounded-[7px] bg-[#F8FAF9] p-2">
                  <dt className="text-[#526058]">Biên lãi gộp</dt>
                  <dd
                    className={`font-bold mt-0.5 ${
                      unitProfit > 0
                        ? "text-[#0F7B4F]"
                        : unitProfit === 0
                          ? "text-[#B45309]"
                          : "text-[#C0362C]"
                    }`}
                  >
                    {marginPct.toFixed(1).replace(".", ",")}%
                  </dd>
                </div>
              </dl>

              {unitProfit === 0 ? (
                <div className="rounded-[8px] bg-[#FFFBF2] border border-[#EFE0C4] px-2.5 py-2 flex items-start gap-2 text-[11px] text-[#92400E]">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" strokeWidth={1.8} aria-hidden="true" />
                  <span>
                    <strong>Hòa vốn gộp:</strong> Giá bán bằng đúng giá vốn ({formatVnd(unitCost)}/{unit}) —
                    hòa vốn gộp trước các chi phí vận hành khác (mặt bằng, điện nước, nhân sự).
                  </span>
                </div>
              ) : unitProfit < 0 ? (
                <div className="rounded-[8px] bg-[#FEF2F2] border border-[#FECACA] px-2.5 py-2 flex items-start gap-2 text-[11px] text-[#B91C1C]">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" strokeWidth={1.8} aria-hidden="true" />
                  <span>
                    <strong>Lỗ gộp:</strong> Mức giảm {clampedPct}% làm giá bán thấp hơn giá vốn (
                    {formatVnd(unitCost)}/{unit}), lỗ gộp {formatVnd(Math.abs(unitProfit))}/{unit}.
                    Mức giảm tối đa để hòa vốn gộp là <strong>{breakEvenLabel}%</strong>.
                  </span>
                </div>
              ) : null}

              <p className="text-[11px] text-[#6E7B73] leading-snug">
                Chỉ tính chính xác biên lãi gộp trên từng {unit} (hòa vốn gộp tối đa −
                {breakEvenLabel}%), không tự dự đoán mức tăng sản lượng khi giảm giá.
              </p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
