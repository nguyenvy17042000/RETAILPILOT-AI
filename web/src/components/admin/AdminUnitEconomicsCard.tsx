import { useState } from "react";
import { AlertCircle, Calculator, SlidersHorizontal } from "lucide-react";
import { formatVnd } from "../../lib/api";

interface ScaleTier {
  stores: number;
  label: string;
  infraNote: string;
  infraFixedVnd: number; // AWS EC2/RDS/Backup/Domain/Monitoring (niêm yết)
  teamFixedVnd: number;  // Định phí vận hành DN: kỹ thuật, kế toán, công cụ nội bộ (giả định)
  csPerStoreVnd: number; // Chi phí CS/Onboarding phân bổ theo quy mô
}

const BLENDED_ARPU_VND = 189_000; // 70% gói tháng (199k) + 30% gói năm (165.8k)
const LLM_COST_PER_CALL_VND = 31; // ~$0.0012/lượt × 25.500đ/USD (niêm yết API)
const EMAIL_R2_QR_PER_STORE_VND = 4_500; // Resend email + R2 storage + VietQR đối soát
const REFUND_TAX_RESERVE_PCT = 7.0; // 2% dự phòng hoàn tiền 14 ngày + 5% thuế/tuân thủ dự phóng

const SCALE_TIERS: ScaleTier[] = [
  {
    stores: 10,
    label: "10 tiệm (Pilot)",
    infraNote: "1× t3.small + PG16 + R2 + Domain",
    infraFixedVnd: 850_000,
    teamFixedVnd: 15_000_000,
    csPerStoreVnd: 30_000,
  },
  {
    stores: 50,
    label: "50 tiệm (Early)",
    infraNote: "1× t3.small + PG16 + Backup + Log",
    infraFixedVnd: 1_100_000,
    teamFixedVnd: 25_000_000,
    csPerStoreVnd: 20_000,
  },
  {
    stores: 200,
    label: "200 tiệm (Traction)",
    infraNote: "1× t3.medium + RDS t4g.micro + APM",
    infraFixedVnd: 2_200_000,
    teamFixedVnd: 45_000_000,
    csPerStoreVnd: 15_000,
  },
  {
    stores: 1000,
    label: "1.000 tiệm (Growth)",
    infraNote: "2× t3.medium + RDS Multi-AZ + ALB",
    infraFixedVnd: 6_800_000,
    teamFixedVnd: 110_000_000,
    csPerStoreVnd: 12_000,
  },
  {
    stores: 5000,
    label: "5.000 tiệm (Scale)",
    infraNote: "5× c6i.large + RDS t4g.large + Queue",
    infraFixedVnd: 24_500_000,
    teamFixedVnd: 280_000_000,
    csPerStoreVnd: 10_000,
  },
];

interface ScenarioPreset {
  id: "conservative" | "base" | "optimistic";
  label: string;
  avgAiCalls: number;
  trialOverheadPerPaidVnd: number;
  monthlyChurnPct: number;
  cacVnd: number;
}

const SCENARIOS: ScenarioPreset[] = [
  {
    id: "conservative",
    label: "Thận trọng",
    avgAiCalls: 500,
    trialOverheadPerPaidVnd: 8_000,
    monthlyChurnPct: 9.0,
    cacVnd: 750_000,
  },
  {
    id: "base",
    label: "Cơ sở",
    avgAiCalls: 250,
    trialOverheadPerPaidVnd: 4_500,
    monthlyChurnPct: 6.5,
    cacVnd: 500_000,
  },
  {
    id: "optimistic",
    label: "Tối ưu",
    avgAiCalls: 150,
    trialOverheadPerPaidVnd: 2_500,
    monthlyChurnPct: 5.0,
    cacVnd: 400_000,
  },
];

export function AdminUnitEconomicsCard() {
  const [selectedStores, setSelectedStores] = useState<number>(200);
  const [scenarioId, setScenarioId] = useState<ScenarioPreset["id"]>("base");
  const [includeTeamOpex, setIncludeTeamOpex] = useState<boolean>(true);
  const [avgAiCalls, setAvgAiCalls] = useState<number>(250);
  const [monthlyChurnPct, setMonthlyChurnPct] = useState<number>(6.5);
  const [cacVnd, setCacVnd] = useState<number>(500_000);
  const [trialOverheadVnd, setTrialOverheadVnd] = useState<number>(4_500);

  const applyScenario = (preset: ScenarioPreset) => {
    setScenarioId(preset.id);
    setAvgAiCalls(preset.avgAiCalls);
    setMonthlyChurnPct(preset.monthlyChurnPct);
    setCacVnd(preset.cacVnd);
    setTrialOverheadVnd(preset.trialOverheadPerPaidVnd);
  };

  const computeTier = (tier: ScaleTier) => {
    const aiPerStore = avgAiCalls * LLM_COST_PER_CALL_VND;
    const reservePerStore = Math.round(BLENDED_ARPU_VND * (REFUND_TAX_RESERVE_PCT / 100));
    const directVarPerStore = aiPerStore + EMAIL_R2_QR_PER_STORE_VND + trialOverheadVnd + tier.csPerStoreVnd + reservePerStore;
    const totalVarVnd = tier.stores * directVarPerStore;
    const fixedVnd = tier.infraFixedVnd + (includeTeamOpex ? tier.teamFixedVnd : 0);
    const totalCostVnd = fixedVnd + totalVarVnd;
    const costPerStoreVnd = totalCostVnd / tier.stores;
    const mrrVnd = tier.stores * BLENDED_ARPU_VND;
    const techAndVarOnlyVnd = tier.infraFixedVnd + totalVarVnd;
    const grossMarginPct = ((mrrVnd - techAndVarOnlyVnd) / mrrVnd) * 100;
    const netOperatingVnd = mrrVnd - totalCostVnd;
    const contributionPerStoreVnd = BLENDED_ARPU_VND - directVarPerStore;
    const infraBreakEven =
      contributionPerStoreVnd > 0 ? Math.ceil(tier.infraFixedVnd / contributionPerStoreVnd) : 0;
    const fullBreakEven =
      contributionPerStoreVnd > 0
        ? Math.ceil((tier.infraFixedVnd + tier.teamFixedVnd) / contributionPerStoreVnd)
        : 0;
    const lifetimeMonths = 100 / Math.max(1, monthlyChurnPct);
    const grossProfitPerStore = Math.max(0, BLENDED_ARPU_VND - techAndVarOnlyVnd / tier.stores);
    const ltvVnd = grossProfitPerStore * lifetimeMonths;
    const ltvCac = cacVnd > 0 ? ltvVnd / cacVnd : 0;
    const paybackMonths = grossProfitPerStore > 0 ? cacVnd / grossProfitPerStore : 0;

    return {
      aiPerStore,
      reservePerStore,
      directVarPerStore,
      totalVarVnd,
      fixedVnd,
      totalCostVnd,
      costPerStoreVnd,
      mrrVnd,
      grossMarginPct,
      netOperatingVnd,
      infraBreakEven,
      fullBreakEven,
      ltvVnd,
      ltvCac,
      paybackMonths,
    };
  };

  const activeTier = SCALE_TIERS.find((t) => t.stores === selectedStores) ?? SCALE_TIERS[2];
  const active = computeTier(activeTier);

  return (
    <section
      aria-label="Mô hình TCO, Chi phí doanh nghiệp và Unit Economics"
      className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
    >
      {/* Header */}
      <div className="px-5 py-4 border-b border-[#E3E7E4] flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 max-w-2xl">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="w-7 h-7 rounded-[7px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Calculator className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            </span>
            <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
              Mô hình TCO, Định phí / Biến phí &amp; Unit Economics (Nội bộ quản trị)
            </h2>
            <span className="px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#E7C78C] text-[#9A4A0B] text-[11px] font-semibold">
              Dự phóng nhạy cảm · Chưa xác thực thực tế
            </span>
          </div>
          <p className="text-xs text-[#526058] leading-relaxed">
            Bao quát đủ 4 lớp chi phí: <strong>Định phí hạ tầng</strong> (giá niêm yết AWS/R2),{" "}
            <strong>Định phí vận hành DN</strong> (nhân sự/kế toán), <strong>Biến phí trực tiếp</strong>{" "}
            (AI Copilot, Email/R2/VietQR, CS, chi phí khách trial không chuyển đổi), và{" "}
            <strong>Dự phòng hoàn tiền 14 ngày &amp; thuế ({REFUND_TAX_RESERVE_PCT}%)</strong>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="Chọn kịch bản nhạy cảm"
            className="inline-flex items-center rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] p-0.5"
          >
            {SCENARIOS.map((sc) => {
              const isAct = sc.id === scenarioId;
              return (
                <button
                  key={sc.id}
                  type="button"
                  onClick={() => applyScenario(sc)}
                  className={`min-h-[30px] px-2.5 rounded-[7px] text-xs font-medium transition-colors cursor-pointer ${
                    isAct
                      ? "bg-[#111C16] text-[#FFFFFF] font-semibold"
                      : "text-[#526058] hover:text-[#111C16]"
                  }`}
                >
                  {sc.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Interactive Sensitivity Controls */}
      <div className="px-5 py-3.5 bg-[#F6F7F6]/70 border-b border-[#E3E7E4] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#111C16]">
            <SlidersHorizontal className="w-3.5 h-3.5 text-[#0F7B4F]" aria-hidden="true" />
            <span>Tinh chỉnh giả định nhạy cảm (áp dụng tức thì lên toàn bảng)</span>
          </span>
          <label className="inline-flex items-center gap-2 text-xs font-medium text-[#111C16] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeTeamOpex}
              onChange={(e) => setIncludeTeamOpex(e.target.checked)}
              className="rounded border-[#C7D0CA] text-[#0F7B4F] focus:ring-[#0F7B4F]"
            />
            <span>Tính gộp định phí đội ngũ &amp; G&amp;A doanh nghiệp</span>
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <label className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[8px] px-3 py-2 space-y-1">
            <div className="flex justify-between">
              <span className="text-[#526058]">Lượt AI / tiệm / tháng</span>
              <span className="font-semibold text-[#111C16] tnum">
                {avgAiCalls} lượt (~{formatVnd(active.aiPerStore)})
              </span>
            </div>
            <input
              type="range"
              min={50}
              max={1000}
              step={50}
              value={avgAiCalls}
              onChange={(e) => setAvgAiCalls(Number(e.target.value))}
              className="w-full accent-[#0F7B4F]"
            />
          </label>

          <label className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[8px] px-3 py-2 space-y-1">
            <div className="flex justify-between">
              <span className="text-[#526058]">Tỷ lệ Churn / tháng</span>
              <span className="font-semibold text-[#111C16] tnum">
                {monthlyChurnPct.toFixed(1).replace(".", ",")}%
              </span>
            </div>
            <input
              type="range"
              min={3}
              max={15}
              step={0.5}
              value={monthlyChurnPct}
              onChange={(e) => setMonthlyChurnPct(Number(e.target.value))}
              className="w-full accent-[#0F7B4F]"
            />
          </label>

          <label className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[8px] px-3 py-2 space-y-1">
            <div className="flex justify-between">
              <span className="text-[#526058]">CAC mục tiêu / khách</span>
              <span className="font-semibold text-[#111C16] tnum">{formatVnd(cacVnd)}</span>
            </div>
            <input
              type="range"
              min={250_000}
              max={1_500_000}
              step={50_000}
              value={cacVnd}
              onChange={(e) => setCacVnd(Number(e.target.value))}
              className="w-full accent-[#0F7B4F]"
            />
          </label>
        </div>
      </div>

      {/* Selected-tier KPI Strip */}
      <div className="px-5 py-4 bg-[#F8FBF9] border-b border-[#E3E7E4] grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">
            Biên gộp SaaS ({activeTier.stores.toLocaleString("vi-VN")} tiệm)
          </p>
          <p className="text-base sm:text-lg font-semibold text-[#0F7B4F] tnum mt-0.5">
            {active.grossMarginPct.toFixed(1).replace(".", ",")}%
          </p>
          <p className="text-[11px] text-[#526058] tnum">
            Biến phí + dự phòng: {formatVnd(active.directVarPerStore)}/tiệm
          </p>
        </div>

        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">
            {includeTeamOpex ? "Lãi/Lỗ ròng vận hành / tháng" : "Lãi đóng góp (chưa trừ lương)"}
          </p>
          <p
            className={`text-base sm:text-lg font-semibold tnum mt-0.5 ${
              active.netOperatingVnd >= 0 ? "text-[#0F7B4F]" : "text-[#C0362C]"
            }`}
          >
            {active.netOperatingVnd >= 0 ? "+" : ""}
            {formatVnd(active.netOperatingVnd)}
          </p>
          <p className="text-[11px] text-[#526058] tnum">
            MRR {formatVnd(active.mrrVnd)} · Chi {formatVnd(active.totalCostVnd)}
          </p>
        </div>

        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">Điểm hòa vốn (Break-even)</p>
          <p className="text-base sm:text-lg font-semibold text-[#111C16] tnum mt-0.5">
            {includeTeamOpex
              ? `${active.fullBreakEven.toLocaleString("vi-VN")} tiệm`
              : `${active.infraBreakEven.toLocaleString("vi-VN")} tiệm`}
          </p>
          <p className="text-[11px] text-[#526058] tnum">
            Hạ tầng: ~{active.infraBreakEven} tiệm · Toàn DN: ~{active.fullBreakEven} tiệm
          </p>
        </div>

        <div className="rounded-[9px] bg-[#FFFFFF] border border-[#DCE5E0] p-3">
          <p className="text-[11px] font-medium text-[#526058]">LTV / CAC &amp; Payback</p>
          <p className="text-base sm:text-lg font-semibold text-[#111C16] tnum mt-0.5">
            {active.ltvCac.toFixed(1).replace(".", ",")}x ·{" "}
            {active.paybackMonths.toFixed(1).replace(".", ",")} tháng
          </p>
          <p className="text-[11px] text-[#526058] tnum">
            LTV {formatVnd(active.ltvVnd)} / CAC {formatVnd(cacVnd)}
          </p>
        </div>
      </div>

      {/* Full 5-tier TCO comparison table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="border-b border-[#E3E7E4] bg-[#F6F7F6]/70 text-[11px] font-semibold uppercase tracking-wide text-[#526058]">
              <th className="py-2.5 px-4">Mốc quy mô</th>
              <th className="py-2.5 px-3 text-right">Định phí Infra</th>
              {includeTeamOpex && <th className="py-2.5 px-3 text-right">Định phí DN/Đội ngũ</th>}
              <th className="py-2.5 px-3 text-right">Biến phí + Thuế/Hoàn</th>
              <th className="py-2.5 px-3 text-right">Tổng chi/tháng</th>
              <th className="py-2.5 px-3 text-right">MRR/tháng</th>
              <th className="py-2.5 px-3 text-right">Biên gộp</th>
              <th className="py-2.5 px-4 text-right">Lãi/Lỗ vận hành</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E3E7E4] text-xs">
            {SCALE_TIERS.map((tier) => {
              const m = computeTier(tier);
              const isSelected = tier.stores === selectedStores;
              return (
                <tr
                  key={tier.stores}
                  onClick={() => setSelectedStores(tier.stores)}
                  className={`cursor-pointer transition-colors ${
                    isSelected ? "bg-[#EBF4EF]/70 font-medium" : "hover:bg-[#F6F7F6]/60"
                  }`}
                >
                  <td className="py-2.5 px-4 text-[#111C16] whitespace-nowrap">
                    <span className="font-semibold">{tier.label}</span>
                    <span className="block text-[11px] text-[#6E7B73]">{tier.infraNote}</span>
                  </td>
                  <td className="py-2.5 px-3 text-right tnum text-[#526058] whitespace-nowrap">
                    {formatVnd(tier.infraFixedVnd)}
                  </td>
                  {includeTeamOpex && (
                    <td className="py-2.5 px-3 text-right tnum text-[#526058] whitespace-nowrap">
                      {formatVnd(tier.teamFixedVnd)}
                    </td>
                  )}
                  <td className="py-2.5 px-3 text-right tnum text-[#526058] whitespace-nowrap">
                    {formatVnd(m.totalVarVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum font-semibold text-[#111C16] whitespace-nowrap">
                    {formatVnd(m.totalCostVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum text-[#0F7B4F] font-semibold whitespace-nowrap">
                    {formatVnd(m.mrrVnd)}
                  </td>
                  <td className="py-2.5 px-3 text-right tnum font-semibold text-[#0F7B4F] whitespace-nowrap">
                    {m.grossMarginPct.toFixed(1).replace(".", ",")}%
                  </td>
                  <td
                    className={`py-2.5 px-4 text-right tnum font-semibold whitespace-nowrap ${
                      m.netOperatingVnd >= 0 ? "text-[#0F7B4F]" : "text-[#C0362C]"
                    }`}
                  >
                    {m.netOperatingVnd >= 0 ? "+" : ""}
                    {formatVnd(m.netOperatingVnd)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Honest verification disclaimer */}
      <div className="px-5 py-3 bg-[#FFFBF2] border-t border-[#EFE0C4] flex items-start gap-2 text-[11px] text-[#7C3F0E] leading-relaxed">
        <AlertCircle className="w-4 h-4 text-[#B45309] shrink-0 mt-0.5" aria-hidden="true" />
        <div>
          <strong>Minh bạch mức độ xác thực:</strong> Đơn giá gói (199k/1,99tr) và đơn giá AWS/LLM/Resend dựa trên bảng giá niêm yết hiện hành. Các tham số <em>Churn, CAC, lượt hỏi AI thực tế, giờ CS/tiệm, tỷ lệ chuyển đổi Trial→Paid</em> và <em>định phí đội ngũ</em> hiện là <strong>giả định mô hình cần xác thực qua giai đoạn Pilot 3–5 cửa hàng thật</strong>.
        </div>
      </div>
    </section>
  );
}
