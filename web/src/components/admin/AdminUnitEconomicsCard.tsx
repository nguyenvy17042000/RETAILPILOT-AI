import { useState } from "react";
import { Calculator } from "lucide-react";
import { formatVnd } from "../../lib/api";

interface ScaleTier {
  stores: number;
  label: string;
  infraNote: string;
  infraVnd: number;
  variablePerStoreVnd: number;
  opsCsVnd: number;
  monthlyChurnPct: number;
  cacVnd: number;
}

const BLENDED_ARPU_VND = 189_000; // 70% gói tháng (199k) + 30% gói năm (165.8k)

const SCALE_TIERS: ScaleTier[] = [
  {
    stores: 10,
    label: "10 cửa hàng (Pilot)",
    infraNote: "1× t3.small + PG16 + R2",
    infraVnd: 640_000,
    variablePerStoreVnd: 19_800,
    opsCsVnd: 300_000,
    monthlyChurnPct: 8.0,
    cacVnd: 600_000,
  },
  {
    stores: 50,
    label: "50 cửa hàng (Early)",
    infraNote: "1× t3.small + PG16 + R2",
    infraVnd: 765_000,
    variablePerStoreVnd: 19_800,
    opsCsVnd: 750_000,
    monthlyChurnPct: 7.5,
    cacVnd: 550_000,
  },
  {
    stores: 200,
    label: "200 cửa hàng (Traction)",
    infraNote: "1× t3.medium + RDS t4g.micro",
    infraVnd: 1_660_000,
    variablePerStoreVnd: 19_800,
    opsCsVnd: 2_400_000,
    monthlyChurnPct: 6.5,
    cacVnd: 500_000,
  },
  {
    stores: 1000,
    label: "1.000 cửa hàng (Growth)",
    infraNote: "2× t3.medium + RDS Multi-AZ + ALB",
    infraVnd: 5_610_000,
    variablePerStoreVnd: 19_800,
    opsCsVnd: 10_000_000,
    monthlyChurnPct: 5.5,
    cacVnd: 450_000,
  },
  {
    stores: 5000,
    label: "5.000 cửa hàng (Scale)",
    infraNote: "5× c6i.large + RDS t4g.large + Queue",
    infraVnd: 21_675_000,
    variablePerStoreVnd: 19_800,
    opsCsVnd: 40_000_000,
    monthlyChurnPct: 5.0,
    cacVnd: 450_000,
  },
];

function computeTierMetrics(tier: ScaleTier) {
  const variableVnd = tier.stores * tier.variablePerStoreVnd;
  const totalTcoVnd = tier.infraVnd + variableVnd + tier.opsCsVnd;
  const tcoPerStoreVnd = totalTcoVnd / tier.stores;
  const mrrVnd = tier.stores * BLENDED_ARPU_VND;
  const grossMarginPct = ((mrrVnd - totalTcoVnd) / mrrVnd) * 100;
  const contributionVnd = mrrVnd - totalTcoVnd;
  const lifetimeMonths = 100 / tier.monthlyChurnPct;
  const grossProfitPerStoreVnd = BLENDED_ARPU_VND - tcoPerStoreVnd;
  const ltvVnd = Math.max(0, grossProfitPerStoreVnd * lifetimeMonths);
  const ltvCac = tier.cacVnd > 0 ? ltvVnd / tier.cacVnd : 0;
  const paybackMonths = grossProfitPerStoreVnd > 0 ? tier.cacVnd / grossProfitPerStoreVnd : 0;
  return {
    variableVnd,
    totalTcoVnd,
    tcoPerStoreVnd,
    mrrVnd,
    grossMarginPct,
    contributionVnd,
    lifetimeMonths,
    ltvVnd,
    ltvCac,
    paybackMonths,
  };
}

export function AdminUnitEconomicsCard() {
  const [selectedStores, setSelectedStores] = useState<number>(200);
  const activeTier = SCALE_TIERS.find((t) => t.stores === selectedStores) ?? SCALE_TIERS[2];
  const activeMetrics = computeTierMetrics(activeTier);

  return (
    <section
      aria-label="Mô hình TCO và Unit Economics theo mốc mở rộng"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
    >
      <div className="px-5 py-4 border-b border-[#E3E7E4] flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <span className="w-7 h-7 rounded-[7px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Calculator className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            </span>
            <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
              Mô hình TCO &amp; Unit Economics theo tháng (Nội bộ quản trị)
            </h2>
          </div>
          <p className="text-xs text-[#526058]">
            Dự phóng theo bảng giá thực tế (Blended ARPU {formatVnd(BLENDED_ARPU_VND)}/tháng · 70% gói tháng 199k + 30% gói năm 1,99tr) và hạ tầng EC2/PG16/VietQR hiện hành.
          </p>
        </div>

        <div
          role="group"
          aria-label="Chọn mốc quy mô cửa hàng"
          className="inline-flex flex-wrap items-center gap-1 rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] p-0.5"
        >
          {SCALE_TIERS.map((tier) => {
            const active = tier.stores === selectedStores;
            return (
              <button
                key={tier.stores}
                type="button"
                onClick={() => setSelectedStores(tier.stores)}
                className={`min-h-[30px] px-2.5 rounded-[7px] text-xs font-medium transition-colors cursor-pointer tnum ${
                  active
                    ? "bg-[#0F7B4F] text-[#FFFFFF] font-semibold"
                    : "text-[#526058] hover:text-[#111C16]"
                }`}
              >
                {tier.stores.toLocaleString("vi-VN")} tiệm
              </button>
            );
          })}
        </div>
      </div>

      {/* Selected-tier Unit Economics KPI Strip */}
      <div className="px-5 py-4 bg-[#F8FBF9] border-b border-[#E3E7E4] grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">TCO / cửa hàng / tháng</p>
          <p className="text-base sm:text-lg font-semibold text-[#111C16] tnum mt-0.5">
            {formatVnd(activeMetrics.tcoPerStoreVnd)}
          </p>
          <p className="text-[11px] text-[#0F7B4F] font-medium tnum">
            Biên gộp {activeMetrics.grossMarginPct.toFixed(1).replace(".", ",")}%
          </p>
        </div>

        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">Lợi nhuận đóng góp / tháng</p>
          <p className="text-base sm:text-lg font-semibold text-[#0F7B4F] tnum mt-0.5">
            {formatVnd(activeMetrics.contributionVnd)}
          </p>
          <p className="text-[11px] text-[#526058] tnum">
            MRR {formatVnd(activeMetrics.mrrVnd)}
          </p>
        </div>

        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">LTV / CAC (Churn {activeTier.monthlyChurnPct}%)</p>
          <p className="text-base sm:text-lg font-semibold text-[#111C16] tnum mt-0.5">
            {activeMetrics.ltvCac.toFixed(1).replace(".", ",")}x
          </p>
          <p className="text-[11px] text-[#526058] tnum">
            LTV {formatVnd(activeMetrics.ltvVnd)} · CAC {formatVnd(activeTier.cacVnd)}
          </p>
        </div>

        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">Hoàn vốn CAC (Payback)</p>
          <p className="text-base sm:text-lg font-semibold text-[#111C16] tnum mt-0.5">
            {activeMetrics.paybackMonths.toFixed(1).replace(".", ",")} tháng
          </p>
          <p className="text-[11px] text-[#526058]">
            Hòa vốn hạ tầng từ ~6 tiệm trả phí
          </p>
        </div>
      </div>

      {/* Full 5-tier TCO comparison table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-[#E3E7E4] bg-[#F6F7F6]/70 text-[11px] font-semibold uppercase tracking-wide text-[#526058]">
              <th className="py-2.5 px-4">Mốc quy mô</th>
              <th className="py-2.5 px-3">Hạ tầng</th>
              <th className="py-2.5 px-3 text-right">Infra + Ops/CS</th>
              <th className="py-2.5 px-3 text-right">Biến phí AI/R2/QR</th>
              <th className="py-2.5 px-3 text-right">Tổng TCO/tháng</th>
              <th className="py-2.5 px-3 text-right">TCO/tiệm</th>
              <th className="py-2.5 px-3 text-right">MRR</th>
              <th className="py-2.5 px-4 text-right">Biên gộp</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E3E7E4] text-xs">
            {SCALE_TIERS.map((tier) => {
              const m = computeTierMetrics(tier);
              const isSelected = tier.stores === selectedStores;
              return (
                <tr
                  key={tier.stores}
                  onClick={() => setSelectedStores(tier.stores)}
                  className={`cursor-pointer transition-colors ${
                    isSelected ? "bg-[#EBF4EF]/70 font-medium" : "hover:bg-[#F6F7F6]/60"
                  }`}
                >
                  <td className="py-2.5 px-4 text-[#111C16] font-semibold whitespace-nowrap">
                    {tier.label}
                  </td>
                  <td className="py-2.5 px-3 text-[#526058] whitespace-nowrap">{tier.infraNote}</td>
                  <td className="py-2.5 px-3 text-right tnum text-[#526058] whitespace-nowrap">
                    {formatVnd(tier.infraVnd + tier.opsCsVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum text-[#526058] whitespace-nowrap">
                    {formatVnd(m.variableVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum font-semibold text-[#111C16] whitespace-nowrap">
                    {formatVnd(m.totalTcoVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum text-[#111C16] whitespace-nowrap">
                    {formatVnd(m.tcoPerStoreVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum text-[#0F7B4F] font-semibold whitespace-nowrap">
                    {formatVnd(m.mrrVnd)}
                  </td>
                  <td className="py-2.5 px-4 text-right tnum font-semibold text-[#0F7B4F] whitespace-nowrap">
                    {m.grossMarginPct.toFixed(1).replace(".", ",")}%
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
