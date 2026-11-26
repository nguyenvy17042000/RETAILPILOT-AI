import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock,
  Globe,
  Loader2,
  LogOut,
  Monitor,
  RefreshCw,
  Smartphone,
} from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import {
  ApiError,
  apiRequest,
  type LogoutAllResponse,
  type RevokeSessionResponse,
  type UserSessionOut,
  type UserSessionsResponse,
} from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useNotify } from "../../lib/notifications";
import { AlertBanner } from "../AlertBanner";
import { ConfirmModal } from "../ConfirmModal";

function isMobileOrTabletDevice(deviceLabel: string): boolean {
  return /iphone|ipad|android/i.test(deviceLabel);
}

function formatDateTimeVn(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  const tz = "Asia/Ho_Chi_Minh";
  const fmt = (opts: Intl.DateTimeFormatOptions) => {
    try {
      return new Intl.DateTimeFormat("vi-VN", { ...opts, timeZone: tz }).format(date);
    } catch {
      return new Intl.DateTimeFormat("vi-VN", opts).format(date);
    }
  };
  const datePart = fmt({ day: "2-digit", month: "2-digit", year: "numeric" }).replace(/-/g, "/");
  const timePart = fmt({ hour: "2-digit", minute: "2-digit", hour12: false });
  return `${datePart} · ${timePart}`;
}

export function AccountSessionsSection() {
  const { clearLocalSession } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [logoutAllConfirmOpen, setLogoutAllConfirmOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const sessionsQuery = useQuery<UserSessionsResponse>({
    queryKey: ["auth-sessions"],
    queryFn: () =>
      apiRequest<UserSessionsResponse>("/api/v1/auth/sessions", {
        method: "GET",
      }),
  });

  const revokeSessionMutation = useMutation({
    mutationFn: (session: UserSessionOut) =>
      apiRequest<RevokeSessionResponse>(
        `/api/v1/auth/sessions/${encodeURIComponent(session.id)}`,
        {
          method: "DELETE",
        }
      ),
    onMutate: (session) => {
      setRevokingId(session.id);
      setActionError(null);
    },
    onSuccess: (res, session) => {
      if (res.revoked_current) {
        clearLocalSession();
        notify.info(
          "Đã đăng xuất thiết bị hiện tại",
          "Phiên đăng nhập này đã được kết thúc. Vui lòng đăng nhập lại khi cần."
        );
        navigate("/login", { replace: true });
        return;
      }
      void queryClient.invalidateQueries({ queryKey: ["auth-sessions"] });
      notify.success(
        "Đã đăng xuất thiết bị",
        `Đã kết thúc phiên đăng nhập trên ${session.device_label || "thiết bị đã chọn"}.`
      );
    },
    onError: (err) => {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể đăng xuất thiết bị này. Vui lòng thử lại.";
      setActionError(detail);
      notify.error("Không thể đăng xuất thiết bị", detail);
    },
    onSettled: () => {
      setRevokingId(null);
    },
  });

  const logoutOthersMutation = useMutation({
    mutationFn: () =>
      apiRequest<LogoutAllResponse>("/api/v1/auth/logout-all", {
        method: "POST",
        json: { keep_current: true },
      }),
    onMutate: () => {
      setActionError(null);
    },
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ["auth-sessions"] });
      const count = Number.isFinite(res.revoked_count) ? res.revoked_count : 0;
      notify.success(
        "Đã đăng xuất các thiết bị khác",
        count > 0
          ? `Đã thu hồi ${count} phiên đăng nhập khác. Thiết bị hiện tại vẫn đang hoạt động.`
          : "Không còn thiết bị nào khác đang đăng nhập."
      );
    },
    onError: (err) => {
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể đăng xuất các thiết bị khác lúc này.";
      setActionError(detail);
      notify.error("Thao tác chưa hoàn tất", detail);
    },
  });

  const logoutAllMutation = useMutation({
    mutationFn: () =>
      apiRequest<LogoutAllResponse>("/api/v1/auth/logout-all", {
        method: "POST",
        json: { keep_current: false },
      }),
    onMutate: () => {
      setActionError(null);
    },
    onSuccess: () => {
      setLogoutAllConfirmOpen(false);
      clearLocalSession();
      notify.info(
        "Đã đăng xuất tất cả thiết bị",
        "Toàn bộ phiên đăng nhập đã được thu hồi. Vui lòng đăng nhập lại."
      );
      navigate("/login", { replace: true });
    },
    onError: (err) => {
      setLogoutAllConfirmOpen(false);
      const detail =
        err instanceof ApiError
          ? err.detail
          : "Không thể đăng xuất tất cả thiết bị lúc này.";
      setActionError(detail);
      notify.error("Thao tác chưa hoàn tất", detail);
    },
  });

  const sessions = sessionsQuery.data?.sessions ?? [];
  const otherSessionsCount = sessions.filter((item) => !item.is_current).length;
  const isBulkBusy = logoutOthersMutation.isPending || logoutAllMutation.isPending;

  return (
    <div className="space-y-4">
      <section
        aria-label="Thiết bị đăng nhập"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
      >
        {/* Header + Bulk Actions */}
        <div className="p-5 sm:p-6 border-b border-[#E3E7E4] space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
            <div className="space-y-1">
              <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
                Thiết bị đăng nhập
              </h2>
              <p className="text-xs sm:text-sm text-[#526058]">
                Kiểm tra các trình duyệt và thiết bị đang giữ phiên đăng nhập vào tài khoản của bạn.
                Bạn có thể đăng xuất từ xa bất kỳ lúc nào.
              </p>
            </div>

            <button
              type="button"
              disabled={sessionsQuery.isFetching}
              onClick={() => void sessionsQuery.refetch()}
              aria-label="Làm mới danh sách thiết bị"
              className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 text-xs font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0 self-start"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 ${sessionsQuery.isFetching ? "animate-spin" : ""}`}
                strokeWidth={1.8}
                aria-hidden="true"
              />
              <span>Làm mới</span>
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={
                sessionsQuery.isLoading ||
                otherSessionsCount === 0 ||
                isBulkBusy ||
                revokingId !== null
              }
              onClick={() => logoutOthersMutation.mutate()}
              className="min-h-[40px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-45 disabled:cursor-not-allowed text-xs sm:text-sm font-semibold text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              {logoutOthersMutation.isPending ? (
                <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
              ) : (
                <LogOut className="w-4 h-4 text-[#526058]" strokeWidth={1.7} aria-hidden="true" />
              )}
              <span>
                Đăng xuất các thiết bị khác
                {otherSessionsCount > 0 ? ` (${otherSessionsCount})` : ""}
              </span>
            </button>

            <button
              type="button"
              disabled={
                sessionsQuery.isLoading ||
                sessions.length === 0 ||
                isBulkBusy ||
                revokingId !== null
              }
              onClick={() => setLogoutAllConfirmOpen(true)}
              className="min-h-[40px] px-3.5 rounded-[9px] border border-[#FECACA] bg-[#FEF2F2] hover:bg-[#FEE2E2] disabled:opacity-45 disabled:cursor-not-allowed text-xs sm:text-sm font-semibold text-[#C0362C] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <LogOut className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
              <span>Đăng xuất tất cả thiết bị</span>
            </button>
          </div>
        </div>

        {/* Inline Action Error */}
        {actionError && (
          <div className="px-5 sm:px-6 pt-4">
            <AlertBanner
              tone="error"
              description={actionError}
              closable
              onClose={() => setActionError(null)}
            />
          </div>
        )}

        {/* Sessions List Content */}
        {sessionsQuery.isLoading ? (
          <div className="p-5 sm:p-6 space-y-3" aria-label="Đang tải danh sách thiết bị">
            {[0, 1].map((idx) => (
              <div
                key={idx}
                className="rounded-[10px] border border-[#E3E7E4] p-4 flex items-center justify-between gap-4"
              >
                <div className="flex items-center gap-3.5 flex-1">
                  <div className="w-10 h-10 rounded-[10px] rp-skeleton shrink-0" />
                  <div className="space-y-2 flex-1 max-w-[280px]">
                    <div className="h-4 w-3/4 rounded rp-skeleton" />
                    <div className="h-3 w-full rounded rp-skeleton" />
                  </div>
                </div>
                <div className="h-9 w-24 rounded-[8px] rp-skeleton shrink-0" />
              </div>
            ))}
          </div>
        ) : sessionsQuery.isError ? (
          <div className="p-5 sm:p-6">
            <AlertBanner
              tone="error"
              title="Không tải được danh sách phiên đăng nhập"
              description={
                sessionsQuery.error instanceof ApiError
                  ? sessionsQuery.error.detail
                  : "Vui lòng kiểm tra kết nối mạng và thử tải lại."
              }
              action={
                <button
                  type="button"
                  onClick={() => void sessionsQuery.refetch()}
                  className="min-h-[36px] px-3 rounded-[8px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-xs font-semibold text-[#C0362C] cursor-pointer"
                >
                  Thử lại
                </button>
              }
            />
          </div>
        ) : sessions.length === 0 ? (
          <div className="p-6 text-sm text-[#526058]">
            Chưa ghi nhận phiên đăng nhập nào đang hoạt động.
          </div>
        ) : (
          <ul className="divide-y divide-[#E3E7E4]">
            {sessions.map((session) => {
              const isMobile = isMobileOrTabletDevice(session.device_label || "");
              const isRevokingThis = revokingId === session.id;
              return (
                <li
                  key={session.id}
                  className="px-5 sm:px-6 py-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3.5 hover:bg-[#F6F7F6]/60 transition-colors"
                >
                  <div className="flex items-start gap-3.5 min-w-0">
                    <span
                      className={`w-10 h-10 rounded-[10px] border inline-flex items-center justify-center shrink-0 ${
                        session.is_current
                          ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                          : "bg-[#F6F7F6] border-[#E3E7E4] text-[#526058]"
                      }`}
                    >
                      {isMobile ? (
                        <Smartphone className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
                      ) : (
                        <Monitor className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
                      )}
                    </span>

                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-semibold text-[#111C16] break-words">
                          {session.device_label || "Trình duyệt web"}
                        </p>
                        {session.is_current && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-[11px] font-semibold">
                            <CheckCircle2 className="w-3 h-3" strokeWidth={2} aria-hidden="true" />
                            <span>Thiết bị hiện tại</span>
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#526058]">
                        <span className="inline-flex items-center gap-1 tnum">
                          <Globe className="w-3.5 h-3.5 text-[#6E7B73]" strokeWidth={1.7} aria-hidden="true" />
                          <span>
                            {!session.ip_address ||
                            session.ip_address === "127.0.0.1" ||
                            session.ip_address === "::1"
                              ? "Thiết bị truy cập cục bộ"
                              : `Địa chỉ truy cập: ${session.ip_address}`}
                          </span>
                        </span>
                        <span className="inline-flex items-center gap-1 tnum">
                          <Clock className="w-3.5 h-3.5 text-[#6E7B73]" strokeWidth={1.7} aria-hidden="true" />
                          <span>Đăng nhập: {formatDateTimeVn(session.created_at)}</span>
                        </span>
                        <span className="tnum text-[#6E7B73]">
                          Hoạt động gần nhất: {formatDateTimeVn(session.last_seen_at)}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="shrink-0 sm:self-center">
                    <button
                      type="button"
                      disabled={isRevokingThis || isBulkBusy}
                      onClick={() => revokeSessionMutation.mutate(session)}
                      className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] hover:text-[#C0362C] disabled:opacity-45 disabled:cursor-not-allowed text-xs sm:text-sm font-medium text-[#526058] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                    >
                      {isRevokingThis ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <LogOut className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                      )}
                      <span>{isRevokingThis ? "Đang xử lý..." : "Đăng xuất"}</span>
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <ConfirmModal
        open={logoutAllConfirmOpen}
        tone="danger"
        title="Đăng xuất tất cả thiết bị?"
        description="Toàn bộ phiên đăng nhập bao gồm cả trình duyệt hiện tại sẽ bị thu hồi ngay lập tức. Bạn sẽ cần đăng nhập lại để tiếp tục sử dụng."
        details={[
          { label: "Tổng số phiên đang hoạt động", value: `${sessions.length} thiết bị` },
          { label: "Thiết bị hiện tại", value: "Sẽ đăng xuất ngay" },
        ]}
        confirmLabel="Đăng xuất tất cả"
        cancelLabel="Hủy"
        loading={logoutAllMutation.isPending}
        loadingLabel="Đang đăng xuất..."
        onConfirm={() => logoutAllMutation.mutate()}
        onCancel={() => {
          if (!logoutAllMutation.isPending) {
            setLogoutAllConfirmOpen(false);
          }
        }}
      />
    </div>
  );
}
