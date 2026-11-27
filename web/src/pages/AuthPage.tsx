import {
  ArrowLeft,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  ShoppingBag,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { LegalModal, type LegalDocKind } from "../components/LegalModal";
import { PasswordStrengthChecklist } from "../components/PasswordStrengthChecklist";
import { ApiError } from "../lib/api";
import { useAuth } from "../lib/auth";
import { PASSWORD_POLICY_HINT, validateNewPassword } from "../lib/passwordPolicy";
import { parsePlanCode, setPreferredPlan } from "../lib/planIntent";

export interface AuthPageProps {
  mode: "login" | "register";
}

type FieldErrors = {
  fullName?: string;
  identifier?: string;
  password?: string;
};

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function inputToneClass(hasError: boolean): string {
  return hasError
    ? "border-[#C0362C] bg-[#FEF2F2]/40 text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#C0362C] focus:ring-2 focus:ring-[#C0362C]/15 focus:outline-none"
    : "border-[#E3E7E4] bg-[#FFFFFF] text-[#111C16] placeholder:text-[#6E7B73] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none";
}

export function AuthPage({ mode }: AuthPageProps) {
  const { user, store, loading, isPublicSandbox, login, register } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const planFromUrl = parsePlanCode(searchParams.get("plan"));
  const isResetSuccess = searchParams.get("reset") === "success";

  useEffect(() => {
    if (planFromUrl) {
      setPreferredPlan(planFromUrl);
    }
  }, [planFromUrl]);

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});

  // Legal modal state (preserves form inputs when opened mid-registration)
  const [legalDoc, setLegalDoc] = useState<LegalDocKind>(null);

  const fullNameRef = useRef<HTMLInputElement>(null);
  const identifierRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  const isRegister = mode === "register";

  // Clear validation banners when toggling tabs while preserving typed form fields
  useEffect(() => {
    setErrorMessage(null);
    setFieldErrors({});
  }, [mode]);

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

  if (!loading && !submitting && user && !isPublicSandbox) {
    const role = (user.role || "owner").toLowerCase();
    if (role === "admin") {
      return <Navigate to="/admin" replace />;
    }
    if (user.email_verified === false) {
      return <Navigate to="/verify-email" replace />;
    }
    if (role !== "staff" && store && store.active_upload_id === null) {
      return <Navigate to="/app/connect" replace />;
    }
    if (planFromUrl && role !== "staff") {
      return <Navigate to={`/app/settings?section=billing&plan=${planFromUrl}`} replace />;
    }
    return <Navigate to="/app" replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setErrorMessage(null);

    const nextErrors: FieldErrors = {};
    const cleanedIdentifier = identifier.trim();
    const cleanedFullName = fullName.trim();

    if (isRegister) {
      if (!cleanedFullName) {
        nextErrors.fullName = "Vui lòng nhập họ và tên của bạn.";
      }
      if (!cleanedIdentifier) {
        nextErrors.identifier = "Vui lòng nhập email của bạn.";
      } else if (!EMAIL_RE.test(cleanedIdentifier)) {
        nextErrors.identifier = "Vui lòng nhập địa chỉ email hợp lệ (ví dụ: ten@cuahang.vn).";
      }
      const pwdError = validateNewPassword(password, {
        identifier: cleanedIdentifier,
        fieldLabel: "Mật khẩu",
      });
      if (pwdError) {
        nextErrors.password = pwdError;
      }
    } else {
      if (!cleanedIdentifier) {
        nextErrors.identifier = "Vui lòng nhập email đăng nhập.";
      }
      if (!password) {
        nextErrors.password = "Vui lòng nhập mật khẩu.";
      }
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      if (nextErrors.fullName) {
        fullNameRef.current?.focus();
      } else if (nextErrors.identifier) {
        identifierRef.current?.focus();
      } else if (nextErrors.password) {
        passwordRef.current?.focus();
      }
      return;
    }

    setFieldErrors({});
    setSubmitting(true);
    try {
      if (isRegister) {
        const res = await register({
          identifier: cleanedIdentifier,
          password,
          full_name: cleanedFullName,
          business_type: "grocery",
          pos_source: "kiotviet",
        });
        if (res.user.email_verified === false) {
          navigate("/verify-email", {
            replace: true,
            state: {
              devVerificationCode: res.dev_verification_code ?? null,
              resendAfterSeconds: res.otp_resend_after_seconds ?? 60,
            },
          });
        } else {
          navigate("/app/connect", { replace: true });
        }
      } else {
        const res = await login({
          identifier: cleanedIdentifier,
          password,
        });
        const role = (res.user.role || "owner").toLowerCase();
        if (role === "admin") {
          navigate("/admin", { replace: true });
        } else if (res.user.email_verified === false) {
          navigate("/verify-email", { replace: true });
        } else if (role !== "staff" && res.store && res.store.active_upload_id === null) {
          navigate("/app/connect", { replace: true });
        } else if (planFromUrl && role !== "staff") {
          navigate(`/app/settings?section=billing&plan=${planFromUrl}`, { replace: true });
        } else {
          navigate("/app", { replace: true });
        }
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
      } else {
        setErrorMessage("Không thể kết nối tới máy chủ. Vui lòng thử lại.");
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
            to="/"
            className="min-h-[36px] px-3 rounded-[8px] inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors duration-150"
          >
            <ArrowLeft className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            <span>Về trang giới thiệu</span>
          </Link>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 py-6 lg:py-8">
        <div className="w-full max-w-[444px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_4px_20px_rgba(17,28,22,0.04)] rounded-[14px] p-5 sm:p-8 space-y-5">
          {/* Unified Mode Switch Tabs — mouse click clears stray focus outline, keyboard Tab keeps focus-visible ring */}
          <div
            role="tablist"
            aria-label="Chuyển đổi Đăng nhập và Đăng ký"
            className="grid grid-cols-2 gap-1 p-1 rounded-[10px] bg-[#ECEFED] border border-[#E3E7E4]"
          >
            <Link
              to={planFromUrl ? `/login?plan=${planFromUrl}` : "/login"}
              role="tab"
              aria-selected={!isRegister}
              onClick={(event) => {
                if (event.detail > 0) {
                  event.currentTarget.blur();
                }
              }}
              className={`min-h-[38px] rounded-[8px] inline-flex items-center justify-center text-sm transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0F7B4F] focus-visible:ring-offset-1 ${
                !isRegister
                  ? "bg-[#FFFFFF] text-[#111C16] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
                  : "text-[#526058] hover:text-[#111C16] font-medium"
              }`}
            >
              Đăng nhập
            </Link>
            <Link
              to={planFromUrl ? `/register?plan=${planFromUrl}` : "/register"}
              role="tab"
              aria-selected={isRegister}
              onClick={(event) => {
                if (event.detail > 0) {
                  event.currentTarget.blur();
                }
              }}
              className={`min-h-[38px] rounded-[8px] inline-flex items-center justify-center text-sm transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0F7B4F] focus-visible:ring-offset-1 ${
                isRegister
                  ? "bg-[#FFFFFF] text-[#111C16] font-semibold shadow-[0_1px_2px_rgba(17,28,22,0.08)]"
                  : "text-[#526058] hover:text-[#111C16] font-medium"
              }`}
            >
              Đăng ký
            </Link>
          </div>

          <div className="space-y-1">
            <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
              {isRegister ? "Tạo tài khoản" : "Chào mừng trở lại"}
            </h1>
            <p className="text-sm text-[#526058] leading-relaxed">
              {isRegister
                ? "Dùng thử miễn phí 14 ngày đầy đủ tính năng cho cửa hàng của bạn — hỗ trợ KiotViet và tệp Excel / CSV."
                : "Đăng nhập để xem dự báo bán hàng và lên đơn nhập hàng theo vốn."}
            </p>
          </div>

          {errorMessage && (
            <AlertBanner
              tone="error"
              description={errorMessage}
              className="py-2.5 px-3.5"
            />
          )}

          {!isRegister && isResetSuccess && (
            <div
              role="status"
              className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-3.5 py-2.5 text-sm font-medium text-[#111C16] flex items-center gap-2"
            >
              <CheckCircle2 className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.6} aria-hidden="true" />
              <span>Đã đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới.</span>
            </div>
          )}

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4" noValidate>
            {isRegister && (
              <div className="space-y-2">
                <label
                  htmlFor="auth-full-name"
                  className="block text-[13px] font-semibold text-[#111C16]"
                >
                  Họ và tên
                </label>
                <input
                  ref={fullNameRef}
                  id="auth-full-name"
                  name="full_name"
                  type="text"
                  autoComplete="name"
                  required
                  aria-invalid={Boolean(fieldErrors.fullName)}
                  aria-describedby={fieldErrors.fullName ? "auth-full-name-error" : undefined}
                  value={fullName}
                  onChange={(e) => {
                    setFullName(e.target.value);
                    clearFieldError("fullName");
                  }}
                  placeholder="Nguyễn Thị Lan"
                  className={`w-full min-h-[44px] px-3.5 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                    Boolean(fieldErrors.fullName)
                  )}`}
                />
                {fieldErrors.fullName && (
                  <p id="auth-full-name-error" role="alert" className="text-xs text-[#C0362C]">
                    {fieldErrors.fullName}
                  </p>
                )}
              </div>
            )}

            <div className="space-y-2">
              <label
                htmlFor="auth-identifier"
                className="block text-[13px] font-semibold text-[#111C16]"
              >
                {isRegister ? "Email" : "Email đăng nhập"}
              </label>
              <input
                ref={identifierRef}
                id="auth-identifier"
                name="identifier"
                type="email"
                autoComplete={isRegister ? "email" : "username"}
                inputMode="email"
                required
                aria-invalid={Boolean(fieldErrors.identifier)}
                aria-describedby={fieldErrors.identifier ? "auth-identifier-error" : undefined}
                value={identifier}
                onChange={(e) => {
                  setIdentifier(e.target.value);
                  clearFieldError("identifier");
                }}
                placeholder={isRegister ? "Nhập địa chỉ email" : "Nhập email đăng nhập"}
                className={`w-full min-h-[44px] px-3.5 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                  Boolean(fieldErrors.identifier)
                )}`}
              />
              {fieldErrors.identifier && (
                <p id="auth-identifier-error" role="alert" className="text-xs text-[#C0362C]">
                  {fieldErrors.identifier}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <label
                htmlFor="auth-password"
                className="block text-[13px] font-semibold text-[#111C16]"
              >
                Mật khẩu
              </label>
              <div className="relative">
                <input
                  ref={passwordRef}
                  id="auth-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete={isRegister ? "new-password" : "current-password"}
                  minLength={isRegister ? 8 : undefined}
                  required
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? "auth-password-error" : undefined}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    clearFieldError("password");
                  }}
                  placeholder={isRegister ? PASSWORD_POLICY_HINT : "Nhập mật khẩu"}
                  className={`w-full min-h-[44px] pl-3.5 pr-11 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                    Boolean(fieldErrors.password)
                  )}`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                  className="absolute right-0 top-0 min-w-[44px] min-h-[44px] inline-flex items-center justify-center text-[#526058] hover:text-[#111C16] rounded-r-[10px] cursor-pointer"
                >
                  {showPassword ? (
                    <EyeOff className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                  ) : (
                    <Eye className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                  )}
                </button>
              </div>
              {fieldErrors.password && (
                <p id="auth-password-error" role="alert" className="text-xs text-[#C0362C]">
                  {fieldErrors.password}
                </p>
              )}
              {isRegister && password.length > 0 && (
                <PasswordStrengthChecklist password={password} identifier={identifier} />
              )}

              {!isRegister && (
                <div className="flex justify-end pt-0.5">
                  <Link
                    to={
                      identifier.trim() && EMAIL_RE.test(identifier.trim())
                        ? `/forgot-password?email=${encodeURIComponent(identifier.trim())}`
                        : "/forgot-password"
                    }
                    className="text-[13px] font-medium text-[#0F7B4F] hover:text-[#0B613E] hover:underline"
                  >
                    Quên mật khẩu?
                  </Link>
                </div>
              )}
            </div>

            {isRegister && (
              <p className="text-xs text-[#526058] leading-relaxed">
                Bằng việc đăng ký, bạn đồng ý với{" "}
                <button
                  type="button"
                  onClick={() => setLegalDoc("terms")}
                  className="text-[#0F7B4F] hover:underline font-medium cursor-pointer"
                >
                  Điều khoản sử dụng
                </button>{" "}
                và{" "}
                <button
                  type="button"
                  onClick={() => setLegalDoc("privacy")}
                  className="text-[#0F7B4F] hover:underline font-medium cursor-pointer"
                >
                  Chính sách quyền riêng tư
                </button>
                .
              </p>
            )}

            <button
              type="submit"
              disabled={submitting}
              aria-busy={submitting}
              className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
            >
              {submitting && (
                <Loader2 className="w-4 h-4 animate-spin shrink-0" strokeWidth={1.8} aria-hidden="true" />
              )}
              <span>
                {submitting
                  ? isRegister
                    ? "Đang tạo tài khoản..."
                    : "Đang đăng nhập..."
                  : isRegister
                    ? "Tạo tài khoản miễn phí"
                    : "Đăng nhập"}
              </span>
            </button>
          </form>

          <p className="text-center text-sm text-[#526058] pt-3 border-t border-[#E3E7E4]">
            {isRegister ? (
              <>
                Đã có tài khoản?{" "}
                <Link
                  to={planFromUrl ? `/login?plan=${planFromUrl}` : "/login"}
                  className="font-semibold text-[#0F7B4F] hover:underline"
                >
                  Đăng nhập
                </Link>
              </>
            ) : (
              <>
                Chưa có tài khoản?{" "}
                <Link
                  to={planFromUrl ? `/register?plan=${planFromUrl}` : "/register"}
                  className="font-semibold text-[#0F7B4F] hover:underline"
                >
                  Đăng ký
                </Link>
              </>
            )}
          </p>
          <p className="text-center text-xs text-[#526058] pt-1">
            Chưa muốn tạo tài khoản?{" "}
            <Link to="/demo" className="font-semibold text-[#0F7B4F] hover:underline">
              Xem thử cửa hàng mẫu không cần đăng ký →
            </Link>
          </p>
        </div>
      </main>

      {/* Shared Legal Modal (Terms of Use / Privacy Policy) */}
      <LegalModal doc={legalDoc} onClose={() => setLegalDoc(null)} />
    </div>
  );
}
