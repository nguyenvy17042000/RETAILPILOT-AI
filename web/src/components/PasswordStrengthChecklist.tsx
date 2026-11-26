import { CheckCircle2, Circle, XCircle } from "lucide-react";

import { evaluatePasswordPolicy, extractEmailLocalPart } from "../lib/passwordPolicy";

interface PasswordStrengthChecklistProps {
  password: string;
  identifier?: string | null;
  currentPassword?: string | null;
  confirmPassword?: string | null;
  showCurrentDiffCheck?: boolean;
  showConfirmCheck?: boolean;
  compact?: boolean;
}

const STRENGTH_BAR_COLORS: Record<number, string> = {
  1: "bg-[#C0362C]",
  2: "bg-[#D97706]",
  3: "bg-[#0D9488]",
  4: "bg-[#0F7B4F]",
};

const STRENGTH_TEXT_COLORS: Record<number, string> = {
  0: "text-[#6E7B73]",
  1: "text-[#C0362C]",
  2: "text-[#B45309]",
  3: "text-[#0F766E]",
  4: "text-[#0F7B4F]",
};

export function PasswordStrengthChecklist({
  password,
  identifier,
  currentPassword,
  confirmPassword,
  showCurrentDiffCheck = false,
  showConfirmCheck = false,
  compact = false,
}: PasswordStrengthChecklistProps) {
  const evalResult = evaluatePasswordPolicy(password, {
    identifier,
    currentPassword,
    confirmPassword,
  });

  const emailLocal = extractEmailLocalPart(identifier);
  const showEmailCheck = emailLocal.length >= 4 && password.length > 0;
  const barFillClass = STRENGTH_BAR_COLORS[evalResult.score] ?? "bg-[#D5DDD8]";
  const labelColorClass = STRENGTH_TEXT_COLORS[evalResult.score] ?? "text-[#6E7B73]";

  const baseItems: Array<{ ok: boolean; label: string; warnIfBad?: boolean }> = [
    { ok: evalResult.hasMinLength, label: "Ít nhất 8 ký tự" },
    { ok: evalResult.hasUpper, label: "Chữ in hoa (A–Z)" },
    { ok: evalResult.hasLower, label: "Chữ thường (a–z)" },
    { ok: evalResult.hasDigit, label: "Chữ số (0–9)" },
    { ok: evalResult.hasSpecial, label: "Ký tự đặc biệt (!@#$)" },
    { ok: evalResult.hasNoSpaces, label: "Không chứa khoảng trắng", warnIfBad: true },
  ];

  const extraItems: Array<{ ok: boolean; label: string; warnIfBad?: boolean }> = [];
  if (!evalResult.hasNoRepeatedRun) {
    extraItems.push({ ok: false, label: "Không lặp ký tự quá 3 lần liên tiếp", warnIfBad: true });
  }
  if (!evalResult.notCommonWeak) {
    extraItems.push({ ok: false, label: "Tránh mật khẩu phổ biến dễ đoán", warnIfBad: true });
  }
  if (showEmailCheck && !evalResult.notContainingEmail) {
    extraItems.push({ ok: false, label: "Không chứa tên email đăng nhập", warnIfBad: true });
  } else if (showEmailCheck) {
    extraItems.push({ ok: true, label: "Không chứa tên email đăng nhập" });
  }
  if (showCurrentDiffCheck && (currentPassword?.length ?? 0) > 0) {
    extraItems.push({ ok: evalResult.isDifferentFromCurrent, label: "Khác mật khẩu hiện tại" });
  }
  if (showConfirmCheck) {
    extraItems.push({ ok: evalResult.isConfirmMatched, label: "Xác nhận mật khẩu trùng khớp" });
  }

  return (
    <div
      className={`rounded-[10px] bg-[#F6F7F6] border border-[#E3E7E4] ${
        compact ? "px-3 py-2 space-y-2" : "px-3.5 py-2.5 space-y-2.5"
      }`}
    >
      {/* Strength bar */}
      <div className="space-y-1">
        <div className="flex items-center justify-between text-[11.5px]">
          <span className="text-[#526058] font-medium">Độ mạnh mật khẩu</span>
          <span className={`font-semibold ${labelColorClass}`}>{evalResult.strengthLabel}</span>
        </div>
        <div className="grid grid-cols-4 gap-1.5" aria-hidden="true">
          {[1, 2, 3, 4].map((step) => (
            <span
              key={step}
              className={`h-1.5 rounded-full transition-colors duration-150 ${
                evalResult.score >= step ? barFillClass : "bg-[#E3E7E4]"
              }`}
            />
          ))}
        </div>
      </div>

      {/* Rules checklist */}
      <ul className="grid grid-cols-1 sm:grid-cols-2 gap-x-3 gap-y-1 text-[11.5px]">
        {[...baseItems, ...extraItems].map((item) => {
          const isFailedExplicit = !item.ok && Boolean(item.warnIfBad) && password.length > 0;
          return (
            <li
              key={item.label}
              className={`flex items-center gap-1.5 ${
                item.ok
                  ? "text-[#0F7B4F] font-medium"
                  : isFailedExplicit
                  ? "text-[#C0362C] font-medium"
                  : "text-[#526058]"
              }`}
            >
              {item.ok ? (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
              ) : isFailedExplicit ? (
                <XCircle className="w-3.5 h-3.5 shrink-0" strokeWidth={2} aria-hidden="true" />
              ) : (
                <Circle className="w-3.5 h-3.5 shrink-0 text-[#9AA69F]" strokeWidth={1.8} aria-hidden="true" />
              )}
              <span>{item.label}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
