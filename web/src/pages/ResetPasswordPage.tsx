import {
  AlertCircle,
  ArrowLeft,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  ShoppingBag,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { PasswordStrengthChecklist } from "../components/PasswordStrengthChecklist";
import {
  ApiError,
  apiRequest,
  type ResetPasswordResponse,
  type ResetPasswordValidateResponse,
} from "../lib/api";
import {
  MIN_PASSWORD_LENGTH,
  PASSWORD_POLICY_HINT,
  validateNewPassword,
} from "../lib/passwordPolicy";

type ValidationStatus = "loading" | "valid" | "invalid";

type FieldErrors = {
  newPassword?: string;
  confirmPassword?: string;
};

function inputToneClass(hasError: boolean): string {
  return hasError
    ? "border-[#C0362C] bg-[#FEF2F2]/40 text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#C0362C] focus:ring-2 focus:ring-[#C0362C]/15 focus:outline-none"
    : "border-[#E3E7E4] bg-[#FFFFFF] text-[#111C16] placeholder:text-[#6E7B73] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none";
}

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = (searchParams.get("token") ?? "").trim();

  const [validationStatus, setValidationStatus] = useState<ValidationStatus>(() =>
    token ? "loading" : "invalid"
  );
  const [validationMessage, setValidationMessage] = useState<string>(() =>
    token
      ? ""
      : "Liên kết đặt lại mật khẩu không hợp lệ hoặc thiếu mã xác thực."
  );

  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const newPasswordRef = useRef<HTMLInputElement>(null);
  const confirmPasswordRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!token) {
      setValidationStatus("invalid");
      setValidationMessage("Liên kết đặt lại mật khẩu không hợp lệ hoặc thiếu mã xác thực.");
      return;
    }

    const controller = new AbortController();
    setValidationStatus("loading");
    setValidationMessage("");

    void (async () => {
      try {
        const res = await apiRequest<ResetPasswordValidateResponse>(
          `/api/v1/auth/reset-password/validate?token=${encodeURIComponent(token)}`,
          {
            method: "GET",
            signal: controller.signal,
          }
        );
        if (controller.signal.aborted) {
          return;
        }
        if (res.valid) {
          setValidationStatus("valid");
        } else {
          setValidationStatus("invalid");
          setValidationMessage(
            res.message || "Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn."
          );
        }
      } catch (err) {
        if (controller.signal.aborted) {
          return;
        }
        setValidationStatus("invalid");
        setValidationMessage(
          err instanceof ApiError
            ? err.detail
            : "Không thể kiểm tra liên kết đặt lại mật khẩu. Vui lòng thử lại."
        );
      }
    })();

    return () => {
      controller.abort();
    };
  }, [token]);

  const clearFieldError = (field: keyof FieldErrors) => {
    setFieldErrors((prev) => {
      if (!prev[field]) {
        return prev;
      }
      const next = { ...prev };
      delete next[field];
      return next;
    });
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setErrorMessage(null);

    const nextErrors: FieldErrors = {};
    const pwdError = validateNewPassword(newPassword, { fieldLabel: "Mật khẩu mới" });
    if (pwdError) {
      nextErrors.newPassword = pwdError;
    }

    if (!confirmPassword) {
      nextErrors.confirmPassword = "Vui lòng xác nhận mật khẩu mới.";
    } else if (confirmPassword !== newPassword) {
      nextErrors.confirmPassword = "Mật khẩu xác nhận không khớp.";
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      if (nextErrors.newPassword) {
        newPasswordRef.current?.focus();
      } else if (nextErrors.confirmPassword) {
        confirmPasswordRef.current?.focus();
      }
      return;
    }

    setFieldErrors({});
    setSubmitting(true);
    try {
      await apiRequest<ResetPasswordResponse>("/api/v1/auth/reset-password", {
        method: "POST",
        json: {
          token,
          new_password: newPassword,
        },
      });
      navigate("/login?reset=success", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
      } else {
        setErrorMessage("Không thể đặt lại mật khẩu lúc này. Vui lòng thử lại.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F6F7F6] text-[#111C16] flex flex-col">
      <header className="h-14 bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#E3E7E4]">
        <div className="max-w-[1200px] h-full mx-auto px-4 lg:px-6 flex items-center justify-between gap-4">
          <Link to="/" className="inline-flex items-center gap-2.5 min-h-[40px]">
            <span className="w-8 h-8 rounded-[8px] bg-[#0F7B4F] text-[#FFFFFF] inline-flex items-center justify-center">
              <ShoppingBag className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            </span>
            <span className="text-[15px] font-semibold tracking-[-0.01em] text-[#111C16]">
              RetailPilot AI
            </span>
          </Link>

          <Link
            to="/login"
            className="min-h-[40px] px-3 rounded-[8px] inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors duration-150"
          >
            <ArrowLeft className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            <span>Quay lại đăng nhập</span>
          </Link>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 py-6 lg:py-8">
        <div className="w-full max-w-[444px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_4px_20px_rgba(17,28,22,0.04)] rounded-[14px] p-5 sm:p-8 space-y-5">
          {validationStatus === "loading" && (
            <div className="py-8 flex flex-col items-center justify-center text-center gap-3">
              <Loader2
                className="w-6 h-6 animate-spin text-[#0F7B4F]"
                strokeWidth={1.8}
                aria-hidden="true"
              />
              <p className="text-sm font-medium text-[#526058]">
                Đang kiểm tra liên kết đặt lại mật khẩu...
              </p>
            </div>
          )}

          {validationStatus === "invalid" && (
            <div className="space-y-5">
              <div className="flex flex-col items-center text-center space-y-2.5">
                <div className="w-12 h-12 rounded-[12px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] inline-flex items-center justify-center">
                  <AlertCircle className="w-6 h-6" strokeWidth={1.6} aria-hidden="true" />
                </div>
                <div className="space-y-1.5">
                  <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
                    Liên kết không hợp lệ
                  </h1>
                  <p role="alert" className="text-sm text-[#526058] leading-relaxed">
                    {validationMessage ||
                      "Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn."}
                  </p>
                </div>
              </div>

              <p className="text-xs text-center text-[#6E7B73]">
                Mỗi liên kết đặt lại mật khẩu chỉ có hiệu lực trong 15 phút và chỉ dùng được một
                lần.
              </p>

              <div className="space-y-2.5">
                <Link
                  to="/forgot-password"
                  className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center transition-colors duration-150"
                >
                  Yêu cầu liên kết mới
                </Link>
                <Link
                  to="/login"
                  className="w-full min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#526058] hover:text-[#111C16] inline-flex items-center justify-center transition-colors duration-150"
                >
                  Quay lại đăng nhập
                </Link>
              </div>
            </div>
          )}

          {validationStatus === "valid" && (
            <>
              <div className="space-y-2.5">
                <div className="w-11 h-11 rounded-[12px] bg-[#EBF4EF] border border-[#D5EDE1] text-[#0F7B4F] inline-flex items-center justify-center">
                  <KeyRound className="w-5 h-5" strokeWidth={1.6} aria-hidden="true" />
                </div>
                <div className="space-y-1">
                  <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
                    Đặt mật khẩu mới
                  </h1>
                  <p className="text-sm text-[#526058] leading-relaxed">
                    {PASSWORD_POLICY_HINT}. Sau khi cập nhật, toàn bộ phiên đăng nhập cũ sẽ được đăng xuất để bảo vệ tài khoản.
                  </p>
                </div>
              </div>

              {errorMessage && (
                <AlertBanner
                  tone="error"
                  description={errorMessage}
                  className="py-2.5 px-3.5"
                />
              )}

              <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
                <div className="space-y-2">
                  <label
                    htmlFor="reset-new-password"
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Mật khẩu mới
                  </label>
                  <div className="relative">
                    <input
                      ref={newPasswordRef}
                      id="reset-new-password"
                      name="new_password"
                      type={showNewPassword ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={MIN_PASSWORD_LENGTH}
                      required
                      aria-invalid={Boolean(fieldErrors.newPassword)}
                      aria-describedby={
                        fieldErrors.newPassword ? "reset-new-password-error" : undefined
                      }
                      value={newPassword}
                      onChange={(e) => {
                        setNewPassword(e.target.value);
                        clearFieldError("newPassword");
                      }}
                      placeholder={PASSWORD_POLICY_HINT}
                      className={`w-full min-h-[44px] pl-3.5 pr-11 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                        Boolean(fieldErrors.newPassword)
                      )}`}
                    />
                    <button
                      type="button"
                      onClick={() => setShowNewPassword((prev) => !prev)}
                      aria-label={showNewPassword ? "Ẩn mật khẩu mới" : "Hiện mật khẩu mới"}
                      className="absolute right-0 top-0 min-w-[44px] min-h-[44px] inline-flex items-center justify-center text-[#526058] hover:text-[#111C16] rounded-r-[10px] cursor-pointer"
                    >
                      {showNewPassword ? (
                        <EyeOff className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                      ) : (
                        <Eye className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                      )}
                    </button>
                  </div>
                  {fieldErrors.newPassword && (
                    <p
                      id="reset-new-password-error"
                      role="alert"
                      className="text-xs text-[#C0362C]"
                    >
                      {fieldErrors.newPassword}
                    </p>
                  )}
                  {(newPassword.length > 0 || confirmPassword.length > 0) && (
                    <PasswordStrengthChecklist
                      password={newPassword}
                      confirmPassword={confirmPassword}
                      showConfirmCheck
                    />
                  )}
                </div>

                <div className="space-y-2">
                  <label
                    htmlFor="reset-confirm-password"
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Xác nhận mật khẩu mới
                  </label>
                  <div className="relative">
                    <input
                      ref={confirmPasswordRef}
                      id="reset-confirm-password"
                      name="confirm_password"
                      type={showConfirmPassword ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={8}
                      required
                      aria-invalid={Boolean(fieldErrors.confirmPassword)}
                      aria-describedby={
                        fieldErrors.confirmPassword ? "reset-confirm-password-error" : undefined
                      }
                      value={confirmPassword}
                      onChange={(e) => {
                        setConfirmPassword(e.target.value);
                        clearFieldError("confirmPassword");
                      }}
                      placeholder="Nhập lại mật khẩu mới"
                      className={`w-full min-h-[44px] pl-3.5 pr-11 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                        Boolean(fieldErrors.confirmPassword)
                      )}`}
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirmPassword((prev) => !prev)}
                      aria-label={
                        showConfirmPassword
                          ? "Ẩn mật khẩu xác nhận"
                          : "Hiện mật khẩu xác nhận"
                      }
                      className="absolute right-0 top-0 min-w-[44px] min-h-[44px] inline-flex items-center justify-center text-[#526058] hover:text-[#111C16] rounded-r-[10px] cursor-pointer"
                    >
                      {showConfirmPassword ? (
                        <EyeOff className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                      ) : (
                        <Eye className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                      )}
                    </button>
                  </div>
                  {fieldErrors.confirmPassword && (
                    <p
                      id="reset-confirm-password-error"
                      role="alert"
                      className="text-xs text-[#C0362C]"
                    >
                      {fieldErrors.confirmPassword}
                    </p>
                  )}
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  aria-busy={submitting}
                  className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
                >
                  {submitting && (
                    <Loader2
                      className="w-4 h-4 animate-spin shrink-0"
                      strokeWidth={1.8}
                      aria-hidden="true"
                    />
                  )}
                  <span>{submitting ? "Đang cập nhật..." : "Cập nhật mật khẩu"}</span>
                </button>
              </form>

              <p className="text-center text-sm text-[#526058] pt-3 border-t border-[#E3E7E4]">
                Liên kết gặp sự cố?{" "}
                <Link
                  to="/forgot-password"
                  className="font-semibold text-[#0F7B4F] hover:underline"
                >
                  Yêu cầu liên kết mới
                </Link>
              </p>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
