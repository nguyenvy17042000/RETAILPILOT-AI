import { ArrowRight, CalendarDays, Megaphone, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

export interface SeasonalSuggestedItemOut {
  sku: string;
  product_name: string;
  days_of_cover?: number | null;
  demand?: number;
  expected_lift_label?: string;
  badge_label: string;
  reason: string;
}

export interface SeasonalAdvisoryOut {
  today_vn: string;
  today_short: string;
  event_code: string;
  event_name: string;
  countdown_label: string;
  days_to_event?: number | null;
  badge_label: string;
  ticker_text: string;
  cta_label: string;
  cta_url: string;
  matched_skus: string[];
  suggested_items: SeasonalSuggestedItemOut[];
}

interface SeasonalTickerBannerProps {
  advisory: SeasonalAdvisoryOut | null | undefined;
  /** On OrdersPage, hide the redundant CTA button and show seasonal SKU chips directly. */
  mode?: "home" | "orders";
}

export function SeasonalTickerBanner({
  advisory,
  mode = "home",
}: SeasonalTickerBannerProps) {
  if (!advisory || !advisory.ticker_text) {
    return null;
  }

  const topItems = advisory.suggested_items?.slice(0, 4) ?? [];

  return (
    <section
      aria-label="Thông báo mùa vụ bán lẻ"
      className="rounded-[12px] border border-[#F0D29A] bg-gradient-to-r from-[#FFF9ED] via-[#FFFDF7] to-[#F3FAF6] overflow-hidden shadow-[0_1px_4px_rgba(154,74,11,0.06)]"
    >
      {/* Inline keyframes for smooth, pause-on-hover marquee ticker */}
      <style>{`
        @keyframes rpSeasonalMarquee {
          0% { transform: translateX(0%); }
          100% { transform: translateX(-50%); }
        }
        .rp-seasonal-track {
          display: inline-flex;
          align-items: center;
          white-space: nowrap;
          will-change: transform;
          animation: rpSeasonalMarquee 26s linear infinite;
        }
        .rp-seasonal-track:hover {
          animation-play-state: paused;
        }
        @media (prefers-reduced-motion: reduce) {
          .rp-seasonal-track {
            animation: none;
          }
        }
      `}</style>

      {/* Top Ticker Row */}
      <div className="px-3.5 py-2.5 flex items-center gap-3">
        {/* Date + Event Pill */}
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[7px] bg-[#9A4A0B] text-[#FFFFFF] text-[11px] sm:text-xs font-bold shrink-0">
          <Megaphone className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
          <span>{advisory.event_name}</span>
          <span className="opacity-80 font-medium hidden sm:inline">· {advisory.today_short}</span>
        </span>

        {/* Smooth Scrolling Ticker */}
        <div className="flex-1 min-w-0 overflow-hidden relative">
          <div className="rp-seasonal-track text-xs sm:text-[13px] font-semibold text-[#7C3A06]">
            <span className="pr-12">
              {advisory.ticker_text} ({advisory.countdown_label})
            </span>
            <span className="pr-12" aria-hidden="true">
              {advisory.ticker_text} ({advisory.countdown_label})
            </span>
          </div>
        </div>

        {/* 1-click CTA to Orders on HomePage */}
        {mode === "home" && (
          <Link
            to={advisory.cta_url || "/app/orders"}
            className="shrink-0 inline-flex items-center gap-1 px-3 py-1.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold transition-colors whitespace-nowrap"
          >
            <span>{advisory.cta_label || "Lên đơn nhập →"}</span>
            <ArrowRight className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
          </Link>
        )}
      </div>

      {/* Matched Store SKUs Bar */}
      {topItems.length > 0 && (
        <div className="px-3.5 py-2 border-t border-[#F2DFB8]/80 bg-[#FFFFFF]/70 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-[#6E5637] font-medium shrink-0">
              <CalendarDays className="w-3.5 h-3.5 text-[#9A4A0B]" strokeWidth={1.8} aria-hidden="true" />
              <span>Hôm nay {advisory.today_vn} — Dự kiến tăng sức bán:</span>
            </span>
            {topItems.map((item) => (
              <span
                key={item.sku}
                title={item.reason}
                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-[6px] bg-[#FFF5E0] border border-[#EED096] text-[#8A4600] font-semibold"
              >
                <Sparkles className="w-3 h-3 shrink-0" strokeWidth={1.9} aria-hidden="true" />
                <span>{item.product_name}</span>
                {item.expected_lift_label && (
                  <span className="px-1.5 py-0.2 rounded-[4px] bg-[#E8F6EE] text-[#0F7B4F] text-[11px] font-bold tnum">
                    {item.expected_lift_label}
                  </span>
                )}
              </span>
            ))}
          </div>
          <span className="text-[11px] text-[#846E52] italic">
            Ước tính tham chiếu lịch bán lẻ mùa vụ
          </span>
        </div>
      )}
    </section>
  );
}
