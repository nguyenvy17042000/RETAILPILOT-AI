import { useEffect, useState, type FormEvent } from "react";

import { useWorkspace, type HorizonDays } from "../lib/workspace";

const HORIZON_OPTIONS: readonly { days: HorizonDays; label: string }[] = [
  { days: 7, label: "7 ngày" },
  { days: 14, label: "14 ngày" },
  { days: 30, label: "30 ngày" },
];

export interface HorizonSwitcherProps {
  variant?: "hero" | "light";
  onSelectHorizon?: (days: HorizonDays) => void;
  allowCustom?: boolean;
}

export function HorizonSwitcher({
  variant = "hero",
  onSelectHorizon,
  allowCustom = true,
}: HorizonSwitcherProps) {
  const { horizonDays, setHorizonDays } = useWorkspace();
  const isPreset = horizonDays === 7 || horizonDays === 14 || horizonDays === 30;
  const [customText, setCustomText] = useState<string>(isPreset ? "" : String(horizonDays));

  useEffect(() => {
    const preset = horizonDays === 7 || horizonDays === 14 || horizonDays === 30;
    setCustomText(preset ? "" : String(horizonDays));
  }, [horizonDays]);

  const handleSelect = (days: HorizonDays) => {
    const clamped = Math.min(90, Math.max(1, Math.round(days)));
    if (clamped === horizonDays) {
      return;
    }
    if (onSelectHorizon) {
      onSelectHorizon(clamped);
      return;
    }
    setHorizonDays(clamped);
  };

  const handleCustomSubmit = (e: FormEvent) => {
    e.preventDefault();
    const parsed = Number(customText.replace(/\D/g, ""));
    if (Number.isFinite(parsed) && parsed >= 1) {
      handleSelect(parsed);
    }
  };

  const containerClass =
    variant === "hero"
      ? "bg-[#0B613E] border border-[#FFFFFF]/12 p-1 rounded-[10px] inline-flex flex-wrap items-center gap-1"
      : "bg-[#ECEFED] border border-[#E3E7E4] p-1 rounded-[10px] inline-flex flex-wrap items-center gap-1";

  return (
    <div
      role="group"
      aria-label="Chọn khung ngày dự kiến"
      className={containerClass}
    >
      {HORIZON_OPTIONS.map(({ days, label }) => {
        const active = horizonDays === days;
        const buttonClass =
          variant === "hero"
            ? active
              ? "bg-[#FFFFFF] text-[#0F7B4F] font-semibold shadow-[0_1px_2px_rgba(0,0,0,0.08)] focus-visible:outline-[#FFFFFF]"
              : "text-[#D5EDE1] hover:text-[#FFFFFF] hover:bg-[#FFFFFF]/10 font-medium focus-visible:outline-[#FFFFFF]"
            : active
              ? "bg-[#FFFFFF] text-[#111C16] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
              : "text-[#526058] hover:text-[#111C16] font-medium";

        return (
          <button
            key={days}
            type="button"
            aria-pressed={active}
            onClick={() => handleSelect(days)}
            className={`min-h-[36px] sm:min-h-[38px] px-3 sm:px-3.5 rounded-[8px] text-sm whitespace-nowrap transition-colors duration-150 cursor-pointer tnum ${buttonClass}`}
          >
            {label}
          </button>
        );
      })}

      {allowCustom && (
        <form
          onSubmit={handleCustomSubmit}
          className={`inline-flex items-center rounded-[8px] px-2 min-h-[36px] sm:min-h-[38px] transition-colors ${
            !isPreset
              ? variant === "hero"
                ? "bg-[#FFFFFF] text-[#0F7B4F] font-semibold shadow-[0_1px_2px_rgba(0,0,0,0.08)]"
                : "bg-[#FFFFFF] text-[#111C16] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
              : variant === "hero"
                ? "text-[#D5EDE1] hover:bg-[#FFFFFF]/10"
                : "text-[#526058] hover:bg-[#FFFFFF]/60"
          }`}
        >
          <input
            type="text"
            inputMode="numeric"
            aria-label="Nhập số ngày tùy chỉnh (1 đến 90 ngày)"
            value={customText}
            onChange={(e) => setCustomText(e.target.value.replace(/\D/g, "").slice(0, 2))}
            onBlur={() => {
              const parsed = Number(customText);
              if (Number.isFinite(parsed) && parsed >= 1) {
                handleSelect(parsed);
              }
            }}
            placeholder="Khác"
            className={`w-[42px] bg-transparent text-center text-sm font-semibold tnum focus:outline-none ${
              !isPreset
                ? "text-[#0F7B4F]"
                : variant === "hero"
                  ? "text-[#FFFFFF] placeholder:text-[#D5EDE1]/80"
                  : "text-[#111C16] placeholder:text-[#6E7B73]"
            }`}
          />
          <span className="text-xs font-medium opacity-80">ngày</span>
        </form>
      )}
    </div>
  );
}
