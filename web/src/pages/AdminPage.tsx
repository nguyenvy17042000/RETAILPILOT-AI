import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Layers,
  LayoutDashboard,
  LifeBuoy,
  Link2,
  LogOut,
  Menu,
  Receipt,
  ScrollText,
  Settings,
  ShoppingBag,
  Sparkles,
  Store,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { ListRowsSkeleton } from "../components/PageSkeleton";
import { AdminAiUsageTab } from "../components/admin/AdminAiUsageTab";
import { AdminConfigTab } from "../components/admin/AdminConfigTab";
import { AdminKiotVietTab } from "../components/admin/AdminKiotVietTab";
import { AdminLogsTab } from "../components/admin/AdminLogsTab";
import { AdminOverviewTab, type AdminSection } from "../components/admin/AdminOverviewTab";
import { AdminPlansTab } from "../components/admin/AdminPlansTab";
import { AdminStoresTab } from "../components/admin/AdminStoresTab";
import { AdminSupportTab } from "../components/admin/AdminSupportTab";
import { AdminTransactionsTab } from "../components/admin/AdminTransactionsTab";
import { AdminUsersTab } from "../components/admin/AdminUsersTab";
import { ADMIN_KEY_STORAGE, adminFetch } from "../components/admin/adminApi";
import type {
  AdminDashboardAnalyticsOut,
  AdminOverviewOut,
} from "../components/admin/types";
import { ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";

export type { AdminSection };

function parseAdminSection(raw: string | null): AdminSection {
  const norm = (raw || "").trim().toLowerCase();
  if (
    norm === "overview" ||
    norm === "users" ||
    norm === "stores" ||
    norm === "plans" ||
    norm === "payments" ||
    norm === "kiotviet" ||
    norm === "ai" ||
    norm === "support" ||
    norm === "logs" ||
    norm === "config"
  ) {
    return norm;
  }
  if (norm === "transactions") return "payments";
  if (norm === "ops" || norm === "audit") return "logs";
  return "overview";
}

interface SidebarNavItem {
  id: AdminSection;
  label: string;
  icon: LucideIcon;
  badge?: number;
  badgeTone?: "neutral" | "warning" | "danger";
}

export function AdminPage() {
  const { user, loading, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const isSessionAdmin = (user?.role || "").toLowerCase() === "admin";
  const adminKey = "";

  const activeSection = parseAdminSection(searchParams.get("section"));
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    try {
      window.sessionStorage.removeItem(ADMIN_KEY_STORAGE);
    } catch {
      // ignore storage errors
    }
  }, []);

  const overviewQuery = useQuery<AdminOverviewOut, ApiError>({
    queryKey: ["admin-overview", user?.id ?? "session"],
    queryFn: () => adminFetch<AdminOverviewOut>("/api/v1/admin/overview", adminKey),
    enabled: !loading && isSessionAdmin,
    retry: false,
  });

  const data = overviewQuery.data;

  // Shares query cache with AdminOverviewTab (months=6) so sidebar action-queue badges stay live everywhere.
  const analyticsBadgeQuery = useQuery<AdminDashboardAnalyticsOut, ApiError>({
    queryKey: ["admin-dashboard-analytics", adminKey, 6],
    queryFn: () =>
      adminFetch<AdminDashboardAnalyticsOut>(
        "/api/v1/admin/analytics/dashboard?months=6",
        adminKey
      ),
    enabled: !loading && isSessionAdmin && Boolean(data),
    staleTime: 30_000,
    retry: false,
  });

  useEffect(() => {
    if (!mobileNavOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileNavOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen]);

  const handleSelectSection = useCallback(
    (
      section: AdminSection,
      opts?: { kiotvietFilter?: string; supportFilter?: string }
    ) => {
      setActionError(null);
      setMobileNavOpen(false);
      const nextParams = new URLSearchParams();
      nextParams.set("section", section);
      if (section === "kiotviet" && opts?.kiotvietFilter) {
        nextParams.set("status", opts.kiotvietFilter);
      }
      if (section === "support" && opts?.supportFilter) {
        nextParams.set("status", opts.supportFilter);
      }
      setSearchParams(nextParams);
    },
    [setSearchParams]
  );

  const handleLogout = async () => {
    try {
      window.sessionStorage.removeItem(ADMIN_KEY_STORAGE);
    } catch {
      // ignore
    }
    setActionError(null);
    setMobileNavOpen(false);
    queryClient.removeQueries({
      predicate: (q) => String(q.queryKey[0] ?? "").startsWith("admin-"),
    });
    await logout();
    navigate("/login", { replace: true });
  };

  const queue = analyticsBadgeQuery.data?.action_queue;
  const usersCount = analyticsBadgeQuery.data?.total_users ?? data?.total_users ?? 0;
  const paymentsBadge = queue
    ? queue.pending_payment_orders + queue.unreconciled_transactions + queue.open_refund_requests
    : (data?.pending_payment_orders ?? data?.pending_upgrade_requests ?? 0) +
      (data?.open_refund_requests ?? 0);
  const kiotvietErrorBadge = queue?.kiotviet_error_stores ?? data?.kiotviet_error_stores ?? 0;
  const supportOpenBadge = queue?.open_support_tickets ?? data?.open_support_tickets ?? 0;
  const failedEmailsBadge = queue?.failed_emails_24h ?? 0;

  const navItems: SidebarNavItem[] = [
    { id: "overview", label: "Tổng quan", icon: LayoutDashboard },
    {
      id: "users",
      label: "Khách hàng",
      icon: Users,
      badge: usersCount > 0 ? usersCount : undefined,
      badgeTone: "neutral",
    },
    { id: "stores", label: "Cửa hàng", icon: Store },
    { id: "plans", label: "Gói dịch vụ", icon: Layers },
    {
      id: "payments",
      label: "Thanh toán",
      icon: Receipt,
      badge: paymentsBadge > 0 ? paymentsBadge : undefined,
      badgeTone: "warning",
    },
    {
      id: "kiotviet",
      label: "Kết nối KiotViet",
      icon: Link2,
      badge: kiotvietErrorBadge > 0 ? kiotvietErrorBadge : undefined,
      badgeTone: "danger",
    },
    { id: "ai", label: "Sử dụng AI", icon: Sparkles },
    {
      id: "support",
      label: "Hỗ trợ khách hàng",
      icon: LifeBuoy,
      badge: supportOpenBadge > 0 ? supportOpenBadge : undefined,
      badgeTone: "warning",
    },
    {
      id: "logs",
      label: "Nhật ký hệ thống",
      icon: ScrollText,
      badge: failedEmailsBadge > 0 ? failedEmailsBadge : undefined,
      badgeTone: "danger",
    },
    { id: "config", label: "Cấu hình", icon: Settings },
  ];

  const activeNavMeta = navItems.find((item) => item.id === activeSection) ?? navItems[0];

  const renderSidebarLinks = (isMobileDrawer: boolean) => (
    <nav
      aria-label="Điều hướng quản trị hệ thống"
      className="space-y-1"
    >
      {navItems.map((item) => {
        const Icon = item.icon;
        const active = activeSection === item.id;
        const badgeCls = active
          ? "bg-[#FFFFFF]/20 text-[#FFFFFF]"
          : item.badgeTone === "danger"
            ? "bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C]"
            : item.badgeTone === "warning"
              ? "bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309]"
              : "bg-[#F6F7F6] border border-[#E3E7E4] text-[#526058]";

        return (
          <button
            key={`${isMobileDrawer ? "m" : "d"}-${item.id}`}
            type="button"
            aria-current={active ? "page" : undefined}
            onClick={() => handleSelectSection(item.id)}
            className={`w-full min-h-[40px] px-3 rounded-[9px] text-[13px] flex items-center justify-between gap-2 transition-colors cursor-pointer ${
              active
                ? "bg-[#0F7B4F] text-[#FFFFFF] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
                : "text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] font-medium"
            }`}
          >
            <span className="inline-flex items-center gap-2.5 min-w-0">
              <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
              <span className="truncate">{item.label}</span>
            </span>
            {item.badge !== undefined && item.badge > 0 && (
              <span
                className={`px-1.5 py-0.5 rounded-full text-[11px] font-semibold tnum shrink-0 ${badgeCls}`}
              >
                {item.badge}
              </span>
            )}
          </button>
        );
      })}
    </nav>
  );

  if (loading) {
    return (
      <div className="min-h-screen bg-[#F6F7F6] flex items-center justify-center p-6">
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] px-5 py-4 text-sm font-medium text-[#526058]">
          Đang tải...
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/" replace />;
  }

  if (!isSessionAdmin) {
    return <Navigate to="/app" replace />;
  }

  const isAuthExpired =
    overviewQuery.error?.status === 401 || overviewQuery.error?.status === 403;

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col">
      <header className="h-14 bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#E3E7E4] sticky top-0 z-30">
        <div className="max-w-[1380px] h-full mx-auto px-4 lg:px-6 flex items-center justify-between gap-3">
          <div className="inline-flex items-center gap-2.5 min-w-0">
            {data && !overviewQuery.isError && (
              <button
                type="button"
                onClick={() => setMobileNavOpen((prev) => !prev)}
                aria-label={mobileNavOpen ? "Đóng menu quản trị" : "Mở menu quản trị"}
                aria-expanded={mobileNavOpen}
                className="lg:hidden w-9 h-9 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-[#111C16] inline-flex items-center justify-center cursor-pointer shrink-0"
              >
                {mobileNavOpen ? (
                  <X className="w-4 h-4" strokeWidth={1.8} />
                ) : (
                  <Menu className="w-4 h-4" strokeWidth={1.8} />
                )}
              </button>
            )}
            <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center shrink-0">
              <ShoppingBag className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            </span>
            <span className="text-[15px] font-semibold tracking-[-0.01em] text-[#111C16] whitespace-nowrap">
              RetailPilot AI
            </span>
            <span className="hidden sm:inline text-xs font-medium text-[#6E7B73] border-l border-[#E3E7E4] pl-2.5 whitespace-nowrap">
              Quản trị hệ thống
            </span>
          </div>

          <div className="flex items-center gap-3">
            {user && (
              <span className="hidden sm:inline text-xs font-medium text-[#526058] truncate max-w-[260px]">
                {user.full_name} ({user.identifier})
              </span>
            )}
            <button
              type="button"
              onClick={() => void handleLogout()}
              className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] text-xs font-medium text-[#526058] hover:text-[#C0362C] inline-flex items-center gap-1.5 transition-colors duration-150 cursor-pointer shrink-0"
            >
              <LogOut className="w-3.5 h-3.5" strokeWidth={1.5} aria-hidden="true" />
              <span>Đăng xuất</span>
            </button>
          </div>
        </div>
      </header>

      {overviewQuery.isError ? (
        <main className="flex-1 max-w-[1240px] w-full mx-auto px-4 lg:px-6 py-6">
          <div className="max-w-[460px] mx-auto mt-10 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[14px] p-6 space-y-4">
            <AlertBanner
              tone="error"
              description={
                isAuthExpired
                  ? "Phiên đăng nhập quản trị đã hết hạn hoặc không còn hiệu lực."
                  : overviewQuery.error?.detail ||
                    "Không thể tải dữ liệu quản trị. Vui lòng thử lại."
              }
            />
            <div className="flex justify-end">
              {isAuthExpired ? (
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors duration-150 cursor-pointer"
                >
                  Đăng nhập lại
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => void overviewQuery.refetch()}
                  className="min-h-[40px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold transition-colors duration-150 cursor-pointer"
                >
                  Thử lại
                </button>
              )}
            </div>
          </div>
        </main>
      ) : data ? (
        <div className="flex-1 max-w-[1380px] w-full mx-auto px-4 lg:px-6 py-5 lg:py-6">
          {/* Mobile Section Header + Drawer Trigger */}
          <div className="lg:hidden mb-4 flex items-center justify-between gap-3 bg-[#FFFFFF] border border-[#E3E7E4] rounded-[11px] px-3.5 py-2.5">
            <div className="inline-flex items-center gap-2 min-w-0">
              <activeNavMeta.icon className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.8} />
              <span className="text-sm font-semibold text-[#111C16] truncate">
                {activeNavMeta.label}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="min-h-[32px] px-2.5 rounded-[7px] border border-[#E3E7E4] bg-[#F6F7F6] text-xs font-medium text-[#111C16] inline-flex items-center gap-1.5 cursor-pointer shrink-0"
            >
              <Menu className="w-3.5 h-3.5" />
              <span>Danh mục</span>
            </button>
          </div>

          {/* Mobile Drawer */}
          {mobileNavOpen && (
            <div
              className="lg:hidden fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[1px] flex"
              onClick={(e) => {
                if (e.target === e.currentTarget) setMobileNavOpen(false);
              }}
            >
              <aside
                aria-label="Menu quản trị di động"
                className="w-[272px] max-w-[85vw] h-full bg-[#FFFFFF] border-r border-[#E3E7E4] p-4 flex flex-col gap-4 overflow-y-auto shadow-[0_16px_40px_rgba(17,28,22,0.18)]"
              >
                <div className="flex items-center justify-between border-b border-[#E3E7E4] pb-3">
                  <div>
                    <p className="text-sm font-semibold text-[#111C16]">Quản trị hệ thống</p>
                    <p className="text-[11px] text-[#6E7B73]">10 phân hệ vận hành</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setMobileNavOpen(false)}
                    aria-label="Đóng menu quản trị"
                    className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
                {renderSidebarLinks(true)}
              </aside>
            </div>
          )}

          {/* Desktop 248px Sticky Left Sidebar + Content */}
          <div className="grid grid-cols-1 lg:grid-cols-[248px_minmax(0,1fr)] gap-6 items-start">
            <aside
              aria-label="Thanh điều hướng quản trị"
              className="hidden lg:block sticky top-[76px] max-h-[calc(100vh-92px)] overflow-y-auto bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-3 space-y-3"
            >
              <div className="px-2.5 pt-1 pb-2 border-b border-[#E3E7E4]">
                <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6E7B73]">
                  Điều hành nền tảng
                </p>
                <p className="text-xs text-[#526058] mt-0.5 tnum">
                  {data.total_stores.toLocaleString("vi-VN")} cửa hàng ·{" "}
                  {(data.total_users ?? 0).toLocaleString("vi-VN")} tài khoản
                </p>
              </div>
              {renderSidebarLinks(false)}
            </aside>

            <main className="min-w-0 space-y-5">
              {actionError && (
                <AlertBanner
                  tone="error"
                  description={actionError}
                  closable
                  onClose={() => setActionError(null)}
                />
              )}

              {activeSection === "overview" && (
                <AdminOverviewTab
                  adminKey={adminKey}
                  onSelectSection={handleSelectSection}
                  onActionError={setActionError}
                />
              )}

              {activeSection === "users" && (
                <AdminUsersTab
                  adminKey={adminKey}
                  currentAdminUserId={isSessionAdmin && user ? user.id : null}
                  stores={data.stores}
                  onActionError={setActionError}
                />
              )}

              {activeSection === "stores" && (
                <AdminStoresTab
                  data={data}
                  adminKey={adminKey}
                  onRefresh={() => void overviewQuery.refetch()}
                  onActionError={setActionError}
                />
              )}

              {activeSection === "plans" && (
                <AdminPlansTab adminKey={adminKey} onActionError={setActionError} />
              )}

              {activeSection === "payments" && <AdminTransactionsTab adminKey={adminKey} />}

              {activeSection === "kiotviet" && (
                <AdminKiotVietTab adminKey={adminKey} onActionError={setActionError} />
              )}

              {activeSection === "ai" && (
                <AdminAiUsageTab adminKey={adminKey} onActionError={setActionError} />
              )}

              {activeSection === "support" && (
                <AdminSupportTab adminKey={adminKey} onActionError={setActionError} />
              )}

              {activeSection === "logs" && (
                <AdminLogsTab adminKey={adminKey} onActionError={setActionError} />
              )}

              {activeSection === "config" && (
                <AdminConfigTab adminKey={adminKey} onActionError={setActionError} />
              )}
            </main>
          </div>
        </div>
      ) : (
        <main className="flex-1 max-w-[1240px] w-full mx-auto px-4 lg:px-6 py-6">
          <ListRowsSkeleton rows={4} />
        </main>
      )}
    </div>
  );
}
