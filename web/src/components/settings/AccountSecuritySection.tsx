import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  Clock,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Monitor,
  ShieldCheck,
} from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import {
  ApiError,
  apiRequest,
  type ChangePasswordResponse,
} from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useNotify } from "../../lib/notifications";
import { MIN_PASSWORD_LENGTH, validateNewPassword } from "../../lib/passwordPolicy";
import { AlertBanner } from "../AlertBanner";
import { PasswordStrengthChecklist } from "../PasswordStrengthChecklist";

function formatDateTimeVn(iso: string | null | undefined): string {
  if (!iso) {
    return "Chưa ghi nhận";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "Chưa ghi nhận";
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

export function AccountSecuritySection() {
  const { user, setSessionTokenAndRefresh, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const changePasswordMutation = useMutation({
    mutationFn: (payload: { current_password: string; new_password: string }) =>
      apiRequest<ChangePasswordResponse>("/api/v1/auth/change-password", {
        method: "POST",
        json: payload,
      }),
    onSuccess: async (res) => {
      if (res.access_token) {
        await setSessionTokenAndRefresh(res.access_token);
      } else {
        await refreshMe();
      }
      void queryClient.invalidateQueries({ queryKey: ["auth-sessions"] });

      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setShowCurrent(false);
      setShowNew(false);
      setShowConfirm(false);
      setFormError(null);

      const revokedCount = Number.isFinite(res.revoked_other_sessions)
        ? res.revoked_other_sessions
        : 0;
      const description =
        revokedCount > 0
          ? `Đã tự động đăng xuất ${revokedCount} thiết bị khác. Phiên đăng nhập hiện tại vẫn được giữ nguyên.`
          : "Mật khẩu mới đã có hiệu lực. Phiên đăng nhập hiện tại vẫn được giữ nguyên.";

      notify.success("Đã đổi mật khẩu thành công", description);
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError
          ? err.detail
          : "Không thể đổi mật khẩu lúc này. Vui lòng thử lại."
      );
    },
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);

    if (!currentPassword) {
      setFormError("Vui lòng nhập mật khẩu hiện tại.");
      return;
    }
    const pwdError = validateNewPassword(newPassword, {
      identifier: user?.identifier,
      currentPassword,
      fieldLabel: "Mật khẩu mới",
    });
    if (pwdError) {
      setFormError(pwdError);
      return;
    }
    if (confirmPassword !== newPassword) {
      setFormError("Xác nhận mật khẩu mới chưa khớp.");
      return;
    }

    changePasswordMutation.mutate({
      current_password: currentPassword,
      new_password: newPassword,
    });
  };

  return (
    <div className="space-y-4">
      {/* Card 1: Change Password */}
      <form
        onSubmit={handleSubmit}
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
      >
        <div className="space-y-1">
          <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
            Đổi mật khẩu
          </h2>
          <p className="text-xs sm:text-sm text-[#526058]">
            Mật khẩu mới cần ít nhất 8 ký tự gồm chữ hoa, chữ thường, số và ký tự đặc biệt. Sau khi đổi, mọi thiết bị khác sẽ tự động đăng xuất để bảo vệ tài khoản cửa hàng.
          </p>
        </div>

        <div className="space-y-4 max-w-[480px]">
          {/* Current Password */}
          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-current-password`}
              className="block text-sm font-semibold text-[#111C16]"
            >
              Mật khẩu hiện tại
            </label>
            <div className="relative">
              <input
                id={`${idPrefix}-current-password`}
                type={showCurrent ? "text" : "password"}
                required
                autoComplete="current-password"
                value={currentPassword}
                onChange={(event) => {
                  setCurrentPassword(event.target.value);
                  if (formError) {
                    setFormError(null);
                  }
                }}
                placeholder="Nhập mật khẩu hiện tại"
                className="w-full min-h-[42px] pl-3.5 pr-11 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
              />
              <button
                type="button"
                onClick={() => setShowCurrent((prev) => !prev)}
                aria-label={showCurrent ? "Ẩn mật khẩu hiện tại" : "Hiện mật khẩu hiện tại"}
                className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-[7px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors cursor-pointer"
              >
                {showCurrent ? (
                  <EyeOff className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                ) : (
                  <Eye className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {/* New Password */}
          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-new-password`}
              className="block text-sm font-semibold text-[#111C16]"
            >
              Mật khẩu mới
            </label>
            <div className="relative">
              <input
                id={`${idPrefix}-new-password`}
                type={showNew ? "text" : "password"}
                required
                minLength={MIN_PASSWORD_LENGTH}
                autoComplete="new-password"
                value={newPassword}
                onChange={(event) => {
                  setNewPassword(event.target.value);
                  if (formError) {
                    setFormError(null);
                  }
                }}
                placeholder="Ít nhất 8 ký tự (hoa, thường, số, ký tự đặc biệt)"
                className="w-full min-h-[42px] pl-3.5 pr-11 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
              />
              <button
                type="button"
                onClick={() => setShowNew((prev) => !prev)}
                aria-label={showNew ? "Ẩn mật khẩu mới" : "Hiện mật khẩu mới"}
                className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-[7px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors cursor-pointer"
              >
                {showNew ? (
                  <EyeOff className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                ) : (
                  <Eye className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {/* Confirm New Password */}
          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-confirm-password`}
              className="block text-sm font-semibold text-[#111C16]"
            >
              Xác nhận mật khẩu mới
            </label>
            <div className="relative">
              <input
                id={`${idPrefix}-confirm-password`}
                type={showConfirm ? "text" : "password"}
                required
                minLength={MIN_PASSWORD_LENGTH}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(event) => {
                  setConfirmPassword(event.target.value);
                  if (formError) {
                    setFormError(null);
                  }
                }}
                placeholder="Nhập lại mật khẩu mới"
                className="w-full min-h-[42px] pl-3.5 pr-11 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
              />
              <button
                type="button"
                onClick={() => setShowConfirm((prev) => !prev)}
                aria-label={showConfirm ? "Ẩn xác nhận mật khẩu" : "Hiện xác nhận mật khẩu"}
                className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-[7px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors cursor-pointer"
              >
                {showConfirm ? (
                  <EyeOff className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                ) : (
                  <Eye className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {/* Live Password Strength & Criteria Checklist */}
          {(newPassword.length > 0 || confirmPassword.length > 0) && (
            <PasswordStrengthChecklist
              password={newPassword}
              identifier={user?.identifier}
              currentPassword={currentPassword}
              confirmPassword={confirmPassword}
              showCurrentDiffCheck
              showConfirmCheck
            />
          )}
        </div>

        {formError && (
          <AlertBanner
            tone="error"
            description={formError}
            closable
            onClose={() => setFormError(null)}
          />
        )}

        <div className="pt-1 flex items-center justify-end">
          <button
            type="submit"
            disabled={
              !currentPassword ||
              !newPassword ||
              !confirmPassword ||
              changePasswordMutation.isPending
            }
            className="min-h-[42px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-45 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
          >
            {changePasswordMutation.isPending ? (
              <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
            ) : (
              <KeyRound className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            )}
            <span>{changePasswordMutation.isPending ? "Đang cập nhật..." : "Cập nhật mật khẩu"}</span>
          </button>
        </div>
      </form>

      {/* Card 2: Security Summary & Last Login */}
      <section
        aria-label="Hoạt động bảo mật tài khoản"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
      >
        <div className="flex items-start gap-3">
          <span className="w-10 h-10 rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
            <ShieldCheck className="w-5 h-5" strokeWidth={1.7} aria-hidden="true" />
          </span>
          <div className="min-w-0 space-y-0.5">
            <h2 className="text-base font-semibold text-[#111C16]">
              Trạng thái bảo mật đăng nhập
            </h2>
            <p className="text-xs sm:text-sm text-[#526058]">
              Tài khoản được bảo vệ tự động khóa tạm thời 15 phút nếu phát hiện 5 lần nhập sai mật
              khẩu liên tiếp.
            </p>
          </div>
        </div>

        <dl className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-4 py-1 divide-y divide-[#E3E7E4]">
          <div className="py-3 flex flex-wrap items-center justify-between gap-2 text-sm">
            <dt className="text-[#526058] inline-flex items-center gap-2">
              <Clock className="w-4 h-4 text-[#6E7B73]" strokeWidth={1.7} aria-hidden="true" />
              <span>Lần đăng nhập gần nhất</span>
            </dt>
            <dd className="font-semibold text-[#111C16] tnum">
              {formatDateTimeVn(user?.last_login_at)}
            </dd>
          </div>

          <div className="py-3 flex flex-wrap items-center justify-between gap-2 text-sm">
            <dt className="text-[#526058] inline-flex items-center gap-2">
              <Monitor className="w-4 h-4 text-[#6E7B73]" strokeWidth={1.7} aria-hidden="true" />
              <span>Quản lý phiên đang hoạt động</span>
            </dt>
            <dd>
              <Link
                to="/app/settings?section=sessions"
                className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#0F7B4F] hover:text-[#0B613E] transition-colors"
              >
                <span>Xem Thiết bị đăng nhập</span>
                <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              </Link>
            </dd>
          </div>
        </dl>
      </section>
    </div>
  );
}
