"""Account security helpers: device UA parsing, OTP/reset HMAC hashing, per-device sessions, and audit logs."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.config import Settings
from api.models import SecurityAuditLog, User, UserSession, utcnow
from api.services.rate_limit import extract_client_ip

_SENSITIVE_DETAIL_SUBSTRINGS = (
    "password",
    "passwd",
    "secret",
    "otp",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
    "private_key",
)
_SENSITIVE_EXACT_KEYS = frozenset(
    {
        "token",
        "raw_token",
        "reset_token",
        "access_token",
        "refresh_token",
        "code",
        "otp_code",
        "verification_code",
        "dev_reset_token",
        "dev_verification_code",
    }
)


def _as_utc(dt: datetime | None) -> datetime | None:
    """Normalize a naive or offset-aware datetime to UTC without importing api.auth."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_now(now_utc: datetime | None) -> datetime:
    return _as_utc(now_utc) or utcnow()


def _extract_request_metadata(request: Request | None) -> tuple[str, str]:
    """Extract sanitized (ip_address, user_agent) bounded to database column limits."""
    if request is None:
        return "", ""
    ip_address = (extract_client_ip(request) or "").strip()[:64]
    raw_ua = request.headers.get("User-Agent") or request.headers.get("user-agent") or ""
    user_agent = str(raw_ua).strip()[:512]
    return ip_address, user_agent


def _is_sensitive_detail_key(key: str) -> bool:
    low = key.strip().lower()
    if low in _SENSITIVE_EXACT_KEYS:
        return True
    return any(marker in low for marker in _SENSITIVE_DETAIL_SUBSTRINGS)


def _sanitize_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, datetime):
        return (_as_utc(value) or value).isoformat()
    if isinstance(value, dict):
        return _sanitize_audit_details(value)
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_value(item) for item in value]
    return str(value)[:256]


def _sanitize_audit_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Return a JSON-safe copy of audit details with secret-bearing keys redacted."""
    if not isinstance(details, dict):
        return {}
    sanitized: dict[str, Any] = {}
    for raw_key, raw_val in details.items():
        key = str(raw_key)
        if _is_sensitive_detail_key(key):
            sanitized[key] = "[REDACTED]"
        else:
            sanitized[key] = _sanitize_value(raw_val)
    return sanitized


def parse_device_label(user_agent: str | None) -> str:
    """Parse a User-Agent string into a clean Vietnamese-friendly device label."""
    ua = (user_agent or "").strip()
    if not ua:
        return "Trình duyệt web"

    ua_low = ua.lower()

    browser: str | None = None
    if "coc_coc_browser" in ua_low:
        browser = "Cốc Cốc"
    elif any(tok in ua_low for tok in ("edg/", "edga/", "edgios/", "edge/")):
        browser = "Edge"
    elif "opr/" in ua_low or "opera" in ua_low:
        browser = "Opera"
    elif "samsungbrowser/" in ua_low or "samsungbrowser" in ua_low:
        browser = "Samsung Internet"
    elif "firefox/" in ua_low or "fxios/" in ua_low:
        browser = "Firefox"
    elif "chrome/" in ua_low or "crios/" in ua_low or "chromium/" in ua_low:
        browser = "Chrome"
    elif "safari/" in ua_low:
        browser = "Safari"

    os_name: str | None = None
    if "iphone" in ua_low:
        os_name = "iPhone"
    elif "ipad" in ua_low:
        os_name = "iPad"
    elif "android" in ua_low:
        os_name = "Android"
    elif "windows" in ua_low:
        os_name = "Windows"
    elif "mac os x" in ua_low or "macintosh" in ua_low:
        os_name = "macOS"
    elif "cros" in ua_low:
        os_name = "ChromeOS"
    elif "linux" in ua_low or "x11" in ua_low:
        os_name = "Linux"

    if browser and os_name:
        return f"{browser} · {os_name}"
    if browser:
        return browser
    if os_name:
        return f"Trình duyệt · {os_name}"
    return "Trình duyệt web"


def hash_otp(
    secret: str,
    purpose: str,
    user_id: int,
    target_email: str,
    code: str,
) -> str:
    """Compute HMAC-SHA256 hex digest for a 6-digit email verification OTP."""
    key = (secret or "").encode("utf-8")
    payload = f"{(purpose or '').strip()}:{int(user_id)}:{(target_email or '').strip().lower()}:{(code or '').strip()}"
    return hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_reset_token(secret: str, raw_token: str) -> str:
    """Compute HMAC-SHA256 hex digest for a single-use password reset token."""
    key = (secret or "").encode("utf-8")
    payload = f"pwd_reset:{(raw_token or '').strip()}"
    return hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_user_session(
    db: Session,
    user: User,
    settings: Settings,
    request: Request | None = None,
    *,
    now_utc: datetime | None = None,
) -> UserSession:
    """Create and flush a persisted per-device UserSession row."""
    now = _resolve_now(now_utc)
    ip_address, user_agent = _extract_request_metadata(request)
    session = UserSession(
        id=secrets.token_hex(16),
        user_id=user.id,
        device_label=parse_device_label(user_agent)[:128],
        user_agent=user_agent,
        ip_address=ip_address,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(minutes=int(settings.jwt_expire_minutes)),
        revoked_at=None,
    )
    db.add(session)
    db.flush()
    return session


def revoke_session(
    db: Session,
    session_id: str,
    user_id: int,
    *,
    now_utc: datetime | None = None,
) -> bool:
    """Revoke a single active UserSession strictly owned by user_id."""
    clean_sid = (session_id or "").strip()
    if not clean_sid:
        return False
    session = db.scalar(
        select(UserSession).where(
            UserSession.id == clean_sid,
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        return False
    session.revoked_at = _resolve_now(now_utc)
    db.add(session)
    db.flush()
    return True


def revoke_all_user_sessions(
    db: Session,
    user_id: int,
    *,
    exclude_session_id: str | None = None,
    bump_token_version: bool = False,
    now_utc: datetime | None = None,
) -> int:
    """Revoke all active sessions for user_id, optionally keeping one session and/or bumping token_version."""
    now = _resolve_now(now_utc)
    stmt = select(UserSession).where(
        UserSession.user_id == user_id,
        UserSession.revoked_at.is_(None),
    )
    clean_exclude = (exclude_session_id or "").strip()
    if clean_exclude:
        stmt = stmt.where(UserSession.id != clean_exclude)

    sessions = db.scalars(stmt).all()
    revoked_count = 0
    for sess in sessions:
        exp = _as_utc(sess.expires_at)
        if exp is None or exp > now:
            revoked_count += 1
        sess.revoked_at = now
        db.add(sess)

    if bump_token_version:
        user = db.scalar(select(User).where(User.id == user_id))
        if user is not None:
            user.token_version = int(getattr(user, "token_version", 0) or 0) + 1
            db.add(user)

    db.flush()
    return revoked_count


def record_security_event(
    db: Session,
    *,
    event_type: str,
    user_id: int | None = None,
    store_id: int | None = None,
    request: Request | None = None,
    details: dict[str, Any] | None = None,
    now_utc: datetime | None = None,
) -> SecurityAuditLog:
    """Create and persist a SecurityAuditLog entry without ever storing plaintext secrets."""
    ip_address, user_agent = _extract_request_metadata(request)
    log = SecurityAuditLog(
        user_id=user_id,
        store_id=store_id,
        event_type=(event_type or "unknown").strip()[:64],
        ip_address=ip_address,
        user_agent=user_agent,
        details_json=_sanitize_audit_details(details),
        created_at=_resolve_now(now_utc),
    )
    db.add(log)
    db.flush()
    return log
