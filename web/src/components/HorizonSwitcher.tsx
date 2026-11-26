import { useWorkspace, type HorizonDays } from "../lib/workspace";

const HORIZON_OPTIONS: readonly { days: HorizonDays; label: string }[] = [
  { days: 7, label: "7 ngày" },
  { days: 14, label: "14 ngày" },
  { days: 30, label: "30 ngày" },
];

export interface HorizonSwitcherProps {
  variant?: "hero" | "light";
  onSelectHorizon?: (days: HorizonDays) => void;
}

export function HorizonSwitcher({ variant = "hero", onSelectHorizon }: HorizonSwitcherProps) {
  const { horizonDays, setHorizonDays } = useWorkspace();
  const handleSelect = (days: HorizonDays) => {
    if (days === horizonDays) {
      return;
    }
    if (onSelectHorizon) {
      onSelectHorizon(days);
      return;
    }
    setHorizonDays(days);
  };

  const containerClass =
    variant === "hero"
      ? "bg-[#0B613E] border border-[#FFFFFF]/12 p-1 rounded-[10px] inline-flex items-center gap-1"
      : "bg-[#ECEFED] border border-[#E3E7E4] p-1 rounded-[10px] inline-flex items-center gap-1";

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
    </div>
  );
}
