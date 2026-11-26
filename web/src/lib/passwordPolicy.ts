export const MIN_PASSWORD_LENGTH = 8;
export const MAX_PASSWORD_UTF8_BYTES = 72;
export const PASSWORD_POLICY_HINT =
  "Ít nhất 8 ký tự gồm chữ hoa, chữ thường, số và ký tự đặc biệt";

const COMMON_WEAK_PASSWORDS = new Set([
  "password",
  "password1!",
  "password123",
  "p@ssw0rd",
  "passw0rd",
  "12345678",
  "123456789",
  "1234567890",
  "qwerty123",
  "qwerty@123",
  "admin123",
  "admin@123",
  "admin123!",
  "retailpilot",
  "retailpilot1!",
  "retailpilot@123",
  "matkhau1!",
  "matkhau123",
  "matkhau@123",
  "welcome1!",
  "changeme1!",
  "letmein1!",
  "iloveyou1!",
  "abc12345",
  "abcd1234",
  "00000000",
  "11111111",
]);

const REPEATED_CHAR_RUN_RE = /(.)\1{3,}/i;
const WHITESPACE_RE = /\s/;
const UPPER_RE = /[A-Z]/;
const LOWER_RE = /[a-z]/;
const DIGIT_RE = /[0-9]/;
const SPECIAL_RE = /[^A-Za-z0-9\s]/;

export function getUtf8ByteLength(value: string): number {
  try {
    return new TextEncoder().encode(value).length;
  } catch {
    return value.length;
  }
}

export interface PasswordPolicyEvaluation {
  hasMinLength: boolean;
  hasMaxBytes: boolean;
  hasNoSpaces: boolean;
  hasUpper: boolean;
  hasLower: boolean;
  hasDigit: boolean;
  hasSpecial: boolean;
  hasNoRepeatedRun: boolean;
  notCommonWeak: boolean;
  notContainingEmail: boolean;
  isDifferentFromCurrent: boolean;
  isConfirmMatched: boolean;
  isValid: boolean;
  score: 0 | 1 | 2 | 3 | 4;
  strengthLabel: "Yếu" | "Trung bình" | "Khá" | "Mạnh";
  firstError: string | null;
}

export interface PasswordEvaluateOptions {
  identifier?: string | null;
  currentPassword?: string | null;
  confirmPassword?: string | null;
  fieldLabel?: string;
}

export function extractEmailLocalPart(identifier?: string | null): string {
  const cleaned = String(identifier ?? "").trim().toLowerCase();
  if (!cleaned) return "";
  return cleaned.split("@", 1)[0] ?? "";
}

export function evaluatePasswordPolicy(
  password: string,
  opts: PasswordEvaluateOptions = {}
): PasswordPolicyEvaluation {
  const label = opts.fieldLabel ?? "Mật khẩu";
  const hasMinLength = password.length >= MIN_PASSWORD_LENGTH;
  const hasMaxBytes = getUtf8ByteLength(password) <= MAX_PASSWORD_UTF8_BYTES;
  const hasNoSpaces = !WHITESPACE_RE.test(password);
  const hasUpper = UPPER_RE.test(password);
  const hasLower = LOWER_RE.test(password);
  const hasDigit = DIGIT_RE.test(password);
  const hasSpecial = SPECIAL_RE.test(password);
  const hasNoRepeatedRun = !REPEATED_CHAR_RUN_RE.test(password);
  const notCommonWeak = !COMMON_WEAK_PASSWORDS.has(password.trim().toLowerCase());

  const localPart = extractEmailLocalPart(opts.identifier);
  const notContainingEmail =
    localPart.length < 4 || !password.toLowerCase().includes(localPart);

  const hasCurrent = typeof opts.currentPassword === "string" && opts.currentPassword.length > 0;
  const isDifferentFromCurrent = !hasCurrent || password !== opts.currentPassword;

  const hasConfirm = typeof opts.confirmPassword === "string" && opts.confirmPassword.length > 0;
  const isConfirmMatched = hasConfirm && opts.confirmPassword === password;

  const missingClasses: string[] = [];
  if (!hasUpper) missingClasses.push("chữ in hoa (A-Z)");
  if (!hasLower) missingClasses.push("chữ thường (a-z)");
  if (!hasDigit) missingClasses.push("chữ số (0-9)");
  if (!hasSpecial) missingClasses.push("ký tự đặc biệt (!@#$%)");

  let firstError: string | null = null;
  if (!password) {
    firstError = `Vui lòng nhập ${label.toLowerCase()}.`;
  } else if (!hasMaxBytes) {
    firstError = `${label} tối đa ${MAX_PASSWORD_UTF8_BYTES} ký tự.`;
  } else if (!hasMinLength) {
    firstError = `${label} phải có ít nhất ${MIN_PASSWORD_LENGTH} ký tự.`;
  } else if (!hasNoSpaces) {
    firstError = `${label} không được chứa khoảng trắng.`;
  } else if (missingClasses.length > 0) {
    firstError = `${label} cần thêm: ${missingClasses.join(", ")}.`;
  } else if (!hasNoRepeatedRun) {
    firstError = `${label} không được lặp lại cùng một ký tự quá 3 lần liên tiếp.`;
  } else if (!notCommonWeak) {
    firstError = `${label} quá phổ biến và dễ đoán. Vui lòng chọn mật khẩu an toàn hơn.`;
  } else if (!notContainingEmail) {
    firstError = `${label} không được chứa tên email đăng nhập của bạn.`;
  } else if (!isDifferentFromCurrent) {
    firstError = `${label} phải khác mật khẩu hiện tại.`;
  }

  const classCount = [hasUpper, hasLower, hasDigit, hasSpecial].filter(Boolean).length;
  let score: 0 | 1 | 2 | 3 | 4 = 0;
  if (password.length > 0) {
    if (!hasMinLength || !notCommonWeak || !hasNoSpaces || classCount <= 1) {
      score = 1;
    } else if (classCount === 2 || !hasNoRepeatedRun || !notContainingEmail) {
      score = 2;
    } else if (classCount === 3 || password.length < 10) {
      score = classCount === 4 ? (firstError === null ? 4 : 3) : 3;
    } else {
      score = firstError === null ? 4 : 3;
    }
  }

  const strengthLabel: PasswordPolicyEvaluation["strengthLabel"] =
    score <= 1 ? "Yếu" : score === 2 ? "Trung bình" : score === 3 ? "Khá" : "Mạnh";

  const isValid = firstError === null;

  return {
    hasMinLength,
    hasMaxBytes,
    hasNoSpaces,
    hasUpper,
    hasLower,
    hasDigit,
    hasSpecial,
    hasNoRepeatedRun,
    notCommonWeak,
    notContainingEmail,
    isDifferentFromCurrent,
    isConfirmMatched,
    isValid,
    score,
    strengthLabel,
    firstError,
  };
}

export function validateNewPassword(
  password: string,
  opts: PasswordEvaluateOptions = {}
): string | null {
  return evaluatePasswordPolicy(password, opts).firstError;
}
