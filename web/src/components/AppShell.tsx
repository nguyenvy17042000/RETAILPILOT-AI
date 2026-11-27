import { useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  CreditCard,
  FileSpreadsheet,
  LifeBuoy,
  Link2,
  LogOut,
  Package,
  RefreshCw,
  Settings,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Sparkles,
  Store,
  TrendingUp,
  User,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { ApiError, apiRequest, formatPosSourceLabel, type PosSyncRunResponse } from "../lib/api";
import { useAuth } from "../lib/auth";
import { computeDataFreshness } from "../lib/dataFreshness";
import { useNotify } from "../lib/notifications";
import { useWorkspace } from "../lib/workspace";
import { CopilotDrawer } from "./CopilotDrawer";
import { DemoModeBanner } from "./DemoModeBanner";
import { NotificationBell } from "./NotificationBell";
import { PaywallModal } from "./PaywallModal";
import { SystemAnnouncementBanner } from "./SystemAnnouncementBanner";

const PRIMARY_NAV_ITEMS = [
  { label: "Dự báo", to: "/app", icon: TrendingUp, end: true },
  { label: "Nhập hàng", to: "/app/orders", icon: ShoppingCart, end: false },
  { label: "Hàng hóa", to: "/app/products", icon: Package, end: false },
] as const;

const MOBILE_NAV_ITEMS = PRIMARY_NAV_ITEMS;

const SYNC_INVALIDATE_KEYS = [
  ["dashboard-summary"],
  ["inventory"],
  ["forecast"],
  ["orders-optimize"],
  ["orders-list"],
  ["dataset-history"],
  ["pos-sync-config"],
] as const;

function formatSyncTimestamp(isoString: string | null | undefined): {
  shortLabel: string;
  fullLabel: string;
  isStaleDay: boolean;
} | null {
  if (!isoString) {
    return null;
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  const tz = "Asia/Ho_Chi_Minh";
  const fmtParts = (d: Date, opts: Intl.DateTimeFormatOptions) => {
    try {
      return new Intl.DateTimeFormat("vi-VN", { ...opts, timeZone: tz }).format(d);
    } catch {
      return new Intl.DateTimeFormat("vi-VN", opts).format(d);
    }
  };
  const hhmm = fmtParts(parsed, { hour: "2-digit", minute: "2-digit", hour12: false });
  const syncDay = fmtParts(parsed, { day: "2-digit", month: "2-digit", year: "numeric" });
  const todayDay = fmtParts(new Date(), { day: "2-digit", month: "2-digit", year: "numeric" });
  const ddmm = fmtParts(parsed, { day: "2-digit", month: "2-digit" });
  const isStaleDay = syncDay !== todayDay;

  return {
    shortLabel: isStaleDay ? `${ddmm} ${hhmm}` : hhmm,
    fullLabel: isStaleDay ? `${hhmm} ngày ${ddmm}` : `${hhmm} hôm nay`,
    isStaleDay,
  };
}

export interface AppShellProps {
  children?: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const { user, store, subscription, isExpired, isPendingActivation, isPublicSandbox, logout, refreshMe } =
    useAuth();
  const { copilotOpen, setCopilotOpen } = useWorkspace();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const [paywallOpen, setPaywallOpen] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [openAccountMenu, setOpenAccountMenu] = useState<"desktop" | "mobile" | null>(null);
  const desktopAccountMenuRef = useRef<HTMLDivElement>(null);
  const mobileAccountMenuRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const location = useLocation();
  const isAssistantPath =
    location.pathname.startsWith("/app/assistant") || location.pathname.startsWith("/app/copilot");
  const isOrdersPath = location.pathname.startsWith("/app/orders");
  const isSettingsPath = location.pathname.startsWith("/app/settings");
  const activeAccountSection = (() => {
    if (!isSettingsPath) {
      return null;
    }
    const raw = new URLSearchParams(location.search).get("section")?.trim().toLowerCase();
    if (
      raw === "profile" ||
      raw === "account" ||
      raw === "security" ||
      raw === "sessions" ||
      raw === "danger"
    ) {
      return "account";
    }
    if (
      raw === "store" ||
      raw === "notifications" ||
      raw === "kiotviet" ||
      raw === "quality" ||
      raw === "billing" ||
      raw === "ai" ||
      raw === "support"
    ) {
      return raw === "quality" ? "kiotviet" : raw;
    }
    if (raw === "settings") {
      return "ai";
    }
    return "kiotviet";
  })();

  const isStaff = (user?.role || "owner").toLowerCase() === "staff";
  const isDemoMode = Boolean(store?.is_demo_mode);
  const posSummary = store?.pos_sync_summary ?? null;
  const isKiotVietConnected = Boolean(posSummary?.connected);
  const hasManualDataset = Boolean(store?.active_upload_id) && !isDemoMode && !isKiotVietConnected;
  const manualSourceLabel = formatPosSourceLabel(store?.pos_source, false);
  const freshness = computeDataFreshness(store);
  const isSyncError = (posSummary?.last_sync_status || "").toLowerCase() === "failed";
  const syncMeta = formatSyncTimestamp(posSummary?.last_synced_at);

  useEffect(() => {
    setOpenAccountMenu(null);
  }, [location.pathname, location.search]);

  useEffect(() => {
    if (!openAccountMenu) {
      return;
    }
    const handleOutsideClick = (event: MouseEvent) => {
      const target = event.target as Node;
      const insideDesktop = desktopAccountMenuRef.current?.contains(target) ?? false;
      const insideMobile = mobileAccountMenuRef.current?.contains(target) ?? false;
      if (!insideDesktop && !insideMobile) {
        setOpenAccountMenu(null);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpenAccountMenu(null);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [openAccountMenu]);

  const kiotVietTooltip = (() => {
    if (!posSummary?.connected) {
      return "Kết nối trực tiếp gian hàng KiotViet";
    }
    const parts = [
      posSummary.retailer_name ? `KiotViet: ${posSummary.retailer_name}` : "KiotViet",
      posSummary.branch_name || null,
      isSyncError
        ? "Lần đồng bộ gần nhất bị lỗi"
        : syncMeta
          ? `Đã cập nhật lúc ${syncMeta.fullLabel}`
          : "Chưa có lịch sử đồng bộ",
    ].filter(Boolean);
    return isStaff ? parts.join(" · ") : `${parts.join(" · ")} — Bấm để đồng bộ ngay`;
  })();

  const handleLogout = async () => {
    setOpenAccountMenu(null);
    await logout();
    navigate("/login", { replace: true });
  };

  const handleQuickSync = async () => {
    if (syncing || isStaff) {
      return;
    }
    setSyncing(true);
    try {
      const res = await apiRequest<PosSyncRunResponse>("/api/v1/pos-sync/run", {
        method: "POST",
      });
      await refreshMe();
      await Promise.all(
        SYNC_INVALIDATE_KEYS.map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );
      notify.success(
        "Đã đồng bộ dữ liệu KiotViet",
        res.message || "Đã cập nhật tồn kho & hóa đơn mới nhất từ KiotViet.",
        { dedupeKey: "quick-sync" }
      );
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : "Chưa thể đồng bộ KiotViet lúc này. Vui lòng thử lại.";
      notify.error("Chưa đồng bộ được KiotViet", message, { dedupeKey: "quick-sync" });
    } finally {
      setSyncing(false);
    }
  };

  const isVipPlan = subscription?.plan_code === "vip" && subscription?.status === "active";

  const trialPillLabel = (() => {
    if (!subscription) {
      return null;
    }
    if (isExpired) {
      return "Hết hạn dùng thử";
    }
    if (isPendingActivation) {
      return "Chờ kết nối · 14 ngày dùng thử";
    }
    if (isVipPlan) {
      return "Gói VIP";
    }
    if (subscription.status === "trialing") {
      return `Dùng thử còn ${subscription.days_remaining} ngày`;
    }
    return "Gói đang hoạt động";
  })();

  const trialPillStyle = isExpired
    ? "bg-[#FEF2F2] text-[#C0362C] border-[#FECACA]"
    : isPendingActivation
      ? "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]"
      : isVipPlan
        ? "bg-[#FFFBF2] text-[#9A4A0B] border-[#E7C78C] font-semibold"
        : subscription?.status === "trialing"
          ? "bg-[#FFFBF2] text-[#9A4A0B] border-[#EFE0C4]"
          : "bg-[#EBF4EF] text-[#0F7B4F] border-[#D4E6DC]";

  const syncPillTone = isSyncError
    ? "border-[#FECACA] bg-[#FEF2F2] hover:bg-[#FDE2E2] text-[#C0362C]"
    : "border-[#D4E6DC] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F]";

  const syncDotColor = isSyncError ? "bg-[#C0362C]" : "bg-[#0F7B4F]";

  const isLifetimeVip = Boolean(isVipPlan && subscription?.is_lifetime);

  const accountMenuItems = [
    {
      section: "kiotviet" as const,
      label: "Dữ liệu cửa hàng",
      to: "/app/settings?section=kiotviet",
      icon: Link2,
    },
    {
      section: "store" as const,
      label: "Cửa hàng",
      to: "/app/settings?section=store",
      icon: Settings,
    },
    {
      section: "notifications" as const,
      label: "Thông báo",
      to: "/app/settings?section=notifications",
      icon: Bell,
    },
    {
      section: "ai" as const,
      label: "Trợ lý AI",
      to: "/app/settings?section=ai",
      icon: ShieldCheck,
    },
    {
      section: "account" as const,
      label: "Tài khoản & bảo mật",
      to: "/app/settings?section=account",
      icon: User,
    },
    {
      section: "billing" as const,
      label: "Gói dịch vụ",
      to: "/app/settings?section=billing",
      icon: CreditCard,
    },
    {
      section: "support" as const,
      label: "Trợ giúp",
      to: "/app/settings?section=support",
      icon: LifeBuoy,
    },
  ];

  const renderAccountMenu = () => (
    <div
      role="menu"
      aria-label="Menu cửa hàng và tài khoản"
      className="rp-modal-in absolute right-0 mt-2 w-[276px] rounded-[12px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_14px_34px_rgba(17,28,22,0.12)] overflow-hidden z-40"
    >
      <div className="px-4 py-3 border-b border-[#E3E7E4] flex items-center gap-2.5">
        <span className="w-8 h-8 rounded-[8px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
          <Store className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-[#111C16] truncate">
            {store?.name || "Cửa hàng của bạn"}
          </p>
          <p className="text-xs text-[#526058] truncate">
            {posSummary?.branch_name || user?.full_name || "Chủ tiệm"}
          </p>
        </div>
      </div>

      <div className="px-4 py-2.5 border-b border-[#E3E7E4] bg-[#F6F7F6]/70 space-y-2">
        {store && (
          <div className="flex items-center gap-1.5 text-xs">
            <CheckCircle2
              className={`w-3.5 h-3.5 shrink-0 ${
                isKiotVietConnected
                  ? isSyncError
                    ? "text-[#C0362C]"
                    : "text-[#0F7B4F]"
                  : hasManualDataset
                    ? "text-[#0F7B4F]"
                    : "text-[#6E7B73]"
              }`}
              strokeWidth={1.9}
              aria-hidden="true"
            />
            <span
              className={`font-medium truncate ${
                isKiotVietConnected
                  ? isSyncError
                    ? "text-[#C0362C]"
                    : "text-[#0F7B4F]"
                  : hasManualDataset
                    ? "text-[#0F7B4F]"
                    : "text-[#526058]"
              }`}
            >
              {isKiotVietConnected
                ? isSyncError
                  ? "KiotViet gặp lỗi đồng bộ"
                  : "Đã kết nối KiotViet"
                : hasManualDataset
                  ? `Nguồn: ${manualSourceLabel}`
                  : "Chưa có dữ liệu cửa hàng"}
            </span>
          </div>
        )}

        {trialPillLabel && (
          <div className="flex items-center justify-between gap-2">
            <span
              className={`px-2 py-0.5 rounded-[6px] border text-[11px] font-semibold tnum ${trialPillStyle}`}
            >
              {trialPillLabel}
            </span>
            {!isLifetimeVip && (
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpenAccountMenu(null);
                  setPaywallOpen(true);
                }}
                className="text-xs font-semibold text-[#0F7B4F] hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                <CreditCard className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                <span>Nâng cấp</span>
              </button>
            )}
          </div>
        )}
      </div>

      <div className="p-1.5 space-y-0.5">
        {isPublicSandbox ? (
          <>
            <p className="px-3 py-1.5 text-xs text-[#526058] leading-relaxed">
              Bạn đang xem thử cửa hàng mẫu (chế độ chỉ xem). Tạo tài khoản miễn phí để dùng dữ liệu
              cửa hàng của bạn.
            </p>
            <Link
              to="/register"
              role="menuitem"
              onClick={() => setOpenAccountMenu(null)}
              className="w-full min-h-[38px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] font-semibold text-sm flex items-center justify-center transition-colors"
            >
              Dùng thử miễn phí 14 ngày
            </Link>
            <Link
              to="/login"
              role="menuitem"
              onClick={() => setOpenAccountMenu(null)}
              className="w-full min-h-[36px] px-3 rounded-[8px] hover:bg-[#F6F7F6] text-[#111C16] font-medium text-sm flex items-center gap-2.5 transition-colors"
            >
              <User className="w-4 h-4 shrink-0 text-[#526058]" strokeWidth={1.6} aria-hidden="true" />
              <span>Đăng nhập tài khoản có sẵn</span>
            </Link>
          </>
        ) : (
          accountMenuItems.map(({ section, label, to, icon: Icon }) => {
            const isSectionActive = activeAccountSection === section;
            return (
              <Link
                key={section}
                to={to}
                role="menuitem"
                onClick={() => setOpenAccountMenu(null)}
                className={`w-full min-h-[36px] px-3 rounded-[8px] text-sm flex items-center gap-2.5 transition-colors ${
                  isSectionActive
                    ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                    : "hover:bg-[#F6F7F6] text-[#111C16] font-normal"
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    isSectionActive ? "text-[#0F7B4F]" : "text-[#526058]"
                  }`}
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
                <span>{label}</span>
              </Link>
            );
          })
        )}

        <Link
          to="/help"
          role="menuitem"
          onClick={() => setOpenAccountMenu(null)}
          className="w-full min-h-[36px] px-3 rounded-[8px] hover:bg-[#F6F7F6] text-[#111C16] font-normal text-sm flex items-center gap-2.5 transition-colors"
        >
          <BookOpen className="w-4 h-4 shrink-0 text-[#526058]" strokeWidth={1.6} aria-hidden="true" />
          <span>Trung tâm trợ giúp</span>
        </Link>

        <div className="my-1 border-t border-[#E3E7E4]" role="separator" />

        <button
          type="button"
          role="menuitem"
          onClick={() => {
            if (isPublicSandbox) {
              setOpenAccountMenu(null);
              void logout().then(() => navigate("/", { replace: true }));
            } else {
              void handleLogout();
            }
          }}
          className="w-full min-h-[36px] px-3 rounded-[8px] hover:bg-[#FEF2F2] text-sm font-medium text-[#C0362C] flex items-center gap-2.5 transition-colors cursor-pointer"
        >
          <LogOut className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
          <span>{isPublicSandbox ? "Thoát chế độ xem thử" : "Đăng xuất"}</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col overflow-x-clip">
      {/* Streamlined Desktop Top Bar (>= 1024px) */}
      <header className="hidden lg:block sticky top-0 z-30 h-14 bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#E3E7E4]">
        <div className="max-w-[1200px] h-full mx-auto px-4 xl:px-6 flex items-center justify-between gap-4">
          <Link
            to="/app"
            className="inline-flex items-center gap-2.5 min-h-[40px] shrink-0 whitespace-nowrap"
          >
            <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
              <ShoppingBag className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            </span>
            <span className="text-[15px] font-semibold tracking-[-0.01em] text-[#111C16]">
              RetailPilot AI
            </span>
          </Link>

          <nav aria-label="Điều hướng chính" className="flex items-center gap-1">
            {PRIMARY_NAV_ITEMS.map(({ label, to, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `min-h-[36px] px-3.5 rounded-[8px] inline-flex items-center gap-2 text-sm whitespace-nowrap shrink-0 transition-colors duration-150 ${
                    isActive
                      ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                      : "text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] font-medium"
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>

          {/* Compact Right Utilities: Data Source Status + Notification Bell + Store Account Menu */}
          <div className="flex items-center gap-2 shrink-0">
            {store && isKiotVietConnected ? (
              isStaff ? (
                <span
                  title={kiotVietTooltip}
                  className={`min-h-[36px] px-3 rounded-[8px] border text-xs font-medium tnum whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 ${
                    isSyncError
                      ? "border-[#FECACA] bg-[#FEF2F2] text-[#C0362C]"
                      : "border-[#D4E6DC] bg-[#EBF4EF] text-[#0F7B4F]"
                  }`}
                >
                  <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${syncDotColor}`} aria-hidden="true" />
                  <RefreshCw className="w-3.5 h-3.5 shrink-0" strokeWidth={1.6} aria-hidden="true" />
                  <span>
                    {isSyncError
                      ? "Lỗi KiotViet"
                      : syncMeta
                        ? `KiotViet · ${syncMeta.shortLabel}`
                        : "KiotViet đã kết nối"}
                  </span>
                </span>
              ) : (
                <button
                  type="button"
                  disabled={syncing}
                  aria-busy={syncing}
                  title={kiotVietTooltip}
                  onClick={() => void handleQuickSync()}
                  className={`min-h-[36px] px-3 rounded-[8px] border disabled:opacity-65 text-xs font-semibold tnum whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 transition-colors duration-150 cursor-pointer ${syncPillTone}`}
                >
                  {!syncing && (
                    <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${syncDotColor}`} aria-hidden="true" />
                  )}
                  <RefreshCw
                    className={`w-3.5 h-3.5 shrink-0 ${syncing ? "animate-spin" : ""}`}
                    strokeWidth={1.8}
                    aria-hidden="true"
                  />
                  <span>
                    {syncing
                      ? "Đang đồng bộ..."
                      : isSyncError
                        ? "Lỗi KiotViet · Thử lại"
                        : syncMeta
                          ? `KiotViet · ${syncMeta.shortLabel}`
                          : "Đồng bộ KiotViet"}
                  </span>
                </button>
              )
            ) : store && hasManualDataset ? (
              isStaff ? (
                <span className="min-h-[36px] px-3 rounded-[8px] border border-[#D4E6DC] bg-[#EBF4EF] text-[#0F7B4F] text-xs font-medium whitespace-nowrap shrink-0 inline-flex items-center gap-1.5">
                  <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>{manualSourceLabel}</span>
                </span>
              ) : (
                <Link
                  to="/app/connect?tab=upload"
                  title={`${freshness.sourceLabel} · ${freshness.ageLabel} — Bấm để cập nhật dữ liệu`}
                  className={`min-h-[36px] px-3 rounded-[8px] border text-xs font-semibold whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 transition-colors duration-150 ${
                    freshness.isStaleAlert
                      ? "border-[#EFE0C4] bg-[#FFFBF2] hover:bg-[#FEF6E6] text-[#9A4A0B]"
                      : "border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F]"
                  }`}
                >
                  {freshness.isStaleAlert && (
                    <span className="w-1.5 h-1.5 rounded-full bg-[#B45309] shrink-0" aria-hidden="true" />
                  )}
                  <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>{manualSourceLabel} · Cập nhật</span>
                </Link>
              )
            ) : store && !isDemoMode ? (
              isStaff ? (
                <span className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#F6F7F6] text-[#526058] text-xs font-medium whitespace-nowrap shrink-0 inline-flex items-center">
                  Chưa có dữ liệu
                </span>
              ) : (
                <Link
                  to="/app/connect"
                  className="min-h-[36px] px-3 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs font-semibold whitespace-nowrap shrink-0 inline-flex items-center transition-colors duration-150"
                >
                  Thêm dữ liệu →
                </Link>
              )
            ) : null}

            <NotificationBell />

            {/* Consolidated Store & Account Dropdown */}
            <div ref={desktopAccountMenuRef} className="relative">
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={openAccountMenu === "desktop"}
                onClick={() =>
                  setOpenAccountMenu((prev) => (prev === "desktop" ? null : "desktop"))
                }
                className={`min-h-[36px] pl-3 pr-2.5 rounded-[8px] border text-xs inline-flex items-center gap-1.5 transition-colors duration-150 cursor-pointer max-w-[260px] ${
                  isSettingsPath || openAccountMenu === "desktop"
                    ? "border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                    : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16] font-medium"
                }`}
              >
                <Store
                  className={`w-3.5 h-3.5 shrink-0 ${
                    isSettingsPath || openAccountMenu === "desktop"
                      ? "text-[#0F7B4F]"
                      : "text-[#526058]"
                  }`}
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
                <span className="truncate">{store?.name || "Cửa hàng"}</span>
                {isExpired && (
                  <span className="px-1.5 py-0.5 rounded-[5px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] text-[11px] font-semibold leading-none shrink-0">
                    Hết hạn
                  </span>
                )}
                <ChevronDown
                  className={`w-3.5 h-3.5 shrink-0 transition-transform duration-150 ${
                    isSettingsPath || openAccountMenu === "desktop"
                      ? "text-[#0F7B4F]"
                      : "text-[#526058]"
                  } ${openAccountMenu === "desktop" ? "rotate-180" : ""}`}
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
              </button>

              {openAccountMenu === "desktop" && renderAccountMenu()}
            </div>
          </div>
        </div>
      </header>

      {/* Mobile compact top bar (< 1024px) */}
      <header className="lg:hidden sticky top-0 z-30 h-14 bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#E3E7E4] px-3 sm:px-4 flex items-center justify-between gap-2">
        <Link to="/app" className="inline-flex items-center gap-2 min-h-[40px] min-w-0 flex-1">
          <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
            <ShoppingBag className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
          </span>
          <span className="text-sm font-semibold text-[#111C16] truncate">
            {store?.name || "RetailPilot AI"}
          </span>
        </Link>

        <div className="flex items-center gap-1.5 shrink-0">
          {store && isKiotVietConnected ? (
            isStaff ? (
              <span
                title={kiotVietTooltip}
                className={`min-h-[34px] px-2 rounded-[8px] border text-[11px] font-medium tnum inline-flex items-center gap-1 ${
                  isSyncError
                    ? "border-[#FECACA] bg-[#FEF2F2] text-[#C0362C]"
                    : "border-[#D4E6DC] bg-[#EBF4EF] text-[#0F7B4F]"
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${syncDotColor}`} aria-hidden="true" />
                <span>{isSyncError ? "Lỗi" : syncMeta?.shortLabel || "KiotViet"}</span>
              </span>
            ) : (
              <button
                type="button"
                disabled={syncing}
                aria-busy={syncing}
                aria-label="Đồng bộ nhanh KiotViet"
                title={kiotVietTooltip}
                onClick={() => void handleQuickSync()}
                className={`min-h-[34px] px-2 rounded-[8px] border disabled:opacity-65 text-[11px] font-semibold tnum inline-flex items-center gap-1 cursor-pointer ${syncPillTone}`}
              >
                <RefreshCw
                  className={`w-3.5 h-3.5 shrink-0 ${syncing ? "animate-spin" : ""}`}
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
                <span>{isSyncError ? "Lỗi" : syncMeta?.shortLabel || "Đồng bộ"}</span>
              </button>
            )
          ) : store && hasManualDataset ? (
            isStaff ? (
              <span className="min-h-[34px] px-2 rounded-[8px] border border-[#D4E6DC] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-medium inline-flex items-center gap-1">
                <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Excel/CSV</span>
              </span>
            ) : (
              <Link
                to="/app/connect?tab=upload"
                aria-label="Cập nhật tệp dữ liệu Excel hoặc CSV"
                className="min-h-[34px] px-2 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold whitespace-nowrap inline-flex items-center gap-1"
              >
                <FileSpreadsheet className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Cập nhật tệp</span>
              </Link>
            )
          ) : store && !isStaff && !isDemoMode ? (
            <Link
              to="/app/connect"
              aria-label="Thêm dữ liệu cửa hàng"
              className="min-h-[34px] px-2 rounded-[8px] border border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold whitespace-nowrap inline-flex items-center"
            >
              Thêm dữ liệu →
            </Link>
          ) : null}
          {isExpired && (
            <button
              type="button"
              title="Gói dịch vụ đã hết hạn"
              onClick={() => setPaywallOpen(true)}
              className="min-h-[34px] px-2 rounded-[8px] border bg-[#FEF2F2] text-[#C0362C] border-[#FECACA] text-[11px] font-semibold whitespace-nowrap cursor-pointer"
            >
              Hết hạn
            </button>
          )}
          <NotificationBell compact />
          <div ref={mobileAccountMenuRef} className="relative">
            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={openAccountMenu === "mobile"}
              aria-label="Mở menu tài khoản"
              onClick={() =>
                setOpenAccountMenu((prev) => (prev === "mobile" ? null : "mobile"))
              }
              className={`min-h-[34px] px-2 rounded-[8px] border inline-flex items-center gap-1 transition-colors cursor-pointer ${
                isSettingsPath || openAccountMenu === "mobile"
                  ? "border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F]"
                  : "border-[#E3E7E4] bg-[#FFFFFF] text-[#526058]"
              }`}
            >
              <User className="w-4 h-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
              <ChevronDown
                className={`w-3.5 h-3.5 shrink-0 transition-transform duration-150 ${
                  openAccountMenu === "mobile" ? "rotate-180" : ""
                }`}
                strokeWidth={1.7}
                aria-hidden="true"
              />
            </button>

            {openAccountMenu === "mobile" && renderAccountMenu()}
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col">
        <SystemAnnouncementBanner />
        <DemoModeBanner />
        <main
          className={
            isAssistantPath
              ? "flex-1 w-full pb-14 lg:pb-0"
              : "flex-1 max-w-[1140px] w-full mx-auto px-4 lg:px-6 py-6 pb-36 lg:pb-16"
          }
        >
          {children ?? <Outlet />}
        </main>
      </div>

      {/* Mobile Fixed 3-Tab Bottom Bar (< 1024px) */}
      <nav
        aria-label="Điều hướng dưới cùng"
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 bg-[#FFFFFF] border-t border-[#E3E7E4]"
      >
        <div className="grid grid-cols-3">
          {MOBILE_NAV_ITEMS.map(({ label, to, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `min-h-[56px] py-2 px-1 flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors duration-150 ${
                  isActive ? "text-[#0F7B4F] font-semibold" : "text-[#526058]"
                }`
              }
            >
              <Icon className="w-5 h-5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
              <span className="truncate max-w-full">{label}</span>
            </NavLink>
          ))}
        </div>
      </nav>

      {/* Global Contextual AI Assistant Floating Button */}
      {!isAssistantPath && !copilotOpen && (
        <button
          type="button"
          onClick={() => setCopilotOpen(true)}
          aria-label="Hỏi trợ lý AI"
          aria-expanded={copilotOpen}
          aria-controls="copilot-drawer-slot"
          className={`fixed right-4 lg:right-6 z-40 min-h-[44px] px-4 rounded-full bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-[13.5px] font-semibold shadow-[0_10px_28px_rgba(15,123,79,0.28)] inline-flex items-center gap-2 transition-all duration-150 cursor-pointer ${
            isOrdersPath ? "bottom-[142px] lg:bottom-[88px]" : "bottom-[72px] lg:bottom-6"
          }`}
        >
          <Sparkles className="w-4 h-4 shrink-0" strokeWidth={1.9} aria-hidden="true" />
          <span>Hỏi trợ lý AI</span>
        </button>
      )}

      {/* Contextual AI Copilot Drawer mounted across all workspace routes */}
      <CopilotDrawer />

      {/* Persistent Paywall Modal listening to HTTP 402 & manual open */}
      <PaywallModal open={paywallOpen} onClose={() => setPaywallOpen(false)} />
    </div>
  );
}
