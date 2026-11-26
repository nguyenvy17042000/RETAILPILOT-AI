import {
  ArrowLeft,
  CheckCircle2,
  Loader2,
  LogOut,
  MailCheck,
  ShoppingBag,
} from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import {
  ApiError,
  apiRequest,
  type AuthMeResponse,
  type ChangeUnverifiedEmailResponse,
  type ResendVerificationResponse,
} from "../lib/api";
import { useAuth } from "../lib/auth";

interface VerifyEmailLocationState {
  devVerificationCode?: string | null;
  resendAfterSeconds?: number;
}

const CODE_LENGTH = 6;
const EMPTY_DIGITS: string[] = ["", "", "", "", "", ""];
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function inputToneClass(hasError: boolean): string {
  return hasError
    ? "border-[#C0362C] bg-[#FEF2F2]/40 text-[#111C16] placeholder:text-[#6E7B73] focus:border-[#C0362C] focus:ring-2 focus:ring-[#C0362C]/15 focus:outline-none"
    : "border-[#E3E7E4] bg-[#FFFFFF] text-[#111C16] placeholder:text-[#6E7B73] hover:border-[#C7D0CA] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none";
}

function getInitialCooldown(state: VerifyEmailLocationState | null): number {
  if (state && typeof state.resendAfterSeconds === "number" && Number.isFinite(state.resendAfterSeconds)) {
    return Math.max(0, Math.floor(state.resendAfterSeconds));
  }
  if (state) {
    return 60;
  }
  return 0;
}

export function VerifyEmailPage() {
  const { user, store, loading, logout, refreshMe, applyAuthResponse } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const locationState = (location.state as VerifyEmailLocationState | null) ?? null;

  const [digits, setDigits] = useState<string[]>(EMPTY_DIGITS);
  const [verifying, setVerifying] = useState(false);
  const [resending, setResending] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [cooldown, setCooldown] = useState<number>(() => getInitialCooldown(locationState));
  const [devCode, setDevCode] = useState<string | null>(
    () => locationState?.devVerificationCode ?? null
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  // Inline email edit state for fixing a mistyped signup email
  const [editEmailOpen, setEditEmailOpen] = useState(false);
  const [newEmail, setNewEmail] = useState("");
  const [changingEmail, setChangingEmail] = useState(false);
  const [editEmailError, setEditEmailError] = useState<string | null>(null);

  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);
  const newEmailInputRef = useRef<HTMLInputElement | null>(null);
  const cooldownBootstrappedRef = useRef<boolean>(Boolean(locationState));

  // If user landed directly after registration (e.g. refresh within 60s), align initial cooldown smoothly
  useEffect(() => {
    if (cooldownBootstrappedRef.current || !user || user.email_verified !== false) {
      return;
    }
    cooldownBootstrappedRef.current = true;
    const createdMs = Date.parse(user.created_at);
    if (Number.isFinite(createdMs)) {
      const elapsedSec = (Date.now() - createdMs) / 1000;
      if (elapsedSec >= 0 && elapsedSec < 60) {
        setCooldown(Math.ceil(60 - elapsedSec));
      }
    }
  }, [user]);

  // Live 1-second resend cooldown timer
  useEffect(() => {
    if (cooldown <= 0) {
      return;
    }
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown > 0]);

  // Focus first verification code input on mount once unverified user is ready
  useEffect(() => {
    if (!loading && user && user.email_verified === false && !editEmailOpen) {
      inputRefs.current[0]?.focus();
    }
  }, [loading, user?.id, user?.email_verified, editEmailOpen]);

  // Focus inline email input when opened
  useEffect(() => {
    if (editEmailOpen) {
      newEmailInputRef.current?.focus();
    }
  }, [editEmailOpen]);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#F6F7F6] flex items-center justify-center p-6">
        <div className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] px-5 py-4 text-sm font-medium text-[#526058] inline-flex items-center gap-2.5">
          <Loader2
            className="w-4 h-4 animate-spin text-[#0F7B4F] shrink-0"
            strokeWidth={1.8}
            aria-hidden="true"
          />
          <span>Đang kiểm tra trạng thái tài khoản...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  const role = (user.role || "owner").toLowerCase();
  if (role === "admin") {
    return <Navigate to="/admin" replace />;
  }

  if (user.email_verified !== false) {
    const nextPath =
      role !== "staff" && store && store.active_upload_id === null ? "/app/connect" : "/app";
    return <Navigate to={nextPath} replace />;
  }

  const verificationCode = digits.join("");
  const isComplete = verificationCode.length === CODE_LENGTH && /^\d{6}$/.test(verificationCode);

  const handleDigitChange = (index: number, rawValue: string) => {
    const onlyDigits = rawValue.replace(/\D/g, "");
    setErrorMessage(null);

    if (!onlyDigits) {
      setDigits((prev) => {
        const next = [...prev];
        next[index] = "";
        return next;
      });
      return;
    }

    if (onlyDigits.length === 1) {
      setDigits((prev) => {
        const next = [...prev];
        next[index] = onlyDigits;
        return next;
      });
      if (index < CODE_LENGTH - 1) {
        inputRefs.current[index + 1]?.focus();
      }
      return;
    }

    // Handle typing over an existing single digit smoothly (e.g. "12" when box already had "1")
    const currentVal = digits[index];
    if (onlyDigits.length === 2 && currentVal) {
      const nextChar =
        onlyDigits[0] === currentVal
          ? onlyDigits[1]
          : onlyDigits[1] === currentVal
            ? onlyDigits[0]
            : onlyDigits.slice(-1);
      setDigits((prev) => {
        const next = [...prev];
        next[index] = nextChar;
        return next;
      });
      if (index < CODE_LENGTH - 1) {
        inputRefs.current[index + 1]?.focus();
      }
      return;
    }

    // Handle multi-digit mobile autofill / paste via onChange (when maxLength is not restricting box 0)
    const startIdx = onlyDigits.length >= CODE_LENGTH ? 0 : index;
    const next = onlyDigits.length >= CODE_LENGTH ? [...EMPTY_DIGITS] : [...digits];
    const chars = onlyDigits.slice(0, CODE_LENGTH - startIdx).split("");
    chars.forEach((ch, offset) => {
      next[startIdx + offset] = ch;
    });
    setDigits(next);
    const focusIdx = Math.min(startIdx + chars.length, CODE_LENGTH - 1);
    inputRefs.current[focusIdx]?.focus();
  };

  const handleDigitKeyDown = (index: number, event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Backspace") {
      event.preventDefault();
      setErrorMessage(null);
      if (digits[index]) {
        setDigits((prev) => {
          const next = [...prev];
          next[index] = "";
          return next;
        });
      } else if (index > 0) {
        setDigits((prev) => {
          const next = [...prev];
          next[index - 1] = "";
          return next;
        });
        inputRefs.current[index - 1]?.focus();
      }
      return;
    }

    if (event.key === "Delete") {
      event.preventDefault();
      setErrorMessage(null);
      setDigits((prev) => {
        const next = [...prev];
        next[index] = "";
        return next;
      });
      return;
    }

    if (event.key === "ArrowLeft") {
      event.preventDefault();
      if (index > 0) {
        inputRefs.current[index - 1]?.focus();
      }
      return;
    }

    if (event.key === "ArrowRight") {
      event.preventDefault();
      if (index < CODE_LENGTH - 1) {
        inputRefs.current[index + 1]?.focus();
      }
      return;
    }

    if (event.key === "Home") {
      event.preventDefault();
      inputRefs.current[0]?.focus();
      return;
    }

    if (event.key === "End") {
      event.preventDefault();
      inputRefs.current[CODE_LENGTH - 1]?.focus();
    }
  };

  const handleDigitPaste = (index: number, event: ClipboardEvent<HTMLInputElement>) => {
    event.preventDefault();
    const pasted = event.clipboardData.getData("text").replace(/\D/g, "");
    if (!pasted) {
      return;
    }
    setErrorMessage(null);

    if (pasted.length >= CODE_LENGTH) {
      const filled = pasted.slice(0, CODE_LENGTH).split("");
      setDigits(filled);
      inputRefs.current[CODE_LENGTH - 1]?.focus();
      return;
    }

    const next = [...digits];
    pasted.split("").forEach((ch, offset) => {
      if (index + offset < CODE_LENGTH) {
        next[index + offset] = ch;
      }
    });
    setDigits(next);
    const focusIdx = Math.min(index + pasted.length, CODE_LENGTH - 1);
    inputRefs.current[focusIdx]?.focus();
  };

  const handleVerifySubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!isComplete || verifying) {
      return;
    }
    setErrorMessage(null);
    setStatusMessage(null);
    setVerifying(true);
    try {
      const res = await apiRequest<AuthMeResponse>("/api/v1/auth/verify-email", {
        method: "POST",
        json: { otp_code: verificationCode },
      });
      applyAuthResponse(res);
      const nextRole = (res.user.role || "owner").toLowerCase();
      const target =
        nextRole !== "staff" && res.store && res.store.active_upload_id === null
          ? "/app/connect"
          : "/app";
      navigate(target, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
      } else {
        setErrorMessage("Không thể xác minh mã lúc này. Vui lòng thử lại.");
      }
    } finally {
      setVerifying(false);
    }
  };

  const handleResend = async () => {
    if (resending || cooldown > 0) {
      return;
    }
    setErrorMessage(null);
    setStatusMessage(null);
    setResending(true);
    try {
      const res = await apiRequest<ResendVerificationResponse>(
        "/api/v1/auth/resend-verification",
        {
          method: "POST",
          json: {},
        }
      );
      setStatusMessage(res.message || "Đã gửi lại mã xác minh mới đến email của bạn.");
      setCooldown(Math.max(0, res.resend_after_seconds ?? 60));
      setDevCode(res.dev_verification_code ?? null);
      setDigits(EMPTY_DIGITS);
      inputRefs.current[0]?.focus();
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.detail);
        if (err.status === 429 && typeof err.retryAfterSeconds === "number" && err.retryAfterSeconds > 0) {
          setCooldown(err.retryAfterSeconds);
        }
      } else {
        setErrorMessage("Không thể gửi lại mã xác minh. Vui lòng thử lại.");
      }
    } finally {
      setResending(false);
    }
  };

  const handleChangeEmailSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (changingEmail) {
      return;
    }
    setEditEmailError(null);
    const cleaned = newEmail.trim().toLowerCase();
    if (!cleaned) {
      setEditEmailError("Vui lòng nhập địa chỉ email mới.");
      return;
    }
    if (!EMAIL_RE.test(cleaned)) {
      setEditEmailError("Vui lòng nhập địa chỉ email hợp lệ (ví dụ: ten@cuahang.vn).");
      return;
    }
    if (cleaned === user.identifier.trim().toLowerCase()) {
      setEditEmailError("Email mới phải khác địa chỉ email hiện tại.");
      return;
    }

    setChangingEmail(true);
    try {
      const res = await apiRequest<ChangeUnverifiedEmailResponse>(
        "/api/v1/auth/change-unverified-email",
        {
          method: "POST",
          json: { new_email: cleaned },
        }
      );
      await refreshMe();
      setDigits(EMPTY_DIGITS);
      setCooldown(Math.max(0, res.resend_after_seconds ?? 60));
      setDevCode(res.dev_verification_code ?? null);
      setEditEmailOpen(false);
      setNewEmail("");
      setEditEmailError(null);
      setErrorMessage(null);
      setStatusMessage(
        res.message || `Đã cập nhật email sang ${res.email} và gửi mã xác minh mới.`
      );
      window.setTimeout(() => {
        inputRefs.current[0]?.focus();
      }, 0);
    } catch (err) {
      if (err instanceof ApiError) {
        setEditEmailError(err.detail);
      } else {
        setEditEmailError("Không thể cập nhật email lúc này. Vui lòng thử lại.");
      }
    } finally {
      setChangingEmail(false);
    }
  };

  const handleLogout = async () => {
    if (loggingOut) {
      return;
    }
    setLoggingOut(true);
    try {
      await logout();
      navigate("/login", { replace: true });
    } finally {
      setLoggingOut(false);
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

          <button
            type="button"
            onClick={() => void handleLogout()}
            disabled={loggingOut}
            className="min-h-[40px] px-3 rounded-[8px] inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] disabled:opacity-60 transition-colors duration-150 cursor-pointer"
          >
            {loggingOut ? (
              <Loader2 className="w-4 h-4 animate-spin" strokeWidth={1.6} aria-hidden="true" />
            ) : (
              <LogOut className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
            )}
            <span>Đăng xuất</span>
          </button>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 py-6 lg:py-8">
        <div className="w-full max-w-[444px] bg-[#FFFFFF] border border-[#E3E7E4] shadow-[0_4px_20px_rgba(17,28,22,0.04)] rounded-[14px] p-5 sm:p-8 space-y-5">
          <div className="flex flex-col items-center text-center space-y-2.5">
            <div className="w-12 h-12 rounded-[12px] bg-[#EBF4EF] border border-[#D5EDE1] text-[#0F7B4F] inline-flex items-center justify-center">
              <MailCheck className="w-6 h-6" strokeWidth={1.6} aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h1 className="text-2xl font-semibold tracking-[-0.015em] text-[#111C16] leading-tight">
                Xác minh email
              </h1>
              <p className="text-sm text-[#526058] leading-relaxed">
                Chúng tôi đã gửi mã xác minh gồm 6 chữ số đến email của bạn.
              </p>
              <p className="text-sm font-semibold text-[#111C16] break-all pt-0.5">
                {user.identifier}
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

          {statusMessage && (
            <div
              role="status"
              className="rounded-[10px] bg-[#EBF4EF] border border-[#C6DFD2] px-3.5 py-2.5 text-sm font-medium text-[#111C16] flex items-center gap-2"
            >
              <CheckCircle2
                className="w-4 h-4 text-[#0F7B4F] shrink-0"
                strokeWidth={1.6}
                aria-hidden="true"
              />
              <span>{statusMessage}</span>
            </div>
          )}

          {devCode && (
            <div
              role="note"
              className="rounded-[10px] bg-[#FFFBF2] border border-[#EFE0C4] px-3.5 py-2.5 text-xs text-[#111C16] tnum"
            >
              Chế độ test nội bộ — Mã xác minh của bạn:{" "}
              <strong className="font-semibold text-[#B45309] tracking-wider">{devCode}</strong>
            </div>
          )}

          <form onSubmit={(e) => void handleVerifySubmit(e)} className="space-y-4" noValidate>
            <div
              className="flex items-center justify-center gap-2 sm:gap-2.5"
              role="group"
              aria-label="Mã xác minh 6 chữ số"
            >
              {digits.map((digit, index) => (
                <input
                  key={index}
                  ref={(el) => {
                    inputRefs.current[index] = el;
                  }}
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  autoComplete={index === 0 ? "one-time-code" : "off"}
                  autoCorrect="off"
                  autoCapitalize="off"
                  spellCheck={false}
                  aria-label={`Chữ số thứ ${index + 1}`}
                  aria-invalid={Boolean(errorMessage)}
                  disabled={verifying}
                  value={digit}
                  onFocus={(e) => e.currentTarget.select()}
                  onChange={(e) => handleDigitChange(index, e.target.value)}
                  onKeyDown={(e) => handleDigitKeyDown(index, e)}
                  onPaste={(e) => handleDigitPaste(index, e)}
                  className={`w-11 h-12 sm:w-12 sm:h-12 rounded-[10px] border text-center text-lg font-semibold tnum transition-colors duration-150 ${inputToneClass(
                    Boolean(errorMessage)
                  )}`}
                />
              ))}
            </div>

            <button
              type="submit"
              disabled={!isComplete || verifying}
              aria-busy={verifying}
              className="w-full min-h-[44px] px-5 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 disabled:cursor-not-allowed text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
            >
              {verifying && (
                <Loader2
                  className="w-4 h-4 animate-spin shrink-0"
                  strokeWidth={1.8}
                  aria-hidden="true"
                />
              )}
              <span>{verifying ? "Đang xác minh..." : "Xác minh tài khoản"}</span>
            </button>
          </form>

          <div className="space-y-1.5 text-center">
            <div className="flex items-center justify-center gap-1.5 text-sm text-[#526058]">
              <span>Chưa nhận được mã?</span>
              <button
                type="button"
                onClick={() => void handleResend()}
                disabled={resending || cooldown > 0}
                className={`min-h-[36px] px-1 inline-flex items-center text-sm font-semibold transition-colors duration-150 ${
                  resending || cooldown > 0
                    ? "text-[#6E7B73] cursor-not-allowed tnum"
                    : "text-[#0F7B4F] hover:text-[#0B613E] hover:underline cursor-pointer"
                }`}
              >
                {resending
                  ? "Đang gửi lại..."
                  : cooldown > 0
                    ? `Gửi lại sau ${cooldown}s`
                    : "Gửi lại mã"}
              </button>
            </div>
            <p className="text-xs text-[#6E7B73]">
              Mã xác minh có hiệu lực trong 5 phút.
            </p>
          </div>

          <div className="pt-4 border-t border-[#E3E7E4] space-y-3">
            <div className="flex justify-center">
              <button
                type="button"
                onClick={() => {
                  setEditEmailOpen((prev) => !prev);
                  setEditEmailError(null);
                  setNewEmail("");
                }}
                aria-expanded={editEmailOpen}
                className="min-h-[44px] px-3 rounded-[8px] inline-flex items-center gap-1.5 text-sm font-medium text-[#526058] hover:bg-[#F1F3F1] hover:text-[#111C16] transition-colors duration-150 cursor-pointer"
              >
                <ArrowLeft className="w-4 h-4" strokeWidth={1.5} aria-hidden="true" />
                <span>Thay đổi địa chỉ email</span>
              </button>
            </div>

            {editEmailOpen && (
              <form
                onSubmit={(e) => void handleChangeEmailSubmit(e)}
                className="rounded-[12px] border border-[#E3E7E4] bg-[#F6F7F6] p-4 space-y-3"
                noValidate
              >
                <div className="space-y-1.5">
                  <label
                    htmlFor="verify-new-email"
                    className="block text-[13px] font-semibold text-[#111C16]"
                  >
                    Địa chỉ email mới
                  </label>
                  <input
                    ref={newEmailInputRef}
                    id="verify-new-email"
                    name="new_email"
                    type="email"
                    inputMode="email"
                    autoComplete="email"
                    required
                    aria-invalid={Boolean(editEmailError)}
                    aria-describedby={editEmailError ? "verify-new-email-error" : undefined}
                    value={newEmail}
                    onChange={(e) => {
                      setNewEmail(e.target.value);
                      if (editEmailError) {
                        setEditEmailError(null);
                      }
                    }}
                    placeholder="Nhập địa chỉ email chính xác"
                    className={`w-full min-h-[44px] px-3.5 rounded-[10px] border text-sm transition-colors duration-150 ${inputToneClass(
                      Boolean(editEmailError)
                    )}`}
                  />
                  {editEmailError && (
                    <p
                      id="verify-new-email-error"
                      role="alert"
                      className="text-xs text-[#C0362C]"
                    >
                      {editEmailError}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="submit"
                    disabled={changingEmail}
                    aria-busy={changingEmail}
                    className="flex-1 min-h-[44px] px-4 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
                  >
                    {changingEmail && (
                      <Loader2
                        className="w-4 h-4 animate-spin shrink-0"
                        strokeWidth={1.8}
                        aria-hidden="true"
                      />
                    )}
                    <span>{changingEmail ? "Đang cập nhật..." : "Cập nhật & gửi mã"}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEditEmailOpen(false);
                      setEditEmailError(null);
                      setNewEmail("");
                    }}
                    className="min-h-[44px] px-3.5 rounded-[10px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#526058] transition-colors duration-150 cursor-pointer"
                  >
                    Hủy
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
