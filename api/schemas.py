"""Pydantic v2 request and response schemas for the RetailPilot AI API."""
from __future__ import annotations

import base64
import binascii
import math
import re
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from api.auth import as_utc, effective_subscription_status
from api.models import Subscription

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_VN_PHONE_RE = re.compile(r"^(?:\+?84|0)[0-9]{8,10}$")
_AVATAR_DATA_URI_RE = re.compile(
    r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)
_MAX_AVATAR_BYTES = 256 * 1024


def _strip_non_empty(value: str, field_label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_label} không được để trống.")
    return cleaned


def _normalize_identifier(value: str) -> str:
    cleaned = _strip_non_empty(value, "Email hoặc số điện thoại").lower()
    if len(cleaned) < 3:
        raise ValueError("Email hoặc số điện thoại phải có ít nhất 3 ký tự.")
    return cleaned


def _normalize_email(value: str, field_label: str = "Email") -> str:
    cleaned = _strip_non_empty(value, field_label).lower()
    if not _EMAIL_RE.match(cleaned):
        raise ValueError("Vui lòng nhập địa chỉ email hợp lệ.")
    return cleaned


_COMMON_WEAK_PASSWORDS: frozenset[str] = frozenset(
    {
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
    }
)
_REPEATED_CHAR_RUN_RE = re.compile(r"(.)\1{3,}", re.IGNORECASE)
_UPPER_RE = re.compile(r"[A-Z]")
_LOWER_RE = re.compile(r"[a-z]")
_DIGIT_RE = re.compile(r"[0-9]")
_SPECIAL_RE = re.compile(r"[^A-Za-z0-9\s]")


def _validate_password_utf8_bytes(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Mật khẩu tối đa 72 ký tự.")
    return value


def validate_strong_password(value: str) -> str:
    """Enforce strict password complexity, length/UTF-8 byte cap, and weak-pattern rules."""
    _validate_password_utf8_bytes(value)
    if len(value) < 8:
        raise ValueError("Mật khẩu phải có ít nhất 8 ký tự.")
    if any(ch.isspace() for ch in value):
        raise ValueError("Mật khẩu không được chứa khoảng trắng.")

    missing_classes: list[str] = []
    if not _UPPER_RE.search(value):
        missing_classes.append("chữ in hoa (A-Z)")
    if not _LOWER_RE.search(value):
        missing_classes.append("chữ thường (a-z)")
    if not _DIGIT_RE.search(value):
        missing_classes.append("chữ số (0-9)")
    if not _SPECIAL_RE.search(value):
        missing_classes.append("ký tự đặc biệt (!@#$%)")
    if missing_classes:
        raise ValueError(f"Mật khẩu cần thêm: {', '.join(missing_classes)}.")

    if _REPEATED_CHAR_RUN_RE.search(value):
        raise ValueError("Mật khẩu không được lặp lại cùng một ký tự quá 3 lần liên tiếp.")

    if value.strip().lower() in _COMMON_WEAK_PASSWORDS:
        raise ValueError("Mật khẩu quá phổ biến và dễ đoán. Vui lòng chọn mật khẩu an toàn hơn.")

    return value


def validate_password_against_identifier(password: str, identifier: str | None) -> None:
    """Reject passwords containing the user's email local-part (when >= 4 characters)."""
    cleaned = str(identifier or "").strip().lower()
    if not cleaned:
        return
    local = cleaned.split("@", 1)[0]
    if len(local) >= 4 and local in password.lower():
        raise ValueError("Mật khẩu không được chứa tên email đăng nhập của bạn.")


_NON_EMPTY_FIELD_LABELS: dict[str, str] = {
    "name": "Tên cửa hàng",
    "business_type": "Loại hình kinh doanh",
    "pos_source": "Phần mềm bán hàng",
    "default_budget_vnd": "Ngân sách mặc định",
    "default_horizon_days": "Khung ngày dự kiến",
    "ai_cloud_enabled": "Trợ lý AI thông minh",
    "ai_mask_cost": "Ẩn giá vốn",
    "morning_digest_enabled": "Bản tin sáng",
    "morning_digest_hour_vn": "Giờ gửi bản tin sáng",
    "title": "Tiêu đề",
    "is_pinned": "Trạng thái ghim",
    "category": "Danh mục",
    "content": "Nội dung",
    "is_active": "Trạng thái kích hoạt",
    "description": "Mô tả",
    "price_vnd": "Giá gói",
    "ai_quota_monthly": "Hạn mức AI hàng tháng",
    "features": "Danh sách quyền lợi",
    "is_public": "Hiển thị công khai",
    "sort_order": "Thứ tự hiển thị",
    "reset_to_env_default": "Khôi phục mặc định",
    "severity": "Mức độ",
    "audience": "Đối tượng hiển thị",
    "is_dismissible": "Cho phép đóng thông báo",
    "is_enabled": "Trạng thái bật/tắt",
    "rollout_mode": "Phạm vi áp dụng",
    "allowed_plans": "Gói được bật",
    "allowed_store_ids": "Cửa hàng được bật",
    "blocked_store_ids": "Cửa hàng bị tắt",
    "status": "Trạng thái",
    "priority": "Mức độ ưu tiên",
}


def _format_non_empty_field_error(field_names: list[str]) -> str:
    labels = [_NON_EMPTY_FIELD_LABELS.get(name, name) for name in sorted(field_names)]
    return f"Các thông tin sau không được để trống: {', '.join(labels)}."


def _validate_six_digit_otp(value: Any) -> str:
    cleaned = str(value or "").strip()
    if not re.fullmatch(r"\d{6}", cleaned):
        raise ValueError("Mã xác minh phải gồm đúng 6 chữ số.")
    return cleaned


class UserOut(BaseModel):
    """Public user DTO (excludes password_hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    identifier: str
    full_name: str
    role: str = "owner"
    is_active: bool = True
    email_verified: bool = True
    email_verified_at: datetime | None = None
    phone: str | None = None
    avatar_url: str | None = None
    last_login_at: datetime | None = None
    created_at: datetime


class PosSyncSummaryOut(BaseModel):
    """Compact POS sync status summary embedded on StoreOut for header display."""

    connected: bool = False
    retailer_name: str = ""
    branch_name: str = ""
    last_synced_at: datetime | None = None
    last_sync_status: str | None = None


class ActiveDatasetSummaryOut(BaseModel):
    """Summary of the store's currently active real dataset upload."""

    upload_id: int
    pos_source: str
    import_mode: str = "replace_all"
    update_scope: str = "all"
    branch: str | None = None
    stock_date: str | None = None
    sales_coverage_start: str | None = None
    sales_coverage_end: str | None = None
    coverage_status: str = "insufficient"
    readiness_status: str = "insufficient"
    created_at: datetime


class StoreOut(BaseModel):
    """Tenant store workspace DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int
    name: str
    business_type: str
    pos_source: str
    default_budget_vnd: int
    default_horizon_days: int
    column_mappings_json: dict[str, Any]
    ai_cloud_enabled: bool
    ai_mask_cost: bool
    morning_digest_enabled: bool = False
    morning_digest_hour_vn: int = 7
    morning_digest_last_sent_date: str | None = None
    active_upload_id: int | None
    dataset_version: int = 1
    is_demo_mode: bool
    created_at: datetime
    pos_sync_summary: PosSyncSummaryOut | None = None
    active_dataset_summary: ActiveDatasetSummaryOut | None = None


class MorningDigestPreviewOut(BaseModel):
    """Live morning digest preview computed from the store's latest dataset."""

    store_name: str
    recipient_email: str
    enabled: bool = False
    send_hour_vn: int = 7
    last_sent_date: str | None = None
    has_dataset: bool = False
    should_send: bool = False
    low_stock_count: int = 0
    urgent_low_stock_2d_count: int = 0
    overstock_count: int = 0
    overstock_capital_vnd: float = 0.0
    recommended_budget_vnd: float = 0.0
    missing_cost_count: int = 0
    horizon_days: int = 7
    subject: str = ""
    cta_url: str = ""


class MorningDigestSendOut(BaseModel):
    """Result returned after sending a morning digest test or scheduled email."""

    sent: bool
    provider: str
    recipient: str
    subject: str
    message: str
    preview: MorningDigestPreviewOut


class SubscriptionOut(BaseModel):
    """Store subscription DTO with computed effective status and days remaining."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    plan_code: str
    status: str
    is_lifetime: bool = False
    custom_ai_quota_monthly: int | None = None
    admin_note: str | None = None
    trial_started_at: datetime | None = None
    activation_deadline_at: datetime | None = None
    trial_ends_at: datetime | None
    current_period_end: datetime | None
    upgrade_request_note: str | None
    upgrade_requested_at: datetime | None
    upgrade_rejected_reason: str | None = None
    upgrade_rejected_at: datetime | None = None
    updated_at: datetime
    days_remaining: int = 0

    @classmethod
    def from_model(cls, sub: Subscription) -> "SubscriptionOut":
        """Serialize Subscription ORM instance using computed effective status."""
        eff_status = effective_subscription_status(sub)
        now = datetime.now(timezone.utc)
        is_lifetime = bool(getattr(sub, "is_lifetime", False)) or (
            sub.plan_code == "vip" and sub.current_period_end is None and eff_status == "active"
        )
        trial_started_at = as_utc(getattr(sub, "trial_started_at", None))
        activation_deadline_at = as_utc(getattr(sub, "activation_deadline_at", None))
        days_remaining = 0
        if eff_status == "pending_activation":
            if activation_deadline_at is not None:
                seconds_left = (activation_deadline_at - now).total_seconds()
                days_remaining = max(0, math.ceil(seconds_left / 86400))
        else:
            target_end = (
                as_utc(sub.trial_ends_at)
                if sub.plan_code == "trial" or eff_status == "trialing"
                else as_utc(sub.current_period_end)
            )
            if target_end is None and not is_lifetime:
                target_end = as_utc(sub.current_period_end) or as_utc(sub.trial_ends_at)
            if not is_lifetime and target_end is not None and eff_status in {"trialing", "active"}:
                seconds_left = (target_end - now).total_seconds()
                days_remaining = max(0, math.ceil(seconds_left / 86400))

        return cls(
            id=sub.id,
            store_id=sub.store_id,
            plan_code=sub.plan_code,
            status=eff_status,
            is_lifetime=is_lifetime,
            custom_ai_quota_monthly=getattr(sub, "custom_ai_quota_monthly", None),
            admin_note=getattr(sub, "admin_note", None),
            trial_started_at=trial_started_at,
            activation_deadline_at=activation_deadline_at,
            trial_ends_at=as_utc(sub.trial_ends_at),
            current_period_end=as_utc(sub.current_period_end),
            upgrade_request_note=sub.upgrade_request_note,
            upgrade_requested_at=as_utc(sub.upgrade_requested_at),
            upgrade_rejected_reason=getattr(sub, "upgrade_rejected_reason", None),
            upgrade_rejected_at=as_utc(getattr(sub, "upgrade_rejected_at", None)),
            updated_at=as_utc(sub.updated_at) or now,
            days_remaining=days_remaining,
        )


DEFAULT_STORE_NAME = "Cửa hàng của bạn"


class RegisterRequest(BaseModel):
    """Store owner registration payload (requires valid email for OTP recovery and >= 8-char password)."""

    identifier: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=1, max_length=255)
    store_name: str | None = Field(default=None, max_length=255)
    business_type: str = Field(default="grocery", min_length=1, max_length=64)
    pos_source: str = Field(default="standard", min_length=1, max_length=64)

    @field_validator("identifier")
    @classmethod
    def normalize_identifier(cls, value: str) -> str:
        cleaned = _strip_non_empty(value, "Email").lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError(
                "Vui lòng nhập địa chỉ email hợp lệ để đăng ký và nhận mã khôi phục mật khẩu."
            )
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return validate_strong_password(value)

    @model_validator(mode="after")
    def validate_password_not_email(self) -> "RegisterRequest":
        validate_password_against_identifier(self.password, self.identifier)
        return self

    @field_validator("store_name")
    @classmethod
    def normalize_optional_store_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("full_name", "business_type", "pos_source")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return _strip_non_empty(value, "Trường thông tin")


class LoginRequest(BaseModel):
    """Store owner login payload."""

    identifier: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("identifier")
    @classmethod
    def normalize_identifier(cls, value: str) -> str:
        return _strip_non_empty(value, "Email hoặc số điện thoại").lower()


class AuthResponse(BaseModel):
    """Authentication payload returned by /register and /login (store is None for admin)."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut
    store: StoreOut | None = None
    subscription: SubscriptionOut | None = None
    otp_resend_after_seconds: int | None = None
    dev_verification_code: str | None = None


class AuthMeResponse(BaseModel):
    """Current authenticated session summary returned by /auth/me (store is None for admin)."""

    user: UserOut
    store: StoreOut | None = None
    subscription: SubscriptionOut | None = None


class LogoutResponse(BaseModel):
    """Logout acknowledgement payload."""

    ok: bool = True
    message: str = "Đã đăng xuất."


class StoreUpdateRequest(BaseModel):
    """Partial update payload for /store."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    business_type: str | None = Field(default=None, min_length=1, max_length=64)
    pos_source: str | None = Field(default=None, min_length=1, max_length=64)
    default_budget_vnd: int | None = Field(default=None, gt=0)
    default_horizon_days: Literal[7, 14, 30] | None = None
    ai_cloud_enabled: bool | None = None
    ai_mask_cost: bool | None = None
    morning_digest_enabled: bool | None = None
    morning_digest_hour_vn: int | None = Field(default=None, ge=5, le=10)

    @field_validator("name", "business_type", "pos_source")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Trường thông tin")

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> "StoreUpdateRequest":
        """Reject explicit JSON null values for non-nullable Store columns."""
        null_fields = [
            field_name
            for field_name in self.model_fields_set
            if getattr(self, field_name) is None
        ]
        if null_fields:
            raise ValueError(_format_non_empty_field_error(null_fields))
        return self


class UpgradeRequest(BaseModel):
    """Subscription upgrade interest payload submitted after VietQR transfer."""

    plan_code: Literal["starter_monthly", "starter_yearly"]
    note: str | None = Field(default=None, max_length=500)
    upgrade_request_note: str | None = Field(default=None, max_length=500)

    def resolved_note(self) -> str:
        """Combine selected plan_code and optional transfer note for admin review."""
        raw = self.upgrade_request_note if self.upgrade_request_note is not None else self.note
        cleaned = (raw or "").strip()
        if cleaned:
            return f"[{self.plan_code}] {cleaned}"
        return f"[{self.plan_code}]"


class PricingPlanOut(BaseModel):
    """Single commercial subscription plan definition."""

    plan_code: str
    name: str
    price_vnd: int
    billing_cycle: str
    savings_pct: int = 0
    features: list[str]
    ai_quota_monthly: int | None = None


class VietQRInfoOut(BaseModel):
    """Platform bank transfer details for VietQR billing."""

    bank_name: str
    account_no: str
    account_name: str
    transfer_syntax: str


class PricingResponse(BaseModel):
    """Public pricing and VietQR billing configuration."""

    currency: str = "VND"
    trial_days: int = 14
    trial_ai_quota: int = 100
    plans: list[PricingPlanOut]
    vietqr: VietQRInfoOut


class AdminActivateRequest(BaseModel):
    """Admin subscription activation, VIP grant, and renewal payload."""

    plan_code: Literal["starter_monthly", "starter_yearly", "vip"] = "starter_monthly"
    period_days: int | None = Field(default=None, gt=0, le=3660)
    extend_existing: bool = True
    is_lifetime: bool | None = None
    custom_ai_quota_monthly: int | None = Field(default=None, ge=0, le=1_000_000)
    admin_note: str | None = Field(default=None, max_length=500)
    record_payment: bool | None = None
    payment_amount_vnd: int | None = Field(default=None, ge=0, le=1_000_000_000)
    order_code: str | None = Field(default=None, max_length=32)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("order_code", "idempotency_key")
    @classmethod
    def clean_optional_tracking_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AdminRejectUpgradeRequest(BaseModel):
    """Admin rejection payload for a pending customer upgrade request."""

    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return _strip_non_empty(value, "Lý do từ chối")


class VietQRPaymentIntentOut(BaseModel):
    """Offline EMVCo / NAPAS 247 VietQR payment payload and inline SVG data URI."""

    plan_code: Literal["starter_monthly", "starter_yearly"]
    plan_name: str
    amount_vnd: int
    bank_name: str
    bank_bin: str
    account_no: str
    account_name: str
    transfer_content: str
    emv_payload: str
    qr_svg_data_uri: str


class AdminRevokeSubscriptionRequest(BaseModel):
    """Admin subscription revoke or downgrade payload."""

    target: Literal["expired", "trial"] = "expired"
    trial_days: int = Field(default=14, ge=1, le=365)
    reason: str | None = Field(default=None, max_length=500)


class AdminQuotaUpdateRequest(BaseModel):
    """Admin per-store monthly AI quota override (None = plan default, 0 = unlimited)."""

    custom_ai_quota_monthly: int | None = Field(default=None, ge=0, le=1_000_000)
    admin_note: str | None = Field(default=None, max_length=500)


class AdminResetPasswordRequest(BaseModel):
    """Admin temporary password reset payload."""

    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return validate_strong_password(value)


class AdminResetPasswordResponse(BaseModel):
    """Admin password reset confirmation payload."""

    ok: bool = True
    user_id: int
    identifier: str


class HeaderInspectOut(BaseModel):
    """Header inspection and POS column-mapping diagnostics."""

    model_config = ConfigDict(from_attributes=True)

    filename: str
    kind: Literal["sales", "stock", "terms"]
    pos_source: str
    columns: list[str]
    detected_mapping: dict[str, str | None]
    missing_fields: list[str]
    required_field_labels: dict[str, str]
    needs_mapping: bool


class DatasetUploadOut(BaseModel):
    """Tenant dataset upload summary DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    pos_source: str
    is_demo: bool
    status: str
    data_sha256: str
    filenames_json: dict[str, Any]
    has_terms_file: bool
    inventory_confirmed: bool
    purchase_terms_confirmed: bool
    reconciliation_issues_json: list[Any]
    warnings_json: list[Any]
    import_mode: str = "replace_all"
    import_summary_json: dict[str, Any] = Field(default_factory=dict)
    branch: str | None
    stock_date: str | None
    update_scope: str = "all"
    sales_coverage_start: str | None = None
    sales_coverage_end: str | None = None
    coverage_status: str = "insufficient"
    readiness_status: str = "insufficient"
    created_at: datetime


class DatasetUploadActionOut(DatasetUploadOut):
    """Upload and activate-demo response including active store state."""

    active_upload_id: int | None = None
    is_demo_mode: bool = False
    dataset_version: int = 1
    pos_auto_sync_paused: bool = False
    ready_skus_count: int = 0
    short_history_fallback: bool = False


class ImportPreviewOut(BaseModel):
    """Staged preview session summary returned before explicit user commit."""

    preview_id: str
    status: str
    base_upload_id: int | None = None
    base_dataset_version: int
    bundle_sha256: str
    pos_source: str
    import_mode: str
    update_scope: str
    branch: str | None = None
    stock_date: str | None = None
    sales_coverage_start: str | None = None
    sales_coverage_end: str | None = None
    coverage_status: str = "insufficient"
    readiness_status: str = "insufficient"
    readiness_label: str = ""
    observed_sales_days: int = 0
    complete_months_count: int = 0
    ready_skus_count: int = 0
    bundle_status: str = "needs_fix"
    can_commit: bool = False
    has_terms_file: bool = False
    inventory_confirmed: bool = False
    purchase_terms_confirmed: bool = False
    short_history_fallback: bool = False
    filenames_json: dict[str, Any] = Field(default_factory=dict)
    import_summary_json: dict[str, Any] = Field(default_factory=dict)
    blocking_conflicts: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reconciliation_issues_count: int = 0
    reconciliation_issues_sample: list[dict[str, Any]] = Field(default_factory=list)
    will_pause_kiotviet_auto_sync: bool = False
    will_cleanup_demo_data: bool = False
    expires_at: datetime
    created_at: datetime


class ImportPreviewCommitRequest(BaseModel):
    """Optimistic concurrency and idempotency payload for committing a staged preview."""

    expected_dataset_version: int | None = None
    expected_bundle_sha256: str | None = None
    idempotency_key: str | None = None


class DatasetHistoryItemOut(BaseModel):
    """Dataset version history item eligible for rollback inspection."""

    id: int
    store_id: int
    pos_source: str
    is_demo: bool
    status: str
    import_mode: str = "replace_all"
    update_scope: str = "all"
    branch: str | None = None
    stock_date: str | None = None
    sales_coverage_start: str | None = None
    sales_coverage_end: str | None = None
    coverage_status: str = "insufficient"
    readiness_status: str = "insufficient"
    is_active: bool = False
    can_activate: bool = False
    filenames_json: dict[str, Any] = Field(default_factory=dict)
    import_summary_json: dict[str, Any] = Field(default_factory=dict)
    warnings_json: list[Any] = Field(default_factory=list)
    reconciliation_issues_count: int = 0
    created_at: datetime


class DatasetRollbackOut(BaseModel):
    """Safe rollback activation response flagging any open POs needing review."""

    ok: bool = True
    active_upload_id: int
    previous_upload_id: int | None = None
    dataset_version: int
    pos_source: str
    already_active: bool = False
    pos_auto_sync_paused: bool = False
    open_po_review_count: int = 0
    open_po_ids: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    message: str


class DashboardReorderItem(BaseModel):
    """Prioritized reorder recommendation row for the home dashboard."""

    sku: str
    product_name: str
    unit: str
    supplier: str
    reason: str
    order_qty: int
    subtotal_vnd: float
    urgent: bool
    days_of_cover: float
    pack_size: int
    opening_stock: float = 0.0
    incoming_stock: int = 0


class OverstockItem(BaseModel):
    """High-capital slow-moving SKU summary for the home dashboard."""

    sku: str
    product_name: str
    unit: str
    opening_stock: float
    days_of_cover: float
    capital_vnd: float
    note: str


class DashboardSummaryOut(BaseModel):
    """Executive home dashboard payload scaled to 7, 14, or 30 days."""

    store_name: str
    owner_name: str
    is_demo_mode: bool
    horizon_days: int
    budget_vnd: float
    spend_needed_vnd: float
    recommended_full_spend_vnd: float
    low_stock_count: int
    overstock_count: int
    overstock_capital_vnd: float
    projected_revenue_vnd: float
    reorder_total_count: int = 0
    top_reorder_items: list[DashboardReorderItem]
    overstock_items: list[OverstockItem]
    warnings: list[str]
    short_history_fallback: bool
    missing_cost_count: int = 0
    min_low_days_of_cover: float | None = None
    urgent_low_stock_2d_count: int = 0
    last_synced_at: datetime | None = None
    unselected_low_stock_count: int = 0
    unselected_low_reasons: list[str] = Field(default_factory=list)
    seasonal_advisory: dict[str, Any] | None = None


class ImpactTrendPointOut(BaseModel):
    """Single chronological snapshot data point for the 30-day impact report."""

    label: str
    captured_at: datetime
    overstock_capital_vnd: float
    low_stock_count: int
    total_skus: int
    low_stock_rate_pct: float


class DashboardImpactOut(BaseModel):
    """Real 30-day operational impact summary derived from PurchaseOrders and AnalysisSnapshots."""

    window_days: int = 30
    orders_used_count: int = 0
    total_ordered_vnd: float = 0.0
    estimated_hours_saved: float = 0.0
    time_saved_assumption_note: str = ""
    snapshot_count: int = 0
    has_baseline_comparison: bool = False
    current_overstock_capital_vnd: float = 0.0
    baseline_overstock_capital_vnd: float | None = None
    overstock_capital_delta_vnd: float | None = None
    current_low_stock_rate_pct: float = 0.0
    baseline_low_stock_rate_pct: float | None = None
    low_stock_rate_delta_pct: float | None = None
    overstock_trend: list[ImpactTrendPointOut] = Field(default_factory=list)
    baseline_note: str = ""
    methodology_note: str = ""


class InventoryCountsOut(BaseModel):
    """SKU bucket counts across the active store catalog."""

    all: int
    low: int
    overstock: int
    healthy: int
    incoming: int = 0


class InventoryPendingPoOut(BaseModel):
    """Open KiotViet draft/pending PO linked to a SKU's incoming quantity."""

    po_code: str
    order_id: int | None = None
    supplier_name: str = ""
    qty: int = 0
    status: Literal["draft", "pending"] = "draft"
    created_at: datetime | None = None


class InventoryCoverageOut(BaseModel):
    """Catalog analysis coverage transparency from latest KiotViet sync diagnostics."""

    total_catalog_skus: int = 0
    analyzed_skus: int = 0
    missing_cost_count: int = 0
    unsold_count: int = 0
    needs_review_count: int = 0
    is_demo_mode: bool = False


class InventoryItemOut(BaseModel):
    """Single SKU inventory health row for /inventory."""

    sku: str
    product_name: str
    unit: str
    supplier: str
    status: Literal["low", "overstock", "healthy"]
    opening_stock: float
    incoming_stock: int
    days_of_cover: float
    capital_vnd: float
    purchase_unit_cost: float
    ref_price: float
    pack_size: int
    minimum_order_qty: int
    scaled_demand: float
    reason: str
    is_negative_margin: bool = False
    suggested_order_qty: int = 0
    suggested_order_cost_vnd: float = 0.0
    pending_pos: list[InventoryPendingPoOut] = Field(default_factory=list)


class InventoryOut(BaseModel):
    """Inventory screen payload with bucket counts, coverage scope, supplier list, and filtered items."""

    horizon_days: int
    counts: InventoryCountsOut
    overstock_capital_vnd: float = 0.0
    total_capital_vnd: float = 0.0
    coverage: InventoryCoverageOut = Field(default_factory=InventoryCoverageOut)
    suppliers: list[str]
    items: list[InventoryItemOut]


class ForecastChartPointOut(BaseModel):
    """Single bar or point for the forecast comparison chart."""

    label: str
    revenue_vnd: float
    kind: Literal["actual", "forecast"]


class ForecastFastMoverOut(BaseModel):
    """Top projected fast-moving SKU for the selected horizon."""

    sku: str
    product_name: str
    unit: str
    projected_qty: float
    projected_revenue_vnd: float
    reason: str


class ForecastSlowingItemOut(BaseModel):
    """High-capital slow-moving SKU surfaced on the forecast screen."""

    sku: str
    product_name: str
    unit: str
    opening_stock: float
    days_of_cover: float
    capital_vnd: float


class ForecastModelBreakdownOut(BaseModel):
    """Count of SKUs using each real forecasting model/method in the active snapshot."""

    model_name: str
    sku_count: int


class ForecastReliabilityOut(BaseModel):
    """Plain-Vietnamese forecast data reliability and technical transparency summary."""

    complete_months: int
    method_label: str
    note: str
    short_history_fallback: bool
    analyzed_sku_count: int = 0
    ml_sku_count: int = 0
    fallback_sku_count: int = 0
    data_source_label: str = "Lịch sử hóa đơn KiotViet"
    date_min: str | None = None
    date_max: str | None = None
    updated_at: datetime | None = None
    model_breakdown: list[ForecastModelBreakdownOut] = Field(default_factory=list)
    readiness_status: str = "insufficient"
    readiness_label: str = ""
    coverage_status: str = "insufficient"
    observed_sales_days: int = 0


class ForecastScenarioSummaryOut(BaseModel):
    """Real engine revenue & demand scenario output for conservative / expected / optimistic."""

    risk_level: Literal["conservative", "expected", "optimistic"]
    label: str
    description: str
    projected_revenue_vnd: float


class ForecastDemandItemOut(BaseModel):
    """Per-SKU demand forecast joined with current stock, pending incoming POs, and health rules."""

    sku: str
    product_name: str
    unit: str
    supplier: str
    status: Literal["low", "overstock", "healthy"]
    projected_qty: float
    projected_revenue_vnd: float
    opening_stock: float
    incoming_stock: int
    days_of_cover: float
    shortage_without_incoming: float
    shortage_with_incoming: float
    is_negative_margin: bool = False
    suggested_order_qty: int = 0
    pack_size: int = 1
    minimum_order_qty: int = 1
    selected_model: str = ""
    reason: str = ""


class ForecastInsightOut(BaseModel):
    """Deterministic business insight derived directly from forecast & stock data."""

    tone: Literal["positive", "neutral", "warning", "danger"]
    title: str
    detail: str


class ForecastOut(BaseModel):
    """Sales forecast screen payload scaled to 7, 14, or 30 days and demand scenario."""

    horizon_days: int
    risk_level: Literal["conservative", "expected", "optimistic"] = "expected"
    projected_revenue_vnd: float
    achievable_revenue_stock_only_vnd: float = 0.0
    achievable_revenue_with_incoming_vnd: float = 0.0
    comparison_baseline_label: str = ""
    comparison_delta_pct: float | None = None
    projected_units: float
    analyzed_sku_count: int = 0
    scenarios: list[ForecastScenarioSummaryOut] = Field(default_factory=list)
    chart_points: list[ForecastChartPointOut]
    demand_items: list[ForecastDemandItemOut] = Field(default_factory=list)
    insights: list[ForecastInsightOut] = Field(default_factory=list)
    fast_movers: list[ForecastFastMoverOut]
    slowing_items: list[ForecastSlowingItemOut]
    reliability: ForecastReliabilityOut


class StoreSkuOverrideItemIn(BaseModel):
    """Single SKU supplier/cost/pack/MOQ override input."""

    sku: str = Field(min_length=1, max_length=128)
    supplier_name: str | None = Field(default=None, max_length=255)
    purchase_unit_cost: float | None = Field(default=None, gt=0)
    pack_size: int | None = Field(default=None, ge=1)
    minimum_order_qty: int | None = Field(default=None, ge=1)

    @field_validator("sku")
    @classmethod
    def clean_sku(cls, value: str) -> str:
        return _strip_non_empty(value, "Mã hàng")

    @field_validator("supplier_name")
    @classmethod
    def clean_supplier_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("purchase_unit_cost")
    @classmethod
    def validate_finite_cost(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Giá nhập phải là số dương hợp lệ.")
        return value


class StoreSkuOverridesPatchRequest(BaseModel):
    """Batch upsert request for tenant SKU supplier and buying-term overrides."""

    overrides: list[StoreSkuOverrideItemIn] = Field(default_factory=list)


class StoreSkuOverrideOut(BaseModel):
    """Persisted per-store SKU override DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    sku: str
    supplier_name: str | None
    purchase_unit_cost: float | None
    pack_size: int | None
    minimum_order_qty: int | None
    updated_at: datetime


class PresetOptionOut(BaseModel):
    """Single budget preset recommendation (Tiết kiệm / Cân bằng / Mở rộng)."""

    budget_vnd: float
    label: str
    description: str = ""


class OrderCompareBudgetsRequest(BaseModel):
    """Input payload for comparing multiple real OR-Tools budget scenarios side-by-side."""

    horizon_days: int = Field(default=7, ge=1, le=90)
    risk_level: Literal["conservative", "expected", "optimistic"] = "expected"
    budgets_vnd: list[float] | None = Field(default=None, min_length=2, max_length=6)
    include_skus: list[str] | None = None

    @field_validator("budgets_vnd")
    @classmethod
    def validate_budgets_list(cls, value: list[float] | None) -> list[float] | None:
        if value is None:
            return None
        cleaned: list[float] = []
        for raw in value:
            if not math.isfinite(raw) or raw <= 0:
                raise ValueError("Mỗi mức ngân sách so sánh phải lớn hơn 0.")
            cleaned.append(float(round(raw)))
        return sorted(set(cleaned))


class OrderBudgetComparisonTierOut(BaseModel):
    """Exact OR-Tools optimization outcome and stockout trade-off for one budget tier."""

    budget_vnd: float
    label: str
    spent_vnd: float
    remaining_vnd: float
    restocked_item_count: int
    still_at_risk_count: int
    total_units: int
    projected_gross_profit_vnd: float
    summary_text: str


class OrderCompareBudgetsResponse(BaseModel):
    """Multi-budget trade-off comparison response powered by real OR-Tools MIP solves."""

    horizon_days: int
    risk_level: Literal["conservative", "expected", "optimistic"] = "expected"
    recommended_full_spend_vnd: float
    total_at_risk_before_order: int
    tiers: list[OrderBudgetComparisonTierOut] = Field(default_factory=list)


class OrderOptimizeRequest(BaseModel):
    """Input payload for 2-step order optimization and manual quantity preview."""

    horizon_days: int = Field(default=7, ge=1, le=90)
    preset_mode: Literal["saving", "balanced", "strong", "custom"] = "balanced"
    budget_vnd: float | None = None
    risk_level: Literal["conservative", "expected", "optimistic"] = "expected"
    manual_overrides: dict[str, int] | None = None
    supplier_overrides: dict[str, str] | None = None
    include_skus: list[str] | None = None

    @field_validator("budget_vnd")
    @classmethod
    def validate_budget_vnd(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Mức vốn nhập hàng phải lớn hơn 0.")
        return value

    @field_validator("manual_overrides")
    @classmethod
    def validate_manual_overrides(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        if value is None:
            return None
        cleaned: dict[str, int] = {}
        for sku, qty in value.items():
            sku_clean = str(sku).strip()
            if not sku_clean:
                continue
            if isinstance(qty, bool) or not isinstance(qty, int) or qty < 0:
                raise ValueError(f"Số lượng chỉnh tay cho mã {sku_clean} phải là số nguyên không âm.")
            cleaned[sku_clean] = qty
        return cleaned

    @field_validator("supplier_overrides")
    @classmethod
    def validate_supplier_overrides(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        cleaned: dict[str, str] = {}
        for sku, sup in value.items():
            sku_clean = str(sku).strip()
            sup_clean = str(sup or "").strip()
            if sku_clean and sup_clean:
                cleaned[sku_clean] = sup_clean
        return cleaned

    @field_validator("include_skus")
    @classmethod
    def validate_include_skus(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [str(s).strip() for s in value if str(s).strip()]

    @model_validator(mode="after")
    def validate_custom_budget(self) -> "OrderOptimizeRequest":
        if self.preset_mode == "custom" and (self.budget_vnd is None or self.budget_vnd <= 0):
            raise ValueError("Khi chọn mức vốn tự nhập, vui lòng nhập số tiền vốn lớn hơn 0.")
        return self


class OrderCreateRequest(OrderOptimizeRequest):
    """Input payload for confirming and saving a purchase order."""


class OrderPreviewExportRequest(OrderOptimizeRequest):
    """Input payload for downloading a draft Excel/PDF preview without confirming the order."""

    supplier: str | None = None


class OrderPlanItemOut(BaseModel):
    """Per-SKU order recommendation and manual adjustment line item."""

    sku: str
    product_name: str
    unit: str
    supplier: str
    reason: str
    inventory_status: Literal["low", "overstock", "healthy"] = "healthy"
    reason_codes: list[str] = Field(default_factory=list)
    decision_reason: str = ""
    opening_stock: float
    incoming_stock: int
    days_of_cover: float
    demand: int
    unmet_need: int
    recommended_qty: int
    order_qty: int
    over_order_qty: int
    purchase_unit_cost: float
    ref_price: float
    subtotal_vnd: float
    projected_gross_profit_vnd: float
    new_purchase_gross_profit_vnd: float = 0.0
    sold_from_stock: int = 0
    sold_from_buy: int = 0
    pack_size: int
    minimum_order_qty: int
    is_negative_margin: bool = False
    pack_violation: bool = False
    delivery_violation: bool = False


class SupplierGroupOut(BaseModel):
    """Grouped purchase order lines per supplier with pre-formatted Zalo text."""

    supplier: str
    item_count: int
    total_units: int
    total_vnd: float
    items: list[OrderPlanItemOut]
    zalo_text: str


class OrderOptimizeResponse(BaseModel):
    """Optimization preview payload returned by POST /orders/optimize."""

    horizon_days: int
    preset_mode: Literal["saving", "balanced", "strong", "custom"]
    effective_budget_vnd: float
    recommended_full_spend_vnd: float = 0.0
    presets: dict[str, PresetOptionOut]
    total_cost_vnd: float
    remaining_budget_vnd: float
    item_count: int
    total_units: int
    projected_revenue_vnd: float
    projected_gross_profit_vnd: float
    new_purchase_gross_profit_vnd: float = 0.0
    opening_stock_gross_profit_vnd: float = 0.0
    missing_cost_count: int = 0
    items: list[OrderPlanItemOut]
    supplier_groups: list[SupplierGroupOut]
    warnings: list[str]
    seasonal_advisory: dict[str, Any] | None = None


class KiotVietPoSyncEntryOut(BaseModel):
    """Tracked KiotViet draft/completed/cancelled purchase order sync state per supplier."""

    po_id: int
    po_code: str
    supplier_id: int
    supplier_name: str
    branch_id: int | None = None
    branch_name: str = ""
    item_count: int = 0
    total_vnd: float = 0
    status: Literal["draft", "completed", "cancelled"] = "draft"
    pushed_at: datetime | None = None
    completed_at: datetime | None = None
    previous_po_codes: list[str] = Field(default_factory=list)


class PurchaseOrderOut(BaseModel):
    """Confirmed or received purchase order summary and line items."""

    id: int
    store_id: int
    upload_id: int | None
    status: str
    horizon_days: int
    budget_vnd: int
    total_cost_vnd: int
    item_count: int
    approval_stamp: str
    supplier_groups: list[SupplierGroupOut]
    items: list[OrderPlanItemOut]
    warnings: list[str] = Field(default_factory=list)
    received_at: datetime | None = None
    received_items: list[dict[str, Any]] = Field(default_factory=list)
    receipt_note: str | None = None
    kiotviet_po_sync: dict[str, KiotVietPoSyncEntryOut] = Field(default_factory=dict)
    created_at: datetime


class OrderPushKiotVietRequest(BaseModel):
    """Push a single supplier slip of a confirmed order as a KiotViet Draft PO."""

    supplier: str = Field(min_length=1, max_length=255)
    kiotviet_supplier_id: int | None = Field(default=None, gt=0)
    branch_id: int | None = Field(default=None, gt=0)
    note: str | None = Field(default=None, max_length=500)
    trigger_sync_after: bool = True

    @field_validator("supplier")
    @classmethod
    def clean_supplier(cls, value: str) -> str:
        return _strip_non_empty(value, "Nhà cung cấp")


class OrderPushKiotVietResponse(BaseModel):
    """Result of creating a KiotViet Draft PO (PNxxxxxx) for one supplier slip."""

    ok: bool = True
    order: PurchaseOrderOut
    pushed: KiotVietPoSyncEntryOut
    synced_incoming: bool = False
    reconciled_existing: bool = False
    message: str


class OrderReconcileKiotVietResponse(BaseModel):
    """Result of reconciling KiotViet PO statuses for a confirmed order."""

    ok: bool = True
    order: PurchaseOrderOut
    checked_count: int = 0
    reconciled_suppliers: list[str] = Field(default_factory=list)
    message: str


class ZaloSupplierGroupOut(BaseModel):
    """Copy-ready Zalo text block for one supplier."""

    supplier: str
    item_count: int
    total_vnd: float
    text: str


class OrderZaloTextOut(BaseModel):
    """Zalo export payload grouped by supplier for a confirmed order."""

    order_id: int
    store_name: str
    horizon_days: int
    groups: list[ZaloSupplierGroupOut]


class CopilotAskRequest(BaseModel):
    """Natural-language question payload for Grocery AI Copilot."""

    question: str = Field(min_length=1, max_length=2000)
    horizon_days: int = Field(default=7, ge=1, le=90)
    current_budget_vnd: float | None = Field(default=None, gt=0)
    session_id: int | None = Field(default=None, gt=0)
    current_page: str | None = Field(default=None, max_length=64)
    selected_sku: str | None = Field(default=None, max_length=128)
    mentioned_skus: list[str] = Field(default_factory=list, max_length=10)
    active_upload_id: int | None = Field(default=None, gt=0)
    regenerate_from_message_id: int | None = Field(default=None, gt=0)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        return _strip_non_empty(value, "Câu hỏi")

    @field_validator("current_budget_vnd")
    @classmethod
    def validate_current_budget(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Ngân sách hiện tại phải lớn hơn 0.")
        return value

    @field_validator("current_page", "selected_sku")
    @classmethod
    def clean_optional_ctx(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("mentioned_skus")
    @classmethod
    def clean_mentioned_skus(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for raw in value or []:
            s = str(raw or "").strip()[:128]
            if s and s not in seen:
                seen.append(s)
        return seen[:10]


class CopilotActionOut(BaseModel):
    """One-click actionable button suggestion returned by Copilot."""

    type: Literal["apply_budget"] = "apply_budget"
    budget_vnd: int
    horizon_days: int
    label: str


class CopilotCtaOut(BaseModel):
    """Safe user-confirmed navigation or draft handoff CTA returned alongside a Copilot answer."""

    type: Literal["apply_budget", "navigate"] = "navigate"
    label: str
    path: str = "/app/orders"
    budget_vnd: int | None = None
    horizon_days: int | None = None
    sku: str | None = None
    variant: Literal["primary", "secondary"] = "secondary"


class CopilotToolStepOut(BaseModel):
    """Shop-owner readable execution step performed by backend tools."""

    label: str
    status: Literal["done", "failed"] = "done"


class CopilotCardOut(BaseModel):
    """Structured rich/interactive card attached to a Copilot response or persisted message."""

    card_type: str
    data: dict[str, Any] = Field(default_factory=dict)


CopilotResponseType = Literal[
    "text",
    "product_insight",
    "budget_simulation",
    "revenue_chart",
    "product_ranking",
    "purchase_order",
]


CopilotIntent = Literal[
    "budget_simulation",
    "overstock",
    "rationale",
    "summary",
    "sku_lookup",
    "monthly_sales",
    "order_history",
    "supplier_lookup",
    "security_refusal",
    "user_profile",
    "store_context",
    "general_chat",
    "knowledge_query",
]


class CopilotAskResponse(BaseModel):
    """Plain-Vietnamese Grocery AI Copilot answer payload with structured rich data."""

    intent: CopilotIntent
    answer_text: str
    highlights: list[str] = Field(default_factory=list)
    action: CopilotActionOut | None = None
    used_cloud_llm: bool = False
    session_id: int | None = None
    message_id: int | None = None
    tools_used: list[str] = Field(default_factory=list)
    security_blocked: bool = False
    response_type: CopilotResponseType = "text"
    mode: Literal["internal", "cloud_masked", "cloud_full"] = "internal"
    masked_financials: bool = True
    context: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, Any] | None = None
    cards: list[CopilotCardOut] = Field(default_factory=list)
    actions: list[CopilotCtaOut] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    tool_steps: list[CopilotToolStepOut] = Field(default_factory=list)
    data_scope_note: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    token_source: Literal["actual", "estimated", "none"] | None = None
    model_name: str | None = None


class CopilotSimulateBudgetRequest(BaseModel):
    """Read-only interactive What-if Simulator request executing real OR-Tools MIP optimization."""

    horizon_days: int = Field(default=7, ge=1, le=90)
    budget_vnd: float = Field(gt=0)

    @field_validator("budget_vnd")
    @classmethod
    def validate_sim_budget(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Mức vốn mô phỏng phải lớn hơn 0.")
        return value


class CopilotSimulateBudgetResponse(BaseModel):
    """Verified OR-Tools simulation snapshot returned for interactive What-if Budget Card switching."""

    data: dict[str, Any]
    action: CopilotActionOut
    actions: list[CopilotCtaOut] = Field(default_factory=list)
    data_scope_note: str | None = None


class ChatSessionOut(BaseModel):
    """Persisted Copilot chat session summary."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    title: str
    is_pinned: bool = False
    summary_text: str | None = None
    created_at: datetime
    updated_at: datetime


class ChatSessionUpdateRequest(BaseModel):
    """Partial update payload for renaming or pinning a user's own Copilot session."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_pinned: bool | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Tiêu đề cuộc trò chuyện")

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> "ChatSessionUpdateRequest":
        null_fields = [
            field_name
            for field_name in self.model_fields_set
            if getattr(self, field_name) is None
        ]
        if null_fields:
            raise ValueError(_format_non_empty_field_error(null_fields))
        return self


class ChatMessageFeedbackRequest(BaseModel):
    """User thumbs up/down feedback and optional note on an assistant Copilot message."""

    feedback: Literal["up", "down"] | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


StoreMemoryCategory = Literal[
    "purchasing_rule",
    "supplier_pref",
    "budget_pref",
    "store_note",
]


class StoreMemoryCreateRequest(BaseModel):
    """Owner request to add a persistent store purchasing/operations preference."""

    category: StoreMemoryCategory = "purchasing_rule"
    content: str = Field(min_length=1, max_length=500)
    source: Literal["user", "copilot"] = "user"

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        return _strip_non_empty(value, "Nội dung quy tắc")


class StoreMemoryUpdateRequest(BaseModel):
    """Owner partial update payload for an existing store memory."""

    category: StoreMemoryCategory | None = None
    content: str | None = Field(default=None, min_length=1, max_length=500)
    is_active: bool | None = None

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Nội dung quy tắc")

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> "StoreMemoryUpdateRequest":
        null_fields = [
            field_name
            for field_name in self.model_fields_set
            if getattr(self, field_name) is None
        ]
        if null_fields:
            raise ValueError(_format_non_empty_field_error(null_fields))
        return self


class StoreMemoryOut(BaseModel):
    """Persisted store preference/rule DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    user_id: int | None = None
    category: StoreMemoryCategory
    content: str
    source: Literal["user", "copilot"] = "user"
    is_active: bool = True
    created_at: datetime
    updated_at: datetime


class CopilotMentionOut(BaseModel):
    """Autocomplete suggestion item for @SKU and @supplier mentions in Copilot composer."""

    kind: Literal["sku", "supplier"]
    id: str
    label: str
    sublabel: str = ""


class CopilotActionProposalOut(BaseModel):
    """Human-in-the-Loop Copilot action proposal summary and preview."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    proposal_uid: str
    action_type: str
    title: str
    summary: str = ""
    preview: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("preview", "preview_json"),
    )
    status: Literal["pending", "processing", "confirmed", "cancelled", "expired", "failed"] = (
        "pending"
    )
    result: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("result", "result_json"),
    )
    expires_at: datetime | None = None
    confirmed_at: datetime | None = None
    created_at: datetime


class CopilotActionConfirmResponse(BaseModel):
    """Execution response returned after confirming a pending Copilot action proposal."""

    ok: bool = True
    proposal: CopilotActionProposalOut
    message: str = ""
    result: dict[str, Any] = Field(default_factory=dict)
    draft_plan_handoff: dict[str, Any] | None = None


class ChatMessageOut(BaseModel):
    """Persisted Copilot chat message DTO with optional hydrated structured response payload."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    role: Literal["user", "assistant"]
    content: str
    intent: str | None = None
    tools_used: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    action: CopilotActionOut | None = None
    used_cloud_llm: bool = False
    security_blocked: bool = False
    feedback: Literal["up", "down"] | None = None
    feedback_note: str | None = None
    created_at: datetime
    response_type: CopilotResponseType = "text"
    mode: Literal["internal", "cloud_masked", "cloud_full"] = "internal"
    masked_financials: bool = True
    context: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, Any] | None = None
    cards: list[CopilotCardOut] = Field(default_factory=list)
    actions: list[CopilotCtaOut] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    tool_steps: list[CopilotToolStepOut] = Field(default_factory=list)
    data_scope_note: str | None = None


class CopilotAuditLogOut(BaseModel):
    """Owner-only Copilot security and tool audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    user_id: int
    user_role: str
    session_id: int | None = None
    question: str
    intent: str
    tools_called: list[str] = Field(default_factory=list)
    decision: str
    denied_reason: str | None = None
    used_cloud_llm: bool = False
    estimated_tokens: int = 0
    latency_ms: int = 0
    created_at: datetime


class CopilotUsageOut(BaseModel):
    """Monthly AI Copilot usage & quota telemetry for the current store."""

    month: str
    used_this_month: int
    monthly_limit: int
    remaining: int
    is_unlimited: bool = False
    internal_calls: int = 0
    cloud_llm_calls: int
    blocked_count: int
    estimated_tokens: int
    plan_code: str
    period_end: datetime | None = None
    quota_rule_note: str = ""
    llm_configured: bool
    llm_model_label: str


class StorePaymentTxOut(BaseModel):
    """Sanitized store-scoped VietQR payment transaction history item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    amount_vnd: int
    plan_code: str | None = None
    status: str
    transfer_content: str
    payment_order_id: int | None = None
    receipt_number: str | None = None
    order_code: str | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    created_at: datetime


class CreatePaymentOrderRequest(BaseModel):
    """Customer request to create or reuse a trackable VietQR payment order."""

    plan_code: Literal["starter_monthly", "starter_yearly"]
    force_new: bool = False


class MarkOrderTransferredRequest(BaseModel):
    """Customer manual transfer confirmation note (moves order to awaiting_review only)."""

    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PaymentOrderOut(BaseModel):
    """Trackable per-checkout VietQR payment order DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_code: str
    store_id: int
    plan_code: str
    plan_name: str
    order_type: str
    amount_vnd: int
    period_days: int
    status: str
    bank_name: str
    bank_bin: str
    account_no: str
    account_name: str
    transfer_content: str
    customer_note: str | None = None
    reject_reason: str | None = None
    expires_at: datetime
    remaining_seconds: int = 0
    paid_at: datetime | None = None
    payment_tx_id: int | None = None
    receipt_number: str | None = None
    projected_period_start: datetime | None = None
    projected_period_end: datetime | None = None
    emv_payload: str | None = None
    qr_svg_data_uri: str | None = None
    created_at: datetime


class PaymentOrderDetailOut(PaymentOrderOut):
    """Detailed payment order DTO including the store's live subscription state."""

    subscription: SubscriptionOut | None = None


class CreateRefundRequest(BaseModel):
    """Customer refund request payload for an eligible applied payment transaction."""

    payment_tx_id: int
    reason: str = Field(min_length=10, max_length=1000)
    bank_name: str = Field(min_length=2, max_length=128)
    bank_account_no: str = Field(min_length=4, max_length=64)
    bank_account_name: str = Field(min_length=2, max_length=255)

    @field_validator("reason", "bank_name", "bank_account_no", "bank_account_name", mode="before")
    @classmethod
    def strip_text_fields(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class RefundRequestOut(BaseModel):
    """Store-scoped refund request record DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int
    payment_tx_id: int
    receipt_number: str | None = None
    amount_vnd: int
    reason: str
    bank_name: str
    bank_account_no: str
    bank_account_name: str
    status: str
    admin_note: str | None = None
    resolved_by: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime


class ForgotPasswordRequest(BaseModel):
    """Request a password reset link via email."""

    identifier: str = Field(min_length=3, max_length=255)

    @field_validator("identifier")
    @classmethod
    def clean_identifier(cls, value: str) -> str:
        return _normalize_identifier(value)


class ForgotPasswordResponse(BaseModel):
    """Safe password reset acknowledgement (dev fields exposed only in local console mode)."""

    ok: bool = True
    message: str
    delivery_channel: str = "console"
    dev_reset_code: str | None = None
    dev_reset_token: str | None = None
    dev_reset_url: str | None = None


class ResetPasswordValidateResponse(BaseModel):
    """Single-use password reset link validity check (zero user PII)."""

    valid: bool
    message: str


class ResetPasswordRequest(BaseModel):
    """Complete self-service password reset with a single-use reset link token."""

    token: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("token")
    @classmethod
    def clean_token(cls, value: str) -> str:
        return _strip_non_empty(value, "Liên kết đặt lại mật khẩu")

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return validate_strong_password(value)


class ResetPasswordResponse(BaseModel):
    """Password reset completion acknowledgement."""

    ok: bool = True
    message: str


class VerifyEmailRequest(BaseModel):
    """Verify signup email ownership using a 6-digit numeric OTP."""

    otp_code: str = Field(min_length=6, max_length=6)

    @field_validator("otp_code", mode="before")
    @classmethod
    def clean_otp_code(cls, value: Any) -> str:
        return _validate_six_digit_otp(value)


class ResendVerificationResponse(BaseModel):
    """Acknowledgement returned after resending a signup verification OTP."""

    ok: bool = True
    message: str
    resend_after_seconds: int = 60
    dev_verification_code: str | None = None


class ChangeUnverifiedEmailRequest(BaseModel):
    """Correct a mistyped email address before completing initial verification."""

    new_email: str = Field(min_length=5, max_length=255)

    @field_validator("new_email")
    @classmethod
    def clean_new_email(cls, value: str) -> str:
        return _normalize_email(value, "Email mới")


class ChangeUnverifiedEmailResponse(BaseModel):
    """Acknowledgement returned after updating an unverified email and issuing a fresh OTP."""

    ok: bool = True
    message: str
    email: str
    resend_after_seconds: int = 60
    dev_verification_code: str | None = None


class ChangePasswordRequest(BaseModel):
    """Authenticated password change request."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=72)

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return validate_strong_password(value)


class ChangePasswordResponse(BaseModel):
    """Authenticated password change confirmation carrying a refreshed access token."""

    ok: bool = True
    message: str
    access_token: str
    token_type: str = "bearer"
    revoked_other_sessions: int = 0


class ProfileUpdateRequest(BaseModel):
    """Personal profile update payload (full_name, optional VN phone, safe image data-URI avatar)."""

    full_name: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    avatar_url: str | None = None

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Họ và tên")

    @field_validator("phone")
    @classmethod
    def validate_vn_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        compact = re.sub(r"[\s.\-]+", "", stripped)
        if not _VN_PHONE_RE.fullmatch(compact):
            raise ValueError(
                "Số điện thoại Việt Nam không hợp lệ (ví dụ: 0912345678 hoặc +84912345678)."
            )
        return compact

    @field_validator("avatar_url")
    @classmethod
    def validate_avatar_data_uri(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        match = _AVATAR_DATA_URI_RE.fullmatch(cleaned)
        if not match:
            raise ValueError(
                "Ảnh đại diện chỉ hỗ trợ định dạng PNG, JPEG hoặc WebP."
            )
        mime_subtype = match.group(1).lower()
        b64_payload = re.sub(r"\s+", "", match.group(2))
        if not b64_payload or len(b64_payload) > 400_000:
            raise ValueError("Ảnh đại diện vượt quá giới hạn dung lượng 256 KB.")
        try:
            decoded = base64.b64decode(b64_payload, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Dữ liệu ảnh đại diện không hợp lệ.") from exc
        if not decoded:
            raise ValueError("Dữ liệu ảnh đại diện không hợp lệ.")
        if len(decoded) > _MAX_AVATAR_BYTES:
            raise ValueError("Ảnh đại diện vượt quá giới hạn dung lượng 256 KB.")
        return f"data:image/{mime_subtype};base64,{b64_payload}"

    @model_validator(mode="after")
    def reject_null_full_name(self) -> "ProfileUpdateRequest":
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("Họ và tên không được để trống.")
        return self


class ChangeEmailRequest(BaseModel):
    """Step 1 of verified email change: verify password and dispatch OTP to new email."""

    current_password: str = Field(min_length=1, max_length=128)
    new_email: str = Field(min_length=5, max_length=255)

    @field_validator("new_email")
    @classmethod
    def clean_new_email(cls, value: str) -> str:
        return _normalize_email(value, "Email mới")


class ChangeEmailRequestResponse(BaseModel):
    """Response returned after dispatching an email-change OTP."""

    ok: bool = True
    message: str
    target_email: str
    resend_after_seconds: int = 60
    dev_verification_code: str | None = None


class ChangeEmailConfirmRequest(BaseModel):
    """Step 2 of verified email change: confirm ownership of new_email with 6-digit OTP."""

    new_email: str = Field(min_length=5, max_length=255)
    otp_code: str = Field(min_length=6, max_length=6)

    @field_validator("new_email")
    @classmethod
    def clean_new_email(cls, value: str) -> str:
        return _normalize_email(value, "Email mới")

    @field_validator("otp_code", mode="before")
    @classmethod
    def clean_otp_code(cls, value: Any) -> str:
        return _validate_six_digit_otp(value)


class UserSessionOut(BaseModel):
    """Active per-device login session DTO."""

    id: str
    device_label: str
    ip_address: str = ""
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    is_current: bool = False


class UserSessionsResponse(BaseModel):
    """List of active per-device sessions for the current account."""

    sessions: list[UserSessionOut] = Field(default_factory=list)


class RevokeSessionResponse(BaseModel):
    """Acknowledgement returned after revoking a single device session."""

    ok: bool = True
    message: str
    revoked_current: bool = False


class LogoutAllRequest(BaseModel):
    """Request to revoke all active login sessions (optionally keeping current session)."""

    keep_current: bool = False


class LogoutAllResponse(BaseModel):
    """Acknowledgement returned after revoking multiple login sessions."""

    ok: bool = True
    message: str
    revoked_count: int = 0


class DeleteAccountRequest(BaseModel):
    """Owner-only self-service permanent account deletion request."""

    current_password: str = Field(min_length=1, max_length=128)
    confirm_text: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=500)
    acknowledge_plan_forfeiture: bool = False

    @field_validator("confirm_text")
    @classmethod
    def clean_confirm_text(cls, value: str) -> str:
        return _strip_non_empty(value, "Chuỗi xác nhận")

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DeleteAccountResponse(BaseModel):
    """Permanent account deletion confirmation payload."""

    ok: bool = True
    message: str


class OrderReceiveItemIn(BaseModel):
    """Actual received quantity for one SKU on a confirmed purchase order."""

    sku: str = Field(min_length=1, max_length=128)
    received_qty: float = Field(ge=0)


class OrderReceiveRequest(BaseModel):
    """Confirm physical goods receipt for a purchase order and add stock to inventory."""

    items: list[OrderReceiveItemIn] | None = None
    note: str | None = Field(default=None, max_length=500)


class OrderReceiveResponse(BaseModel):
    """Updated purchase order after goods receipt plus inventory update summary."""

    order: PurchaseOrderOut
    updated_skus_count: int
    total_units_added: float
    message: str


class VietQRWebhookResponse(BaseModel):
    """Result of processing a VietQR payment transfer webhook."""

    ok: bool = True
    status: str
    transaction_id: str
    store_id: int | None = None
    plan_code: str | None = None
    message: str


class AdminServiceStatusOut(BaseModel):
    """Runtime status of pluggable SaaS infrastructure adapters (no secrets exposed)."""

    database: str
    storage: str
    email: str
    payment_webhook: str
    llm: str
    pos_scheduler: str
    cloudflare_edge: str = "Chưa kết nối (Chế độ cục bộ)"
    public_tunnel: str = "Chỉ chạy cục bộ (localhost)"


class AdminStoreRowOut(BaseModel):
    """Sanitized customer store operational row for the platform admin console."""

    store_id: int
    store_name: str
    owner_id: int
    owner_name: str
    owner_identifier: str
    owner_is_active: bool = True
    pos_source: str
    plan_code: str
    subscription_status: str
    is_lifetime: bool = False
    days_remaining: int
    custom_ai_quota_monthly: int | None = None
    effective_ai_quota: int = 100
    admin_note: str | None = None
    upgrade_request_note: str | None = None
    upgrade_requested_at: datetime | None = None
    orders_count: int = 0
    ai_calls_this_month: int = 0
    kiotviet_connected: bool = False
    kiotviet_retailer: str | None = None
    kiotviet_last_sync_status: str | None = None
    kiotviet_last_synced_at: datetime | None = None
    created_at: datetime


class AdminUserStatusRequest(BaseModel):
    """Admin request to lock or unlock a customer account."""

    is_active: bool


class AdminUserStatusResponse(BaseModel):
    """Customer account lock/unlock result."""

    ok: bool = True
    user_id: int
    identifier: str
    is_active: bool


class AdminPaymentTxOut(BaseModel):
    """Recent VietQR payment transaction record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    store_id: int | None = None
    provider: str
    external_tx_id: str
    amount_vnd: int
    transfer_content: str
    plan_code: str | None = None
    status: str
    payment_order_id: int | None = None
    receipt_number: str | None = None
    order_code: str | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    created_at: datetime


class AdminOverviewOut(BaseModel):
    """Platform-wide operational telemetry for /admin (metadata only, zero SKU/invoice PII)."""

    total_stores: int
    pending_activation_stores: int = 0
    trialing_stores: int
    active_paid_stores: int
    vip_stores: int = 0
    expired_stores: int
    pending_upgrade_requests: int
    total_users: int = 0
    total_revenue_vnd: int = 0
    revenue_this_month_vnd: int = 0
    mrr_vnd: int = 0
    arr_vnd: int = 0
    pending_payment_orders: int = 0
    open_refund_requests: int = 0
    kiotviet_error_stores: int = 0
    open_support_tickets: int = 0
    total_ai_calls_this_month: int
    blocked_ai_calls_this_month: int
    services: AdminServiceStatusOut
    stores: list[AdminStoreRowOut]
    recent_transactions: list[AdminPaymentTxOut]


class AdminSimulateVietQRRequest(BaseModel):
    """Test helper allowing admin to simulate a SePay/PayOS bank transfer webhook locally."""

    store_id: int = Field(gt=0)
    plan_code: Literal["starter_monthly", "starter_yearly"] = "starter_monthly"


class AdminUserRowOut(BaseModel):
    """Platform-wide user account row for Admin Users CRUD."""

    id: int
    identifier: str
    full_name: str
    role: str
    is_active: bool
    email_verified: bool = True
    locked_until: datetime | None = None
    active_sessions_count: int = 0
    store_id: int | None = None
    store_name: str | None = None
    plan_code: str | None = None
    subscription_status: str | None = None
    is_lifetime: bool = False
    created_at: datetime


class AdminUsersListResponse(BaseModel):
    """Filtered user directory returned to the Admin Console."""

    total: int
    users: list[AdminUserRowOut]


class AdminCreateUserRequest(BaseModel):
    """Admin request to provision an owner (with store + plan), staff, or admin account."""

    identifier: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=1, max_length=255)
    role: Literal["owner", "staff", "admin"] = "owner"
    store_id: int | None = Field(default=None, gt=0)
    store_name: str | None = Field(default=None, max_length=255)
    initial_plan_code: Literal["trial", "starter_monthly", "starter_yearly", "vip"] = "trial"
    period_days: int | None = Field(default=None, gt=0, le=3660)
    admin_note: str | None = Field(default=None, max_length=500)

    @field_validator("identifier")
    @classmethod
    def clean_identifier(cls, value: str) -> str:
        return _normalize_identifier(value)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        return _strip_non_empty(value, "Họ và tên")

    @field_validator("store_name")
    @classmethod
    def clean_store_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        return validate_strong_password(value)

    @model_validator(mode="after")
    def validate_password_not_email(self) -> "AdminCreateUserRequest":
        validate_password_against_identifier(self.password, self.identifier)
        return self


class AdminUpdateUserRequest(BaseModel):
    """Admin partial update payload for any user account."""

    full_name: str | None = Field(default=None, min_length=1, max_length=255)
    identifier: str | None = Field(default=None, min_length=3, max_length=255)
    role: Literal["owner", "staff", "admin"] | None = None
    store_id: int | None = Field(default=None, gt=0)
    is_active: bool | None = None

    @field_validator("identifier")
    @classmethod
    def clean_identifier(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_identifier(value)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Họ và tên")


class AdminDeleteResponse(BaseModel):
    """Acknowledgement payload for admin deletion actions."""

    ok: bool = True
    deleted_id: int
    message: str


class AdminTransactionRowOut(AdminPaymentTxOut):
    """VietQR payment transaction enriched with store name for Admin billing tab."""

    store_name: str | None = None


class AdminTransactionsResponse(BaseModel):
    """Filtered VietQR payment transaction ledger with revenue aggregates."""

    total: int
    total_revenue_vnd: int
    revenue_this_month_vnd: int
    transactions: list[AdminTransactionRowOut]


class AdminPaymentOrderRowOut(BaseModel):
    """Admin billing queue row for a customer VietQR payment order."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    order_code: str
    store_id: int
    store_name: str
    owner_identifier: str
    plan_code: str
    order_type: str
    amount_vnd: int
    period_days: int
    status: str
    customer_note: str | None = None
    reject_reason: str | None = None
    payment_tx_id: int | None = None
    expires_at: datetime
    paid_at: datetime | None = None
    created_at: datetime


class AdminPaymentOrdersResponse(BaseModel):
    """Filtered list of customer payment orders for the Admin console."""

    total: int
    orders: list[AdminPaymentOrderRowOut]


class AdminApproveOrderRequest(BaseModel):
    """Admin manual approval payload for a verified customer payment order."""

    admin_note: str | None = Field(default=None, max_length=500)

    @field_validator("admin_note")
    @classmethod
    def clean_admin_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AdminRejectOrderRequest(BaseModel):
    """Admin rejection payload for an unverified or invalid payment order."""

    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class AdminReconcileTransactionRequest(BaseModel):
    """Admin reconciliation payload linking unmatched/underpaid/needs_review transfers to a store plan."""

    store_id: int
    plan_code: Literal["starter_monthly", "starter_yearly"]
    order_code: str | None = Field(default=None, max_length=32)
    extra_tx_ids: list[int] = Field(default_factory=list)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("order_code", "note")
    @classmethod
    def clean_optional_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class AdminRefundRequestRowOut(RefundRequestOut):
    """Admin billing queue row for a customer refund request enriched with store & owner metadata."""

    store_name: str = ""
    owner_identifier: str = ""


class AdminRefundRequestsResponse(BaseModel):
    """Filtered list of customer refund requests for the Admin console."""

    total: int
    requests: list[AdminRefundRequestRowOut]


class AdminDecideRefundRequest(BaseModel):
    """Admin decision payload for approving, rejecting, or completing a refund request."""

    decision: Literal["approved", "rejected", "refunded"]
    admin_note: str = Field(min_length=3, max_length=500)
    revoke_subscription: bool = False

    @field_validator("admin_note", mode="before")
    @classmethod
    def strip_admin_note(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class AdminAuditLogOut(BaseModel):
    """Immutable administrator action record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: int | None = None
    actor_identifier: str
    action: str
    target_type: str
    target_id: int | None = None
    target_label: str
    details_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AdminAuditLogsResponse(BaseModel):
    """Recent administrator audit log entries."""

    total: int
    logs: list[AdminAuditLogOut]


class KiotVietBranchOut(BaseModel):
    """Single KiotViet branch metadata item."""

    id: int
    name: str
    is_active: bool = True


class KiotVietSupplierOut(BaseModel):
    """Single KiotViet supplier metadata item."""

    id: int
    code: str = ""
    name: str


class SyncDiagnosticSkuOut(BaseModel):
    """Single skipped SKU item surfaced in a KiotViet sync quality report."""

    sku: str
    product_name: str
    reason: str


class SyncDiagnosticsOut(BaseModel):
    """Data quality diagnostics captured during a KiotViet sync run."""

    sync_mode: str = "full_12m"
    branch_name: str = ""
    total_catalog_skus: int = 0
    synced_skus: int = 0
    skipped_missing_cost_count: int = 0
    skipped_unsold_count: int = 0
    skipped_incomplete_invoice_lines: int = 0
    cancelled_invoices_excluded: int = 0
    complete_months_count: int = 0
    ml_available: bool = False
    data_truncated: bool = False
    incoming_po_sync_status: Literal["ok", "truncated", "failed"] = "ok"
    sync_warnings: list[str] = Field(default_factory=list)
    analyzed_revenue_share_pct: float | None = None
    skipped_missing_cost_skus: list[SyncDiagnosticSkuOut] = Field(default_factory=list)
    skipped_unsold_skus: list[SyncDiagnosticSkuOut] = Field(default_factory=list)


class PosSyncDiscoverRequest(BaseModel):
    """Verify KiotViet credentials and discover available branches and suppliers."""

    retailer_name: str = Field(min_length=1, max_length=255)
    client_id: str | None = Field(default=None, max_length=255)
    client_secret: str | None = Field(default=None, max_length=512)

    @field_validator("retailer_name")
    @classmethod
    def clean_retailer_name(cls, value: str) -> str:
        return _strip_non_empty(value, "Tên gian hàng")


class PosSyncDiscoverResponse(BaseModel):
    """Result of KiotViet store discovery (product count, branches, suppliers)."""

    ok: bool
    retailer_name: str
    product_count: int = 0
    branches: list[KiotVietBranchOut] = Field(default_factory=list)
    suppliers: list[KiotVietSupplierOut] = Field(default_factory=list)
    default_branch_id: int | None = None
    message: str


class PosSyncHistoryEntryOut(BaseModel):
    """Single historical POS sync attempt (manual, scheduled auto, or full backfill)."""

    synced_at: datetime
    sync_type: Literal["full_backfill", "manual", "auto"] = "manual"
    status: Literal["success", "failed"] = "success"
    branch_name: str = ""
    synced_skus: int = 0
    message: str = ""


class PosSyncConfigOut(BaseModel):
    """Sanitized single-branch POS API sync configuration (credentials masked)."""

    provider: Literal["kiotviet", "sapo"] = "kiotviet"
    retailer_name: str = ""
    has_credentials: bool = False
    has_client_secret: bool = False
    credential_hint: str = ""
    use_test_mode: bool = False
    auto_sync_enabled: bool = False
    sync_hour_vn: int = 22
    branch_id: int | None = None
    branch_name: str = ""
    branches: list[KiotVietBranchOut] = Field(default_factory=list)
    suppliers: list[KiotVietSupplierOut] = Field(default_factory=list)
    last_sync_diagnostics: SyncDiagnosticsOut | None = None
    sync_history: list[PosSyncHistoryEntryOut] = Field(default_factory=list)
    last_synced_at: datetime | None = None
    last_sync_status: str | None = None
    last_sync_message: str | None = None


class PosSyncConfigUpdateRequest(BaseModel):
    """Save single-branch KiotViet API sync settings."""

    provider: Literal["kiotviet", "sapo"] = "kiotviet"
    retailer_name: str = Field(default="", max_length=255)
    client_id: str | None = Field(default=None, max_length=255)
    client_secret: str | None = Field(default=None, max_length=512)
    use_test_mode: bool = False
    auto_sync_enabled: bool = False
    sync_hour_vn: int = Field(default=22, ge=0, le=23)
    branch_id: int | None = Field(default=None, gt=0)
    branch_name: str | None = Field(default=None, max_length=255)


class PosSyncTestResponse(BaseModel):
    """Connection handshake test result for KiotViet / Sapo."""

    ok: bool
    provider: str
    mode: Literal["live", "test"]
    message: str


class PosSyncRunResponse(BaseModel):
    """Result of pulling fresh sales & stock from POS API and refreshing analytics."""

    ok: bool
    provider: str
    mode: Literal["live", "test"]
    upload_id: int
    ready_skus_count: int
    synced_at: datetime
    message: str
    diagnostics: SyncDiagnosticsOut | None = None


# ---------------------------------------------------------------------------
# Phase 03: Admin Portal & SaaS Platform Operations Schemas
# ---------------------------------------------------------------------------

CORE_PLAN_CODES: tuple[str, ...] = ("trial", "starter_monthly", "starter_yearly", "vip")

CorePlanCode = Literal["trial", "starter_monthly", "starter_yearly", "vip"]
KiotVietSyncHealth = Literal["healthy", "failed", "stale", "never_synced", "disconnected"]
AnnouncementSeverity = Literal["info", "warning", "maintenance", "success"]
AnnouncementAudience = Literal["all", "authenticated", "trial", "paid", "expired"]
FeatureRolloutMode = Literal["all", "plans", "stores", "off"]
SupportTicketCategory = Literal[
    "kiotviet_sync",
    "billing",
    "forecast_order",
    "ai_copilot",
    "account",
    "bug",
    "other",
]
SupportTicketPriority = Literal["low", "normal", "high", "urgent"]
SupportTicketStatus = Literal["open", "in_progress", "waiting_customer", "resolved", "closed"]


def _validate_safe_cta_url(value: Any) -> str | None:
    """Allow None, relative '/' (non-'//') paths, or http(s):// URLs; reject javascript:/data:."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Đường dẫn nút hành động phải là chuỗi ký tự hợp lệ.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("Đường dẫn nút hành động chứa ký tự điều khiển không hợp lệ.")
    low = cleaned.lower()
    if low.startswith(("javascript:", "data:", "vbscript:")):
        raise ValueError("Đường dẫn nút hành động không hợp lệ hoặc không an toàn.")
    if cleaned.startswith("/"):
        if cleaned.startswith("//"):
            raise ValueError("Đường dẫn tương đối không được bắt đầu bằng '//'.")
        return cleaned
    if low.startswith(("https://", "http://")):
        return cleaned
    raise ValueError("Đường dẫn nút hành động phải bắt đầu bằng '/', 'https://' hoặc 'http://'.")


def _reject_explicit_null_fields(
    model: BaseModel,
    non_nullable_fields: frozenset[str],
) -> None:
    """Raise ValueError if any non-nullable field was explicitly passed as JSON null."""
    null_fields = [
        name
        for name in (model.model_fields_set & non_nullable_fields)
        if getattr(model, name) is None
    ]
    if null_fields:
        raise ValueError(_format_non_empty_field_error(null_fields))


def _clean_positive_int_list(value: Any, field_label: str) -> Any:
    """Normalize and deduplicate a list of positive integer IDs."""
    if value is None or not isinstance(value, list):
        return value
    cleaned: list[int] = []
    seen: set[int] = set()
    for raw in value:
        if isinstance(raw, bool):
            raise ValueError(f"{field_label} chỉ chấp nhận ID cửa hàng là số nguyên dương.")
        try:
            num = int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_label} chỉ chấp nhận ID cửa hàng là số nguyên dương.") from exc
        if num <= 0:
            raise ValueError(f"{field_label} chỉ chấp nhận ID cửa hàng lớn hơn 0.")
        if num not in seen:
            seen.add(num)
            cleaned.append(num)
    return cleaned


def _clean_plan_code_list(value: Any) -> Any:
    """Strip, lowercase, and deduplicate plan codes before Literal validation."""
    if value is None or not isinstance(value, list):
        return value
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in value:
        code = str(raw or "").strip().lower()
        if code and code not in seen:
            seen.add(code)
            cleaned.append(code)
    return cleaned


def _validate_announcement_window(
    starts_at: datetime | None,
    ends_at: datetime | None,
) -> None:
    if starts_at is not None and ends_at is not None:
        s_utc = as_utc(starts_at)
        e_utc = as_utc(ends_at)
        if s_utc is not None and e_utc is not None and e_utc <= s_utc:
            raise ValueError("Thời điểm kết thúc thông báo phải sau thời điểm bắt đầu.")


class AdminMonthlyMetricPointOut(BaseModel):
    """Single monthly aggregate point for Admin overview revenue & store growth chart."""

    month: str
    label: str
    collected_revenue_vnd: int = 0
    new_stores: int = 0
    paid_transactions: int = 0


class AdminActionQueueOut(BaseModel):
    """Actionable pending operator queue counts displayed on Admin overview."""

    pending_payment_orders: int = 0
    unreconciled_transactions: int = 0
    open_refund_requests: int = 0
    kiotviet_error_stores: int = 0
    open_support_tickets: int = 0
    failed_emails_24h: int = 0


class AdminRecentCustomerOut(BaseModel):
    """Sanitized recent store/owner summary row on Admin overview."""

    store_id: int
    store_name: str
    owner_id: int
    owner_name: str
    owner_identifier: str
    plan_code: str
    subscription_status: str
    is_lifetime: bool = False
    days_remaining: int = 0
    kiotviet_connected: bool = False
    kiotviet_last_sync_status: str | None = None
    created_at: datetime


class AdminDashboardAnalyticsOut(BaseModel):
    """Comprehensive SaaS Admin overview analytics with MRR/ARR, monthly chart, and action queue."""

    months: int = 6
    mrr_vnd: int = 0
    arr_vnd: int = 0
    total_revenue_vnd: int = 0
    revenue_this_month_vnd: int = 0
    total_stores: int = 0
    total_users: int = 0
    active_paid_stores: int = 0
    vip_stores: int = 0
    trialing_stores: int = 0
    pending_activation_stores: int = 0
    expired_stores: int = 0
    monthly_series: list[AdminMonthlyMetricPointOut] = Field(default_factory=list)
    action_queue: AdminActionQueueOut = Field(default_factory=AdminActionQueueOut)
    recent_customers: list[AdminRecentCustomerOut] = Field(default_factory=list)


class AdminKiotVietConnectionRowOut(BaseModel):
    """Sanitized KiotViet connection & sync health row (zero encrypted credentials)."""

    store_id: int
    store_name: str
    owner_identifier: str
    plan_code: str
    subscription_status: str
    provider: str = "kiotviet"
    connected: bool = False
    sync_health: KiotVietSyncHealth = "disconnected"
    retailer_name: str = ""
    branch_id: int | None = None
    branch_name: str = ""
    use_test_mode: bool = False
    auto_sync_enabled: bool = False
    sync_hour_vn: int = 22
    last_synced_at: datetime | None = None
    last_sync_status: str | None = None
    last_sync_message: str | None = None
    branches_count: int = 0
    suppliers_count: int = 0
    sync_diagnostics_summary: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime | None = None


class AdminKiotVietConnectionsResponse(BaseModel):
    """Filtered list of store KiotViet connections and health bucket counts."""

    total: int = 0
    counts_by_health: dict[str, int] = Field(default_factory=dict)
    connections: list[AdminKiotVietConnectionRowOut] = Field(default_factory=list)


class AdminStoreSyncRequest(BaseModel):
    """Admin manual KiotViet sync trigger payload for a single store."""

    force_full_backfill: bool = False


class AdminStoreSyncResponse(BaseModel):
    """Result of an admin-triggered single-store KiotViet sync."""

    ok: bool = True
    store_id: int
    store_name: str
    provider: str = "kiotviet"
    mode: Literal["live", "test"] = "live"
    upload_id: int
    ready_skus_count: int = 0
    synced_at: datetime
    message: str


class AdminAiDailyPointOut(BaseModel):
    """Single day bucket of AI Copilot call volume, tokens, and estimated cost."""

    date: str
    label: str
    total_calls: int = 0
    allowed_calls: int = 0
    blocked_calls: int = 0
    cloud_calls: int = 0
    internal_calls: int = 0
    actual_tokens: int = 0
    estimated_fallback_tokens: int = 0
    estimated_cost_usd: float = 0.0
    estimated_cost_vnd: int = 0


class AdminAiStoreUsageOut(BaseModel):
    """Per-store AI consumption and monthly quota utilization row (zero raw questions)."""

    store_id: int
    store_name: str
    owner_identifier: str
    plan_code: str
    total_calls: int = 0
    cloud_calls: int = 0
    blocked_calls: int = 0
    actual_tokens: int = 0
    estimated_fallback_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    estimated_cost_vnd: int = 0
    calls_this_month: int = 0
    effective_monthly_quota: int = 0
    quota_usage_pct: float | None = None


class AdminAiDeniedReasonOut(BaseModel):
    """Count of blocked/denied Copilot requests grouped by denied_reason."""

    reason: str
    count: int = 0


class AdminAiUsageResponse(BaseModel):
    """Platform-wide AI Copilot telemetry, token split, and estimated cost report."""

    days: int = 30
    total_calls: int = 0
    allowed_calls: int = 0
    blocked_calls: int = 0
    cloud_calls: int = 0
    internal_calls: int = 0
    actual_prompt_tokens: int = 0
    actual_completion_tokens: int = 0
    actual_tokens: int = 0
    estimated_fallback_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    estimated_cost_vnd: int = 0
    avg_latency_ms: int = 0
    input_cost_per_1m_usd: float = 0.59
    output_cost_per_1m_usd: float = 0.79
    usd_to_vnd_rate: int = 25_500
    daily_series: list[AdminAiDailyPointOut] = Field(default_factory=list)
    top_stores: list[AdminAiStoreUsageOut] = Field(default_factory=list)
    denied_reasons: list[AdminAiDeniedReasonOut] = Field(default_factory=list)


class AdminStoreDiagnosticsRequest(BaseModel):
    """Mandatory audited reason required before viewing read-only store diagnostics."""

    reason: str = Field(min_length=10, max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class AdminStoreDiagnosticsOut(BaseModel):
    """Audited read-only store diagnostics payload (zero credentials, SKU arrays, raw prompts, or email bodies)."""

    store_id: int
    store_name: str
    business_type: str
    pos_source: str
    is_demo_mode: bool = False
    default_budget_vnd: int = 6_000_000
    default_horizon_days: int = 7
    ai_cloud_enabled: bool = True
    ai_mask_cost: bool = False
    morning_digest_enabled: bool = False
    morning_digest_hour_vn: int = 7
    morning_digest_last_sent_date: str | None = None
    active_upload_id: int | None = None
    created_at: datetime
    owner_id: int
    owner_name: str
    owner_identifier: str
    owner_is_active: bool = True
    owner_email_verified: bool = True
    subscription: SubscriptionOut | None = None
    effective_ai_quota: int = 100
    ai_calls_this_month: int = 0
    blocked_ai_calls_this_month: int = 0
    kiotviet: dict[str, Any] = Field(default_factory=dict)
    recent_uploads: list[dict[str, Any]] = Field(default_factory=list)
    recent_orders: list[dict[str, Any]] = Field(default_factory=list)
    copilot_summary: dict[str, Any] = Field(default_factory=dict)
    recent_payment_orders: list[dict[str, Any]] = Field(default_factory=list)
    recent_refund_requests: list[dict[str, Any]] = Field(default_factory=list)
    recent_support_tickets: list[dict[str, Any]] = Field(default_factory=list)
    recent_failed_emails: list[dict[str, Any]] = Field(default_factory=list)
    diagnostics_reason: str
    viewed_at: datetime


class AdminRevokeSessionsResponse(BaseModel):
    """Confirmation payload returned after revoking all active sessions for a user."""

    ok: bool = True
    user_id: int
    identifier: str
    revoked_count: int = 0
    message: str


class AdminSecurityLogOut(BaseModel):
    """Platform-wide security and account lifecycle audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None = None
    user_identifier: str | None = None
    store_id: int | None = None
    store_name: str | None = None
    event_type: str
    ip_address: str = ""
    user_agent: str = ""
    details_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AdminSecurityLogsResponse(BaseModel):
    """Filtered list of security audit log records."""

    total: int = 0
    logs: list[AdminSecurityLogOut] = Field(default_factory=list)


class AdminEmailLogOut(BaseModel):
    """Metadata-only email delivery log entry (strictly excludes body_text and body_html)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None = None
    store_id: int | None = None
    store_name: str | None = None
    email_type: str
    recipient: str
    subject: str
    provider: str
    status: str
    attempt_count: int = 0
    max_attempts: int = 3
    last_error: str | None = None
    can_retry: bool = False
    created_at: datetime
    sent_at: datetime | None = None
    next_retry_at: datetime | None = None


class AdminEmailLogsResponse(BaseModel):
    """Filtered list of transactional email delivery metadata logs."""

    total: int = 0
    logs: list[AdminEmailLogOut] = Field(default_factory=list)


class AdminSystemHealthOut(BaseModel):
    """Live platform health check across DB, scheduler heartbeat, email queue, KiotViet, and Edge Worker."""

    status: Literal["healthy", "degraded", "error"] = "healthy"
    checked_at: datetime
    app_env: str = "development"
    database_ok: bool = True
    database_dialect: str = "sqlite"
    database_latency_ms: float = 0.0
    database_error: str | None = None
    scheduler: dict[str, Any] = Field(default_factory=dict)
    email_queue: dict[str, int] = Field(default_factory=dict)
    kiotviet_summary: dict[str, int] = Field(default_factory=dict)
    cloudflare_edge: dict[str, Any] | None = None
    services: AdminServiceStatusOut | None = None


class AdminPlanOut(BaseModel):
    """Commercial subscription plan configuration DTO for the 4 core plans."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    plan_code: str
    name: str
    description: str = ""
    price_vnd: int
    billing_cycle: str
    period_days: int
    ai_quota_monthly: int
    features: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("features", "features_json"),
    )
    is_public: bool = True
    is_active: bool = True
    is_custom_price: bool = False
    sort_order: int = 0
    active_stores_count: int = 0
    updated_at: datetime


class AdminPlanUpdateRequest(BaseModel):
    """Admin update payload for one of the 4 core subscription plans (supports env reset)."""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)
    price_vnd: int | None = Field(default=None, ge=0, le=1_000_000_000)
    ai_quota_monthly: int | None = Field(default=None, ge=0, le=1_000_000)
    features: list[str] | None = None
    is_public: bool | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    reset_to_env_default: bool = False

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Tên gói dịch vụ")

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("features", mode="before")
    @classmethod
    def clean_features(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, list):
            raise ValueError("Danh sách quyền lợi phải là mảng chuỗi.")
        return [str(item).strip()[:300] for item in value if str(item).strip()][:20]

    @model_validator(mode="after")
    def reject_nulls(self) -> "AdminPlanUpdateRequest":
        _reject_explicit_null_fields(
            self,
            frozenset(
                {
                    "name",
                    "description",
                    "price_vnd",
                    "ai_quota_monthly",
                    "features",
                    "is_public",
                    "is_active",
                    "sort_order",
                    "reset_to_env_default",
                }
            ),
        )
        return self


class SystemAnnouncementOut(BaseModel):
    """Platform-wide maintenance/feature announcement DTO."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    message: str
    severity: AnnouncementSeverity = "info"
    audience: AnnouncementAudience = "authenticated"
    cta_label: str | None = None
    cta_url: str | None = None
    is_dismissible: bool = True
    is_active: bool = True
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    created_by: str = ""
    created_at: datetime
    updated_at: datetime


class SystemAnnouncementCreateRequest(BaseModel):
    """Admin payload to create a new system announcement banner."""

    title: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=2000)
    severity: AnnouncementSeverity = "info"
    audience: AnnouncementAudience = "authenticated"
    cta_label: str | None = Field(default=None, max_length=80)
    cta_url: str | None = Field(default=None, max_length=255)
    is_dismissible: bool = True
    is_active: bool = True
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @field_validator("title", mode="before")
    @classmethod
    def clean_title(cls, value: Any) -> Any:
        return _strip_non_empty(str(value or ""), "Tiêu đề thông báo")

    @field_validator("message", mode="before")
    @classmethod
    def clean_message(cls, value: Any) -> Any:
        return _strip_non_empty(str(value or ""), "Nội dung thông báo")

    @field_validator("cta_label", mode="before")
    @classmethod
    def clean_cta_label(cls, value: Any) -> Any:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("cta_url", mode="before")
    @classmethod
    def clean_cta_url(cls, value: Any) -> str | None:
        return _validate_safe_cta_url(value)

    @model_validator(mode="after")
    def validate_schedule_window(self) -> "SystemAnnouncementCreateRequest":
        _validate_announcement_window(self.starts_at, self.ends_at)
        return self


class SystemAnnouncementUpdateRequest(BaseModel):
    """Admin partial update payload for an existing system announcement."""

    title: str | None = Field(default=None, min_length=1, max_length=160)
    message: str | None = Field(default=None, min_length=1, max_length=2000)
    severity: AnnouncementSeverity | None = None
    audience: AnnouncementAudience | None = None
    cta_label: str | None = Field(default=None, max_length=80)
    cta_url: str | None = Field(default=None, max_length=255)
    is_dismissible: bool | None = None
    is_active: bool | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Tiêu đề thông báo")

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Nội dung thông báo")

    @field_validator("cta_label", mode="before")
    @classmethod
    def clean_cta_label(cls, value: Any) -> Any:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("cta_url", mode="before")
    @classmethod
    def clean_cta_url(cls, value: Any) -> str | None:
        return _validate_safe_cta_url(value)

    @model_validator(mode="after")
    def validate_update(self) -> "SystemAnnouncementUpdateRequest":
        _reject_explicit_null_fields(
            self,
            frozenset(
                {
                    "title",
                    "message",
                    "severity",
                    "audience",
                    "is_dismissible",
                    "is_active",
                }
            ),
        )
        _validate_announcement_window(self.starts_at, self.ends_at)
        return self


class FeatureFlagOut(BaseModel):
    """Feature flag configuration DTO for Admin toggle and rollout rules."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    flag_key: str
    name: str
    description: str = ""
    is_enabled: bool = True
    rollout_mode: FeatureRolloutMode = "all"
    allowed_plans: list[str] = Field(
        default_factory=list,
        validation_alias=AliasChoices("allowed_plans", "allowed_plans_json"),
    )
    allowed_store_ids: list[int] = Field(
        default_factory=list,
        validation_alias=AliasChoices("allowed_store_ids", "allowed_store_ids_json"),
    )
    blocked_store_ids: list[int] = Field(
        default_factory=list,
        validation_alias=AliasChoices("blocked_store_ids", "blocked_store_ids_json"),
    )
    updated_by: str = "system"
    updated_at: datetime


class FeatureFlagUpdateRequest(BaseModel):
    """Admin partial update payload for a feature flag's enablement and rollout targeting."""

    is_enabled: bool | None = None
    rollout_mode: FeatureRolloutMode | None = None
    allowed_plans: list[CorePlanCode] | None = None
    allowed_store_ids: list[int] | None = None
    blocked_store_ids: list[int] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_non_empty(value, "Tên tính năng")

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("allowed_plans", mode="before")
    @classmethod
    def clean_allowed_plans(cls, value: Any) -> Any:
        return _clean_plan_code_list(value)

    @field_validator("allowed_store_ids", mode="before")
    @classmethod
    def clean_allowed_store_ids(cls, value: Any) -> Any:
        return _clean_positive_int_list(value, "Danh sách cửa hàng được bật")

    @field_validator("blocked_store_ids", mode="before")
    @classmethod
    def clean_blocked_store_ids(cls, value: Any) -> Any:
        return _clean_positive_int_list(value, "Danh sách cửa hàng bị tắt")

    @model_validator(mode="after")
    def reject_nulls(self) -> "FeatureFlagUpdateRequest":
        _reject_explicit_null_fields(
            self,
            frozenset(
                {
                    "is_enabled",
                    "rollout_mode",
                    "allowed_plans",
                    "allowed_store_ids",
                    "blocked_store_ids",
                    "name",
                    "description",
                }
            ),
        )
        return self


class SystemFeaturesOut(BaseModel):
    """Resolved feature flag map for the authenticated store & effective subscription plan."""

    flags: dict[str, bool] = Field(default_factory=dict)


class SupportTicketMessageOut(BaseModel):
    """Single message in a support ticket thread (internal notes stripped on customer API)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    sender_role: Literal["customer", "admin", "system"] | str
    sender_label: str
    body: str
    is_internal: bool = False
    created_at: datetime


class SupportTicketSummaryOut(BaseModel):
    """Customer-facing support ticket list item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_code: str
    store_id: int
    category: str
    priority: str
    status: str
    subject: str
    last_customer_reply_at: datetime | None = None
    last_admin_reply_at: datetime | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    messages_count: int = 0


class SupportTicketDetailOut(SupportTicketSummaryOut):
    """Customer-facing support ticket thread with non-internal messages."""

    description: str
    messages: list[SupportTicketMessageOut] = Field(default_factory=list)


class SupportTicketCreateRequest(BaseModel):
    """Customer payload to submit a new support ticket."""

    category: SupportTicketCategory = "other"
    priority: SupportTicketPriority = "normal"
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=4000)

    @field_validator("subject", mode="before")
    @classmethod
    def clean_subject(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("description", mode="before")
    @classmethod
    def clean_description(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class SupportTicketReplyRequest(BaseModel):
    """Customer reply payload on an existing support ticket."""

    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body", mode="before")
    @classmethod
    def clean_body(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class AdminSupportTicketRowOut(SupportTicketSummaryOut):
    """Admin triage queue row enriched with store, owner, and plan metadata."""

    store_name: str = ""
    owner_identifier: str = ""
    plan_code: str | None = None
    assigned_admin: str | None = None
    creator_identifier: str | None = None


class AdminSupportTicketsResponse(BaseModel):
    """Filtered list of support tickets for Admin triage."""

    total: int = 0
    open_count: int = 0
    tickets: list[AdminSupportTicketRowOut] = Field(default_factory=list)


class AdminSupportTicketDetailOut(AdminSupportTicketRowOut):
    """Admin support ticket thread including internal staff notes and subscription status."""

    description: str
    subscription_status: str | None = None
    messages: list[SupportTicketMessageOut] = Field(default_factory=list)


class AdminSupportTicketReplyRequest(BaseModel):
    """Admin reply or internal note payload on a support ticket."""

    body: str = Field(min_length=1, max_length=4000)
    is_internal: bool = False
    new_status: SupportTicketStatus | None = None

    @field_validator("body", mode="before")
    @classmethod
    def clean_body(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class AdminSupportTicketUpdateRequest(BaseModel):
    """Admin triage update payload for status, priority, category, or assignee."""

    status: SupportTicketStatus | None = None
    priority: SupportTicketPriority | None = None
    category: SupportTicketCategory | None = None
    assigned_admin: str | None = Field(default=None, max_length=255)

    @field_validator("assigned_admin", mode="before")
    @classmethod
    def clean_assigned_admin(cls, value: Any) -> Any:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @model_validator(mode="after")
    def reject_nulls(self) -> "AdminSupportTicketUpdateRequest":
        _reject_explicit_null_fields(
            self,
            frozenset({"status", "priority", "category"}),
        )
        return self


class OnboardingStepOut(BaseModel):
    """Single store onboarding checklist step."""

    key: str
    title: str
    description: str
    completed: bool
    action_label: str
    action_url: str


class OnboardingStatusOut(BaseModel):
    """Live customer onboarding checklist status calculated from store state."""

    dismissed: bool = False
    dismissed_at: datetime | None = None
    is_demo_mode: bool = False
    completed_count: int = 0
    total_steps: int = 4
    all_completed: bool = False
    steps: list[OnboardingStepOut] = Field(default_factory=list)


class DemoModeExitOut(BaseModel):
    """Confirmation payload returned when exiting built-in sample dataset mode."""

    ok: bool = True
    is_demo_mode: bool = False
    active_upload_id: int | None = None
    message: str


class PublicSystemInfoOut(BaseModel):
    """Public support contact, refund window, and legal entity metadata for /help and legal pages."""

    support_email: str
    support_hours: str
    support_hotline: str | None = None
    support_zalo_url: str | None = None
    company_legal_name: str | None = None
    company_tax_code: str | None = None
    company_address: str | None = None
    refund_request_window_days: int
    payment_order_ttl_minutes: int
    ai_provider_label: str


class NotificationOut(BaseModel):
    """Single serialized in-app notification row."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    category: str
    severity: str
    title: str
    body: str
    action_url: str | None = None
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationListOut(BaseModel):
    """Paginated in-app notification feed with live unread badge count."""

    unread_count: int = 0
    items: list[NotificationOut] = Field(default_factory=list)


class NotificationReadResponse(BaseModel):
    """Updated unread count after marking one or all notifications as read."""

    ok: bool = True
    unread_count: int = 0
