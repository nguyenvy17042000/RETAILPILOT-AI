"""Pluggable SaaS Email adapter, persistent EmailLog dispatcher, and retry engine."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import json
import logging
import re
import smtplib
import threading
import time
from typing import Any
import urllib.request

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from api.config import Settings
from api.models import EmailLog, utcnow

logger = logging.getLogger("retailpilot.email")

REDACTED_SECRET_EMAIL_BODY = "[REDACTED: sensitive auth email]"
_RETRY_BACKOFF_MINUTES: tuple[int, int, int] = (15, 30, 60)
_MAX_ERROR_CHARS = 500
_RESEND_KEY_RE = re.compile(r"\bre_[A-Za-z0-9_-]{12,}\b")


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _sanitize_email_error(raw_error: str, *, settings: Settings | None = None) -> str:
    """Scrub secrets/API keys from provider errors and truncate to 500 characters."""
    text = str(raw_error or "").strip()
    if not text:
        return "Email delivery failed."
    try:
        from api.services.copilot_security import redact_output_secrets

        cleaned = redact_output_secrets(text, settings=settings)
    except Exception:
        cleaned = text
        if settings is not None:
            for secret in (
                getattr(settings, "resend_api_key", ""),
                getattr(settings, "smtp_password", ""),
                getattr(settings, "jwt_secret", ""),
                getattr(settings, "credential_encryption_key", ""),
                getattr(settings, "admin_api_key", ""),
                getattr(settings, "cloudflare_edge_secret", ""),
            ):
                val = (secret or "").strip()
                if len(val) >= 8 and val in cleaned:
                    cleaned = cleaned.replace(val, "[ĐÃ_ẨN_BẢO_MẬT]")
        cleaned = re.sub(
            r"\bBearer\s+[A-Za-z0-9._-]{16,}\b",
            "Bearer [ĐÃ_ẨN_BẢO_MẬT]",
            cleaned,
            flags=re.IGNORECASE,
        )
    cleaned = _RESEND_KEY_RE.sub("[ĐÃ_ẨN_BẢO_MẬT]", cleaned)
    cleaned = " ".join(cleaned.replace("\r", " ").replace("\n", " ").split())
    return (cleaned or "Email delivery failed.")[:_MAX_ERROR_CHARS]


@dataclass
class EmailDeliveryResult:
    delivered: bool
    provider: str
    recipient: str
    subject: str
    detail: str = ""


_OUTBOX_LOCK = threading.Lock()
_LOCAL_OUTBOX: list[dict[str, Any]] = []


def get_local_outbox() -> list[dict[str, Any]]:
    """Return copy of captured local-mode emails (used in tests and local inspection)."""
    with _OUTBOX_LOCK:
        return list(_LOCAL_OUTBOX)


def clear_local_outbox() -> None:
    """Clear local email outbox (used between tests)."""
    with _OUTBOX_LOCK:
        _LOCAL_OUTBOX.clear()


def _record_local_email(recipient: str, subject: str, body_text: str, provider: str) -> None:
    with _OUTBOX_LOCK:
        _LOCAL_OUTBOX.append(
            {
                "recipient": recipient,
                "subject": subject,
                "body_text": body_text,
                "provider": provider,
            }
        )
        if len(_LOCAL_OUTBOX) > 100:
            del _LOCAL_OUTBOX[:-100]


def send_transactional_email(
    *,
    settings: Settings,
    recipient: str,
    subject: str,
    body_text: str,
    body_html: str | None = None,
) -> EmailDeliveryResult:
    """Send transactional email via Resend or SMTP when configured, else capture in local outbox."""
    provider = settings.email_provider
    clean_recipient = (recipient or "").strip()
    if not clean_recipient:
        return EmailDeliveryResult(False, provider, clean_recipient, subject, "Thiếu địa chỉ người nhận.")

    # Resend REST API (zero external dependencies)
    if provider == "resend" and settings.resend_api_key and "@" in clean_recipient:
        payload: dict[str, Any] = {
            "from": settings.email_from,
            "to": [clean_recipient],
            "subject": subject,
            "text": body_text,
        }
        if body_html:
            payload["html"] = body_html
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {settings.resend_api_key}",
                "User-Agent": "RetailPilotAI/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                resp.read()
            return EmailDeliveryResult(True, "resend", clean_recipient, subject, "sent")
        except Exception as exc:
            logger.warning("Resend email delivery failed: %s", exc)
            _record_local_email(clean_recipient, subject, body_text, "resend_fallback")
            return EmailDeliveryResult(False, "resend", clean_recipient, subject, str(exc))

    # Standard SMTP (STARTTLS or SSL)
    if provider == "smtp" and settings.smtp_host and "@" in clean_recipient:
        msg = EmailMessage()
        msg["From"] = settings.email_from
        msg["To"] = clean_recipient
        msg["Subject"] = subject
        msg.set_content(body_text)
        if body_html:
            msg.add_alternative(body_html, subtype="html")
        try:
            if settings.smtp_port == 465:
                with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=10.0) as server:
                    if settings.smtp_user and settings.smtp_password:
                        server.login(settings.smtp_user, settings.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10.0) as server:
                    if settings.smtp_use_tls:
                        server.starttls()
                    if settings.smtp_user and settings.smtp_password:
                        server.login(settings.smtp_user, settings.smtp_password)
                    server.send_message(msg)
            return EmailDeliveryResult(True, "smtp", clean_recipient, subject, "sent")
        except Exception as exc:
            logger.warning("SMTP email delivery failed: %s", exc)
            _record_local_email(clean_recipient, subject, body_text, "smtp_fallback")
            return EmailDeliveryResult(False, "smtp", clean_recipient, subject, str(exc))

    # Local console / test outbox mode
    _record_local_email(clean_recipient, subject, body_text, "console")
    logger.info("[Local Email Outbox] to=%s subject=%s", clean_recipient, subject)
    return EmailDeliveryResult(True, "console", clean_recipient, subject, "captured_locally")


def _is_non_retryable_email_error(raw_error: str) -> bool:
    """Return True when retrying immediately cannot succeed (missing recipient or permanent 4xx auth/schema error)."""
    lowered = (raw_error or "").strip().lower()
    if not lowered:
        return False
    if "thiếu địa chỉ người nhận" in lowered:
        return True
    return bool(re.search(r"\bhttp error 40[0134]\b|\bhttp error 422\b", lowered))


def _deliver_email_log_row(
    *,
    db: Session,
    settings: Settings,
    log: EmailLog,
    inline_text: str | None = None,
    inline_html: str | None = None,
    contains_secret: bool = False,
    now_utc: datetime | None = None,
) -> EmailLog:
    """Attempt delivery for a persisted EmailLog row and update status/retry metadata without raising."""
    now = _as_utc(now_utc) or utcnow()
    is_secret = bool(contains_secret) or (log.body_text == REDACTED_SECRET_EMAIL_BODY)
    text_to_send = inline_text if inline_text is not None else log.body_text
    html_to_send = inline_html if inline_html is not None else log.body_html

    if text_to_send == REDACTED_SECRET_EMAIL_BODY:
        log.status = "failed"
        log.next_retry_at = None
        log.last_error = "Sensitive email body redacted; cannot retry without inline content."
        try:
            db.add(log)
            db.commit()
            db.refresh(log)
        except Exception as db_exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("Failed to update redacted EmailLog id=%s: %s", getattr(log, "id", None), db_exc)
        return log

    def _attempt_send() -> tuple[bool, str, str]:
        try:
            result = send_transactional_email(
                settings=settings,
                recipient=log.recipient,
                subject=log.subject,
                body_text=text_to_send,
                body_html=html_to_send,
            )
            ok = bool(result.delivered)
            prov = (result.provider or settings.email_provider).strip()[:32] or settings.email_provider
            err = "" if ok else (result.detail or "Email delivery failed.")
            return ok, prov, err
        except Exception as exc:
            return False, settings.email_provider, str(exc) or exc.__class__.__name__

    max_attempts = max(1, int(log.max_attempts or (2 if is_secret else 3)))
    log.attempt_count = int(log.attempt_count or 0) + 1
    delivered, provider_used, raw_error = _attempt_send()

    # Secret-bearing emails (OTP / reset password) cannot be persisted in DB for deferred cron retries,
    # so perform one immediate in-memory retry after a brief pause on transient provider/network errors.
    if (
        not delivered
        and is_secret
        and log.attempt_count < max_attempts
        and bool((log.recipient or "").strip())
        and not _is_non_retryable_email_error(raw_error)
    ):
        time.sleep(1.0)
        log.attempt_count = int(log.attempt_count or 0) + 1
        delivered, provider_used, raw_error = _attempt_send()

    log.provider = provider_used
    if delivered:
        log.status = "sent"
        log.sent_at = now
        log.next_retry_at = None
        log.last_error = None
    else:
        log.last_error = _sanitize_email_error(raw_error, settings=settings)
        if not is_secret and log.attempt_count < max_attempts:
            backoff_idx = min(max(log.attempt_count - 1, 0), len(_RETRY_BACKOFF_MINUTES) - 1)
            log.status = "retrying"
            log.next_retry_at = now + timedelta(minutes=_RETRY_BACKOFF_MINUTES[backoff_idx])
        else:
            log.status = "failed"
            log.next_retry_at = None

    try:
        db.add(log)
        db.commit()
        db.refresh(log)
    except Exception as db_exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning(
            "Failed to persist EmailLog delivery state for id=%s: %s",
            getattr(log, "id", None),
            db_exc,
        )
    return log


def _deliver_email_log_background(
    session_factory: sessionmaker[Session],
    settings: Settings,
    log_id: int,
    *,
    inline_text: str | None = None,
    inline_html: str | None = None,
    contains_secret: bool = False,
) -> None:
    """FastAPI BackgroundTasks worker that delivers a persisted EmailLog row in a fresh DB session."""
    db = session_factory()
    try:
        log = db.scalar(select(EmailLog).where(EmailLog.id == log_id))
        if log is None or log.status == "sent":
            return
        _deliver_email_log_row(
            db=db,
            settings=settings,
            log=log,
            inline_text=inline_text,
            inline_html=inline_html,
            contains_secret=contains_secret,
        )
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Background email delivery crashed for log_id=%s: %s", log_id, exc)
    finally:
        db.close()


def queue_or_send_email(
    db: Session,
    settings: Settings,
    *,
    email_type: str,
    recipient: str,
    subject: str,
    body_text: str,
    body_html: str | None = None,
    user_id: int | None = None,
    store_id: int | None = None,
    dedupe_key: str | None = None,
    contains_secret: bool = False,
    background_tasks: BackgroundTasks | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> EmailLog:
    """Persist an EmailLog row (with dedupe & secret redaction) and dispatch via BackgroundTasks or inline."""
    clean_type = (email_type or "transactional").strip()[:64] or "transactional"
    clean_recipient = (recipient or "").strip()[:255]
    clean_subject = " ".join((subject or "").replace("\r", " ").replace("\n", " ").split())[:255]
    clean_dedupe = (dedupe_key or "").strip()[:160] or None

    stored_body_text = REDACTED_SECRET_EMAIL_BODY if contains_secret else (body_text or "")
    stored_body_html = None if contains_secret else body_html
    max_attempts = 2 if contains_secret else 3

    log: EmailLog | None = None
    if clean_dedupe:
        existing = db.scalar(select(EmailLog).where(EmailLog.dedupe_key == clean_dedupe))
        if existing is not None:
            prev_status = existing.status
            if prev_status in {"queued", "sent"}:
                return existing
            existing.user_id = user_id if user_id is not None else existing.user_id
            existing.store_id = store_id if store_id is not None else existing.store_id
            existing.email_type = clean_type
            existing.recipient = clean_recipient
            existing.subject = clean_subject
            existing.body_text = stored_body_text
            existing.body_html = stored_body_html
            existing.provider = settings.email_provider
            existing.status = "queued"
            existing.max_attempts = max_attempts
            if prev_status == "failed" or int(existing.attempt_count or 0) >= max_attempts:
                existing.attempt_count = 0
            existing.last_error = None
            existing.next_retry_at = None
            try:
                db.add(existing)
                db.commit()
                db.refresh(existing)
                log = existing
            except Exception as exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning("Failed to reset EmailLog dedupe_key=%s: %s", clean_dedupe, exc)
                existing.status = "failed"
                existing.last_error = _sanitize_email_error(str(exc), settings=settings)
                return existing

    if log is None:
        log = EmailLog(
            user_id=user_id,
            store_id=store_id,
            email_type=clean_type,
            recipient=clean_recipient,
            subject=clean_subject,
            body_text=stored_body_text,
            body_html=stored_body_html,
            provider=settings.email_provider,
            status="queued",
            dedupe_key=clean_dedupe,
            attempt_count=0,
            max_attempts=max_attempts,
            last_error=None,
            created_at=utcnow(),
            sent_at=None,
            next_retry_at=None,
        )
        db.add(log)
        try:
            db.commit()
            db.refresh(log)
        except IntegrityError as exc:
            db.rollback()
            if clean_dedupe:
                raced = db.scalar(select(EmailLog).where(EmailLog.dedupe_key == clean_dedupe))
                if raced is not None:
                    return raced
            logger.warning("EmailLog IntegrityError for recipient=%s: %s", clean_recipient, exc)
            log.status = "failed"
            log.last_error = _sanitize_email_error(str(exc), settings=settings)
            return log
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            logger.warning("Failed to persist EmailLog for recipient=%s: %s", clean_recipient, exc)
            log.status = "failed"
            log.last_error = _sanitize_email_error(str(exc), settings=settings)
            return log

    if (
        background_tasks is not None
        and session_factory is not None
        and settings.email_provider != "console"
        and log.id is not None
    ):
        background_tasks.add_task(
            _deliver_email_log_background,
            session_factory,
            settings,
            log.id,
            inline_text=body_text,
            inline_html=body_html,
            contains_secret=contains_secret,
        )
        return log

    return _deliver_email_log_row(
        db=db,
        settings=settings,
        log=log,
        inline_text=body_text,
        inline_html=body_html,
        contains_secret=contains_secret,
    )


def process_pending_email_retries(
    db: Session,
    settings: Settings,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Retry due non-secret EmailLog rows currently in 'retrying' status."""
    now = _as_utc(now_utc) or utcnow()
    due_logs = db.scalars(
        select(EmailLog)
        .where(
            EmailLog.status == "retrying",
            EmailLog.next_retry_at.is_not(None),
            EmailLog.next_retry_at <= now,
            EmailLog.body_text != REDACTED_SECRET_EMAIL_BODY,
        )
        .order_by(EmailLog.next_retry_at.asc(), EmailLog.id.asc())
        .limit(100)
    ).all()

    checked = len(due_logs)
    sent = 0
    retrying = 0
    failed = 0

    for log in due_logs:
        try:
            updated = _deliver_email_log_row(
                db=db,
                settings=settings,
                log=log,
                contains_secret=False,
                now_utc=now,
            )
            if updated.status == "sent":
                sent += 1
            elif updated.status == "retrying":
                retrying += 1
            else:
                failed += 1
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            failed += 1
            logger.warning("Email retry loop error for log_id=%s: %s", getattr(log, "id", None), exc)

    return {
        "checked": checked,
        "sent": sent,
        "retrying": retrying,
        "failed": failed,
    }
