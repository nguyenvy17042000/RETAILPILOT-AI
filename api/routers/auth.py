"""Authentication, email verification, password recovery, session management, profile, and account deletion endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta
import hmac
import math
import secrets
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import (
    _extract_token,
    as_utc,
    create_access_token,
    decode_access_token,
    effective_subscription_status,
    get_app_settings,
    get_current_user,
    get_current_verified_user,
    hash_password,
    verify_password,
)
from api.config import Settings
from api.db import get_db
from api.models import (
    AnalysisSnapshot,
    ChatMessage,
    ChatSession,
    CopilotActionProposal,
    CopilotAuditLog,
    DatasetUpload,
    EmailVerificationCode,
    Notification,
    PasswordResetToken,
    PaymentOrder,
    PosConnection,
    PurchaseOrder,
    RefundRequest,
    SecurityAuditLog,
    Store,
    StoreMemory,
    StoreSkuOverride,
    Subscription,
    SupportTicket,
    SupportTicketMessage,
    User,
    UserSession,
    utcnow,
)
from api.schemas import (
    DEFAULT_STORE_NAME,
    ActiveDatasetSummaryOut,
    AuthMeResponse,
    AuthResponse,
    ChangeEmailConfirmRequest,
    ChangeEmailRequest,
    ChangeEmailRequestResponse,
    ChangePasswordRequest,
    ChangePasswordResponse,
    ChangeUnverifiedEmailRequest,
    ChangeUnverifiedEmailResponse,
    DeleteAccountRequest,
    DeleteAccountResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    LogoutAllRequest,
    LogoutAllResponse,
    LogoutResponse,
    PosSyncSummaryOut,
    ProfileUpdateRequest,
    RegisterRequest,
    ResendVerificationResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    ResetPasswordValidateResponse,
    RevokeSessionResponse,
    StoreOut,
    SubscriptionOut,
    UserOut,
    UserSessionOut,
    UserSessionsResponse,
    VerifyEmailRequest,
    validate_password_against_identifier,
)
from api.services.account_security import (
    create_user_session,
    hash_otp,
    hash_reset_token,
    record_security_event,
    revoke_all_user_sessions,
    revoke_session,
)
from api.services.email_service import queue_or_send_email
from api.services.email_templates import format_vn_datetime, render_lifecycle_email
from api.services.in_app_notifications import create_notification
from api.services.pos_sync_service import decrypt_credentials
from api.services.rate_limit import enforce_rate_limit, extract_client_ip
from api.services.storage_service import delete_store_storage
from api.services.trial_service import record_trial_claims_for_store

router = APIRouter(prefix="/auth", tags=["auth"])


def _get_session_factory(request: Request) -> Any:
    return getattr(request.app.state, "session_factory", None)


def _get_current_session_id(request: Request) -> str | None:
    sid = getattr(request.state, "session_id", None)
    clean = str(sid).strip() if sid else ""
    return clean or None


def _should_expose_dev_secret(settings: Settings) -> bool:
    return bool(
        settings.expose_dev_reset_code
        and settings.email_provider == "console"
        and not settings.is_production
    )


def _ensure_live_email_in_production(settings: Settings, detail: str) -> None:
    if settings.is_production and not settings.is_live_email_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=detail,
        )


def _generate_otp_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )


def _serialize_store_out(db: Session, store: Store) -> StoreOut:
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    summary = PosSyncSummaryOut(
        connected=bool(
            conn is not None
            and not conn.use_test_mode
            and bool((conn.encrypted_credentials or "").strip())
        ),
        retailer_name=(conn.retailer_name or "") if conn is not None else "",
        branch_name=(conn.branch_name or "") if conn is not None else "",
        last_synced_at=as_utc(conn.last_synced_at) if conn is not None else None,
        last_sync_status=conn.last_sync_status if conn is not None else None,
    )
    active_ds_summary: ActiveDatasetSummaryOut | None = None
    if store.active_upload_id is not None and not bool(store.is_demo_mode):
        active_upload = db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
            )
        )
        if active_upload is not None and not bool(active_upload.is_demo):
            active_ds_summary = ActiveDatasetSummaryOut(
                upload_id=active_upload.id,
                pos_source=active_upload.pos_source,
                import_mode=active_upload.import_mode,
                update_scope=active_upload.update_scope,
                branch=active_upload.branch,
                stock_date=active_upload.stock_date,
                sales_coverage_start=active_upload.sales_coverage_start,
                sales_coverage_end=active_upload.sales_coverage_end,
                coverage_status=active_upload.coverage_status,
                readiness_status=active_upload.readiness_status,
                created_at=as_utc(active_upload.created_at) or utcnow(),
            )
    return StoreOut.model_validate(store).model_copy(
        update={
            "pos_sync_summary": summary,
            "active_dataset_summary": active_ds_summary,
        }
    )


def _load_store_and_subscription(db: Session, user: User) -> tuple[Store, Subscription]:
    store = db.scalar(select(Store).where(Store.owner_id == user.id).order_by(Store.id.asc()))
    if store is None and getattr(user, "store_id", None) is not None:
        store = db.scalar(select(Store).where(Store.id == user.store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng của tài khoản này.",
        )
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy gói dịch vụ của cửa hàng.",
        )
    return store, sub


def _resolve_user_store_id(db: Session, user: User) -> int | None:
    role = (getattr(user, "role", "owner") or "owner").strip().lower()
    if role == "admin":
        return None
    store = db.scalar(select(Store).where(Store.owner_id == user.id).order_by(Store.id.asc()))
    if store is not None:
        return store.id
    if getattr(user, "store_id", None) is not None:
        return int(user.store_id)  # type: ignore[arg-type]
    return None


def _build_auth_me_response(db: Session, user: User) -> AuthMeResponse:
    if (getattr(user, "role", "owner") or "owner").strip().lower() == "admin":
        return AuthMeResponse(
            user=UserOut.model_validate(user),
            store=None,
            subscription=None,
        )
    store, subscription = _load_store_and_subscription(db, user)
    return AuthMeResponse(
        user=UserOut.model_validate(user),
        store=_serialize_store_out(db, store),
        subscription=SubscriptionOut.from_model(subscription),
    )


def _check_otp_resend_cooldown(
    db: Session,
    *,
    user_id: int,
    purpose: str,
    cooldown_seconds: int,
    now: datetime,
) -> None:
    if cooldown_seconds <= 0:
        return
    latest = db.scalar(
        select(EmailVerificationCode)
        .where(
            EmailVerificationCode.user_id == user_id,
            EmailVerificationCode.purpose == purpose,
        )
        .order_by(EmailVerificationCode.id.desc())
    )
    if latest is None:
        return
    created = as_utc(latest.created_at)
    if created is None:
        return
    elapsed = (now - created).total_seconds()
    if elapsed < cooldown_seconds:
        remaining = max(1, math.ceil(cooldown_seconds - elapsed))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Vui lòng đợi {remaining} giây trước khi yêu cầu gửi lại mã mới.",
            headers={"Retry-After": str(remaining)},
        )


def _issue_email_otp(
    db: Session,
    settings: Settings,
    *,
    user_id: int,
    purpose: str,
    target_email: str,
    client_ip: str,
    now: datetime,
) -> str:
    db.execute(
        update(EmailVerificationCode)
        .where(
            EmailVerificationCode.user_id == user_id,
            EmailVerificationCode.purpose == purpose,
            EmailVerificationCode.used_at.is_(None),
            EmailVerificationCode.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )
    otp_code = _generate_otp_code()
    code_row = EmailVerificationCode(
        user_id=user_id,
        purpose=purpose,
        target_email=target_email,
        code_hash=hash_otp(settings.jwt_secret, purpose, user_id, target_email, otp_code),
        attempt_count=0,
        max_attempts=max(1, int(settings.email_otp_max_attempts)),
        expires_at=now + timedelta(minutes=max(1, int(settings.email_otp_ttl_minutes))),
        used_at=None,
        invalidated_at=None,
        requested_ip=(client_ip or "")[:64],
        created_at=now,
    )
    db.add(code_row)
    return otp_code


def _verify_email_otp(
    db: Session,
    settings: Settings,
    *,
    user_id: int,
    purpose: str,
    target_email: str,
    otp_code: str,
    now: datetime,
) -> EmailVerificationCode:
    code_row = db.scalar(
        select(EmailVerificationCode)
        .where(
            EmailVerificationCode.user_id == user_id,
            EmailVerificationCode.purpose == purpose,
            EmailVerificationCode.target_email == target_email,
            EmailVerificationCode.used_at.is_(None),
            EmailVerificationCode.invalidated_at.is_(None),
        )
        .order_by(EmailVerificationCode.id.desc())
    )
    exp = as_utc(code_row.expires_at) if code_row is not None else None
    max_attempts = (
        max(1, int(getattr(code_row, "max_attempts", settings.email_otp_max_attempts) or 5))
        if code_row is not None
        else max(1, int(settings.email_otp_max_attempts))
    )
    if (
        code_row is None
        or exp is None
        or exp < now
        or int(code_row.attempt_count or 0) >= max_attempts
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mã xác minh không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu mã mới.",
        )

    expected_hash = hash_otp(settings.jwt_secret, purpose, user_id, target_email, otp_code)
    if not hmac.compare_digest(code_row.code_hash, expected_hash):
        code_row.attempt_count = int(code_row.attempt_count or 0) + 1
        remaining = max(0, max_attempts - code_row.attempt_count)
        if code_row.attempt_count >= max_attempts:
            code_row.invalidated_at = now
        db.add(code_row)
        db.commit()
        if remaining == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Bạn đã nhập sai mã xác minh quá số lần cho phép (còn 0 lần thử). "
                    "Mã hiện tại đã bị khóa, vui lòng yêu cầu mã mới."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mã xác minh không đúng. Bạn còn {remaining} lần thử.",
        )

    code_row.used_at = now
    db.add(code_row)
    return code_row


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Register a new store owner (unverified email + pending_activation trial) and dispatch a 6-digit OTP."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_register_ip",
        subject=client_ip,
        limit=settings.auth_register_rate_limit_per_min,
        window_seconds=60,
        detail="Bạn đăng ký quá nhiều lần trong thời gian ngắn. Vui lòng thử lại sau 1 phút.",
    )
    _ensure_live_email_in_production(
        settings,
        "Hệ thống gửi email xác minh hiện đang tạm bảo trì. Vui lòng thử lại sau.",
    )

    existing = db.scalar(select(User).where(User.identifier == payload.identifier))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tài khoản với email này đã tồn tại.",
        )

    now = utcnow()
    user = User(
        identifier=payload.identifier,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        role="owner",
        is_active=True,
        email_verified=False,
        email_verified_at=None,
        last_login_at=now,
        created_at=now,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tài khoản với email này đã tồn tại.",
        ) from exc

    store = Store(
        owner_id=user.id,
        name=payload.store_name or DEFAULT_STORE_NAME,
        business_type=payload.business_type,
        pos_source=payload.pos_source,
        default_budget_vnd=6_000_000,
        default_horizon_days=7,
        ai_cloud_enabled=True,
        ai_mask_cost=False,
        is_demo_mode=False,
        created_at=now,
    )
    db.add(store)
    db.flush()
    user.store_id = store.id

    activation_days = max(1, int(settings.trial_activation_window_days))
    subscription = Subscription(
        store_id=store.id,
        plan_code="trial",
        status="pending_activation",
        trial_started_at=None,
        activation_deadline_at=now + timedelta(days=activation_days),
        trial_ends_at=None,
        updated_at=now,
    )
    db.add(subscription)

    otp_code = _issue_email_otp(
        db,
        settings,
        user_id=user.id,
        purpose="register_verify",
        target_email=user.identifier,
        client_ip=client_ip,
        now=now,
    )
    session = create_user_session(db, user, settings, request, now_utc=now)
    record_security_event(
        db,
        event_type="register",
        user_id=user.id,
        store_id=store.id,
        request=request,
        details={"store_name": store.name},
        now_utc=now,
    )

    db.commit()
    db.refresh(user)
    db.refresh(store)
    db.refresh(subscription)

    user_id = user.id
    store_id = store.id
    user_email = user.identifier
    user_full_name = user.full_name
    user_tv = int(getattr(user, "token_version", 0) or 0)
    session_id = session.id

    user_out = UserOut.model_validate(user)
    store_out = _serialize_store_out(db, store)
    sub_out = SubscriptionOut.from_model(subscription)

    subject, body_text, body_html = render_lifecycle_email(
        "verify_email",
        {
            "full_name": user_full_name,
            "otp_code": otp_code,
            "ttl_minutes": settings.email_otp_ttl_minutes,
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="verify_email",
        recipient=user_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=user_id,
        store_id=store_id,
        contains_secret=True,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    token = create_access_token(
        user_id,
        settings=settings,
        store_id=store_id,
        token_version=user_tv,
        session_id=session_id,
    )
    _set_session_cookie(response, token, settings)

    return AuthResponse(
        access_token=token,
        user=user_out,
        store=store_out,
        subscription=sub_out,
        otp_resend_after_seconds=int(settings.email_otp_resend_cooldown_seconds),
        dev_verification_code=otp_code if _should_expose_dev_secret(settings) else None,
    )


@router.post("/verify-email", response_model=AuthMeResponse)
def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    """Verify signup email ownership via 6-digit OTP and unlock full workspace access."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_verify_email_user",
        subject=str(user.id),
        limit=10,
        window_seconds=900,
        detail="Bạn thử nhập mã xác minh quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_verify_email_ip",
        subject=client_ip,
        limit=30,
        window_seconds=900,
        detail="Quá nhiều lượt xác minh từ địa chỉ mạng này. Vui lòng thử lại sau 15 phút.",
    )

    if bool(getattr(user, "email_verified", False)):
        return _build_auth_me_response(db, user)

    now = utcnow()
    _verify_email_otp(
        db,
        settings,
        user_id=user.id,
        purpose="register_verify",
        target_email=user.identifier,
        otp_code=payload.otp_code,
        now=now,
    )

    user.email_verified = True
    user.email_verified_at = now
    db.add(user)

    store_id = _resolve_user_store_id(db, user)
    record_security_event(
        db,
        event_type="email_verified",
        user_id=user.id,
        store_id=store_id,
        request=request,
        details={"email": user.identifier},
        now_utc=now,
    )
    db.commit()
    db.refresh(user)

    response_payload = _build_auth_me_response(db, user)
    store_name = response_payload.store.name if response_payload.store is not None else DEFAULT_STORE_NAME

    subject, body_text, body_html = render_lifecycle_email(
        "welcome",
        {
            "full_name": user.full_name,
            "store_name": store_name,
            "app_url": f"{settings.app_public_url.rstrip('/')}/app/connect",
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="welcome",
        recipient=user.identifier,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=user.id,
        store_id=store_id,
        dedupe_key=f"welcome:user:{user.id}",
        contains_secret=False,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )
    create_notification(
        db,
        user_id=user.id,
        store_id=store_id,
        category="onboarding",
        severity="info",
        title="Chào mừng đến với RetailPilot AI!",
        body="Kết nối gian hàng KiotViet để kích hoạt 14 ngày dùng thử hoặc trải nghiệm ngay với bộ dữ liệu tạp hóa mẫu 7,5 tháng.",
        action_url="/app/connect",
        dedupe_key=f"welcome_notif:user:{user.id}",
        commit=True,
    )

    return response_payload


@router.post("/resend-verification", response_model=ResendVerificationResponse)
def resend_verification(
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ResendVerificationResponse:
    """Resend a fresh 6-digit signup verification OTP after the cooldown window."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    _ensure_live_email_in_production(
        settings,
        "Hệ thống gửi email xác minh hiện đang tạm bảo trì. Vui lòng thử lại sau.",
    )
    if bool(getattr(user, "email_verified", False)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Địa chỉ email này đã được xác minh trước đó.",
        )

    now = utcnow()
    cooldown = max(1, int(settings.email_otp_resend_cooldown_seconds))
    _check_otp_resend_cooldown(
        db,
        user_id=user.id,
        purpose="register_verify",
        cooldown_seconds=cooldown,
        now=now,
    )
    enforce_rate_limit(
        request,
        bucket="auth_resend_verify_user",
        subject=str(user.id),
        limit=5,
        window_seconds=900,
        detail="Bạn đã yêu cầu gửi lại mã xác minh quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_resend_verify_ip",
        subject=client_ip,
        limit=15,
        window_seconds=900,
        detail="Quá nhiều yêu cầu gửi lại mã từ địa chỉ mạng này. Vui lòng thử lại sau 15 phút.",
    )

    otp_code = _issue_email_otp(
        db,
        settings,
        user_id=user.id,
        purpose="register_verify",
        target_email=user.identifier,
        client_ip=client_ip,
        now=now,
    )
    store_id = _resolve_user_store_id(db, user)
    user_id = user.id
    user_email = user.identifier
    user_full_name = user.full_name
    db.commit()

    subject, body_text, body_html = render_lifecycle_email(
        "verify_email",
        {
            "full_name": user_full_name,
            "otp_code": otp_code,
            "ttl_minutes": settings.email_otp_ttl_minutes,
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="verify_email",
        recipient=user_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=user_id,
        store_id=store_id,
        contains_secret=True,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    return ResendVerificationResponse(
        ok=True,
        message="Đã gửi lại mã xác minh 6 chữ số đến email của bạn.",
        resend_after_seconds=cooldown,
        dev_verification_code=otp_code if _should_expose_dev_secret(settings) else None,
    )


@router.post("/change-unverified-email", response_model=ChangeUnverifiedEmailResponse)
def change_unverified_email(
    payload: ChangeUnverifiedEmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChangeUnverifiedEmailResponse:
    """Correct a mistyped email address prior to verification and send a fresh OTP."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    _ensure_live_email_in_production(
        settings,
        "Hệ thống gửi email xác minh hiện đang tạm bảo trì. Vui lòng thử lại sau.",
    )
    if bool(getattr(user, "email_verified", False)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email đã được xác minh. Vui lòng đổi email trong mục Cài đặt.",
        )

    new_email = payload.new_email
    old_email = (user.identifier or "").strip().lower()
    if new_email == old_email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email mới phải khác địa chỉ email hiện tại.",
        )

    now = utcnow()
    cooldown = max(1, int(settings.email_otp_resend_cooldown_seconds))
    # Allow immediate first typo fix right after signup; enforce cooldown only on repeat edits.
    latest_change = db.scalar(
        select(SecurityAuditLog)
        .where(
            SecurityAuditLog.user_id == user.id,
            SecurityAuditLog.event_type == "unverified_email_changed",
        )
        .order_by(SecurityAuditLog.id.desc())
    )
    if latest_change is not None:
        changed_at = as_utc(latest_change.created_at)
        if changed_at is not None:
            elapsed = (now - changed_at).total_seconds()
            if elapsed < cooldown:
                remaining = max(1, math.ceil(cooldown - elapsed))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Vui lòng đợi {remaining} giây trước khi đổi lại địa chỉ email.",
                    headers={"Retry-After": str(remaining)},
                )

    enforce_rate_limit(
        request,
        bucket="auth_change_unverified_email_user",
        subject=str(user.id),
        limit=3,
        window_seconds=900,
        detail="Bạn đã thay đổi email quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_change_unverified_email_ip",
        subject=client_ip,
        limit=10,
        window_seconds=900,
        detail="Quá nhiều yêu cầu đổi email từ địa chỉ mạng này. Vui lòng thử lại sau 15 phút.",
    )

    existing = db.scalar(
        select(User).where(User.identifier == new_email, User.id != user.id)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Địa chỉ email này đã được sử dụng bởi một tài khoản khác.",
        )

    user.identifier = new_email
    db.add(user)

    otp_code = _issue_email_otp(
        db,
        settings,
        user_id=user.id,
        purpose="register_verify",
        target_email=new_email,
        client_ip=client_ip,
        now=now,
    )
    store_id = _resolve_user_store_id(db, user)
    record_security_event(
        db,
        event_type="unverified_email_changed",
        user_id=user.id,
        store_id=store_id,
        request=request,
        details={"old_email": old_email, "new_email": new_email},
        now_utc=now,
    )
    user_id = user.id
    user_full_name = user.full_name
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Địa chỉ email này đã được sử dụng bởi một tài khoản khác.",
        ) from exc

    subject, body_text, body_html = render_lifecycle_email(
        "verify_email",
        {
            "full_name": user_full_name,
            "otp_code": otp_code,
            "ttl_minutes": settings.email_otp_ttl_minutes,
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="verify_email",
        recipient=new_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=user_id,
        store_id=store_id,
        contains_secret=True,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    return ChangeUnverifiedEmailResponse(
        ok=True,
        message=f"Đã cập nhật địa chỉ email sang {new_email} và gửi mã xác minh mới.",
        email=new_email,
        resend_after_seconds=cooldown,
        dev_verification_code=otp_code if _should_expose_dev_secret(settings) else None,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Authenticate an existing owner, staff member, or admin and issue a per-device JWT + HttpOnly cookie."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    ident_key = (payload.identifier or "").strip().lower()
    enforce_rate_limit(
        request,
        bucket="auth_login_ident",
        subject=f"{client_ip}:{ident_key}",
        limit=settings.auth_login_rate_limit_per_min,
        window_seconds=60,
        detail="Bạn nhập sai hoặc thử đăng nhập quá nhiều lần. Vui lòng đợi 1 phút rồi thử lại.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_login_ip",
        subject=client_ip,
        limit=max(40, settings.auth_login_rate_limit_per_min * 3),
        window_seconds=60,
        detail="Quá nhiều lượt đăng nhập từ địa chỉ mạng này. Vui lòng thử lại sau 1 phút.",
    )

    user = db.scalar(select(User).where(User.identifier == payload.identifier))
    if (
        user is None
        or getattr(user, "deleted_at", None) is not None
        or (getattr(user, "role", "") or "").strip().lower() == "demo_guest"
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tài khoản hoặc mật khẩu.",
        )

    now = utcnow()
    locked_until = as_utc(getattr(user, "locked_until", None))
    if locked_until is not None:
        if locked_until > now:
            remaining_minutes = max(1, math.ceil((locked_until - now).total_seconds() / 60))
            remaining_seconds = max(1, math.ceil((locked_until - now).total_seconds()))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Tài khoản tạm khóa đăng nhập do nhập sai mật khẩu nhiều lần. "
                    f"Vui lòng thử lại sau {remaining_minutes} phút hoặc dùng Quên mật khẩu."
                ),
                headers={"Retry-After": str(remaining_seconds)},
            )
        user.failed_login_attempts = 0
        user.locked_until = None

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_attempts = int(getattr(user, "failed_login_attempts", 0) or 0) + 1
        threshold = max(1, int(settings.login_lockout_threshold))
        lock_minutes = max(1, int(settings.login_lockout_minutes))
        record_security_event(
            db,
            event_type="login_failed",
            user_id=user.id,
            store_id=user.store_id,
            request=request,
            details={"failed_attempts": user.failed_login_attempts},
            now_utc=now,
        )
        if user.failed_login_attempts >= threshold:
            new_locked_until = now + timedelta(minutes=lock_minutes)
            user.locked_until = new_locked_until
            db.add(user)
            record_security_event(
                db,
                event_type="account_locked",
                user_id=user.id,
                store_id=user.store_id,
                request=request,
                details={
                    "lockout_minutes": lock_minutes,
                    "locked_until": new_locked_until.isoformat(),
                },
                now_utc=now,
            )
            user_id = user.id
            store_id = user.store_id
            user_email = user.identifier
            user_full_name = user.full_name
            attempts_count = user.failed_login_attempts
            db.commit()

            if "@" in (user_email or ""):
                subject, body_text, body_html = render_lifecycle_email(
                    "security_alert",
                    {
                        "full_name": user_full_name,
                        "alert_title": "Tài khoản tạm khóa đăng nhập",
                        "alert_detail": (
                            f"Tài khoản của bạn vừa bị tạm khóa đăng nhập trong {lock_minutes} phút "
                            f"do nhập sai mật khẩu {attempts_count} lần liên tiếp."
                        ),
                        "occurred_at_vn": format_vn_datetime(now),
                        "ip_address": client_ip,
                        "app_url": f"{settings.app_public_url.rstrip('/')}/forgot-password",
                    },
                )
                queue_or_send_email(
                    db,
                    settings,
                    email_type="security_alert",
                    recipient=user_email,
                    subject=subject,
                    body_text=body_text,
                    body_html=body_html,
                    user_id=user_id,
                    store_id=store_id,
                    dedupe_key=f"lockout:{user_id}:{int(new_locked_until.timestamp() // 60)}",
                    contains_secret=False,
                    background_tasks=background_tasks,
                    session_factory=_get_session_factory(request),
                )

            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Tài khoản tạm khóa đăng nhập do nhập sai mật khẩu nhiều lần. "
                    f"Vui lòng thử lại sau {lock_minutes} phút hoặc dùng Quên mật khẩu."
                ),
                headers={"Retry-After": str(lock_minutes * 60)},
            )

        db.add(user)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tài khoản hoặc mật khẩu.",
        )

    if not getattr(user, "is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản này đang tạm khóa. Vui lòng liên hệ quản trị viên để hỗ trợ.",
        )

    role = (getattr(user, "role", "owner") or "owner").strip().lower()
    store: Store | None = None
    subscription: Subscription | None = None
    if role != "admin":
        store, subscription = _load_store_and_subscription(db, user)
        if role == "staff":
            owner = db.scalar(select(User).where(User.id == store.owner_id))
            if owner is not None and (
                not getattr(owner, "is_active", True)
                or getattr(owner, "deleted_at", None) is not None
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Tài khoản cửa hàng này đang tạm khóa. Vui lòng liên hệ quản trị viên để hỗ trợ.",
                )

    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.add(user)

    session = create_user_session(db, user, settings, request, now_utc=now)
    record_security_event(
        db,
        event_type="login_success",
        user_id=user.id,
        store_id=store.id if store is not None else None,
        request=request,
        details={"session_id": session.id, "device_label": session.device_label},
        now_utc=now,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user.id,
        settings=settings,
        store_id=store.id if store is not None else None,
        token_version=int(getattr(user, "token_version", 0) or 0),
        session_id=session.id,
    )
    _set_session_cookie(response, token, settings)

    return AuthResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        store=_serialize_store_out(db, store) if store is not None else None,
        subscription=SubscriptionOut.from_model(subscription) if subscription is not None else None,
    )


@router.post("/public-demo", response_model=AuthResponse)
def enter_public_demo_sandbox(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Issue a stateless, server-enforced read-only JWT cookie for the shared 7.5-month demo store."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="public_demo_enter",
        subject=client_ip,
        limit=20,
        window_seconds=60,
        detail="Bạn mở chế độ xem thử quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    from api.services.public_sandbox import ensure_public_sandbox_workspace

    user, store, subscription = ensure_public_sandbox_workspace(db, settings)
    token = create_access_token(
        user.id,
        settings=settings,
        store_id=store.id,
        expires_delta=timedelta(hours=4),
        token_version=int(getattr(user, "token_version", 0) or 0),
        session_id=None,
        sandbox=True,
    )
    _set_session_cookie(response, token, settings)
    return AuthResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        store=_serialize_store_out(db, store),
        subscription=SubscriptionOut.from_model(subscription),
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Clear the HttpOnly session cookie and revoke only the current device session."""
    settings = get_app_settings(request)
    raw_token = _extract_token(request, settings)
    if raw_token:
        try:
            payload = decode_access_token(raw_token, settings=settings)
            if payload.get("sbx"):
                _clear_session_cookie(response, settings)
                return LogoutResponse()
            uid = int(payload.get("sub") or 0)
            if uid > 0:
                user = db.scalar(select(User).where(User.id == uid))
                if user is not None:
                    now = utcnow()
                    sid = str(payload.get("sid") or "").strip()
                    if sid:
                        revoke_session(db, sid, user.id, now_utc=now)
                    else:
                        user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
                        db.add(user)
                    record_security_event(
                        db,
                        event_type="logout",
                        user_id=user.id,
                        store_id=user.store_id,
                        request=request,
                        details={"session_id": sid or None},
                        now_utc=now,
                    )
                    db.commit()
        except Exception:
            db.rollback()
    _clear_session_cookie(response, settings)
    return LogoutResponse()


@router.get("/me", response_model=AuthMeResponse)
def me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    """Return the authenticated user, store workspace (None for admin), and effective subscription."""
    return _build_auth_me_response(db, user)


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> ForgotPasswordResponse:
    """Issue a single-use random password reset link (15 min TTL) without revealing whether an email exists."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    ident_key = (payload.identifier or "").strip().lower()
    enforce_rate_limit(
        request,
        bucket="auth_forgot_ident",
        subject=f"{client_ip}:{ident_key}",
        limit=settings.auth_reset_rate_limit_per_min,
        window_seconds=60,
        detail="Bạn yêu cầu đặt lại mật khẩu quá nhiều lần. Vui lòng thử lại sau ít phút.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_forgot_ip",
        subject=client_ip,
        limit=max(15, settings.auth_reset_rate_limit_per_min * 3),
        window_seconds=60,
        detail="Bạn yêu cầu đặt lại mật khẩu quá nhiều lần. Vui lòng thử lại sau ít phút.",
    )

    if (settings.is_production and not settings.is_live_email_configured) or (
        not settings.is_live_email_configured and not settings.expose_dev_reset_code
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Hệ thống gửi email đặt lại mật khẩu tự động đang tạm tắt. "
                "Vui lòng liên hệ quản trị viên để được hỗ trợ."
            ),
        )

    ttl_minutes = max(1, int(settings.password_reset_ttl_minutes))
    generic_msg = (
        f"Nếu email tồn tại trong hệ thống, liên kết đặt lại mật khẩu đã được gửi "
        f"(hiệu lực {ttl_minutes} phút)."
    )

    user = db.scalar(select(User).where(User.identifier == payload.identifier))
    if (
        user is None
        or not getattr(user, "is_active", True)
        or getattr(user, "deleted_at", None) is not None
    ):
        return ForgotPasswordResponse(
            ok=True,
            message=generic_msg,
            delivery_channel=settings.email_provider,
        )

    now = utcnow()
    cooldown = max(1, int(settings.email_otp_resend_cooldown_seconds))
    latest_tok = db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id)
        .order_by(PasswordResetToken.id.desc())
    )
    if latest_tok is not None:
        created = as_utc(latest_tok.created_at)
        if created is not None and (now - created).total_seconds() < cooldown:
            return ForgotPasswordResponse(
                ok=True,
                message=generic_msg,
                delivery_channel=settings.email_provider,
            )

    # Invalidate prior unused reset tokens before issuing a fresh link token
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = secrets.token_urlsafe(32)
    token_row = PasswordResetToken(
        user_id=user.id,
        code_hash=hash_reset_token(settings.jwt_secret, raw_token),
        expires_at=now + timedelta(minutes=ttl_minutes),
        used_at=None,
        requested_ip=(client_ip or "")[:64],
        created_at=now,
    )
    db.add(token_row)
    record_security_event(
        db,
        event_type="password_reset_requested",
        user_id=user.id,
        store_id=user.store_id,
        request=request,
        details={},
        now_utc=now,
    )
    user_id = user.id
    store_id = user.store_id
    user_email = user.identifier
    user_full_name = user.full_name
    db.commit()

    reset_url = f"{settings.app_public_url.rstrip('/')}/reset-password?token={raw_token}"
    subject, body_text, body_html = render_lifecycle_email(
        "reset_password",
        {
            "full_name": user_full_name,
            "reset_url": reset_url,
            "ttl_minutes": ttl_minutes,
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="reset_password",
        recipient=user_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=user_id,
        store_id=store_id,
        contains_secret=True,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    expose_dev = _should_expose_dev_secret(settings)
    return ForgotPasswordResponse(
        ok=True,
        message=generic_msg,
        delivery_channel=settings.email_provider,
        dev_reset_code=None,
        dev_reset_token=raw_token if expose_dev else None,
        dev_reset_url=reset_url if expose_dev else None,
    )


@router.get("/reset-password/validate", response_model=ResetPasswordValidateResponse)
def validate_reset_password_token(
    request: Request,
    token: str = Query(default="", max_length=512),
    db: Session = Depends(get_db),
) -> ResetPasswordValidateResponse:
    """Validate whether a password reset link token is active without leaking user PII."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_reset_validate_ip",
        subject=client_ip,
        limit=20,
        window_seconds=60,
        detail="Bạn kiểm tra liên kết quá nhiều lần. Vui lòng thử lại sau 1 phút.",
    )

    clean_token = (token or "").strip()
    if not clean_token:
        return ResetPasswordValidateResponse(
            valid=False,
            message="Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.",
        )

    now = utcnow()
    expected_hash = hash_reset_token(settings.jwt_secret, clean_token)
    tok = db.scalar(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.code_hash == expected_hash,
            PasswordResetToken.used_at.is_(None),
        )
        .order_by(PasswordResetToken.id.desc())
    )
    if tok is None or not hmac.compare_digest(tok.code_hash, expected_hash):
        return ResetPasswordValidateResponse(
            valid=False,
            message="Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.",
        )
    exp = as_utc(tok.expires_at)
    if exp is None or exp < now:
        return ResetPasswordValidateResponse(
            valid=False,
            message="Liên kết đặt lại mật khẩu đã hết hạn. Vui lòng yêu cầu liên kết mới.",
        )
    user = db.scalar(select(User).where(User.id == tok.user_id))
    if (
        user is None
        or not getattr(user, "is_active", True)
        or getattr(user, "deleted_at", None) is not None
    ):
        return ResetPasswordValidateResponse(
            valid=False,
            message="Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.",
        )

    return ResetPasswordValidateResponse(
        valid=True,
        message="Liên kết đặt lại mật khẩu hợp lệ.",
    )


@router.post("/reset-password", response_model=ResetPasswordResponse)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> ResetPasswordResponse:
    """Verify a single-use reset link token, update password, unlock account, and revoke all sessions."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_reset_ip_15m",
        subject=client_ip,
        limit=10,
        window_seconds=900,
        detail="Bạn thử đặt lại mật khẩu quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )

    now = utcnow()
    expected_hash = hash_reset_token(settings.jwt_secret, payload.token)
    matched_token = db.scalar(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.code_hash == expected_hash,
            PasswordResetToken.used_at.is_(None),
        )
        .order_by(PasswordResetToken.id.desc())
    )
    exp = as_utc(matched_token.expires_at) if matched_token is not None else None
    if (
        matched_token is None
        or exp is None
        or exp < now
        or not hmac.compare_digest(matched_token.code_hash, expected_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu liên kết mới.",
        )

    user = db.scalar(select(User).where(User.id == matched_token.user_id))
    if (
        user is None
        or not getattr(user, "is_active", True)
        or getattr(user, "deleted_at", None) is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu liên kết mới.",
        )

    try:
        validate_password_against_identifier(payload.new_password, user.identifier)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu mới phải khác mật khẩu hiện tại.",
        )

    matched_token.used_at = now
    db.add(matched_token)
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )

    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    db.add(user)

    revoke_all_user_sessions(
        db,
        user.id,
        bump_token_version=True,
        now_utc=now,
    )
    record_security_event(
        db,
        event_type="password_reset_completed",
        user_id=user.id,
        store_id=user.store_id,
        request=request,
        details={},
        now_utc=now,
    )
    user_id = user.id
    store_id = user.store_id
    user_email = user.identifier
    user_full_name = user.full_name
    db.commit()

    if "@" in (user_email or ""):
        subject, body_text, body_html = render_lifecycle_email(
            "password_changed",
            {
                "full_name": user_full_name,
                "changed_at_vn": format_vn_datetime(now),
                "ip_address": client_ip,
                "app_url": f"{settings.app_public_url.rstrip('/')}/login",
            },
        )
        queue_or_send_email(
            db,
            settings,
            email_type="password_changed",
            recipient=user_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            user_id=user_id,
            store_id=store_id,
            contains_secret=False,
            background_tasks=background_tasks,
            session_factory=_get_session_factory(request),
        )

    return ResetPasswordResponse(
        ok=True,
        message="Đã đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới.",
    )


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> ChangePasswordResponse:
    """Change password for the authenticated user, rotate current session, and revoke all other devices."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_change_password_user",
        subject=str(user.id),
        limit=5,
        window_seconds=900,
        detail="Bạn thay đổi mật khẩu quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )

    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu mới phải khác mật khẩu hiện tại.",
        )
    try:
        validate_password_against_identifier(payload.new_password, user.identifier)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    now = utcnow()
    current_sid = _get_current_session_id(request)
    user.password_hash = hash_password(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    db.add(user)

    revoked_other = revoke_all_user_sessions(
        db,
        user.id,
        exclude_session_id=current_sid,
        bump_token_version=True,
        now_utc=now,
    )
    if current_sid:
        revoke_session(db, current_sid, user.id, now_utc=now)
    fresh_session = create_user_session(db, user, settings, request, now_utc=now)

    store_id = _resolve_user_store_id(db, user)
    record_security_event(
        db,
        event_type="password_changed",
        user_id=user.id,
        store_id=store_id,
        request=request,
        details={"revoked_other_sessions": revoked_other},
        now_utc=now,
    )
    db.commit()
    db.refresh(user)

    user_id = user.id
    user_email = user.identifier
    user_full_name = user.full_name
    new_tv = int(getattr(user, "token_version", 0) or 0)
    fresh_sid = fresh_session.id

    new_token = create_access_token(
        user_id,
        settings=settings,
        store_id=store_id,
        token_version=new_tv,
        session_id=fresh_sid,
    )
    _set_session_cookie(response, new_token, settings)

    if "@" in (user_email or ""):
        subject, body_text, body_html = render_lifecycle_email(
            "password_changed",
            {
                "full_name": user_full_name,
                "changed_at_vn": format_vn_datetime(now),
                "ip_address": client_ip,
                "app_url": f"{settings.app_public_url.rstrip('/')}/app/settings?section=security",
            },
        )
        queue_or_send_email(
            db,
            settings,
            email_type="password_changed",
            recipient=user_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            user_id=user_id,
            store_id=store_id,
            contains_secret=False,
            background_tasks=background_tasks,
            session_factory=_get_session_factory(request),
        )

    return ChangePasswordResponse(
        ok=True,
        message="Đã đổi mật khẩu thành công. Các thiết bị khác đã được đăng xuất.",
        access_token=new_token,
        revoked_other_sessions=revoked_other,
    )


@router.patch("/profile", response_model=UserOut)
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> UserOut:
    """Update the authenticated user's personal profile (full_name, phone, avatar_url)."""
    if "full_name" in payload.model_fields_set and payload.full_name is not None:
        user.full_name = payload.full_name
    if "phone" in payload.model_fields_set:
        user.phone = payload.phone
    if "avatar_url" in payload.model_fields_set:
        user.avatar_url = payload.avatar_url
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/change-email/request", response_model=ChangeEmailRequestResponse)
def request_change_email(
    payload: ChangeEmailRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> ChangeEmailRequestResponse:
    """Step 1 of verified email change: verify password and send a 6-digit OTP to the new email."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    _ensure_live_email_in_production(
        settings,
        "Hệ thống gửi email xác minh hiện đang tạm bảo trì. Vui lòng thử lại sau.",
    )

    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )

    new_email = payload.new_email
    if new_email == (user.identifier or "").strip().lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Địa chỉ email mới phải khác địa chỉ email hiện tại.",
        )

    existing = db.scalar(
        select(User).where(User.identifier == new_email, User.id != user.id)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Địa chỉ email này đã được sử dụng bởi một tài khoản khác.",
        )

    now = utcnow()
    cooldown = max(1, int(settings.email_otp_resend_cooldown_seconds))
    _check_otp_resend_cooldown(
        db,
        user_id=user.id,
        purpose="email_change",
        cooldown_seconds=cooldown,
        now=now,
    )
    enforce_rate_limit(
        request,
        bucket="auth_change_email_req_user",
        subject=str(user.id),
        limit=3,
        window_seconds=900,
        detail="Bạn đã yêu cầu đổi email quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_change_email_req_ip",
        subject=client_ip,
        limit=10,
        window_seconds=900,
        detail="Quá nhiều yêu cầu đổi email từ địa chỉ mạng này. Vui lòng thử lại sau 15 phút.",
    )

    otp_code = _issue_email_otp(
        db,
        settings,
        user_id=user.id,
        purpose="email_change",
        target_email=new_email,
        client_ip=client_ip,
        now=now,
    )
    store_id = _resolve_user_store_id(db, user)
    record_security_event(
        db,
        event_type="email_change_requested",
        user_id=user.id,
        store_id=store_id,
        request=request,
        details={"target_email": new_email},
        now_utc=now,
    )
    user_id = user.id
    user_full_name = user.full_name
    db.commit()

    subject, body_text, body_html = render_lifecycle_email(
        "email_change_otp",
        {
            "full_name": user_full_name,
            "otp_code": otp_code,
            "new_email": new_email,
            "ttl_minutes": settings.email_otp_ttl_minutes,
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="email_change_otp",
        recipient=new_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        user_id=user_id,
        store_id=store_id,
        contains_secret=True,
        background_tasks=background_tasks,
        session_factory=_get_session_factory(request),
    )

    return ChangeEmailRequestResponse(
        ok=True,
        message=f"Đã gửi mã xác minh 6 chữ số đến {new_email}.",
        target_email=new_email,
        resend_after_seconds=cooldown,
        dev_verification_code=otp_code if _should_expose_dev_secret(settings) else None,
    )


@router.post("/change-email/confirm", response_model=AuthMeResponse)
def confirm_change_email(
    payload: ChangeEmailConfirmRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    """Step 2 of verified email change: verify OTP, update login email, revoke other sessions, notify both emails."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_change_email_confirm_user",
        subject=str(user.id),
        limit=10,
        window_seconds=900,
        detail="Bạn thử xác nhận đổi email quá nhiều lần. Vui lòng thử lại sau 15 phút.",
    )
    enforce_rate_limit(
        request,
        bucket="auth_change_email_confirm_ip",
        subject=client_ip,
        limit=30,
        window_seconds=900,
        detail="Quá nhiều lượt xác nhận đổi email từ địa chỉ mạng này. Vui lòng thử lại sau 15 phút.",
    )

    now = utcnow()
    new_email = payload.new_email
    _verify_email_otp(
        db,
        settings,
        user_id=user.id,
        purpose="email_change",
        target_email=new_email,
        otp_code=payload.otp_code,
        now=now,
    )

    existing = db.scalar(
        select(User).where(User.identifier == new_email, User.id != user.id)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Địa chỉ email này đã được sử dụng bởi một tài khoản khác.",
        )

    old_email = user.identifier
    user.identifier = new_email
    user.email_verified = True
    user.email_verified_at = now
    db.add(user)

    current_sid = _get_current_session_id(request)
    revoked_other = revoke_all_user_sessions(
        db,
        user.id,
        exclude_session_id=current_sid,
        bump_token_version=False,
        now_utc=now,
    )
    store_id = _resolve_user_store_id(db, user)
    record_security_event(
        db,
        event_type="email_changed",
        user_id=user.id,
        store_id=store_id,
        request=request,
        details={
            "old_email": old_email,
            "new_email": new_email,
            "revoked_other_sessions": revoked_other,
        },
        now_utc=now,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Địa chỉ email này đã được sử dụng bởi một tài khoản khác.",
        ) from exc
    db.refresh(user)

    response_payload = _build_auth_me_response(db, user)
    user_id = user.id
    user_full_name = user.full_name
    changed_at_vn = format_vn_datetime(now)
    session_factory = _get_session_factory(request)

    if "@" in (old_email or ""):
        subj_old, text_old, html_old = render_lifecycle_email(
            "email_changed",
            {
                "full_name": user_full_name,
                "old_email": old_email,
                "new_email": new_email,
                "is_old_recipient": True,
                "changed_at_vn": changed_at_vn,
            },
        )
        queue_or_send_email(
            db,
            settings,
            email_type="email_changed",
            recipient=old_email,
            subject=subj_old,
            body_text=text_old,
            body_html=html_old,
            user_id=user_id,
            store_id=store_id,
            contains_secret=False,
            background_tasks=background_tasks,
            session_factory=session_factory,
        )

    subj_new, text_new, html_new = render_lifecycle_email(
        "email_changed",
        {
            "full_name": user_full_name,
            "old_email": old_email,
            "new_email": new_email,
            "is_old_recipient": False,
            "changed_at_vn": changed_at_vn,
        },
    )
    queue_or_send_email(
        db,
        settings,
        email_type="email_changed",
        recipient=new_email,
        subject=subj_new,
        body_text=text_new,
        body_html=html_new,
        user_id=user_id,
        store_id=store_id,
        contains_secret=False,
        background_tasks=background_tasks,
        session_factory=session_factory,
    )

    return response_payload


@router.get("/sessions", response_model=UserSessionsResponse)
def list_sessions(
    request: Request,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> UserSessionsResponse:
    """List active per-device sessions for the authenticated user ordered by recent activity."""
    now = utcnow()
    current_sid = _get_current_session_id(request)
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        .order_by(UserSession.last_seen_at.desc(), UserSession.created_at.desc())
    ).all()

    items: list[UserSessionOut] = []
    for row in rows:
        exp = as_utc(row.expires_at)
        if exp is None or exp <= now:
            continue
        items.append(
            UserSessionOut(
                id=row.id,
                device_label=row.device_label or "Trình duyệt web",
                ip_address=row.ip_address or "",
                created_at=as_utc(row.created_at) or now,
                last_seen_at=as_utc(row.last_seen_at) or now,
                expires_at=exp,
                is_current=bool(current_sid and row.id == current_sid),
            )
        )
    return UserSessionsResponse(sessions=items)


@router.delete("/sessions/{session_id}", response_model=RevokeSessionResponse)
def delete_session(
    session_id: str,
    request: Request,
    response: Response,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> RevokeSessionResponse:
    """Revoke a single active device session strictly belonging to the authenticated user."""
    settings = get_app_settings(request)
    enforce_rate_limit(
        request,
        bucket="auth_session_revoke",
        subject=f"user:{user.id}",
        limit=20,
        window_seconds=60,
        detail="Bạn thao tác thu hồi phiên quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    now = utcnow()
    clean_sid = (session_id or "").strip()
    revoked = revoke_session(db, clean_sid, user.id, now_utc=now)
    if not revoked:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phiên đăng nhập hoặc phiên đã được đăng xuất.",
        )

    current_sid = _get_current_session_id(request)
    revoked_current = bool(current_sid and clean_sid == current_sid)
    record_security_event(
        db,
        event_type="session_revoked",
        user_id=user.id,
        store_id=user.store_id,
        request=request,
        details={"session_id": clean_sid, "revoked_current": revoked_current},
        now_utc=now,
    )
    db.commit()

    if revoked_current:
        _clear_session_cookie(response, settings)

    return RevokeSessionResponse(
        ok=True,
        message=(
            "Đã đăng xuất thiết bị hiện tại."
            if revoked_current
            else "Đã đăng xuất thiết bị khỏi tài khoản."
        ),
        revoked_current=revoked_current,
    )


@router.post("/logout-all", response_model=LogoutAllResponse)
def logout_all_sessions(
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    payload: LogoutAllRequest = Body(default_factory=LogoutAllRequest),
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> LogoutAllResponse:
    """Revoke all active sessions for the user, optionally preserving the current device session."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_logout_all",
        subject=f"user:{user.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn thao tác đăng xuất thiết bị quá nhiều lần. Vui lòng đợi ít phút rồi thử lại.",
    )
    now = utcnow()
    current_sid = _get_current_session_id(request)
    store_id = _resolve_user_store_id(db, user)

    fresh_session: UserSession | None = None
    if payload.keep_current:
        if current_sid:
            revoked_count = revoke_all_user_sessions(
                db,
                user.id,
                exclude_session_id=current_sid,
                bump_token_version=False,
                now_utc=now,
            )
        else:
            revoked_count = revoke_all_user_sessions(
                db,
                user.id,
                bump_token_version=True,
                now_utc=now,
            )
            fresh_session = create_user_session(db, user, settings, request, now_utc=now)
    else:
        revoked_count = revoke_all_user_sessions(
            db,
            user.id,
            bump_token_version=True,
            now_utc=now,
        )

    record_security_event(
        db,
        event_type="sessions_revoked_all",
        user_id=user.id,
        store_id=store_id,
        request=request,
        details={"keep_current": payload.keep_current, "revoked_count": revoked_count},
        now_utc=now,
    )
    db.commit()
    db.refresh(user)

    user_id = user.id
    user_email = user.identifier
    user_full_name = user.full_name

    if payload.keep_current and fresh_session is not None:
        new_token = create_access_token(
            user_id,
            settings=settings,
            store_id=store_id,
            token_version=int(getattr(user, "token_version", 0) or 0),
            session_id=fresh_session.id,
        )
        _set_session_cookie(response, new_token, settings)
    elif not payload.keep_current:
        _clear_session_cookie(response, settings)

    if "@" in (user_email or ""):
        alert_title = (
            "Đăng xuất tất cả thiết bị khác"
            if payload.keep_current
            else "Đăng xuất toàn bộ thiết bị"
        )
        alert_detail = (
            f"Bạn vừa thu hồi {revoked_count} phiên đăng nhập trên các thiết bị khác."
            if payload.keep_current
            else "Toàn bộ phiên đăng nhập trên mọi thiết bị của tài khoản vừa được đăng xuất."
        )
        subject, body_text, body_html = render_lifecycle_email(
            "security_alert",
            {
                "full_name": user_full_name,
                "alert_title": alert_title,
                "alert_detail": alert_detail,
                "occurred_at_vn": format_vn_datetime(now),
                "ip_address": client_ip,
                "app_url": f"{settings.app_public_url.rstrip('/')}/app/settings?section=sessions",
            },
        )
        queue_or_send_email(
            db,
            settings,
            email_type="security_alert",
            recipient=user_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            user_id=user_id,
            store_id=store_id,
            contains_secret=False,
            background_tasks=background_tasks,
            session_factory=_get_session_factory(request),
        )

    return LogoutAllResponse(
        ok=True,
        message=(
            "Đã đăng xuất tất cả thiết bị khác."
            if payload.keep_current
            else "Đã đăng xuất toàn bộ thiết bị."
        ),
        revoked_count=revoked_count,
    )


@router.post("/account/delete", response_model=DeleteAccountResponse)
def delete_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> DeleteAccountResponse:
    """Owner-only self-service permanent account deletion with credential/data purge and compliance retention."""
    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    enforce_rate_limit(
        request,
        bucket="auth_account_delete",
        subject=f"user:{user.id}:{client_ip}",
        limit=3,
        window_seconds=300,
        detail="Bạn đã thử thao tác xóa tài khoản quá nhiều lần. Vui lòng thử lại sau ít phút.",
    )
    role = (getattr(user, "role", "owner") or "owner").strip().lower()
    if role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Tài khoản quản trị viên không thể tự xóa."
                if role == "admin"
                else "Chỉ chủ cửa hàng mới có quyền xóa tài khoản. Vui lòng liên hệ chủ cửa hàng."
            ),
        )

    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng.",
        )
    if payload.confirm_text.strip().upper() != "XÓA TÀI KHOẢN":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Vui lòng nhập chính xác cụm từ "XÓA TÀI KHOẢN" để xác nhận.',
        )

    stores = db.scalars(
        select(Store).where(Store.owner_id == user.id).order_by(Store.id.asc())
    ).all()
    store_ids = [s.id for s in stores]
    if store_ids:
        pending_refund_id = db.scalar(
            select(RefundRequest.id).where(
                RefundRequest.store_id.in_(store_ids),
                RefundRequest.status.in_(("open", "approved")),
            )
        )
        if pending_refund_id is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cửa hàng đang có yêu cầu hoàn tiền chưa xử lý xong. Vui lòng chờ hoàn tất hoàn tiền trước khi xóa tài khoản.",
            )

    store_subs: dict[int, Subscription | None] = {}
    has_active_paid_or_vip = False
    for store in stores:
        sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
        store_subs[store.id] = sub
        if sub is not None and effective_subscription_status(sub) == "active":
            has_active_paid_or_vip = True

    if has_active_paid_or_vip and not payload.acknowledge_plan_forfeiture:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Tài khoản đang có gói dịch vụ còn hiệu lực. "
                "Vui lòng xác nhận đồng ý hủy bỏ thời hạn còn lại của gói dịch vụ trước khi xóa tài khoản."
            ),
        )

    now = utcnow()
    ts = int(now.timestamp())
    original_email = user.identifier
    original_name = user.full_name
    storage_cleanup_jobs: list[tuple[int, list[str], list[tuple[str, dict[str, Any]]]]] = []

    for store in stores:
        uploads = db.scalars(
            select(DatasetUpload).where(DatasetUpload.store_id == store.id)
        ).all()
        upload_locations = [
            u.storage_dir for u in uploads if (u.storage_dir or "").strip()
        ]
        filenames_by_location = [
            (u.storage_dir, u.filenames_json)
            for u in uploads
            if (u.storage_dir or "").strip() and isinstance(u.filenames_json, dict)
        ]
        storage_cleanup_jobs.append((store.id, upload_locations, filenames_by_location))

        retailer_name: str | None = None
        client_id: str | None = None
        pos_conn = db.scalar(
            select(PosConnection).where(PosConnection.store_id == store.id)
        )
        if pos_conn is not None:
            retailer_name = (pos_conn.retailer_name or "").strip() or None
            if (pos_conn.encrypted_credentials or "").strip():
                try:
                    creds = decrypt_credentials(pos_conn.encrypted_credentials, settings)
                    client_id = (creds.get("client_id") or "").strip() or None
                except Exception:
                    client_id = None
            pos_conn.encrypted_credentials = ""
            pos_conn.auto_sync_enabled = False
            db.add(pos_conn)
            db.flush()
            db.delete(pos_conn)

        sub = store_subs.get(store.id)
        if sub is not None:
            if sub.trial_started_at is not None or sub.status in {
                "trialing",
                "active",
                "expired",
            }:
                record_trial_claims_for_store(
                    db,
                    settings,
                    store.id,
                    email=original_email,
                    retailer_name=retailer_name,
                    client_id=client_id,
                    now_utc=now,
                )
            sub.status = "expired"
            sub.upgrade_request_note = None
            sub.updated_at = now
            db.add(sub)

        store.morning_digest_enabled = False
        store.active_upload_id = None
        store.name = f"Cửa hàng đã xóa #{store.id}"
        db.add(store)

        # Cancel open payment orders & scrub personal banking PII on resolved refund requests
        # while preserving financial audit rows (PaymentOrder, PaymentTransaction, RefundRequest, TrialClaim & AdminAuditLog)
        db.execute(
            update(PaymentOrder)
            .where(
                PaymentOrder.store_id == store.id,
                PaymentOrder.status.in_(("pending", "awaiting_review")),
            )
            .values(status="cancelled", updated_at=now)
        )
        db.execute(
            update(RefundRequest)
            .where(RefundRequest.store_id == store.id)
            .values(
                bank_account_no="[ĐÃ ẨN]",
                bank_account_name="[ĐÃ ẨN]",
                updated_at=now,
            )
        )
        db.execute(
            update(SupportTicket)
            .where(
                SupportTicket.store_id == store.id,
                SupportTicket.status != "closed",
            )
            .values(status="closed", closed_at=now, updated_at=now)
        )
        db.execute(
            update(SupportTicketMessage)
            .where(
                SupportTicketMessage.ticket_id.in_(
                    select(SupportTicket.id).where(SupportTicket.store_id == store.id)
                ),
                SupportTicketMessage.sender_role == "customer",
            )
            .values(sender_label="[Người dùng đã xóa]")
        )

        # Delete tenant operational & PII records; preserve PaymentTransaction, TrialClaim & AdminAuditLog
        db.execute(
            delete(CopilotActionProposal).where(CopilotActionProposal.store_id == store.id)
        )
        db.execute(delete(ChatMessage).where(ChatMessage.store_id == store.id))
        db.execute(delete(ChatSession).where(ChatSession.store_id == store.id))
        db.execute(delete(CopilotAuditLog).where(CopilotAuditLog.store_id == store.id))
        db.execute(delete(StoreMemory).where(StoreMemory.store_id == store.id))
        db.execute(delete(PurchaseOrder).where(PurchaseOrder.store_id == store.id))
        db.execute(delete(AnalysisSnapshot).where(AnalysisSnapshot.store_id == store.id))
        db.execute(delete(DatasetUpload).where(DatasetUpload.store_id == store.id))
        db.execute(delete(StoreSkuOverride).where(StoreSkuOverride.store_id == store.id))
        db.execute(delete(Notification).where(Notification.store_id == store.id))

        # Anonymize, deactivate, and revoke all sessions for linked staff users
        staff_users = db.scalars(
            select(User).where(
                User.store_id == store.id,
                User.id != user.id,
                User.role == "staff",
            )
        ).all()
        for staff in staff_users:
            revoke_all_user_sessions(
                db,
                staff.id,
                bump_token_version=True,
                now_utc=now,
            )
            db.execute(
                delete(EmailVerificationCode).where(EmailVerificationCode.user_id == staff.id)
            )
            db.execute(
                delete(PasswordResetToken).where(PasswordResetToken.user_id == staff.id)
            )
            db.execute(delete(Notification).where(Notification.user_id == staff.id))
            staff.is_active = False
            staff.deleted_at = now
            staff.identifier = f"deleted_{staff.id}_{ts}@deleted.local"
            staff.full_name = "Tài khoản đã xóa"
            staff.phone = None
            staff.avatar_url = None
            staff.password_hash = "!"
            staff.failed_login_attempts = 0
            staff.locked_until = None
            db.add(staff)

    db.execute(
        delete(EmailVerificationCode).where(EmailVerificationCode.user_id == user.id)
    )
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    db.execute(delete(Notification).where(Notification.user_id == user.id))

    revoke_all_user_sessions(
        db,
        user.id,
        bump_token_version=True,
        now_utc=now,
    )
    user.is_active = False
    user.deleted_at = now
    user.identifier = f"deleted_{user.id}_{ts}@deleted.local"
    user.full_name = "Tài khoản đã xóa"
    user.phone = None
    user.avatar_url = None
    user.password_hash = "!"
    user.failed_login_attempts = 0
    user.locked_until = None
    db.add(user)

    primary_store_id = store_ids[0] if store_ids else None
    record_security_event(
        db,
        event_type="account_deleted",
        user_id=user.id,
        store_id=primary_store_id,
        request=request,
        details={"reason": payload.reason, "store_ids": store_ids},
        now_utc=now,
    )
    owner_user_id = user.id
    db.commit()

    # Best-effort purge of local disk & R2 storage files after DB commit
    for sid, upload_locs, files_by_loc in storage_cleanup_jobs:
        delete_store_storage(
            settings=settings,
            store_id=sid,
            upload_locations=upload_locs,
            filenames_by_location=files_by_loc,
        )

    if "@" in (original_email or ""):
        subject, body_text, body_html = render_lifecycle_email(
            "account_deleted",
            {
                "full_name": original_name,
                "deleted_at_vn": format_vn_datetime(now),
            },
        )
        queue_or_send_email(
            db,
            settings,
            email_type="account_deleted",
            recipient=original_email,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            user_id=owner_user_id,
            store_id=primary_store_id,
            contains_secret=False,
            background_tasks=background_tasks,
            session_factory=_get_session_factory(request),
        )

    _clear_session_cookie(response, settings)
    return DeleteAccountResponse(
        ok=True,
        message="Tài khoản và dữ liệu cửa hàng của bạn đã được xóa hoàn tất.",
    )
