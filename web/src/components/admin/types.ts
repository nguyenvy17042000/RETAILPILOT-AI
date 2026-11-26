import type { SubscriptionOut } from "../../lib/api";

export interface AdminServiceStatusOut {
  database: string;
  storage: string;
  email: string;
  payment_webhook: string;
  llm: string;
  pos_scheduler: string;
  cloudflare_edge?: string;
  public_tunnel?: string;
}

export interface AdminStoreRowOut {
  store_id: number;
  store_name: string;
  owner_id: number;
  owner_name: string;
  owner_identifier: string;
  owner_is_active: boolean;
  pos_source: string;
  plan_code: string;
  subscription_status: string;
  is_lifetime?: boolean;
  days_remaining: number;
  custom_ai_quota_monthly?: number | null;
  effective_ai_quota?: number;
  admin_note?: string | null;
  upgrade_request_note: string | null;
  upgrade_requested_at: string | null;
  orders_count: number;
  ai_calls_this_month: number;
  created_at: string;
  kiotviet_connected?: boolean;
  kiotviet_retailer?: string | null;
  kiotviet_last_sync_status?: string | null;
  kiotviet_last_synced_at?: string | null;
}

export interface AdminPaymentTxOut {
  id: number;
  store_id: number | null;
  provider: string;
  external_tx_id: string;
  amount_vnd: number;
  transfer_content: string;
  plan_code: string | null;
  status: string;
  payment_order_id?: number | null;
  receipt_number?: string | null;
  order_code?: string | null;
  period_start?: string | null;
  period_end?: string | null;
  created_at: string;
}

export interface AdminOverviewOut {
  total_stores: number;
  pending_activation_stores?: number;
  trialing_stores: number;
  active_paid_stores: number;
  vip_stores?: number;
  expired_stores: number;
  pending_upgrade_requests: number;
  total_users?: number;
  total_revenue_vnd?: number;
  revenue_this_month_vnd?: number;
  mrr_vnd?: number;
  arr_vnd?: number;
  pending_payment_orders?: number;
  open_refund_requests?: number;
  kiotviet_error_stores?: number;
  open_support_tickets?: number;
  total_ai_calls_this_month: number;
  blocked_ai_calls_this_month: number;
  services: AdminServiceStatusOut;
  stores: AdminStoreRowOut[];
  recent_transactions: AdminPaymentTxOut[];
}

export interface AdminUserRowOut {
  id: number;
  identifier: string;
  full_name: string;
  role: "owner" | "staff" | "admin" | string;
  is_active: boolean;
  email_verified?: boolean;
  locked_until?: string | null;
  active_sessions_count?: number;
  store_id: number | null;
  store_name: string | null;
  plan_code: string | null;
  subscription_status: string | null;
  is_lifetime?: boolean;
  created_at: string;
}

export interface AdminUsersListResponse {
  total: number;
  users: AdminUserRowOut[];
}

export interface AdminTransactionRowOut extends AdminPaymentTxOut {
  store_name?: string | null;
}

export interface AdminTransactionsResponse {
  total: number;
  total_revenue_vnd: number;
  revenue_this_month_vnd: number;
  transactions: AdminTransactionRowOut[];
}

export interface AdminPaymentOrderRowOut {
  id: number;
  order_code: string;
  store_id: number;
  store_name: string;
  owner_identifier: string;
  plan_code: string;
  order_type: string;
  amount_vnd: number;
  period_days: number;
  status: string;
  customer_note?: string | null;
  reject_reason?: string | null;
  payment_tx_id?: number | null;
  expires_at: string;
  paid_at?: string | null;
  created_at: string;
}

export interface AdminPaymentOrdersResponse {
  total: number;
  orders: AdminPaymentOrderRowOut[];
}

export interface AdminRefundRequestRowOut {
  id: number;
  store_id: number;
  store_name: string;
  owner_identifier: string;
  payment_tx_id: number;
  receipt_number?: string | null;
  amount_vnd: number;
  reason: string;
  bank_name: string;
  bank_account_no: string;
  bank_account_name: string;
  status: string;
  admin_note?: string | null;
  resolved_by?: string | null;
  resolved_at?: string | null;
  created_at: string;
}

export interface AdminRefundRequestsResponse {
  total: number;
  requests: AdminRefundRequestRowOut[];
}

export interface AdminAuditLogOut {
  id: number;
  actor_user_id: number | null;
  actor_identifier: string;
  action: string;
  target_type: string;
  target_id: number | null;
  target_label: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface AdminAuditLogsResponse {
  total: number;
  logs: AdminAuditLogOut[];
}

export interface CloudflareHealthOut {
  configured: boolean;
  ok: boolean;
  edge_url?: string;
  public_hostname?: string;
  message?: string;
  services?: Record<string, unknown>;
}

// ---------------------------------------------------------------------------
// Phase 03 Admin Portal DTOs (Overview Analytics, Ops, Platform, Support)
// ---------------------------------------------------------------------------

export interface AdminMonthlyMetricPointOut {
  month: string;
  label: string;
  collected_revenue_vnd: number;
  new_stores: number;
  paid_transactions: number;
}

export interface AdminActionQueueOut {
  pending_payment_orders: number;
  unreconciled_transactions: number;
  open_refund_requests: number;
  kiotviet_error_stores: number;
  open_support_tickets: number;
  failed_emails_24h: number;
}

export interface AdminRecentCustomerOut {
  store_id: number;
  store_name: string;
  owner_id: number;
  owner_name: string;
  owner_identifier: string;
  plan_code: string;
  subscription_status: string;
  is_lifetime: boolean;
  days_remaining: number;
  kiotviet_connected: boolean;
  kiotviet_last_sync_status: string | null;
  created_at: string;
}

export interface AdminDashboardAnalyticsOut {
  months: number;
  mrr_vnd: number;
  arr_vnd: number;
  total_revenue_vnd: number;
  revenue_this_month_vnd: number;
  total_stores: number;
  total_users: number;
  active_paid_stores: number;
  vip_stores: number;
  trialing_stores: number;
  pending_activation_stores: number;
  expired_stores: number;
  monthly_series: AdminMonthlyMetricPointOut[];
  action_queue: AdminActionQueueOut;
  recent_customers: AdminRecentCustomerOut[];
}

export type KiotVietSyncHealth =
  | "healthy"
  | "failed"
  | "stale"
  | "never_synced"
  | "disconnected"
  | string;

export interface AdminKiotVietDiagnosticsSummaryOut {
  sync_mode?: string;
  branch_name?: string;
  total_catalog_skus?: number;
  synced_skus?: number;
  skipped_missing_cost_count?: number;
  skipped_unsold_count?: number;
  skipped_incomplete_invoice_lines?: number;
  cancelled_invoices_excluded?: number;
  complete_months_count?: number;
  ml_available?: boolean;
  data_truncated?: boolean;
  incoming_po_sync_status?: string;
  sync_warnings?: string[];
  analyzed_revenue_share_pct?: number | null;
}

export interface AdminKiotVietConnectionRowOut {
  store_id: number;
  store_name: string;
  owner_identifier: string;
  plan_code: string;
  subscription_status: string;
  provider: string;
  connected: boolean;
  sync_health: KiotVietSyncHealth;
  retailer_name: string;
  branch_id: number | null;
  branch_name: string;
  use_test_mode: boolean;
  auto_sync_enabled: boolean;
  sync_hour_vn: number;
  last_synced_at: string | null;
  last_sync_status: string | null;
  last_sync_message: string | null;
  branches_count: number;
  suppliers_count: number;
  sync_diagnostics_summary: AdminKiotVietDiagnosticsSummaryOut;
  updated_at: string | null;
}

export interface AdminKiotVietConnectionsResponse {
  total: number;
  counts_by_health: Record<string, number>;
  connections: AdminKiotVietConnectionRowOut[];
}

export interface AdminStoreSyncResponse {
  ok: boolean;
  store_id: number;
  store_name: string;
  provider: string;
  mode: "live" | "test" | string;
  upload_id: number;
  ready_skus_count: number;
  synced_at: string;
  message: string;
}

export interface AdminAiDailyPointOut {
  date: string;
  label: string;
  total_calls: number;
  allowed_calls: number;
  blocked_calls: number;
  cloud_calls: number;
  internal_calls: number;
  actual_tokens: number;
  estimated_fallback_tokens: number;
  estimated_cost_usd: number;
  estimated_cost_vnd: number;
}

export interface AdminAiStoreUsageOut {
  store_id: number;
  store_name: string;
  owner_identifier: string;
  plan_code: string;
  total_calls: number;
  cloud_calls: number;
  blocked_calls: number;
  actual_tokens: number;
  estimated_fallback_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  estimated_cost_vnd: number;
  calls_this_month: number;
  effective_monthly_quota: number;
  quota_usage_pct: number | null;
}

export interface AdminAiDeniedReasonOut {
  reason: string;
  count: number;
}

export interface AdminAiUsageResponse {
  days: number;
  total_calls: number;
  allowed_calls: number;
  blocked_calls: number;
  cloud_calls: number;
  internal_calls: number;
  actual_prompt_tokens: number;
  actual_completion_tokens: number;
  actual_tokens: number;
  estimated_fallback_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  estimated_cost_vnd: number;
  avg_latency_ms: number;
  input_cost_per_1m_usd: number;
  output_cost_per_1m_usd: number;
  usd_to_vnd_rate: number;
  daily_series: AdminAiDailyPointOut[];
  top_stores: AdminAiStoreUsageOut[];
  denied_reasons: AdminAiDeniedReasonOut[];
}

export interface AdminStoreDiagnosticsOut {
  store_id: number;
  store_name: string;
  business_type: string;
  pos_source: string;
  is_demo_mode: boolean;
  default_budget_vnd: number;
  default_horizon_days: number;
  ai_cloud_enabled: boolean;
  ai_mask_cost: boolean;
  morning_digest_enabled: boolean;
  morning_digest_hour_vn: number;
  morning_digest_last_sent_date: string | null;
  active_upload_id: number | null;
  created_at: string;
  owner_id: number;
  owner_name: string;
  owner_identifier: string;
  owner_is_active: boolean;
  owner_email_verified: boolean;
  subscription: SubscriptionOut | null;
  effective_ai_quota: number;
  ai_calls_this_month: number;
  blocked_ai_calls_this_month: number;
  kiotviet: {
    sync_health?: KiotVietSyncHealth;
    connected?: boolean;
    provider?: string;
    retailer_name?: string;
    branch_id?: number | null;
    branch_name?: string;
    use_test_mode?: boolean;
    auto_sync_enabled?: boolean;
    sync_hour_vn?: number;
    last_synced_at?: string | null;
    last_sync_status?: string | null;
    last_sync_message?: string | null;
    branches_count?: number;
    suppliers_count?: number;
    sync_diagnostics_summary?: AdminKiotVietDiagnosticsSummaryOut | null;
  };
  recent_uploads: Array<{
    id: number;
    pos_source: string;
    is_demo: boolean;
    status: string;
    branch: string | null;
    stock_date: string | null;
    has_terms_file: boolean;
    warnings_count: number;
    reconciliation_issues_count: number;
    created_at: string;
  }>;
  recent_orders: Array<{
    id: number;
    status: string;
    horizon_days: number;
    budget_vnd: number;
    total_cost_vnd: number;
    item_count: number;
    created_at: string;
  }>;
  copilot_summary: {
    total_calls?: number;
    blocked_calls?: number;
    last_call_at?: string | null;
    intent_counts?: Record<string, number>;
    denied_reasons?: Record<string, number>;
  };
  recent_payment_orders: Array<{
    id: number;
    order_code: string;
    plan_code: string;
    amount_vnd: number;
    status: string;
    created_at: string;
  }>;
  recent_refund_requests: Array<{
    id: number;
    payment_tx_id: number;
    amount_vnd: number;
    status: string;
    created_at: string;
  }>;
  recent_support_tickets: Array<{
    id: number;
    ticket_code: string;
    subject: string;
    category: string;
    priority: string;
    status: string;
    created_at: string;
  }>;
  recent_failed_emails: Array<{
    id: number;
    email_type: string;
    recipient: string;
    status: string;
    attempt_count: number;
    last_error: string | null;
    created_at: string;
  }>;
  diagnostics_reason: string;
  viewed_at: string;
}

export interface AdminRevokeSessionsResponse {
  ok: boolean;
  user_id: number;
  identifier: string;
  revoked_count: number;
  message: string;
}

export interface AdminSecurityLogOut {
  id: number;
  user_id: number | null;
  user_identifier: string | null;
  store_id: number | null;
  store_name: string | null;
  event_type: string;
  ip_address: string;
  user_agent: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface AdminSecurityLogsResponse {
  total: number;
  logs: AdminSecurityLogOut[];
}

export interface AdminEmailLogOut {
  id: number;
  user_id: number | null;
  store_id: number | null;
  store_name: string | null;
  email_type: string;
  recipient: string;
  subject: string;
  provider: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  last_error: string | null;
  can_retry: boolean;
  created_at: string;
  sent_at: string | null;
  next_retry_at: string | null;
}

export interface AdminEmailLogsResponse {
  total: number;
  logs: AdminEmailLogOut[];
}

export interface AdminSystemHealthOut {
  status: "healthy" | "degraded" | "error" | string;
  checked_at: string;
  app_env: string;
  database_ok: boolean;
  database_dialect: string;
  database_latency_ms: number;
  database_error: string | null;
  scheduler: {
    enabled_in_web?: boolean;
    status?: string;
    poll_interval_seconds?: number;
    last_tick_at?: string | null;
    last_tick_duration_ms?: number;
    last_tick_summary?: Record<string, unknown>;
    last_tick_error?: string | null;
    is_stale?: boolean;
    [key: string]: unknown;
  };
  email_queue: Record<string, number>;
  kiotviet_summary: Record<string, number>;
  cloudflare_edge: CloudflareHealthOut | Record<string, unknown> | null;
  services: AdminServiceStatusOut | null;
}

export interface AdminPlanOut {
  plan_code: string;
  name: string;
  description: string;
  price_vnd: number;
  billing_cycle: string;
  period_days: number;
  ai_quota_monthly: number;
  features: string[];
  is_public: boolean;
  is_active: boolean;
  is_custom_price: boolean;
  sort_order: number;
  active_stores_count: number;
  updated_at: string;
}

export interface AdminPlanUpdateRequest {
  name?: string;
  description?: string;
  price_vnd?: number;
  ai_quota_monthly?: number;
  features?: string[];
  is_public?: boolean;
  is_active?: boolean;
  sort_order?: number;
  reset_to_env_default?: boolean;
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

export interface FeatureFlagOut {
  flag_key: string;
  name: string;
  description: string;
  is_enabled: boolean;
  rollout_mode: "all" | "plans" | "stores" | "off" | string;
  allowed_plans: string[];
  allowed_store_ids: number[];
  blocked_store_ids: number[];
  updated_by: string;
  updated_at: string;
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

export interface AdminSupportTicketRowOut {
  id: number;
  ticket_code: string;
  store_id: number;
  store_name: string;
  owner_identifier: string;
  plan_code: string | null;
  category: string;
  priority: string;
  status: string;
  subject: string;
  assigned_admin: string | null;
  creator_identifier: string | null;
  last_customer_reply_at: string | null;
  last_admin_reply_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  messages_count: number;
  created_at: string;
  updated_at: string;
}

export interface AdminSupportTicketsResponse {
  total: number;
  open_count: number;
  tickets: AdminSupportTicketRowOut[];
}

export interface AdminSupportTicketDetailOut extends AdminSupportTicketRowOut {
  description: string;
  subscription_status: string | null;
  messages: SupportTicketMessageOut[];
}

export function formatAdminPlanLabel(planCode: string | null | undefined): string {
  if (planCode === "vip") return "Gói VIP";
  if (planCode === "starter_yearly") return "Gói Năm";
  if (planCode === "starter_monthly") return "Gói Tháng";
  if (planCode === "trial") return "Dùng thử";
  return planCode || "—";
}

export function formatRoleLabel(role: string): string {
  const norm = (role || "").toLowerCase();
  if (norm === "admin") return "Quản trị viên";
  if (norm === "staff") return "Nhân viên";
  return "Chủ cửa hàng";
}

export function formatAuditActionLabel(action: string): string {
  const map: Record<string, string> = {
    "subscription.vip_grant": "Cấp VIP",
    "subscription.activate": "Kích hoạt / Gia hạn gói",
    "subscription.upgrade_rejected": "Từ chối yêu cầu nâng cấp",
    "subscription.revoke": "Thu hồi / Hạ gói",
    "subscription.quota_update": "Đổi hạn mức AI",
    "user.create": "Tạo tài khoản",
    "user.update": "Cập nhật tài khoản",
    "user.status_change": "Khóa / Mở khóa TK",
    "user.reset_password": "Cấp lại mật khẩu",
    "user.revoke_sessions": "Thu hồi phiên đăng nhập",
    "user.delete": "Xóa tài khoản",
    "store.delete": "Xóa cửa hàng",
    "store.diagnostics_view": "Xem chẩn đoán cửa hàng",
    "vietqr.simulate": "Mô phỏng VietQR",
    "pos_sync.run_scheduled": "Đồng bộ POS toàn hệ thống",
    "kiotviet.manual_sync": "Đồng bộ KiotViet thủ công",
    "payment_order.approve": "Duyệt đơn VietQR",
    "payment_order.reject": "Từ chối đơn VietQR",
    "payment_tx.reconcile": "Đối soát giao dịch",
    "refund.approved": "Duyệt yêu cầu hoàn tiền",
    "refund.rejected": "Từ chối hoàn tiền",
    "refund.refunded": "Xác nhận đã hoàn tiền",
    "email.retry": "Gửi lại email",
    "plan.update": "Cập nhật gói dịch vụ",
    "announcement.create": "Tạo thông báo hệ thống",
    "announcement.update": "Cập nhật thông báo hệ thống",
    "announcement.delete": "Xóa thông báo hệ thống",
    "feature_flag.update": "Cập nhật Feature Flag",
    "support.reply": "Phản hồi yêu cầu hỗ trợ",
    "support.update": "Cập nhật yêu cầu hỗ trợ",
  };
  return map[action] || action;
}

export function formatKiotVietHealthLabel(health: string | null | undefined): string {
  const norm = (health || "").toLowerCase();
  if (norm === "healthy") return "Ổn định";
  if (norm === "failed") return "Lỗi đồng bộ";
  if (norm === "stale") return "Quá hạn (>36h)";
  if (norm === "never_synced") return "Chưa đồng bộ";
  if (norm === "disconnected") return "Chưa kết nối";
  return health || "—";
}

export function formatTicketStatusLabel(status: string | null | undefined): string {
  const norm = (status || "").toLowerCase();
  if (norm === "open") return "Mới mở";
  if (norm === "in_progress") return "Đang xử lý";
  if (norm === "waiting_customer") return "Chờ khách phản hồi";
  if (norm === "resolved") return "Đã giải quyết";
  if (norm === "closed") return "Đã đóng";
  return status || "—";
}

export function formatTicketCategoryLabel(category: string | null | undefined): string {
  const norm = (category || "").toLowerCase();
  if (norm === "kiotviet_sync") return "Đồng bộ KiotViet";
  if (norm === "billing") return "Thanh toán & gói cước";
  if (norm === "forecast_order") return "Dự báo & đơn nhập";
  if (norm === "ai_copilot") return "Trợ lý AI";
  if (norm === "account") return "Tài khoản & bảo mật";
  if (norm === "bug") return "Lỗi phần mềm";
  if (norm === "other") return "Khác";
  return category || "—";
}

export function formatTicketPriorityLabel(priority: string | null | undefined): string {
  const norm = (priority || "").toLowerCase();
  if (norm === "low") return "Thấp";
  if (norm === "normal") return "Bình thường";
  if (norm === "high") return "Cao";
  if (norm === "urgent") return "Khẩn cấp";
  return priority || "—";
}

export function formatSecurityEventLabel(eventType: string | null | undefined): string {
  const map: Record<string, string> = {
    register: "Đăng ký tài khoản",
    email_verified: "Xác minh email",
    unverified_email_changed: "Đổi email chưa xác minh",
    login_failed: "Đăng nhập thất bại",
    account_locked: "Tạm khóa do sai mật khẩu",
    login_success: "Đăng nhập thành công",
    logout: "Đăng xuất",
    password_reset_requested: "Yêu cầu đặt lại mật khẩu",
    password_reset_completed: "Đặt lại mật khẩu thành công",
    password_changed: "Đổi mật khẩu",
    email_change_requested: "Yêu cầu đổi email",
    email_changed: "Đổi email thành công",
    session_revoked: "Thu hồi một phiên đăng nhập",
    sessions_revoked_all: "Thu hồi toàn bộ phiên đăng nhập",
    account_deleted: "Xóa tài khoản",
    refund_requested: "Gửi yêu cầu hoàn tiền",
    trial_abuse_blocked: "Chặn lạm dụng dùng thử",
    trial_activated: "Kích hoạt dùng thử",
  };
  const key = (eventType || "").toLowerCase();
  return map[key] || eventType || "—";
}

export function formatPaymentProviderLabel(provider: string | null | undefined): string {
  const norm = (provider || "").toLowerCase();
  if (norm === "manual_admin") return "Duyệt thủ công";
  if (norm === "sepay") return "SePay";
  if (norm === "casso") return "Casso";
  if (norm === "simulated") return "Mô phỏng";
  return (provider || "—").toUpperCase();
}

export function formatDateTimeVn(iso: string | null | undefined): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "—";
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(dt);
  } catch {
    return dt.toLocaleString("vi-VN");
  }
}

export function isLiveServiceStatus(val: string): boolean {
  return (
    val.startsWith("https://") ||
    val.includes("Cloudflare") ||
    val.includes("PostgreSQL") ||
    val.includes("Đã kết nối") ||
    val.includes("Đã cấu hình") ||
    val.includes("Đã bật")
  );
}
