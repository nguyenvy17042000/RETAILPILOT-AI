import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Bell,
  CheckCheck,
  CheckCircle2,
  Info,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import {
  fetchNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  type NotificationListOut,
  type NotificationOut,
} from "../lib/api";
import { useAuth } from "../lib/auth";

export interface NotificationBellProps {
  compact?: boolean;
}

const NOTIFICATIONS_QUERY_KEY = ["in-app-notifications"] as const;

function SeverityIcon({ severity }: { severity: string }) {
  const norm = (severity || "info").toLowerCase();
  const cls = "w-4 h-4 shrink-0 mt-0.5";
  if (norm === "success") {
    return <CheckCircle2 className={`${cls} text-[#0F7B4F]`} strokeWidth={1.8} aria-hidden="true" />;
  }
  if (norm === "warning") {
    return <AlertTriangle className={`${cls} text-[#B45309]`} strokeWidth={1.8} aria-hidden="true" />;
  }
  if (norm === "error") {
    return <AlertCircle className={`${cls} text-[#C0362C]`} strokeWidth={1.8} aria-hidden="true" />;
  }
  return <Info className={`${cls} text-[#0F7B4F]`} strokeWidth={1.8} aria-hidden="true" />;
}

function formatNotificationTime(isoString: string): string {
  if (!isoString) {
    return "";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const diffMs = Date.now() - date.getTime();
  if (diffMs < 60_000) {
    return "Vừa xong";
  }
  const diffMinutes = Math.floor(diffMs / 60_000);
  if (diffMinutes < 60) {
    return `${diffMinutes} phút trước`;
  }
  const diffHours = Math.floor(diffMinutes / 60);
  if (diffHours < 24) {
    return `${diffHours} giờ trước`;
  }
  try {
    const parts = new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      timeZone: "Asia/Ho_Chi_Minh",
    }).formatToParts(date);
    const day = parts.find((p) => p.type === "day")?.value;
    const month = parts.find((p) => p.type === "month")?.value;
    if (day && month) {
      return `${day}/${month}`;
    }
  } catch {
    // Fallback below if Intl timeZone formatting is unavailable.
  }
  const day = String(date.getDate()).padStart(2, "0");
  const month = String(date.getMonth() + 1).padStart(2, "0");
  return `${day}/${month}`;
}

export function NotificationBell({ compact = false }: NotificationBellProps) {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [filterTab, setFilterTab] = useState<"all" | "unread">("all");
  const containerRef = useRef<HTMLDivElement>(null);

  const isEnabled = Boolean(
    user &&
      (user.role || "owner").toLowerCase() !== "admin" &&
      user.email_verified !== false
  );

  const notificationsQuery = useQuery<NotificationListOut>({
    queryKey: NOTIFICATIONS_QUERY_KEY,
    queryFn: () => fetchNotifications({ limit: 20 }),
    enabled: isEnabled,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  });

  const markReadMutation = useMutation({
    mutationFn: (notificationId: number) => markNotificationRead(notificationId),
    onSuccess: (res, notificationId) => {
      queryClient.setQueryData<NotificationListOut>(
        NOTIFICATIONS_QUERY_KEY,
        (prev) => {
          if (!prev) {
            return prev;
          }
          const nowIso = new Date().toISOString();
          return {
            unread_count: res.unread_count,
            items: prev.items.map((item) =>
              item.id === notificationId
                ? { ...item, is_read: true, read_at: item.read_at ?? nowIso }
                : item
            ),
          };
        }
      );
      void queryClient.invalidateQueries({ queryKey: NOTIFICATIONS_QUERY_KEY });
    },
  });

  const markAllMutation = useMutation({
    mutationFn: () => markAllNotificationsRead(),
    onSuccess: (res) => {
      queryClient.setQueryData<NotificationListOut>(
        NOTIFICATIONS_QUERY_KEY,
        (prev) => {
          if (!prev) {
            return prev;
          }
          const nowIso = new Date().toISOString();
          return {
            unread_count: res.unread_count,
            items: prev.items.map((item) => ({
              ...item,
              is_read: true,
              read_at: item.read_at ?? nowIso,
            })),
          };
        }
      );
      void queryClient.invalidateQueries({ queryKey: NOTIFICATIONS_QUERY_KEY });
    },
  });

  useEffect(() => {
    setOpen(false);
  }, [location.pathname, location.search]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleOutsideClick = (event: MouseEvent) => {
      const target = event.target as Node;
      if (!containerRef.current?.contains(target)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  const items = notificationsQuery.data?.items ?? [];
  const unreadCount = notificationsQuery.data?.unread_count ?? 0;

  const visibleItems = useMemo(() => {
    if (filterTab === "unread") {
      return items.filter((item) => !item.is_read);
    }
    return items;
  }, [filterTab, items]);

  if (!isEnabled) {
    return null;
  }

  const badgeLabel = unreadCount > 9 ? "9+" : String(unreadCount);

  const handleNotificationClick = (item: NotificationOut) => {
    if (!item.is_read) {
      markReadMutation.mutate(item.id);
    }
    setOpen(false);
    const targetUrl = item.action_url?.trim();
    if (targetUrl && targetUrl.startsWith("/") && !targetUrl.startsWith("//")) {
      navigate(targetUrl);
    }
  };

  return (
    <div ref={containerRef} className="relative shrink-0">
      <button
        type="button"
        aria-label={unreadCount > 0 ? `Thông báo (${unreadCount} chưa đọc)` : "Thông báo"}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className={`relative rounded-[8px] border inline-flex items-center justify-center transition-colors duration-150 cursor-pointer ${
          compact ? "min-h-[34px] min-w-[34px] px-2" : "min-h-[36px] min-w-[36px] px-2.5"
        } ${
          open
            ? "border-[#C6DFD2] bg-[#EBF4EF] text-[#0F7B4F]"
            : "border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16]"
        }`}
      >
        <Bell className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
        {unreadCount > 0 && (
          <span
            aria-hidden="true"
            className="absolute -top-1 -right-1 min-w-[17px] h-[17px] px-1 rounded-full bg-[#C0362C] text-[#FFFFFF] text-[10px] font-semibold leading-none tnum inline-flex items-center justify-center ring-2 ring-[#FFFFFF]"
          >
            {badgeLabel}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Thông báo cửa hàng"
          className="rp-modal-in absolute right-0 mt-2 w-[340px] max-w-[calc(100vw-24px)] rounded-[12px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_14px_34px_rgba(17,28,22,0.12)] overflow-hidden z-40"
        >
          <div className="px-4 py-3 border-b border-[#E3E7E4] flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[#111C16]">Thông báo</h3>
            <button
              type="button"
              disabled={unreadCount === 0 || markAllMutation.isPending}
              onClick={() => markAllMutation.mutate()}
              className="text-xs font-medium text-[#0F7B4F] hover:underline disabled:text-[#6E7B73] disabled:no-underline disabled:cursor-not-allowed cursor-pointer inline-flex items-center gap-1"
            >
              <CheckCheck className="w-3.5 h-3.5 shrink-0" strokeWidth={1.7} aria-hidden="true" />
              <span>Đánh dấu tất cả đã đọc</span>
            </button>
          </div>

          <div className="px-3 py-2 border-b border-[#E3E7E4] bg-[#F6F7F6]/70 flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setFilterTab("all")}
              className={`min-h-[28px] px-2.5 rounded-[7px] text-xs font-medium transition-colors cursor-pointer ${
                filterTab === "all"
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:text-[#111C16] hover:bg-[#FFFFFF]"
              }`}
            >
              Tất cả
            </button>
            <button
              type="button"
              onClick={() => setFilterTab("unread")}
              className={`min-h-[28px] px-2.5 rounded-[7px] text-xs font-medium tnum transition-colors cursor-pointer ${
                filterTab === "unread"
                  ? "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                  : "text-[#526058] hover:text-[#111C16] hover:bg-[#FFFFFF]"
              }`}
            >
              Chưa đọc ({unreadCount})
            </button>
          </div>

          <div className="max-h-[360px] overflow-y-auto divide-y divide-[#E3E7E4]">
            {notificationsQuery.isLoading ? (
              <div className="py-10 px-4 text-center text-xs text-[#6E7B73]">
                Đang tải thông báo...
              </div>
            ) : notificationsQuery.isError ? (
              <div className="py-8 px-4 text-center space-y-2">
                <p className="text-xs text-[#C0362C]">
                  Chưa thể tải danh sách thông báo.
                </p>
                <button
                  type="button"
                  onClick={() => void notificationsQuery.refetch()}
                  className="text-xs font-semibold text-[#0F7B4F] hover:underline cursor-pointer"
                >
                  Thử lại
                </button>
              </div>
            ) : visibleItems.length === 0 ? (
              <div className="py-10 px-4 text-center space-y-1.5">
                <Bell
                  className="w-6 h-6 text-[#6E7B73] mx-auto"
                  strokeWidth={1.5}
                  aria-hidden="true"
                />
                <p className="text-xs font-medium text-[#526058]">
                  Chưa có thông báo mới
                </p>
              </div>
            ) : (
              visibleItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNotificationClick(item)}
                  className={`w-full text-left px-4 py-3 flex items-start gap-2.5 transition-colors cursor-pointer ${
                    item.is_read
                      ? "bg-[#FFFFFF] hover:bg-[#F6F7F6]"
                      : "bg-[#F4FAF6] hover:bg-[#EBF4EF]/70"
                  }`}
                >
                  <SeverityIcon severity={item.severity} />
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-start justify-between gap-2">
                      <p
                        className={`text-xs leading-snug break-words ${
                          item.is_read
                            ? "font-medium text-[#111C16]"
                            : "font-semibold text-[#111C16]"
                        }`}
                      >
                        {item.title}
                      </p>
                      <span className="text-[11px] text-[#6E7B73] whitespace-nowrap shrink-0 tnum">
                        {formatNotificationTime(item.created_at)}
                      </span>
                    </div>
                    <p className="text-xs text-[#526058] leading-relaxed break-words">
                      {item.body}
                    </p>
                  </div>
                  {!item.is_read && (
                    <span
                      className="w-2 h-2 rounded-full bg-[#0F7B4F] shrink-0 mt-1.5"
                      aria-hidden="true"
                    />
                  )}
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
