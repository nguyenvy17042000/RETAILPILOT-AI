import {
  ArrowLeft,
  KeyRound,
  Loader2,
  MailCheck,
  ShoppingBag,
} from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { ApiError, apiRequest, type ForgotPasswordResponse } from "../lib/api";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function inputToneClass(hasError: boolean): string {
  return hasError
    ? "border-[#C0362C] bg-[#FEF2F2]/40 text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#C0362C] focus:ring-2 focus:ring-[#C0362C]/15 focus:outline-none"
    : "border-[#E3E7E4] bg-[#FFFFFF] text-[#111C16] placeholder:text-[#6E7B73] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none";
}

function toLocalRoutePath(rawUrl: string): string {
  try {
    const parsed = new URL(rawUrl, window.location.origin);
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return rawUrl;
  }
}

export function ForgotPasswordPage() {
  const [searchParams] = useSearchParams();
  const [identifier, setIdentifier] = useState(() => (searchParams.get("email") ?? "").trim());
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submittedMessage, setSubmittedMessage] = useState<string | null>(null);
  const [devResetUrl, setDevResetUrl] = useState<string | null>(null);

  const emailRef = useRef<HTMLInputElement>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setErrorMessage(null);
    setFieldError(null);

    const cleaned = identifier.trim();
    if (!cleaned) {
      setFieldError("Vui lòng nhập địa chỉ email đã đăng ký.");
      emailRef.current?.focus();
      return;
    }
    if (!EMAIL_RE.test(cleaned)) {
      setFieldError("Vui lòng nhập địa chỉ email hợp lệ (ví dụ: ten@cuahang.vn).");
      emailRef.current?.focus();
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiRequest<ForgotPasswordResponse>("/api/v1/auth/forgot-password", {
        method: "POST",
        json: { identifier: cleaned },
      });
      setSubmittedMessage(
        res.message ||
          "Nếu email tồn tại trong hệ thống, liên kết đặt lại mật khẩu đã được gửi (hiệu lực 15 phút)."
      );
      setDevResetUrl(res.dev_reset_url ?? null);
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
      } else {
        setErrorMessage("Không thể gửi yêu cầu đặt lại mật khẩu. Vui lòng thử lại.");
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
          {submittedMessage ? (
            <div className="space-y-5">
              <div className="flex flex-col items-center text-center space-y-2.5">
                <div className="w-12 h-12 rounded-[12px] bg-[#EBF4EF] border border-[#D5EDE1] text-[#0F7B4F] inline-flex items-center justify-center">
                  <MailCheck className="w-6 h-6" strokeWidth={1.6} aria-hidden="true" />
                </div>
                <div className="space-y-1.5">
                  <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
                    Kiểm tra hộp thư của bạn
                  </h1>
                  <p role="status" className="text-sm text-[#526058] leading-relaxed">
                    {submittedMessage}
                  </p>
                </div>
              </div>

              <div className="rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] px-3.5 py-3 text-xs text-[#526058] leading-relaxed">
                Nếu chưa thấy email trong hộp thư đến, hãy kiểm tra thêm mục Thư rác (Spam) hoặc
                thử gửi lại với địa chỉ email khác.
              </div>

              {devResetUrl && (
                <div
                  role="note"
                  className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-3 text-xs text-[#111C16] space-y-1.5"
                >
                  <p className="font-semibold text-[#B45309]">Chế độ test nội bộ</p>
                  <Link
                    to={toLocalRoutePath(devResetUrl)}
                    className="inline-flex items-center font-semibold text-[#0F7B4F] hover:text-[#0B613E] hover:underline break-all"
                  >
                    Mở liên kết đặt lại mật khẩu (chế độ test nội bộ)
                  </Link>
                </div>
              )}

              <div className="space-y-2.5 pt-1">
                <Link
                  to="/login"
                  className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center transition-colors duration-150"
                >
                  Quay lại đăng nhập
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setSubmittedMessage(null);
                    setDevResetUrl(null);
                    setErrorMessage(null);
                  }}
                  className="w-full min-h-[44px] px-4 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#526058] hover:text-[#111C16] transition-colors duration-150 cursor-pointer"
                >
                  Thử lại với email khác
                </button>
              </div>
            </div>
          ) : (
            <>
              <div className="space-y-2.5">
                <div className="w-11 h-11 rounded-[12px] bg-[#EBF4EF] border border-[#D5EDE1] text-[#0F7B4F] inline-flex items-center justify-center">
                  <KeyRound className="w-5 h-5" strokeWidth={1.6} aria-hidden="true" />
                </div>
                <div className="space-y-1">
                  <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
                    Quên mật khẩu?
                  </h1>
                  <p className="text-sm text-[#526058] leading-relaxed">
                    Nhập địa chỉ email đã đăng ký. Chúng tôi sẽ gửi liên kết đặt lại mật khẩu có
                    hiệu lực trong 15 phút.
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
                    htmlFor="forgot-email"
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Email đã đăng ký
                  </label>
                  <input
                    ref={emailRef}
                    id="forgot-email"
                    name="identifier"
                    type="email"
                    inputMode="email"
                    autoComplete="email"
                    required
                    aria-invalid={Boolean(fieldError)}
                    aria-describedby={fieldError ? "forgot-email-error" : undefined}
                    value={identifier}
                    onChange={(e) => {
                      setIdentifier(e.target.value);
                      if (fieldError) {
                        setFieldError(null);
                      }
                    }}
                    placeholder="Nhập địa chỉ email của bạn"
                    className={`w-full min-h-[44px] px-3.5 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                      Boolean(fieldError)
                    )}`}
                  />
                  {fieldError && (
                    <p id="forgot-email-error" role="alert" className="text-xs text-[#C0362C]">
                      {fieldError}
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
                  <span>
                    {submitting ? "Đang gửi liên kết..." : "Gửi liên kết đặt lại mật khẩu"}
                  </span>
                </button>
              </form>

              <p className="text-center text-sm text-[#526058] pt-3 border-t border-[#E3E7E4]">
                Nhớ mật khẩu rồi?{" "}
                <Link to="/login" className="font-semibold text-[#0F7B4F] hover:underline">
                  Quay lại đăng nhập
                </Link>
              </p>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
