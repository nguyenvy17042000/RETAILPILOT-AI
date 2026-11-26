export interface UserOut {
  id: number;
  identifier: string;
  full_name: string;
  role?: string;
  email_verified?: boolean;
  email_verified_at?: string | null;
  phone?: string | null;
  avatar_url?: string | null;
  last_login_at?: string | null;
  created_at: string;
}

export interface PosSyncSummaryOut {
  connected: boolean;
  retailer_name: string;
  branch_name: string;
  last_synced_at: string | null;
  last_sync_status: string | null;
}

export interface KiotVietBranchOut {
  id: number;
  name: string;
  is_active: boolean;
}

export interface KiotVietSupplierOut {
  id: number;
  code: string;
  name: string;
}

export interface SyncDiagnosticSkuOut {
  sku: string;
  product_name: string;
  reason: string;
}

export interface SyncDiagnosticsOut {
  sync_mode: string;
  branch_name: string;
  total_catalog_skus: number;
  synced_skus: number;
  skipped_missing_cost_count: number;
  skipped_unsold_count: number;
  skipped_incomplete_invoice_lines: number;
  cancelled_invoices_excluded: number;
  complete_months_count: number;
  ml_available: boolean;
  data_truncated?: boolean;
  incoming_po_sync_status?: "ok" | "truncated" | "failed";
  sync_warnings?: string[];
  analyzed_revenue_share_pct?: number | null;
  skipped_missing_cost_skus: SyncDiagnosticSkuOut[];
  skipped_unsold_skus: SyncDiagnosticSkuOut[];
}

export interface PosSyncHistoryEntryOut {
  synced_at: string;
  sync_type: "full_backfill" | "manual" | "auto";
  status: "success" | "failed";
  branch_name: string;
  synced_skus: number;
  message: string;
}

export interface PosSyncConfigOut {
  provider: "kiotviet" | "sapo";
  retailer_name: string;
  has_credentials: boolean;
  has_client_secret?: boolean;
  credential_hint: string;
  use_test_mode: boolean;
  auto_sync_enabled: boolean;
  sync_hour_vn: number;
  branch_id: number | null;
  branch_name: string;
  branches: KiotVietBranchOut[];
  suppliers: KiotVietSupplierOut[];
  last_sync_diagnostics: SyncDiagnosticsOut | null;
  sync_history?: PosSyncHistoryEntryOut[];
  last_synced_at: string | null;
  last_sync_status: string | null;
  last_sync_message: string | null;
}

export interface StorePaymentTxOut {
  id: number;
  provider: string;
  amount_vnd: number;
  plan_code: string | null;
  status: string;
  transfer_content: string;
  created_at: string;
  payment_order_id?: number | null;
  receipt_number?: string | null;
  order_code?: string | null;
  period_start?: string | null;
  period_end?: string | null;
}

export interface PaymentOrderOut {
  id: number;
  order_code: string;
  store_id: number;
  plan_code: string;
  plan_name: string;
  order_type: string;
  amount_vnd: number;
  period_days: number;
  status: string;
  bank_name: string;
  bank_bin: string;
  account_no: string;
  account_name: string;
  transfer_content: string;
  customer_note: string | null;
  reject_reason: string | null;
  expires_at: string;
  remaining_seconds: number;
  paid_at: string | null;
  payment_tx_id: number | null;
  receipt_number: string | null;
  projected_period_start: string | null;
  projected_period_end: string | null;
  emv_payload: string | null;
  qr_svg_data_uri: string | null;
  created_at: string;
}

export interface PaymentOrderDetailOut extends PaymentOrderOut {
  subscription: SubscriptionOut | null;
}

export interface RefundRequestOut {
  id: number;
  store_id: number;
  payment_tx_id: number;
  receipt_number: string | null;
  amount_vnd: number;
  reason: string;
  bank_name: string;
  bank_account_no: string;
  bank_account_name: string;
  status: string;
  admin_note: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface CreateRefundRequestPayload {
  payment_tx_id: number;
  reason: string;
  bank_name: string;
  bank_account_no: string;
  bank_account_name: string;
}

export interface PosSyncDiscoverResponse {
  ok: boolean;
  retailer_name: string;
  product_count: number;
  branches: KiotVietBranchOut[];
  suppliers: KiotVietSupplierOut[];
  default_branch_id: number | null;
  message: string;
}

export interface PosSyncRunResponse {
  ok: boolean;
  provider: string;
  mode: "live" | "test";
  upload_id: number;
  ready_skus_count: number;
  synced_at: string;
  message: string;
  diagnostics?: SyncDiagnosticsOut | null;
}

export interface KiotVietPoSyncEntryOut {
  po_id: number;
  po_code: string;
  supplier_id: number;
  supplier_name: string;
  branch_id: number | null;
  branch_name: string;
  item_count: number;
  total_vnd: number;
  status: "draft" | "completed" | "cancelled";
  pushed_at: string | null;
  completed_at: string | null;
  previous_po_codes: string[];
}

export interface OrderPushKiotVietResponse {
  ok: boolean;
  order: unknown;
  pushed: KiotVietPoSyncEntryOut;
  synced_incoming: boolean;
  reconciled_existing?: boolean;
  message: string;
}

export interface OrderReconcileKiotVietResponse {
  ok: boolean;
  order: unknown;
  checked_count: number;
  reconciled_suppliers: string[];
  message: string;
}

export interface ActiveDatasetSummaryOut {
  upload_id: number;
  pos_source: string;
  import_mode: string;
  update_scope: string;
  branch: string | null;
  stock_date: string | null;
  sales_coverage_start: string | null;
  sales_coverage_end: string | null;
  coverage_status: string;
  readiness_status: string;
  created_at: string;
}

export interface StoreOut {
  id: number;
  owner_id: number;
  name: string;
  business_type: string;
  pos_source: string;
  default_budget_vnd: number;
  default_horizon_days: number;
  column_mappings_json: Record<string, unknown>;
  ai_cloud_enabled: boolean;
  ai_mask_cost: boolean;
  morning_digest_enabled?: boolean;
  morning_digest_hour_vn?: number;
  morning_digest_last_sent_date?: string | null;
  active_upload_id: number | null;
  dataset_version?: number;
  is_demo_mode: boolean;
  created_at: string;
  pos_sync_summary?: PosSyncSummaryOut | null;
  active_dataset_summary?: ActiveDatasetSummaryOut | null;
}

export interface MorningDigestPreviewOut {
  store_name: string;
  recipient_email: string;
  enabled: boolean;
  send_hour_vn: number;
  last_sent_date: string | null;
  has_dataset: boolean;
  should_send: boolean;
  low_stock_count: number;
  urgent_low_stock_2d_count: number;
  overstock_count: number;
  overstock_capital_vnd: number;
  recommended_budget_vnd: number;
  missing_cost_count: number;
  horizon_days: number;
  subject: string;
  cta_url: string;
}

export interface MorningDigestSendOut {
  sent: boolean;
  provider: string;
  recipient: string;
  subject: string;
  message: string;
  preview: MorningDigestPreviewOut;
}

export interface ImpactTrendPointOut {
  label: string;
  captured_at: string;
  overstock_capital_vnd: number;
  low_stock_count: number;
  total_skus: number;
  low_stock_rate_pct: number;
}

export interface DashboardImpactOut {
  window_days: number;
  orders_used_count: number;
  total_ordered_vnd: number;
  estimated_hours_saved: number;
  time_saved_assumption_note: string;
  snapshot_count: number;
  has_baseline_comparison: boolean;
  current_overstock_capital_vnd: number;
  baseline_overstock_capital_vnd: number | null;
  overstock_capital_delta_vnd: number | null;
  current_low_stock_rate_pct: number;
  baseline_low_stock_rate_pct: number | null;
  low_stock_rate_delta_pct: number | null;
  overstock_trend: ImpactTrendPointOut[];
  baseline_note: string;
  methodology_note: string;
}

export interface OrderBudgetComparisonTierOut {
  budget_vnd: number;
  label: string;
  spent_vnd: number;
  remaining_vnd: number;
  restocked_item_count: number;
  still_at_risk_count: number;
  total_units: number;
  projected_gross_profit_vnd: number;
  summary_text: string;
}

export interface OrderCompareBudgetsResponse {
  horizon_days: number;
  risk_level: "conservative" | "expected" | "optimistic";
  recommended_full_spend_vnd: number;
  total_at_risk_before_order: number;
  tiers: OrderBudgetComparisonTierOut[];
}

export interface SubscriptionOut {
  id: number;
  store_id: number;
  plan_code: string;
  status: string;
  is_lifetime?: boolean;
  custom_ai_quota_monthly?: number | null;
  admin_note?: string | null;
  trial_started_at?: string | null;
  trial_ends_at: string | null;
  activation_deadline_at?: string | null;
  current_period_end: string | null;
  upgrade_request_note: string | null;
  upgrade_requested_at: string | null;
  upgrade_rejected_reason?: string | null;
  upgrade_rejected_at?: string | null;
  updated_at: string;
  days_remaining: number;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserOut;
  store: StoreOut | null;
  subscription: SubscriptionOut | null;
  otp_resend_after_seconds?: number;
  dev_verification_code?: string | null;
}

export interface AuthMeResponse {
  user: UserOut;
  store: StoreOut | null;
  subscription: SubscriptionOut | null;
}

export interface LogoutResponse {
  ok: boolean;
  message: string;
}

export interface UserSessionOut {
  id: string;
  device_label: string;
  ip_address: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  is_current: boolean;
}

export interface UserSessionsResponse {
  sessions: UserSessionOut[];
}

export interface ResendVerificationResponse {
  ok: boolean;
  message: string;
  resend_after_seconds: number;
  dev_verification_code?: string | null;
}

export interface ChangeUnverifiedEmailResponse {
  ok: boolean;
  message: string;
  email: string;
  resend_after_seconds: number;
  dev_verification_code?: string | null;
}

export interface ChangePasswordResponse {
  ok: boolean;
  message: string;
  access_token?: string | null;
  revoked_other_sessions: number;
}

export interface ForgotPasswordResponse {
  ok: boolean;
  message: string;
  delivery_channel?: string;
  dev_reset_token?: string | null;
  dev_reset_url?: string | null;
}

export interface ResetPasswordValidateResponse {
  valid: boolean;
  message: string;
}

export interface ResetPasswordResponse {
  ok: boolean;
  message: string;
}

export interface ChangeEmailRequestResponse {
  ok: boolean;
  message: string;
  target_email: string;
  resend_after_seconds: number;
  dev_verification_code?: string | null;
}

export interface RevokeSessionResponse {
  ok: boolean;
  message: string;
  revoked_current: boolean;
}

export interface LogoutAllResponse {
  ok: boolean;
  message: string;
  revoked_count: number;
}

export interface DeleteAccountResponse {
  ok: boolean;
  message: string;
}

export interface RegisterRequest {
  identifier: string;
  password: string;
  full_name: string;
  store_name?: string;
  business_type?: string;
  pos_source?: string;
}

export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface PricingPlanOut {
  plan_code: string;
  name: string;
  price_vnd: number;
  billing_cycle: string;
  ai_quota_monthly?: number | null;
  savings_pct: number;
  features: string[];
}

export interface VietQRInfoOut {
  bank_name: string;
  account_no: string;
  account_name: string;
  transfer_syntax: string;
}

export interface VietQRPaymentIntentOut {
  plan_code: string;
  plan_name: string;
  amount_vnd: number;
  bank_name: string;
  bank_bin: string;
  account_no: string;
  account_name: string;
  transfer_content: string;
  emv_payload: string;
  qr_svg_data_uri: string;
}

export interface PricingResponse {
  currency: string;
  trial_days: number;
  trial_ai_quota?: number;
  plans: PricingPlanOut[];
  vietqr: VietQRInfoOut;
}

export interface UpgradeRequestPayload {
  plan_code: "starter_monthly" | "starter_yearly";
  note?: string;
}

export interface SystemAnnouncementOut {
  id: number;
  title: string;
  message: string;
  severity: "info" | "warning" | "maintenance" | "success" | string;
  audience: "all" | "authenticated" | "trial" | "paid" | "expired" | string;
  cta_label: string | null;
  cta_url: string | null;
  is_dismissible: boolean;
  is_active: boolean;
  starts_at: string | null;
  ends_at: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface SystemFeaturesOut {
  flags: Record<string, boolean>;
}

export interface SupportTicketMessageOut {
  id: number;
  ticket_id: number;
  sender_role: "customer" | "admin" | "system" | string;
  sender_label: string;
  body: string;
  is_internal: boolean;
  created_at: string;
}

export interface SupportTicketSummaryOut {
  id: number;
  ticket_code: string;
  store_id: number;
  category: string;
  priority: string;
  status: string;
  subject: string;
  last_customer_reply_at: string | null;
  last_admin_reply_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  messages_count: number;
  created_at: string;
  updated_at: string;
}

export interface SupportTicketDetailOut extends SupportTicketSummaryOut {
  description: string;
  messages: SupportTicketMessageOut[];
}

export interface OnboardingStepOut {
  key: string;
  title: string;
  description: string;
  completed: boolean;
  action_label: string;
  action_url: string;
}

export interface OnboardingStatusOut {
  dismissed: boolean;
  dismissed_at: string | null;
  is_demo_mode: boolean;
  completed_count: number;
  total_steps: number;
  all_completed: boolean;
  steps: OnboardingStepOut[];
}

export interface DemoModeExitOut {
  ok: boolean;
  is_demo_mode: boolean;
  active_upload_id: number | null;
  message: string;
}

export interface PublicSystemInfoOut {
  support_email: string;
  support_hours: string;
  support_hotline: string | null;
  support_zalo_url: string | null;
  company_legal_name: string | null;
  company_tax_code: string | null;
  company_address: string | null;
  refund_request_window_days: number;
  payment_order_ttl_minutes: number;
  ai_provider_label: string;
}

export interface NotificationOut {
  id: number;
  category: string;
  severity: "info" | "success" | "warning" | "error" | string;
  title: string;
  body: string;
  action_url: string | null;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface NotificationListOut {
  unread_count: number;
  items: NotificationOut[];
}

export interface NotificationReadResponse {
  ok: boolean;
  unread_count: number;
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;
  readonly payload?: Record<string, unknown>;
  readonly code?: string;
  readonly retryAfterSeconds?: number;

  constructor(
    status: number,
    detail: string,
    payload?: Record<string, unknown>,
    code?: string,
    retryAfterSeconds?: number
  ) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.payload = payload;
    this.code = code;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

type PaywallListener = (detail?: string) => void;

const TOKEN_STORAGE_KEY = "rp_access_token";
let inMemoryToken: string | null = null;
const paywallListeners = new Set<PaywallListener>();

export function getAccessToken(): string | null {
  if (inMemoryToken) {
    return inMemoryToken;
  }
  try {
    const stored = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
    if (stored) {
      inMemoryToken = stored;
      return stored;
    }
  } catch {
    // Ignore storage access restrictions.
  }
  return null;
}

export function setAccessToken(token: string | null): void {
  inMemoryToken = token;
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage access restrictions.
  }
}

export function clearAccessToken(): void {
  setAccessToken(null);
}

export function onPaywallRequired(listener: PaywallListener): () => void {
  paywallListeners.add(listener);
  return () => {
    paywallListeners.delete(listener);
  };
}

export function triggerPaywall(detail?: string): void {
  for (const listener of paywallListeners) {
    listener(detail);
  }
}

export function friendlyHttpStatusMessage(status: number): string {
  if (status === 400 || status === 422) {
    return "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại và thử lần nữa.";
  }
  if (status === 401) {
    return "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.";
  }
  if (status === 402) {
    return "Gói dùng thử hoặc gói trả phí đã hết hạn. Vui lòng nâng cấp để tiếp tục.";
  }
  if (status === 403) {
    return "Bạn không có quyền thực hiện thao tác này hoặc tài khoản chưa xác minh email.";
  }
  if (status === 404) {
    return "Không tìm thấy dữ liệu hoặc mục bạn yêu cầu.";
  }
  if (status === 408) {
    return "Kết nối mất nhiều thời gian hơn bình thường. Vui lòng thử lại.";
  }
  if (status === 409) {
    return "Dữ liệu vừa có thay đổi. Vui lòng tải lại và thử lần nữa.";
  }
  if (status === 429) {
    return "Bạn thao tác hơi nhanh. Vui lòng chờ một chút rồi thử lại.";
  }
  if (status >= 500) {
    return "Hệ thống đang bận xử lý. Vui lòng thử lại sau ít giây.";
  }
  return "Không thể hoàn tất yêu cầu lúc này. Vui lòng thử lại.";
}

function fallbackStatusDetail(fallbackStatus: number): string {
  return friendlyHttpStatusMessage(fallbackStatus);
}

function extractErrorInfo(
  body: unknown,
  fallbackStatus: number
): { detail: string; payload?: Record<string, unknown> } {
  if (body && typeof body === "object" && "detail" in body) {
    const bodyObj = body as Record<string, unknown>;
    const rawDetail = bodyObj.detail;
    if (typeof rawDetail === "string" && rawDetail.trim()) {
      const hasExtraFields = Object.keys(bodyObj).some((k) => k !== "detail");
      return {
        detail: rawDetail.trim(),
        payload: hasExtraFields ? bodyObj : undefined,
      };
    }
    if (rawDetail && typeof rawDetail === "object" && !Array.isArray(rawDetail)) {
      const detailObj = rawDetail as Record<string, unknown>;
      const message =
        typeof detailObj.message === "string" && detailObj.message.trim()
          ? detailObj.message.trim()
          : typeof detailObj.detail === "string" && detailObj.detail.trim()
            ? detailObj.detail.trim()
            : fallbackStatusDetail(fallbackStatus);
      return { detail: message, payload: detailObj };
    }
    if (Array.isArray(rawDetail)) {
      const messages = rawDetail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return "";
        })
        .filter(Boolean);
      if (messages.length > 0) {
        return { detail: messages.join(" ") };
      }
    }
  }
  return { detail: fallbackStatusDetail(fallbackStatus) };
}

export interface ApiRequestOptions extends RequestInit {
  json?: unknown;
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {}
): Promise<T> {
  const { json, headers: customHeaders, body: rawBody, ...rest } = options;
  const headers = new Headers(customHeaders);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  let body = rawBody;
  if (json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(json);
  } else if (
    typeof rawBody === "string" &&
    !headers.has("Content-Type") &&
    (rawBody.trimStart().startsWith("{") || rawBody.trimStart().startsWith("["))
  ) {
    headers.set("Content-Type", "application/json");
  }

  const token = getAccessToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(path, {
    ...rest,
    headers,
    body,
    credentials: "include",
  });

  let parsedBody: unknown = null;
  if (response.status !== 204) {
    const text = await response.text();
    if (text) {
      try {
        parsedBody = JSON.parse(text);
      } catch {
        parsedBody = text;
      }
    }
  }

  if (!response.ok) {
    const { detail, payload } = extractErrorInfo(parsedBody, response.status);
    const headerErrorCode = response.headers.get("X-Error-Code")?.trim();
    const payloadErrorCode =
      typeof payload?.code === "string" && payload.code.trim()
        ? payload.code.trim()
        : undefined;
    const errorCode = headerErrorCode || payloadErrorCode || undefined;

    const retryAfterHeader = response.headers.get("Retry-After")?.trim();
    let retryAfterSeconds: number | undefined;
    if (retryAfterHeader && /^\d+$/.test(retryAfterHeader)) {
      const parsedRetry = Number.parseInt(retryAfterHeader, 10);
      if (Number.isFinite(parsedRetry) && parsedRetry >= 0) {
        retryAfterSeconds = parsedRetry;
      }
    }

    if (response.status === 402) {
      triggerPaywall(detail);
    }
    throw new ApiError(response.status, detail, payload, errorCode, retryAfterSeconds);
  }

  return parsedBody as T;
}

function parseContentDispositionFilename(
  headerValue: string | null,
  fallbackFilename: string
): string {
  if (!headerValue) {
    return fallbackFilename;
  }

  const sanitize = (raw: string): string =>
    raw.trim().replace(/^["']|["']$/g, "").replace(/^.*[/\\]/, "").trim();

  const utf8Match = headerValue.match(/filename\*\s*=\s*UTF-8''([^;\r\n]+)/i);
  if (utf8Match?.[1]) {
    try {
      const decoded = sanitize(decodeURIComponent(utf8Match[1].trim()));
      if (decoded) {
        return decoded;
      }
    } catch {
      // Fallback to standard filename parsing.
    }
  }

  const quotedMatch = headerValue.match(/filename\s*=\s*"([^"]+)"/i);
  if (quotedMatch?.[1]) {
    const cleaned = sanitize(quotedMatch[1]);
    if (cleaned) {
      return cleaned;
    }
  }

  const plainMatch = headerValue.match(/filename\s*=\s*([^;\r\n]+)/i);
  if (plainMatch?.[1]) {
    const cleaned = sanitize(plainMatch[1]);
    if (cleaned) {
      return cleaned;
    }
  }

  return fallbackFilename;
}

export async function downloadApiFile(
  path: string,
  fallbackFilename: string
): Promise<void> {
  const headers = new Headers();
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(path, {
    method: "GET",
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let parsedBody: unknown = null;
    if (response.status !== 204) {
      const text = await response.text();
      if (text) {
        try {
          parsedBody = JSON.parse(text);
        } catch {
          parsedBody = text;
        }
      }
    }

    const { detail, payload } = extractErrorInfo(parsedBody, response.status);
    const headerErrorCode = response.headers.get("X-Error-Code")?.trim();
    const payloadErrorCode =
      typeof payload?.code === "string" && payload.code.trim()
        ? payload.code.trim()
        : undefined;
    const errorCode = headerErrorCode || payloadErrorCode || undefined;

    const retryAfterHeader = response.headers.get("Retry-After")?.trim();
    let retryAfterSeconds: number | undefined;
    if (retryAfterHeader && /^\d+$/.test(retryAfterHeader)) {
      const parsedRetry = Number.parseInt(retryAfterHeader, 10);
      if (Number.isFinite(parsedRetry) && parsedRetry >= 0) {
        retryAfterSeconds = parsedRetry;
      }
    }

    if (response.status === 402) {
      triggerPaywall(detail);
    }
    throw new ApiError(response.status, detail, payload, errorCode, retryAfterSeconds);
  }

  const filename = parseContentDispositionFilename(
    response.headers.get("Content-Disposition"),
    fallbackFilename
  );
  const blob = await response.blob();

  if (
    typeof window === "undefined" ||
    typeof document === "undefined" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return;
  }

  const blobUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = blobUrl;
  anchor.download = filename;
  anchor.style.display = "none";
  document.body.appendChild(anchor);
  try {
    anchor.click();
  } finally {
    anchor.remove();
    window.setTimeout(() => {
      URL.revokeObjectURL(blobUrl);
    }, 1000);
  }
}

export function formatVnd(amount: number): string {
  if (!Number.isFinite(amount)) {
    return "0đ";
  }
  const rounded = Math.round(amount);
  const sign = rounded < 0 ? "-" : "";
  const digits = Math.abs(rounded)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${sign}${digits}đ`;
}

export function formatCompactVnd(amount: number): string {
  if (!Number.isFinite(amount)) {
    return "0đ";
  }
  const sign = amount < 0 ? "-" : "";
  const abs = Math.abs(amount);

  if (abs >= 1_000_000_000) {
    const billions = Math.round((abs / 1_000_000_000) * 10) / 10;
    const formatted = Number.isInteger(billions)
      ? String(billions)
      : billions.toFixed(1).replace(".", ",");
    return `${sign}${formatted} tỷ`;
  }

  if (abs >= 1_000_000) {
    const millions = Math.round((abs / 1_000_000) * 10) / 10;
    const formatted = Number.isInteger(millions)
      ? String(millions)
      : millions.toFixed(1).replace(".", ",");
    return `${sign}${formatted} triệu`;
  }

  if (abs >= 1_000) {
    const thousands = Math.round(abs / 1_000);
    return `${sign}${thousands} nghìn`;
  }

  return formatVnd(amount);
}

export function fetchPublicSystemInfo(): Promise<PublicSystemInfoOut> {
  return apiRequest<PublicSystemInfoOut>("/api/v1/system/public-info", {
    method: "GET",
  });
}

export function activateDemoDataset(): Promise<PosSyncRunResponse> {
  return apiRequest<PosSyncRunResponse>("/api/v1/datasets/demo", {
    method: "POST",
  });
}

export function exitDemoDataset(): Promise<DemoModeExitOut> {
  return apiRequest<DemoModeExitOut>("/api/v1/datasets/demo", {
    method: "DELETE",
  });
}

export type DatasetTemplateKind = "sales" | "stock" | "terms";

export interface HeaderInspectOut {
  filename: string;
  kind: DatasetTemplateKind;
  pos_source: string;
  columns: string[];
  detected_mapping: Record<string, string | null>;
  missing_fields: string[];
  required_field_labels: Record<string, string>;
  needs_mapping: boolean;
}

export type DatasetUpdateScope = "all" | "sales_only" | "stock_only" | "terms_only";
export type DatasetImportMode = "merge_history" | "replace_all";

export interface DatasetUploadOut {
  id: number;
  store_id: number;
  pos_source: string;
  is_demo: boolean;
  status: string;
  data_sha256: string;
  filenames_json: Record<string, unknown>;
  has_terms_file: boolean;
  inventory_confirmed: boolean;
  purchase_terms_confirmed: boolean;
  reconciliation_issues_json: unknown[];
  warnings_json: unknown[];
  import_mode?: string;
  import_summary_json?: Record<string, unknown>;
  branch: string | null;
  stock_date: string | null;
  update_scope?: string;
  sales_coverage_start?: string | null;
  sales_coverage_end?: string | null;
  coverage_status?: string;
  readiness_status?: string;
  created_at: string;
}

export interface DatasetUploadActionOut extends DatasetUploadOut {
  active_upload_id: number | null;
  is_demo_mode: boolean;
  dataset_version?: number;
  pos_auto_sync_paused?: boolean;
  ready_skus_count: number;
  short_history_fallback: boolean;
}

export interface ImportPreviewConflictOut {
  code?: string;
  severity?: string;
  message: string;
  invoice_id?: string | null;
  sku?: string | null;
  detail?: Record<string, unknown>;
}

export interface ImportPreviewOut {
  preview_id: string;
  status: string;
  base_upload_id: number | null;
  base_dataset_version: number;
  bundle_sha256: string;
  pos_source: string;
  import_mode: string;
  update_scope: string;
  branch: string | null;
  stock_date: string | null;
  sales_coverage_start: string | null;
  sales_coverage_end: string | null;
  coverage_status: string;
  readiness_status: string;
  readiness_label: string;
  observed_sales_days: number;
  complete_months_count: number;
  ready_skus_count: number;
  bundle_status: string;
  can_commit: boolean;
  has_terms_file: boolean;
  inventory_confirmed: boolean;
  purchase_terms_confirmed: boolean;
  short_history_fallback: boolean;
  filenames_json: Record<string, unknown>;
  import_summary_json: Record<string, unknown>;
  blocking_conflicts: ImportPreviewConflictOut[];
  warnings: string[];
  reconciliation_issues_count: number;
  reconciliation_issues_sample: Record<string, unknown>[];
  will_pause_kiotviet_auto_sync: boolean;
  will_cleanup_demo_data: boolean;
  expires_at: string;
  created_at: string;
}

export interface ImportPreviewCommitRequest {
  expected_dataset_version?: number;
  expected_bundle_sha256?: string;
  idempotency_key?: string;
}

export interface DatasetHistoryItemOut {
  id: number;
  store_id: number;
  pos_source: string;
  is_demo: boolean;
  status: string;
  import_mode: string;
  update_scope: string;
  branch: string | null;
  stock_date: string | null;
  sales_coverage_start: string | null;
  sales_coverage_end: string | null;
  coverage_status: string;
  readiness_status: string;
  is_active: boolean;
  can_activate: boolean;
  filenames_json: Record<string, unknown>;
  import_summary_json: Record<string, unknown>;
  warnings_json: unknown[];
  reconciliation_issues_count: number;
  created_at: string;
}

export interface DatasetRollbackOut {
  ok: boolean;
  active_upload_id: number;
  previous_upload_id: number | null;
  dataset_version: number;
  pos_source: string;
  already_active: boolean;
  pos_auto_sync_paused: boolean;
  open_po_review_count: number;
  open_po_ids: number[];
  warnings: string[];
  message: string;
}

export function downloadDatasetTemplate(kind: DatasetTemplateKind): Promise<void> {
  return downloadApiFile(
    `/api/v1/datasets/templates/${kind}`,
    `retailpilot_template_${kind}.xlsx`
  );
}

export function downloadDatasetTemplateBundle(): Promise<void> {
  return downloadApiFile(
    "/api/v1/datasets/templates-bundle",
    "retailpilot_bo_file_mau.zip"
  );
}

export function inspectDatasetHeaders(
  file: File,
  kind: DatasetTemplateKind,
  posSource: string
): Promise<HeaderInspectOut> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("kind", kind);
  formData.append("pos_source", posSource);
  return apiRequest<HeaderInspectOut>("/api/v1/datasets/inspect-headers", {
    method: "POST",
    body: formData,
  });
}

export function uploadDatasetFiles(params: {
  salesFile: File;
  stockFile: File;
  termsFile?: File | null;
  posSource: string;
  branch?: string;
  stockDate?: string;
  columnMappings?: Record<string, Record<string, string>>;
}): Promise<DatasetUploadActionOut> {
  const formData = new FormData();
  formData.append("sales_file", params.salesFile);
  formData.append("stock_file", params.stockFile);
  if (params.termsFile) {
    formData.append("terms_file", params.termsFile);
  }
  formData.append("pos_source", params.posSource);
  if (params.branch?.trim()) {
    formData.append("branch", params.branch.trim());
  }
  if (params.stockDate?.trim()) {
    formData.append("stock_date", params.stockDate.trim());
  }
  if (params.columnMappings && Object.keys(params.columnMappings).length > 0) {
    formData.append("column_mappings_json", JSON.stringify(params.columnMappings));
  }
  return apiRequest<DatasetUploadActionOut>("/api/v1/datasets/upload", {
    method: "POST",
    body: formData,
  });
}

export function previewDatasetImport(params: {
  salesFile?: File | null;
  stockFile?: File | null;
  termsFile?: File | null;
  posSource: string;
  branch?: string;
  stockDate?: string;
  salesCoverageStart?: string;
  salesCoverageEnd?: string;
  columnMappings?: Record<string, Record<string, string>>;
  importMode?: DatasetImportMode;
  updateScope?: DatasetUpdateScope;
  confirmBranchSwitch?: boolean;
  confirmSourceSwitch?: boolean;
  allowFullInvoiceReplacement?: boolean;
}): Promise<ImportPreviewOut> {
  const formData = new FormData();
  if (params.salesFile) {
    formData.append("sales_file", params.salesFile);
  }
  if (params.stockFile) {
    formData.append("stock_file", params.stockFile);
  }
  if (params.termsFile) {
    formData.append("terms_file", params.termsFile);
  }
  formData.append("pos_source", params.posSource);
  if (params.branch?.trim()) {
    formData.append("branch", params.branch.trim());
  }
  if (params.stockDate?.trim()) {
    formData.append("stock_date", params.stockDate.trim());
  }
  if (params.salesCoverageStart?.trim()) {
    formData.append("sales_coverage_start", params.salesCoverageStart.trim());
  }
  if (params.salesCoverageEnd?.trim()) {
    formData.append("sales_coverage_end", params.salesCoverageEnd.trim());
  }
  if (params.columnMappings && Object.keys(params.columnMappings).length > 0) {
    formData.append("column_mappings_json", JSON.stringify(params.columnMappings));
  }
  if (params.importMode) {
    formData.append("import_mode", params.importMode);
  }
  if (params.updateScope) {
    formData.append("update_scope", params.updateScope);
  }
  if (params.confirmBranchSwitch) {
    formData.append("confirm_branch_switch", "true");
  }
  if (params.confirmSourceSwitch) {
    formData.append("confirm_source_switch", "true");
  }
  if (params.allowFullInvoiceReplacement) {
    formData.append("allow_full_invoice_replacement", "true");
  }
  return apiRequest<ImportPreviewOut>("/api/v1/datasets/preview", {
    method: "POST",
    body: formData,
  });
}

export function commitDatasetPreview(
  previewId: string,
  payload?: ImportPreviewCommitRequest,
  idempotencyKey?: string
): Promise<DatasetUploadActionOut> {
  const headers: Record<string, string> = {};
  if (idempotencyKey?.trim()) {
    headers["Idempotency-Key"] = idempotencyKey.trim();
  }
  return apiRequest<DatasetUploadActionOut>(
    `/api/v1/datasets/preview/${encodeURIComponent(previewId)}/commit`,
    {
      method: "POST",
      headers,
      body: payload ? JSON.stringify(payload) : undefined,
    }
  );
}

export function downloadPreviewReport(previewId: string): Promise<void> {
  return downloadApiFile(
    `/api/v1/datasets/preview/${encodeURIComponent(previewId)}/report`,
    `retailpilot_kiem_tra_${previewId.slice(0, 8)}.xlsx`
  );
}

export function listDatasetHistory(): Promise<DatasetHistoryItemOut[]> {
  return apiRequest<DatasetHistoryItemOut[]>("/api/v1/datasets/history", {
    method: "GET",
  });
}

export function activateDatasetVersion(uploadId: number): Promise<DatasetRollbackOut> {
  return apiRequest<DatasetRollbackOut>(`/api/v1/datasets/${uploadId}/activate`, {
    method: "POST",
  });
}

export function downloadUploadErrorReport(uploadId: number): Promise<void> {
  return downloadApiFile(
    `/api/v1/datasets/${uploadId}/error-report`,
    `retailpilot_bao_cao_loi_${uploadId}.xlsx`
  );
}

export function listDatasets(): Promise<DatasetUploadOut[]> {
  return apiRequest<DatasetUploadOut[]>("/api/v1/datasets", {
    method: "GET",
  });
}

export function formatPosSourceLabel(
  posSource: string | null | undefined,
  isLiveKiotViet?: boolean
): string {
  if (isLiveKiotViet) {
    return "KiotViet";
  }
  const normalized = (posSource || "").trim().toLowerCase();
  if (normalized === "sapo") {
    return "Sapo (Excel/CSV)";
  }
  if (normalized === "misa") {
    return "MISA eShop (Excel/CSV)";
  }
  if (normalized === "sobanhang") {
    return "Sổ Bán Hàng (Excel/CSV)";
  }
  if (normalized === "ipos") {
    return "iPOS (Excel/CSV)";
  }
  if (normalized === "kiotviet") {
    return "File xuất KiotViet";
  }
  return "Tệp Excel / CSV";
}

export function fetchOnboardingStatus(): Promise<OnboardingStatusOut> {
  return apiRequest<OnboardingStatusOut>("/api/v1/store/onboarding", {
    method: "GET",
  });
}

export function dismissOnboarding(): Promise<OnboardingStatusOut> {
  return apiRequest<OnboardingStatusOut>("/api/v1/store/onboarding/dismiss", {
    method: "POST",
  });
}

export function fetchNotifications(params?: {
  unread_only?: boolean;
  limit?: number;
}): Promise<NotificationListOut> {
  const search = new URLSearchParams();
  if (params?.unread_only !== undefined) {
    search.set("unread_only", String(params.unread_only));
  }
  if (params?.limit !== undefined) {
    search.set("limit", String(params.limit));
  }
  const query = search.toString();
  return apiRequest<NotificationListOut>(
    query ? `/api/v1/notifications?${query}` : "/api/v1/notifications",
    { method: "GET" }
  );
}

export function markNotificationRead(
  notificationId: number
): Promise<NotificationReadResponse> {
  return apiRequest<NotificationReadResponse>(
    `/api/v1/notifications/${notificationId}/read`,
    { method: "POST" }
  );
}

export function markAllNotificationsRead(): Promise<NotificationReadResponse> {
  return apiRequest<NotificationReadResponse>("/api/v1/notifications/read-all", {
    method: "POST",
  });
}

export function cancelBillingOrder(orderCode: string): Promise<PaymentOrderOut> {
  return apiRequest<PaymentOrderOut>(
    `/api/v1/billing/orders/${encodeURIComponent(orderCode)}/cancel`,
    { method: "POST" }
  );
}

export type ForecastRiskLevel = "conservative" | "expected" | "optimistic";
export type StoreRiskLevel = ForecastRiskLevel;

export interface ForecastChartPointOut {
  label: string;
  revenue_vnd: number;
  kind: "actual" | "forecast";
}

export interface ForecastFastMoverOut {
  sku: string;
  product_name: string;
  unit: string;
  projected_qty: number;
  projected_revenue_vnd: number;
  reason: string;
}

export interface ForecastSlowingItemOut {
  sku: string;
  product_name: string;
  unit: string;
  opening_stock: number;
  days_of_cover: number;
  capital_vnd: number;
}

export interface ForecastModelBreakdownOut {
  model_name: string;
  sku_count: number;
}

export interface ForecastReliabilityOut {
  complete_months: number;
  method_label: string;
  note: string;
  short_history_fallback: boolean;
  analyzed_sku_count?: number;
  ml_sku_count?: number;
  fallback_sku_count?: number;
  data_source_label?: string;
  date_min?: string | null;
  date_max?: string | null;
  updated_at?: string | null;
  model_breakdown?: ForecastModelBreakdownOut[];
  readiness_status?: string;
  readiness_label?: string;
  coverage_status?: string;
  observed_sales_days?: number;
}

export interface ForecastScenarioSummaryOut {
  risk_level: ForecastRiskLevel;
  label: string;
  description: string;
  projected_revenue_vnd: number;
}

export interface ForecastDemandItemOut {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  status: "low" | "overstock" | "healthy";
  projected_qty: number;
  projected_revenue_vnd: number;
  opening_stock: number;
  incoming_stock: number;
  days_of_cover: number;
  shortage_without_incoming: number;
  shortage_with_incoming: number;
  is_negative_margin?: boolean;
  suggested_order_qty?: number;
  pack_size?: number;
  minimum_order_qty?: number;
  selected_model?: string;
  reason?: string;
}

export interface ForecastInsightOut {
  tone: "positive" | "neutral" | "warning" | "danger";
  title: string;
  detail: string;
}

export interface ForecastOut {
  horizon_days: number;
  risk_level?: ForecastRiskLevel;
  projected_revenue_vnd: number;
  achievable_revenue_stock_only_vnd?: number;
  achievable_revenue_with_incoming_vnd?: number;
  comparison_baseline_label?: string;
  comparison_delta_pct?: number | null;
  projected_units: number;
  analyzed_sku_count?: number;
  scenarios?: ForecastScenarioSummaryOut[];
  chart_points: ForecastChartPointOut[];
  demand_items?: ForecastDemandItemOut[];
  insights?: ForecastInsightOut[];
  fast_movers: ForecastFastMoverOut[];
  slowing_items: ForecastSlowingItemOut[];
  reliability: ForecastReliabilityOut;
}

const RISK_LEVEL_STORAGE_PREFIX = "retailpilot.default_risk_level.";

export function getStoredRiskLevel(storeId?: number | null): StoreRiskLevel {
  const key = `${RISK_LEVEL_STORAGE_PREFIX}${storeId ?? "default"}`;
  try {
    if (typeof window === "undefined") {
      return "expected";
    }
    const raw = window.localStorage.getItem(key);
    if (raw === "conservative" || raw === "expected" || raw === "optimistic") {
      return raw;
    }
  } catch {
    // Ignore storage access restrictions.
  }
  return "expected";
}

export function setStoredRiskLevel(
  storeId: number | null | undefined,
  level: StoreRiskLevel
): void {
  const key = `${RISK_LEVEL_STORAGE_PREFIX}${storeId ?? "default"}`;
  try {
    if (typeof window === "undefined") {
      return;
    }
    window.localStorage.setItem(key, level);
  } catch {
    // Ignore storage access restrictions.
  }
}
