import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowUpRight, CheckCircle2, Info, Wrench, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { apiRequest, type SystemAnnouncementOut } from "../lib/api";
import { useOptionalAuth } from "../lib/auth";

const DISMISSED_STORAGE_KEY = "rp_dismissed_announcements_v1";

type SafeCtaTarget =
  | { kind: "internal"; href: string }
  | { kind: "external"; href: string };

interface SeverityStyle {
  container: string;
  title: string;
  body: string;
  icon: string;
  cta: string;
  closeBtn: string;
}

const SEVERITY_STYLES: Record<string, SeverityStyle> = {
  maintenance: {
    container: "bg-[#FFF8EB] border-b border-[#E7C78C]",
    title: "text-[#7C3A08]",
    body: "text-[#7C3A08]/90",
    icon: "text-[#9A4A0B]",
    cta: "border-[#E7C78C] bg-[#FFFFFF] hover:bg-[#FFFBF2] text-[#9A4A0B]",
    closeBtn: "text-[#9A4A0B] hover:bg-[#9A4A0B]/10",
  },
  warning: {
    container: "bg-[#FFFBF2] border-b border-[#EFE0C4]",
    title: "text-[#111C16]",
    body: "text-[#52432A]",
    icon: "text-[#B45309]",
    cta: "border-[#EFE0C4] bg-[#FFFFFF] hover:bg-[#FFF5E0] text-[#9A4A0B]",
    closeBtn: "text-[#B45309] hover:bg-[#B45309]/10",
  },
  success: {
    container: "bg-[#EBF4EF] border-b border-[#C6DFD2]",
    title: "text-[#111C16]",
    body: "text-[#1F3A2C]",
    icon: "text-[#0F7B4F]",
    cta: "border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#F5FAF7] text-[#0F7B4F]",
    closeBtn: "text-[#0F7B4F] hover:bg-[#0F7B4F]/10",
  },
  info: {
    container: "bg-[#F6F8F7] border-b border-[#D7E1DC]",
    title: "text-[#111C16]",
    body: "text-[#526058]",
    icon: "text-[#0F7B4F]",
    cta: "border-[#D7E1DC] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F]",
    closeBtn: "text-[#526058] hover:bg-[#111C16]/5",
  },
};

function readDismissedIds(): Set<number> {
  if (typeof window === "undefined") {
    return new Set();
  }
  try {
    const raw = window.localStorage.getItem(DISMISSED_STORAGE_KEY);
    if (!raw) {
      return new Set();
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return new Set();
    }
    const ids = parsed
      .map((val) => Number(val))
      .filter((val) => Number.isInteger(val) && val > 0);
    return new Set(ids);
  } catch {
    return new Set();
  }
}

function writeDismissedIds(ids: Set<number>): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.localStorage.setItem(DISMISSED_STORAGE_KEY, JSON.stringify([...ids]));
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

function resolveSafeCtaHref(rawUrl: string | null | undefined): SafeCtaTarget | null {
  if (!rawUrl) {
    return null;
  }
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return null;
  }
  if (trimmed.startsWith("/") && !trimmed.startsWith("//")) {
    return { kind: "internal", href: trimmed };
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:") {
      return { kind: "external", href: parsed.toString() };
    }
  } catch {
    return null;
  }
  return null;
}

function SeverityIcon({ severity, className }: { severity: string; className: string }) {
  const norm = (severity || "").toLowerCase();
  if (norm === "maintenance") {
    return <Wrench className={className} strokeWidth={1.8} aria-hidden="true" />;
  }
  if (norm === "warning") {
    return <AlertTriangle className={className} strokeWidth={1.8} aria-hidden="true" />;
  }
  if (norm === "success") {
    return <CheckCircle2 className={className} strokeWidth={1.8} aria-hidden="true" />;
  }
  return <Info className={className} strokeWidth={1.8} aria-hidden="true" />;
}

export function SystemAnnouncementBanner() {
  const auth = useOptionalAuth();
  const [dismissedIds, setDismissedIds] = useState<Set<number>>(() => readDismissedIds());

  const announcementsQuery = useQuery<SystemAnnouncementOut[]>({
    queryKey: [
      "system-announcements-active",
      auth?.user?.id ?? "anon",
      auth?.subscription?.plan_code ?? "none",
      auth?.subscription?.status ?? "none",
    ],
    queryFn: () =>
      apiRequest<SystemAnnouncementOut[]>("/api/v1/system/announcements/active", {
        method: "GET",
      }),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });

  const visibleAnnouncements = useMemo(() => {
    const items = announcementsQuery.data;
    if (!Array.isArray(items) || items.length === 0) {
      return [];
    }
    return items.filter((item) => !(item.is_dismissible && dismissedIds.has(item.id)));
  }, [announcementsQuery.data, dismissedIds]);

  const handleDismiss = (announcementId: number) => {
    setDismissedIds((prev) => {
      const next = new Set(prev);
      next.add(announcementId);
      writeDismissedIds(next);
      return next;
    });
  };

  if (announcementsQuery.isError || visibleAnnouncements.length === 0) {
    return null;
  }

  return (
    <div role="region" aria-label="Thông báo hệ thống" className="w-full">
      {visibleAnnouncements.map((item) => {
        const normSeverity = (item.severity || "info").toLowerCase();
        const style = SEVERITY_STYLES[normSeverity] ?? SEVERITY_STYLES.info;
        const ctaTarget = resolveSafeCtaHref(item.cta_url);
        const ctaText = item.cta_label?.trim() || (ctaTarget ? "Xem chi tiết" : "");

        return (
          <div key={item.id} className={style.container}>
            <div className="max-w-[1200px] mx-auto px-4 lg:px-6 py-2.5 flex items-start sm:items-center justify-between gap-3">
              <div className="flex items-start sm:items-center gap-2.5 min-w-0 flex-1">
                <SeverityIcon
                  severity={normSeverity}
                  className={`w-4 h-4 shrink-0 mt-0.5 sm:mt-0 ${style.icon}`}
                />
                <div className="min-w-0 flex-1 text-xs sm:text-[13px] leading-relaxed">
                  {item.title && (
                    <span className={`font-semibold mr-1.5 ${style.title}`}>{item.title}:</span>
                  )}
                  <span className={style.body}>{item.message}</span>
                </div>
              </div>

              {(ctaTarget || item.is_dismissible) && (
                <div className="flex items-center gap-2 shrink-0">
                  {ctaTarget && ctaTarget.kind === "internal" && (
                    <Link
                      to={ctaTarget.href}
                      className={`min-h-[30px] px-2.5 rounded-[7px] border text-xs font-semibold inline-flex items-center gap-1 whitespace-nowrap transition-colors ${style.cta}`}
                    >
                      <span>{ctaText}</span>
                    </Link>
                  )}
                  {ctaTarget && ctaTarget.kind === "external" && (
                    <a
                      href={ctaTarget.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={`min-h-[30px] px-2.5 rounded-[7px] border text-xs font-semibold inline-flex items-center gap-1 whitespace-nowrap transition-colors ${style.cta}`}
                    >
                      <span>{ctaText}</span>
                      <ArrowUpRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                    </a>
                  )}
                  {item.is_dismissible && (
                    <button
                      type="button"
                      onClick={() => handleDismiss(item.id)}
                      aria-label={`Đóng thông báo ${item.title || ""}`.trim()}
                      className={`w-7 h-7 rounded-[7px] inline-flex items-center justify-center transition-colors cursor-pointer ${style.closeBtn}`}
                    >
                      <X className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
