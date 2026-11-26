import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Camera,
  CheckCircle2,
  Clock,
  Eye,
  EyeOff,
  Loader2,
  Mail,
  Save,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";

import {
  ApiError,
  apiRequest,
  type AuthMeResponse,
  type ChangeEmailRequestResponse,
  type UserOut,
} from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useNotify } from "../../lib/notifications";
import { AlertBanner } from "../AlertBanner";

const ALLOWED_AVATAR_MIME_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
]);
const MAX_AVATAR_BYTES = 256 * 1024;
const MAX_RAW_FILE_BYTES = 8 * 1024 * 1024;
const MAX_AVATAR_DIMENSION = 256;
const EMAIL_REGEX = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const VN_PHONE_REGEX = /^(?:\+?84|0)[0-9]{8,10}$/;

function getUserInitials(name: string | null | undefined, fallbackEmail?: string | null): string {
  const source = (name || "").trim();
  if (source) {
    const words = source.split(/\s+/).filter(Boolean);
    if (words.length === 1) {
      return words[0].slice(0, 2).toUpperCase();
    }
    return (words[0][0] + words[words.length - 1][0]).toUpperCase();
  }
  const emailHead = (fallbackEmail || "RP").trim().split("@")[0];
  return (emailHead.slice(0, 2) || "RP").toUpperCase();
}

function normalizePhoneForValidation(raw: string): string {
  return raw.trim().replace(/[\s.-]/g, "");
}

function estimateDataUriDecodedBytes(dataUri: string): number {
  const commaIndex = dataUri.indexOf(",");
  if (commaIndex === -1) {
    return Number.POSITIVE_INFINITY;
  }
  const base64Part = dataUri.slice(commaIndex + 1);
  const padding = base64Part.endsWith("==") ? 2 : base64Part.endsWith("=") ? 1 : 0;
  return Math.floor((base64Part.length * 3) / 4) - padding;
}

function isValidAvatarDataUri(value: string): boolean {
  return /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/i.test(value);
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        resolve(reader.result);
      } else {
        reject(new Error("Không thể đọc tệp ảnh đã chọn."));
      }
    };
    reader.onerror = () => reject(new Error("Không thể đọc tệp ảnh đã chọn."));
    reader.readAsDataURL(file);
  });
}

function compressImageDataUrl(rawDataUrl: string, preferredMime: string): Promise<string | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      try {
        const width = img.naturalWidth || img.width;
        const height = img.naturalHeight || img.height;
        if (!width || !height) {
          resolve(null);
          return;
        }
        const scale = Math.min(1, MAX_AVATAR_DIMENSION / Math.max(width, height));
        const targetW = Math.max(1, Math.round(width * scale));
        const targetH = Math.max(1, Math.round(height * scale));

        const canvas = document.createElement("canvas");
        canvas.width = targetW;
        canvas.height = targetH;
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          resolve(null);
          return;
        }
        ctx.clearRect(0, 0, targetW, targetH);
        ctx.drawImage(img, 0, 0, targetW, targetH);

        const mimeCandidates =
          preferredMime === "image/webp"
            ? ["image/webp", "image/jpeg"]
            : ["image/jpeg", "image/webp"];
        const qualities = [0.85, 0.72, 0.58, 0.45];

        for (const mime of mimeCandidates) {
          for (const quality of qualities) {
            const candidate = canvas.toDataURL(mime, quality);
            if (
              isValidAvatarDataUri(candidate) &&
              estimateDataUriDecodedBytes(candidate) <= MAX_AVATAR_BYTES
            ) {
              resolve(candidate);
              return;
            }
          }
        }
        resolve(null);
      } catch {
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = rawDataUrl;
  });
}

async function processAvatarFile(file: File): Promise<string> {
  if (!ALLOWED_AVATAR_MIME_TYPES.has(file.type)) {
    throw new Error("Chỉ hỗ trợ ảnh định dạng PNG, JPEG hoặc WebP.");
  }
  if (file.size > MAX_RAW_FILE_BYTES) {
    throw new Error("Tệp ảnh quá lớn (tối đa 8 MB trước khi nén). Vui lòng chọn ảnh nhỏ hơn.");
  }

  const rawDataUrl = await readFileAsDataUrl(file);
  if (
    file.size <= MAX_AVATAR_BYTES &&
    isValidAvatarDataUri(rawDataUrl) &&
    estimateDataUriDecodedBytes(rawDataUrl) <= MAX_AVATAR_BYTES
  ) {
    return rawDataUrl;
  }

  const compressed = await compressImageDataUrl(rawDataUrl, file.type);
  if (compressed) {
    return compressed;
  }

  throw new Error("Ảnh đại diện vượt quá giới hạn 256 KB. Vui lòng chọn ảnh có dung lượng nhỏ hơn.");
}

export function AccountProfileSection() {
  const { user, updateUser, applyAuthResponse, refreshMe } = useAuth();
  const notify = useNotify();
  const queryClient = useQueryClient();
  const idPrefix = useId();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Profile Form State
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [phone, setPhone] = useState(user?.phone || "");
  const [avatarUrl, setAvatarUrl] = useState<string | null>(user?.avatar_url || null);
  const [avatarProcessing, setAvatarProcessing] = useState(false);
  const [avatarError, setAvatarError] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  useEffect(() => {
    setFullName(user?.full_name || "");
    setPhone(user?.phone || "");
    setAvatarUrl(user?.avatar_url || null);
  }, [user?.id, user?.full_name, user?.phone, user?.avatar_url]);

  const isProfileDirty = useMemo(() => {
    if (!user) {
      return false;
    }
    const nameChanged = fullName.trim() !== (user.full_name || "").trim();
    const phoneChanged = phone.trim() !== (user.phone || "").trim();
    const avatarChanged = (avatarUrl || null) !== (user.avatar_url || null);
    return nameChanged || phoneChanged || avatarChanged;
  }, [user, fullName, phone, avatarUrl]);

  const profileMutation = useMutation({
    mutationFn: (payload: { full_name: string; phone: string | null; avatar_url: string | null }) =>
      apiRequest<UserOut>("/api/v1/auth/profile", {
        method: "PATCH",
        json: payload,
      }),
    onSuccess: (updatedUser) => {
      updateUser(updatedUser);
      void refreshMe();
      setProfileError(null);
      setAvatarError(null);
      notify.success(
        "Đã cập nhật thông tin cá nhân",
        "Hồ sơ tài khoản của bạn đã được lưu thành công."
      );
    },
    onError: (err) => {
      setProfileError(
        err instanceof ApiError
          ? err.detail
          : "Không thể lưu thông tin cá nhân lúc này. Vui lòng thử lại."
      );
    },
  });

  const handleAvatarFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) {
      return;
    }
    setAvatarError(null);
    setProfileError(null);
    setAvatarProcessing(true);
    try {
      const processed = await processAvatarFile(file);
      setAvatarUrl(processed);
    } catch (err) {
      setAvatarError(
        err instanceof Error
          ? err.message
          : "Không thể xử lý ảnh đại diện. Vui lòng chọn tệp PNG, JPEG hoặc WebP dưới 256 KB."
      );
    } finally {
      setAvatarProcessing(false);
    }
  };

  const handleProfileSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setProfileError(null);

    const trimmedName = fullName.trim();
    if (!trimmedName) {
      setProfileError("Vui lòng nhập họ và tên của bạn.");
      return;
    }
    if (trimmedName.length > 255) {
      setProfileError("Họ và tên tối đa 255 ký tự.");
      return;
    }

    const rawPhone = phone.trim();
    let normalizedPhone: string | null = null;
    if (rawPhone) {
      const compact = normalizePhoneForValidation(rawPhone);
      if (!VN_PHONE_REGEX.test(compact)) {
        setProfileError(
          "Số điện thoại chưa đúng định dạng Việt Nam (ví dụ: 0912 345 678 hoặc +84912345678)."
        );
        return;
      }
      normalizedPhone = compact;
    }

    profileMutation.mutate({
      full_name: trimmedName,
      phone: normalizedPhone,
      avatar_url: avatarUrl || null,
    });
  };

  // Change Email Flow State
  const [emailChangeOpen, setEmailChangeOpen] = useState(false);
  const [emailStep, setEmailStep] = useState<1 | 2>(1);
  const [currentPassword, setCurrentPassword] = useState("");
  const [showCurrentPassword, setShowCurrentPassword] = useState(false);
  const [newEmail, setNewEmail] = useState("");
  const [pendingTargetEmail, setPendingTargetEmail] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [resendCooldown, setResendCooldown] = useState(0);
  const [devVerificationCode, setDevVerificationCode] = useState<string | null>(null);
  const [emailChangeError, setEmailChangeError] = useState<string | null>(null);

  useEffect(() => {
    if (resendCooldown <= 0) {
      return;
    }
    const timer = window.setInterval(() => {
      setResendCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendCooldown]);

  const resetEmailChangeFlow = () => {
    setEmailChangeOpen(false);
    setEmailStep(1);
    setCurrentPassword("");
    setShowCurrentPassword(false);
    setNewEmail("");
    setPendingTargetEmail("");
    setOtpCode("");
    setResendCooldown(0);
    setDevVerificationCode(null);
    setEmailChangeError(null);
  };

  const requestEmailChangeMutation = useMutation({
    mutationFn: (payload: { current_password: string; new_email: string }) =>
      apiRequest<ChangeEmailRequestResponse>("/api/v1/auth/change-email/request", {
        method: "POST",
        json: payload,
      }),
    onSuccess: (res, variables) => {
      const target = res.target_email || variables.new_email;
      setPendingTargetEmail(target);
      setEmailStep(2);
      setOtpCode("");
      setResendCooldown(
        typeof res.resend_after_seconds === "number" && res.resend_after_seconds > 0
          ? res.resend_after_seconds
          : 60
      );
      setDevVerificationCode(res.dev_verification_code || null);
      setEmailChangeError(null);
      notify.info(
        "Đã gửi mã xác minh đến email mới",
        `Kiểm tra hộp thư ${target} và nhập mã gồm 6 chữ số để hoàn tất.`
      );
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        if (err.status === 429 && typeof err.retryAfterSeconds === "number" && err.retryAfterSeconds > 0) {
          setResendCooldown(err.retryAfterSeconds);
        }
        setEmailChangeError(err.detail);
        return;
      }
      setEmailChangeError("Không thể gửi mã xác minh lúc này. Vui lòng thử lại.");
    },
  });

  const confirmEmailChangeMutation = useMutation({
    mutationFn: (payload: { new_email: string; otp_code: string }) =>
      apiRequest<AuthMeResponse>("/api/v1/auth/change-email/confirm", {
        method: "POST",
        json: payload,
      }),
    onSuccess: (res) => {
      applyAuthResponse(res);
      void refreshMe();
      void queryClient.invalidateQueries({ queryKey: ["auth-sessions"] });
      resetEmailChangeFlow();
      notify.success(
        "Đã thay đổi email đăng nhập",
        "Email mới đã được xác minh. Các thiết bị khác đã được đăng xuất để đảm bảo an toàn."
      );
    },
    onError: (err) => {
      setEmailChangeError(
        err instanceof ApiError
          ? err.detail
          : "Mã xác minh không hợp lệ hoặc đã hết hạn. Vui lòng kiểm tra lại."
      );
    },
  });

  const handleRequestEmailChange = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setEmailChangeError(null);

    if (!currentPassword) {
      setEmailChangeError("Vui lòng nhập mật khẩu hiện tại để xác thực.");
      return;
    }
    const cleanedEmail = newEmail.trim().toLowerCase();
    if (!EMAIL_REGEX.test(cleanedEmail)) {
      setEmailChangeError("Vui lòng nhập địa chỉ email mới hợp lệ.");
      return;
    }
    if (cleanedEmail === (user?.identifier || "").trim().toLowerCase()) {
      setEmailChangeError("Email mới phải khác địa chỉ email hiện tại.");
      return;
    }

    requestEmailChangeMutation.mutate({
      current_password: currentPassword,
      new_email: cleanedEmail,
    });
  };

  const handleResendEmailOtp = () => {
    if (resendCooldown > 0 || requestEmailChangeMutation.isPending) {
      return;
    }
    if (!currentPassword || !pendingTargetEmail) {
      setEmailStep(1);
      setEmailChangeError("Vui lòng xác nhận lại mật khẩu và email mới.");
      return;
    }
    setEmailChangeError(null);
    requestEmailChangeMutation.mutate({
      current_password: currentPassword,
      new_email: pendingTargetEmail,
    });
  };

  const handleConfirmEmailChange = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setEmailChangeError(null);

    const cleanedOtp = otpCode.replace(/\D/g, "");
    if (cleanedOtp.length !== 6) {
      setEmailChangeError("Vui lòng nhập đủ 6 chữ số mã xác minh.");
      return;
    }

    confirmEmailChangeMutation.mutate({
      new_email: pendingTargetEmail,
      otp_code: cleanedOtp,
    });
  };

  const initials = getUserInitials(fullName || user?.full_name, user?.identifier);
  const isEmailVerified = user?.email_verified !== false;

  return (
    <div className="space-y-4">
      {/* Card 1: Personal Profile */}
      <form
        onSubmit={handleProfileSubmit}
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5"
      >
        <div className="space-y-1">
          <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
            Thông tin cá nhân
          </h2>
          <p className="text-xs sm:text-sm text-[#526058]">
            Cập nhật ảnh đại diện, họ tên và số điện thoại liên hệ cho tài khoản của bạn.
          </p>
        </div>

        {/* Avatar Row */}
        <div className="flex flex-col sm:flex-row sm:items-center gap-4 rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] p-4">
          <div className="shrink-0">
            {avatarUrl ? (
              <img
                src={avatarUrl}
                alt={`Ảnh đại diện của ${fullName || user?.full_name || "người dùng"}`}
                className="w-16 h-16 rounded-full object-cover border border-[#C6DFD2] bg-[#FFFFFF]"
              />
            ) : (
              <span
                aria-hidden="true"
                className="w-16 h-16 rounded-full bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-lg font-bold inline-flex items-center justify-center select-none"
              >
                {initials}
              </span>
            )}
          </div>

          <div className="min-w-0 flex-1 space-y-2">
            <div>
              <p className="text-sm font-semibold text-[#111C16]">Ảnh đại diện</p>
              <p className="text-xs text-[#526058]">
                Hỗ trợ PNG, JPEG hoặc WebP, dung lượng tối đa 256 KB sau khi tối ưu.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={fileInputRef}
                id={`${idPrefix}-avatar-file`}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={(e) => void handleAvatarFileChange(e)}
                className="sr-only"
              />
              <button
                type="button"
                disabled={avatarProcessing || profileMutation.isPending}
                onClick={() => fileInputRef.current?.click()}
                className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-50 text-xs sm:text-sm font-medium text-[#111C16] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                {avatarProcessing ? (
                  <Loader2 className="w-4 h-4 animate-spin text-[#0F7B4F]" aria-hidden="true" />
                ) : (
                  <Camera className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
                )}
                <span>{avatarUrl ? "Đổi ảnh đại diện" : "Tải ảnh đại diện"}</span>
              </button>

              {avatarUrl && (
                <button
                  type="button"
                  disabled={avatarProcessing || profileMutation.isPending}
                  onClick={() => {
                    setAvatarUrl(null);
                    setAvatarError(null);
                  }}
                  className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] hover:text-[#C0362C] disabled:opacity-50 text-xs sm:text-sm font-medium text-[#526058] inline-flex items-center gap-1.5 transition-colors cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                  <span>Xóa ảnh</span>
                </button>
              )}
            </div>
          </div>
        </div>

        {avatarError && (
          <AlertBanner
            tone="warning"
            description={avatarError}
            closable
            onClose={() => setAvatarError(null)}
          />
        )}

        {/* Full Name & Phone Inputs */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-full-name`}
              className="block text-sm font-semibold text-[#111C16]"
            >
              Họ và tên <span className="text-[#C0362C]">*</span>
            </label>
            <input
              id={`${idPrefix}-full-name`}
              type="text"
              required
              maxLength={255}
              autoComplete="name"
              value={fullName}
              onChange={(event) => {
                setFullName(event.target.value);
                if (profileError) {
                  setProfileError(null);
                }
              }}
              placeholder="Ví dụ: Nguyễn Minh Anh"
              className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor={`${idPrefix}-phone`}
              className="block text-sm font-semibold text-[#111C16]"
            >
              Số điện thoại{" "}
              <span className="text-xs font-normal text-[#6E7B73]">(không bắt buộc)</span>
            </label>
            <input
              id={`${idPrefix}-phone`}
              type="tel"
              inputMode="tel"
              maxLength={32}
              autoComplete="tel"
              value={phone}
              onChange={(event) => {
                setPhone(event.target.value);
                if (profileError) {
                  setProfileError(null);
                }
              }}
              placeholder="0912 345 678 hoặc +84912345678"
              className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16] tnum"
            />
          </div>
        </div>

        {profileError && (
          <AlertBanner
            tone="error"
            description={profileError}
            closable
            onClose={() => setProfileError(null)}
          />
        )}

        <div className="pt-1 flex items-center justify-end gap-3">
          {!isProfileDirty && (
            <span className="text-xs text-[#6E7B73]">Đã lưu mọi thay đổi</span>
          )}
          <button
            type="submit"
            disabled={!isProfileDirty || !fullName.trim() || profileMutation.isPending || avatarProcessing}
            className="min-h-[42px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-45 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
          >
            {profileMutation.isPending ? (
              <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
            ) : (
              <Save className="w-4 h-4 shrink-0" strokeWidth={1.7} aria-hidden="true" />
            )}
            <span>{profileMutation.isPending ? "Đang lưu..." : "Lưu thông tin"}</span>
          </button>
        </div>
      </form>

      {/* Card 2: Login Email Address */}
      <section
        aria-label="Địa chỉ email đăng nhập"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-4"
      >
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3">
          <div className="space-y-1">
            <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">
              Địa chỉ email đăng nhập
            </h2>
            <p className="text-xs sm:text-sm text-[#526058]">
              Email dùng để đăng nhập, khôi phục mật khẩu và nhận cảnh báo bảo mật tài khoản.
            </p>
          </div>

          <button
            type="button"
            onClick={() => {
              if (emailChangeOpen) {
                resetEmailChangeFlow();
              } else {
                setEmailChangeOpen(true);
                setEmailChangeError(null);
              }
            }}
            className="min-h-[40px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs sm:text-sm font-semibold text-[#111C16] inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer shrink-0 self-start"
          >
            <Mail className="w-4 h-4 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
            <span>{emailChangeOpen ? "Đóng lại" : "Thay đổi email"}</span>
          </button>
        </div>

        {/* Current Email Summary Row */}
        <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-4 py-3 flex flex-wrap items-center justify-between gap-2.5">
          <div className="min-w-0 flex items-center gap-2.5">
            <Mail className="w-4 h-4 text-[#526058] shrink-0" strokeWidth={1.7} aria-hidden="true" />
            <span className="text-sm font-semibold text-[#111C16] break-all">
              {user?.identifier || "—"}
            </span>
          </div>

          {isEmailVerified ? (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-xs font-semibold shrink-0">
              <CheckCircle2 className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
              <span>Đã xác minh</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] text-xs font-semibold shrink-0">
              <ShieldAlert className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
              <span>Chưa xác minh</span>
            </span>
          )}
        </div>

        {/* Inline Two-Step Change Email Panel */}
        {emailChangeOpen && (
          <div className="pt-4 border-t border-[#E3E7E4] space-y-4">
            {emailStep === 1 ? (
              <form onSubmit={handleRequestEmailChange} className="space-y-4">
                <div className="space-y-0.5">
                  <p className="text-sm font-semibold text-[#111C16]">
                    Bước 1/2: Xác thực mật khẩu và nhập email mới
                  </p>
                  <p className="text-xs text-[#526058]">
                    Hệ thống sẽ gửi mã xác minh 6 chữ số tới địa chỉ email mới trước khi cập nhật.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <label
                      htmlFor={`${idPrefix}-email-current-pwd`}
                      className="block text-sm font-semibold text-[#111C16]"
                    >
                      Mật khẩu hiện tại
                    </label>
                    <div className="relative">
                      <input
                        id={`${idPrefix}-email-current-pwd`}
                        type={showCurrentPassword ? "text" : "password"}
                        required
                        autoComplete="current-password"
                        value={currentPassword}
                        onChange={(event) => {
                          setCurrentPassword(event.target.value);
                          if (emailChangeError) {
                            setEmailChangeError(null);
                          }
                        }}
                        placeholder="Nhập mật khẩu hiện tại"
                        className="w-full min-h-[42px] pl-3.5 pr-11 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                      />
                      <button
                        type="button"
                        onClick={() => setShowCurrentPassword((prev) => !prev)}
                        aria-label={
                          showCurrentPassword ? "Ẩn mật khẩu hiện tại" : "Hiện mật khẩu hiện tại"
                        }
                        className="absolute right-2 top-1/2 -translate-y-1/2 w-8 h-8 rounded-[7px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors cursor-pointer"
                      >
                        {showCurrentPassword ? (
                          <EyeOff className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                        ) : (
                          <Eye className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor={`${idPrefix}-new-email`}
                      className="block text-sm font-semibold text-[#111C16]"
                    >
                      Địa chỉ email mới
                    </label>
                    <input
                      id={`${idPrefix}-new-email`}
                      type="email"
                      required
                      autoComplete="email"
                      value={newEmail}
                      onChange={(event) => {
                        setNewEmail(event.target.value);
                        if (emailChangeError) {
                          setEmailChangeError(null);
                        }
                      }}
                      placeholder="ten-moi@cuahang.vn"
                      className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm text-[#111C16]"
                    />
                  </div>
                </div>

                {emailChangeError && (
                  <AlertBanner
                    tone="error"
                    description={emailChangeError}
                    closable
                    onClose={() => setEmailChangeError(null)}
                  />
                )}

                <div className="flex flex-wrap items-center justify-end gap-2.5">
                  <button
                    type="button"
                    disabled={requestEmailChangeMutation.isPending}
                    onClick={resetEmailChangeFlow}
                    className="min-h-[42px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-medium text-[#526058] transition-colors cursor-pointer"
                  >
                    Hủy
                  </button>
                  <button
                    type="submit"
                    disabled={
                      !currentPassword ||
                      !newEmail.trim() ||
                      requestEmailChangeMutation.isPending ||
                      resendCooldown > 0
                    }
                    className="min-h-[42px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-45 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
                  >
                    {requestEmailChangeMutation.isPending && (
                      <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                    )}
                    <span>
                      {resendCooldown > 0
                        ? `Thử lại sau ${resendCooldown}s`
                        : "Gửi mã xác minh"}
                    </span>
                  </button>
                </div>
              </form>
            ) : (
              <form onSubmit={handleConfirmEmailChange} className="space-y-4">
                <div className="space-y-1">
                  <p className="text-sm font-semibold text-[#111C16]">
                    Bước 2/2: Nhập mã xác minh gửi tới{" "}
                    <span className="text-[#0F7B4F] break-all">{pendingTargetEmail}</span>
                  </p>
                  <p className="text-xs text-[#526058]">
                    Mã xác minh gồm 6 chữ số có hiệu lực trong 5 phút. Sau khi đổi email, thông báo
                    sẽ được gửi đến cả địa chỉ email cũ và mới.
                  </p>
                </div>

                {devVerificationCode && (
                  <AlertBanner
                    tone="info"
                    title="Mã xác minh môi trường thử nghiệm nội bộ"
                    description={
                      <span className="inline-flex flex-wrap items-center gap-2">
                        <span>Mã xác minh hiện tại:</span>
                        <code className="px-2 py-0.5 rounded-[6px] bg-[#FFFFFF] border border-[#C6DFD2] font-mono text-sm font-bold text-[#0F7B4F] tnum">
                          {devVerificationCode}
                        </code>
                      </span>
                    }
                  />
                )}

                <div className="max-w-[300px] space-y-1.5">
                  <label
                    htmlFor={`${idPrefix}-email-otp`}
                    className="block text-sm font-semibold text-[#111C16]"
                  >
                    Mã xác minh (6 chữ số)
                  </label>
                  <input
                    id={`${idPrefix}-email-otp`}
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    value={otpCode}
                    onChange={(event) => {
                      const digits = event.target.value.replace(/\D/g, "").slice(0, 6);
                      setOtpCode(digits);
                      if (emailChangeError) {
                        setEmailChangeError(null);
                      }
                    }}
                    placeholder="000000"
                    className="w-full min-h-[42px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-base font-semibold tracking-[0.28em] text-[#111C16] tnum"
                  />
                </div>

                {emailChangeError && (
                  <AlertBanner
                    tone="error"
                    description={emailChangeError}
                    closable
                    onClose={() => setEmailChangeError(null)}
                  />
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    <button
                      type="button"
                      disabled={resendCooldown > 0 || requestEmailChangeMutation.isPending}
                      onClick={handleResendEmailOtp}
                      className="inline-flex items-center gap-1.5 font-semibold text-[#0F7B4F] hover:text-[#0B613E] disabled:text-[#6E7B73] disabled:cursor-not-allowed cursor-pointer"
                    >
                      <Clock className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
                      <span>
                        {resendCooldown > 0
                          ? `Gửi lại mã sau ${resendCooldown}s`
                          : requestEmailChangeMutation.isPending
                            ? "Đang gửi lại..."
                            : "Gửi lại mã"}
                      </span>
                    </button>

                    <span className="text-[#D4DCD7]" aria-hidden="true">
                      |
                    </span>

                    <button
                      type="button"
                      disabled={confirmEmailChangeMutation.isPending}
                      onClick={() => {
                        setEmailStep(1);
                        setOtpCode("");
                        setEmailChangeError(null);
                      }}
                      className="font-medium text-[#526058] hover:text-[#111C16] cursor-pointer"
                    >
                      Đổi địa chỉ email khác
                    </button>
                  </div>

                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      disabled={confirmEmailChangeMutation.isPending}
                      onClick={resetEmailChangeFlow}
                      className="min-h-[42px] px-4 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-sm font-medium text-[#526058] transition-colors cursor-pointer"
                    >
                      Hủy
                    </button>
                    <button
                      type="submit"
                      disabled={otpCode.length !== 6 || confirmEmailChangeMutation.isPending}
                      className="min-h-[42px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-45 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
                    >
                      {confirmEmailChangeMutation.isPending && (
                        <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                      )}
                      <span>Xác nhận đổi email</span>
                    </button>
                  </div>
                </div>
              </form>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
