"""Authentication, password hashing, JWT tokens, tenancy, paywall, and admin guards."""
from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.config import Settings, get_settings
from api.db import get_db
from api.models import Store, Subscription, User, UserSession
from api.services.rate_limit import (
    enforce_rate_limit,
    extract_client_ip,
    is_rate_limit_exceeded,
)

_SESSION_LAST_SEEN_THROTTLE_SECONDS = 300


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalize a naive or offset-aware datetime to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt directly."""
    raw = password.encode("utf-8")
    if len(raw) > 72:
        raise ValueError("Mật khẩu tối đa 72 ký tự.")
    return bcrypt.hashpw(raw, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password or not password_hash:
        return False
    raw = password.encode("utf-8")
    if len(raw) > 72:
        return False
    try:
        return bcrypt.checkpw(raw, password_hash.encode("utf-8"))
    except ValueError:
        return False


def get_app_settings(request: Request) -> Settings:
    """Resolve active Settings from app state or environment."""
    return getattr(request.app.state, "settings", None) or get_settings()


def create_access_token(
    user_id: int,
    settings: Settings | None = None,
    store_id: int | None = None,
    expires_delta: timedelta | None = None,
    token_version: int = 0,
    session_id: str | None = None,
    sandbox: bool = False,
) -> str:
    """Create a signed HS256 JWT access token for a user."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    delta = expires_delta if expires_delta is not None else timedelta(minutes=cfg.jwt_expire_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
        "tv": int(token_version or 0),
    }
    if store_id is not None:
        payload["store_id"] = store_id
    if session_id:
        payload["sid"] = str(session_id)
    if sandbox:
        payload["sbx"] = True
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.jwt_secret, algorithms=[cfg.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not isinstance(payload, dict) or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def effective_subscription_status(sub: Subscription | None) -> str:
    """Compute effective subscription status, expiring elapsed activation windows, trials, and periods."""
    if sub is None:
        return "expired"
    now = datetime.now(timezone.utc)
    if sub.status == "pending_activation":
        deadline = as_utc(getattr(sub, "activation_deadline_at", None))
        if deadline is not None and deadline < now:
            return "expired"
        return "pending_activation"
    if sub.status == "trialing":
        trial_end = as_utc(sub.trial_ends_at)
        if trial_end is not None and trial_end < now:
            return "expired"
        return "trialing"
    if sub.status == "active":
        if bool(getattr(sub, "is_lifetime", False)) or (
            sub.plan_code == "vip" and sub.current_period_end is None
        ):
            return "active"
        period_end = as_utc(sub.current_period_end)
        if period_end is not None and period_end < now:
            return "expired"
        return "active"
    return sub.status


def _extract_token(request: Request, settings: Settings) -> str | None:
    """Extract JWT from Authorization Bearer header first, then HttpOnly session cookie."""
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header:
        parts = auth_header.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    cookie_token = request.cookies.get(settings.cookie_name)
    if cookie_token:
        return cookie_token.strip()
    return None


def _validate_user_and_session(
    db: Session,
    user: User,
    payload: dict[str, Any],
    *,
    now_utc: datetime | None = None,
) -> UserSession | None:
    """Validate active/non-deleted user, token_version (tv), and optional UserSession (sid)."""
    if (
        user is None
        or not getattr(user, "is_active", True)
        or getattr(user, "deleted_at", None) is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại hoặc đã bị khóa.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_ver = int(payload.get("tv") or 0)
    current_ver = int(getattr(user, "token_version", 0) or 0)
    if token_ver != current_ver:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if "sid" not in payload:
        return None

    sid = str(payload.get("sid") or "").strip()
    if not sid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ hoặc đã bị thu hồi.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    now = as_utc(now_utc) or datetime.now(timezone.utc)
    session = db.scalar(
        select(UserSession).where(
            UserSession.id == sid,
            UserSession.user_id == user.id,
        )
    )
    exp = as_utc(session.expires_at) if session is not None else None
    if (
        session is None
        or session.revoked_at is not None
        or exp is None
        or exp <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hiệu lực hoặc đã bị đăng xuất. Vui lòng đăng nhập lại.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    last_seen = as_utc(session.last_seen_at)
    if last_seen is None or (now - last_seen).total_seconds() > _SESSION_LAST_SEEN_THROTTLE_SECONDS:
        session.last_seen_at = now
        try:
            db.add(session)
            db.commit()
        except Exception:
            db.rollback()
    return session


def _resolve_authenticated_user(
    request: Request,
    db: Session,
    *,
    settings: Settings | None = None,
) -> User:
    cfg = settings or get_app_settings(request)
    token = _extract_token(request, cfg)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(token, settings=cfg)
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập không hợp lệ.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tài khoản không tồn tại hoặc đã bị khóa.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    session = _validate_user_and_session(db, user, payload)
    if (getattr(user, "role", "owner") or "owner").strip().lower() == "staff" and getattr(
        user, "store_id", None
    ) is not None:
        store = db.scalar(select(Store).where(Store.id == user.store_id))
        if store is not None:
            owner = db.scalar(select(User).where(User.id == store.owner_id))
            if owner is not None and (
                not getattr(owner, "is_active", True)
                or getattr(owner, "deleted_at", None) is not None
            ):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Tài khoản cửa hàng này đang tạm khóa.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
    request.state.session_id = session.id if session is not None else None
    return user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Resolve and validate the currently authenticated User and optional per-device session."""
    return _resolve_authenticated_user(request, db)


def get_optional_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """Resolve authenticated User fail-soft for hybrid endpoints; never raises 401 or 403."""
    try:
        settings = get_app_settings(request)
        if not _extract_token(request, settings):
            return None
        return _resolve_authenticated_user(request, db, settings=settings)
    except Exception:
        return None


def get_current_verified_user(user: User = Depends(get_current_user)) -> User:
    """Enforce Email Verification Hard Gate for non-admin accounts."""
    role = (getattr(user, "role", "owner") or "owner").strip().lower()
    if role != "admin" and not bool(getattr(user, "email_verified", True)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vui lòng xác minh địa chỉ email trước khi tiếp tục.",
            headers={"X-Error-Code": "EMAIL_NOT_VERIFIED"},
        )
    return user


def get_current_store(
    user: User = Depends(get_current_verified_user),
    db: Session = Depends(get_db),
) -> Store:
    """Resolve the single-branch tenant Store owned by or assigned to the authenticated verified User."""
    store = db.scalar(
        select(Store).where(Store.owner_id == user.id).order_by(Store.id.asc())
    )
    if store is None and getattr(user, "store_id", None) is not None:
        store = db.scalar(select(Store).where(Store.id == user.store_id))
    if store is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cửa hàng của tài khoản này.",
        )
    return store


def require_store_owner(user: User = Depends(get_current_verified_user)) -> User:
    """Restrict owner-only actions (financials, settings, staff management, PO confirm)."""
    if (getattr(user, "role", "owner") or "owner").strip().lower() != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ chủ cửa hàng mới có quyền thực hiện thao tác này.",
        )
    return user


def require_connectable_subscription(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Subscription:
    """Allow pending_activation, trialing, and active stores to upload data; block expired with 402."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    eff_status = effective_subscription_status(sub)
    if sub is None or eff_status not in {"pending_activation", "trialing", "active"}:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Gói dùng thử hoặc gói trả phí đã hết hạn. Vui lòng nâng cấp để tiếp tục.",
        )
    return sub


def require_paid_plan_for_kiotviet(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Subscription:
    """Restrict automated KiotViet API sync & draft PO push to paid active plans (Excel/CSV only on free trial)."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    eff_status = effective_subscription_status(sub)
    if sub is None or eff_status == "expired":
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Gói dịch vụ đã hết hạn. Vui lòng nâng cấp gói trả phí để kết nối KiotViet.",
        )
    plan_code = (getattr(sub, "plan_code", "") or "").strip().lower()
    if eff_status != "active" or plan_code in {"", "trial"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Kết nối tự động KiotViet chỉ dành cho gói Trả phí. "
                "Ở gói Dùng thử miễn phí, bạn hãy tải tệp Excel / CSV hoặc nâng cấp gói để mở khóa KiotViet."
            ),
            headers={"X-Error-Code": "PLAN_UPGRADE_REQUIRED"},
        )
    return sub


def require_active_subscription(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Subscription:
    """Allow trialing/active stores (and demo pending_activation stores); raise 403 for unactivated trial or 402 for expired."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    eff_status = effective_subscription_status(sub)
    if sub is not None and eff_status == "pending_activation":
        if bool(getattr(store, "is_demo_mode", False)):
            return sub
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Vui lòng kết nối và đồng bộ dữ liệu KiotViet lần đầu để kích hoạt gói dùng thử 14 ngày.",
            headers={"X-Error-Code": "TRIAL_NOT_ACTIVATED"},
        )
    if sub is None or eff_status == "expired" or eff_status not in {"trialing", "active"}:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Gói dùng thử hoặc gói trả phí đã hết hạn. Vui lòng nâng cấp để tiếp tục.",
        )
    return sub


def get_admin_actor(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    db: Session = Depends(get_db),
) -> tuple[int | None, str]:
    """Authenticate an admin request via admin JWT/cookie or X-Admin-Key and enforce rate limits."""
    cached = getattr(request.state, "admin_actor_resolved", None)
    if cached is not None:
        return cached

    settings = get_app_settings(request)
    client_ip = extract_client_ip(request)
    limited, retry_after = is_rate_limit_exceeded(
        request,
        bucket="admin_auth_fail",
        subject=client_ip,
        limit=20,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần xác thực quản trị thất bại. Vui lòng thử lại sau ít phút.",
            headers={"Retry-After": str(retry_after)},
        )

    actor: tuple[int | None, str] | None = None
    token = _extract_token(request, settings)
    if token:
        try:
            payload = decode_access_token(token, settings=settings)
            user_id = int(payload["sub"])
            user = db.scalar(select(User).where(User.id == user_id))
            if (
                user is not None
                and (getattr(user, "role", "") or "").strip().lower() == "admin"
            ):
                session = _validate_user_and_session(db, user, payload)
                request.state.session_id = session.id if session is not None else None
                actor = (user.id, user.identifier)
        except (HTTPException, TypeError, ValueError):
            pass

    if actor is None:
        expected = settings.admin_api_key or ""
        provided = x_admin_key or ""
        if (
            expected
            and provided
            and hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
        ):
            actor = (None, "X-Admin-Key")

    if actor is None:
        enforce_rate_limit(
            request,
            bucket="admin_auth_fail",
            subject=client_ip,
            limit=20,
            window_seconds=60,
            detail="Quá nhiều lần xác thực quản trị thất bại. Vui lòng thử lại sau ít phút.",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Không có quyền truy cập quản trị.",
        )

    actor_uid, actor_ident = actor
    if not getattr(request.state, "admin_rl_checked", False):
        method = (request.method or "GET").upper()
        is_read = method in {"GET", "HEAD"}
        bucket = "admin_read" if is_read else "admin_write"
        default_limit = 120 if is_read else 40
        raw_limit = getattr(
            settings,
            "admin_rate_limit_read_per_min" if is_read else "admin_rate_limit_write_per_min",
            default_limit,
        )
        limit = default_limit if raw_limit is None else int(raw_limit)
        enforce_rate_limit(
            request,
            bucket=bucket,
            subject=f"{actor_ident}:{client_ip}",
            limit=limit,
            window_seconds=60,
            detail="Bạn thao tác quản trị quá nhanh. Vui lòng thử lại sau ít phút.",
        )
        request.state.admin_rl_checked = True

    request.state.admin_actor_resolved = (actor_uid, actor_ident)
    return actor_uid, actor_ident


def require_admin_key(
    _actor: tuple[int | None, str] = Depends(get_admin_actor),
) -> None:
    """Guard admin endpoints via either valid X-Admin-Key OR an authenticated role='admin' user."""
    return None
