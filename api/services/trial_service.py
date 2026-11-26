"""Delayed 14-day trial activation and HMAC anti-abuse trial claim ledger."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.config import Settings
from api.models import PosConnection, Store, Subscription, TrialClaim, User, utcnow
from api.services.account_security import record_security_event
from api.services.pos_sync_service import decrypt_credentials

logger = logging.getLogger("retailpilot.trial_service")

CLAIM_TYPE_CANONICAL_EMAIL = "canonical_email"
CLAIM_TYPE_KIOTVIET_RETAILER = "kiotviet_retailer"
CLAIM_TYPE_KIOTVIET_CLIENT = "kiotviet_client"
TRIAL_DURATION_DAYS = 14
TRIAL_ABUSE_ADMIN_NOTE = "Trial already claimed by prior store"


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_now(now_utc: datetime | None) -> datetime:
    return _as_utc(now_utc) or utcnow()


def canonicalize_email(email: str) -> str:
    """Normalize an email address to defeat +alias and Gmail dot-trick trial farming."""
    cleaned = (email or "").strip().lower()
    if not cleaned or "@" not in cleaned:
        return cleaned
    local, domain = cleaned.rsplit("@", 1)
    local = local.strip()
    domain = domain.strip()
    if not local or not domain:
        return cleaned
    if "+" in local:
        local = local.split("+", 1)[0]
    if domain in {"gmail.com", "googlemail.com"}:
        local = local.replace(".", "")
        domain = "gmail.com"
    if not local:
        return cleaned
    return f"{local}@{domain}"


def compute_trial_claim_hash(settings: Settings, claim_type: str, raw_value: str) -> str:
    """Compute keyed HMAC-SHA256 digest for a normalized trial claim identifier."""
    clean_type = (claim_type or "").strip().lower()
    if clean_type == CLAIM_TYPE_CANONICAL_EMAIL:
        normalized = canonicalize_email(raw_value)
    else:
        normalized = (raw_value or "").strip().lower()

    secret = (settings.credential_encryption_key or "").strip() or (settings.jwt_secret or "").strip()
    message = f"{clean_type}:{normalized}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _is_usable_email(email: str | None) -> bool:
    clean = (email or "").strip().lower()
    return bool(clean) and not clean.endswith("@deleted.local")


def _build_claim_candidates(
    settings: Settings,
    *,
    email: str | None = None,
    retailer_name: str | None = None,
    client_id: str | None = None,
) -> list[tuple[str, str]]:
    """Build deduplicated (claim_type, claim_hash) tuples from store identifiers."""
    candidates: list[tuple[str, str]] = []
    if _is_usable_email(email):
        canonical = canonicalize_email(email or "")
        if canonical:
            candidates.append(
                (
                    CLAIM_TYPE_CANONICAL_EMAIL,
                    compute_trial_claim_hash(settings, CLAIM_TYPE_CANONICAL_EMAIL, canonical),
                )
            )
    clean_retailer = (retailer_name or "").strip()
    if clean_retailer:
        candidates.append(
            (
                CLAIM_TYPE_KIOTVIET_RETAILER,
                compute_trial_claim_hash(settings, CLAIM_TYPE_KIOTVIET_RETAILER, clean_retailer),
            )
        )
    clean_client = (client_id or "").strip()
    if clean_client:
        candidates.append(
            (
                CLAIM_TYPE_KIOTVIET_CLIENT,
                compute_trial_claim_hash(settings, CLAIM_TYPE_KIOTVIET_CLIENT, clean_client),
            )
        )
    return list(dict.fromkeys(candidates))


def _find_prior_claims(
    db: Session,
    store_id: int,
    candidates: list[tuple[str, str]],
) -> list[TrialClaim]:
    """Return any TrialClaim matching candidates owned by a different or deleted store."""
    if not candidates:
        return []
    match_filters = [
        and_(TrialClaim.claim_type == c_type, TrialClaim.claim_hash == c_hash)
        for c_type, c_hash in candidates
    ]
    return list(
        db.scalars(
            select(TrialClaim).where(
                or_(*match_filters),
                or_(TrialClaim.store_id.is_(None), TrialClaim.store_id != store_id),
            )
        ).all()
    )


def record_trial_claims_for_store(
    db: Session,
    settings: Settings,
    store_id: int,
    *,
    email: str | None = None,
    retailer_name: str | None = None,
    client_id: str | None = None,
    now_utc: datetime | None = None,
) -> int:
    """Idempotently insert missing TrialClaim rows for a store using savepoint protection."""
    candidates = _build_claim_candidates(
        settings,
        email=email,
        retailer_name=retailer_name,
        client_id=client_id,
    )
    if not candidates:
        return 0

    now = _resolve_now(now_utc)
    inserted = 0
    for claim_type, claim_hash in candidates:
        existing = db.scalar(
            select(TrialClaim).where(
                TrialClaim.claim_type == claim_type,
                TrialClaim.claim_hash == claim_hash,
            )
        )
        if existing is not None:
            continue
        try:
            with db.begin_nested():
                db.add(
                    TrialClaim(
                        claim_type=claim_type,
                        claim_hash=claim_hash,
                        store_id=store_id,
                        created_at=now,
                    )
                )
                db.flush()
            inserted += 1
        except IntegrityError:
            continue
    return inserted


def activate_trial_if_pending(
    db: Session,
    settings: Settings,
    store: Store,
    user: User | None = None,
    *,
    retailer_name: str | None = None,
    client_id: str | None = None,
    now_utc: datetime | None = None,
) -> Literal["activated", "abuse_blocked", "not_pending"]:
    """Start a store's 14-day trial on first real sync/upload unless already claimed by a prior store."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    if sub is None or sub.status != "pending_activation":
        return "not_pending"

    now = _resolve_now(now_utc)
    owner = user
    if owner is None and getattr(store, "owner_id", None) is not None:
        owner = db.scalar(select(User).where(User.id == store.owner_id))

    owner_email = getattr(owner, "identifier", None) if owner is not None else None
    candidates = _build_claim_candidates(
        settings,
        email=owner_email,
        retailer_name=retailer_name,
        client_id=client_id,
    )

    def _mark_abuse_blocked(matched_claims: list[TrialClaim]) -> Literal["abuse_blocked"]:
        sub.status = "expired"
        sub.trial_started_at = now
        sub.trial_ends_at = now
        sub.admin_note = TRIAL_ABUSE_ADMIN_NOTE
        sub.updated_at = now
        db.add(sub)
        record_security_event(
            db,
            event_type="trial_abuse_blocked",
            user_id=owner.id if owner is not None else None,
            store_id=store.id,
            details={
                "matched_claim_types": sorted({c.claim_type for c in matched_claims}),
                "matched_store_ids": sorted(
                    {c.store_id for c in matched_claims if c.store_id is not None}
                ),
                "has_deleted_store_claim": any(c.store_id is None for c in matched_claims),
            },
            now_utc=now,
        )
        db.flush()
        return "abuse_blocked"

    prior_claims = _find_prior_claims(db, store.id, candidates)
    if prior_claims:
        return _mark_abuse_blocked(prior_claims)

    inserted = record_trial_claims_for_store(
        db,
        settings,
        store.id,
        email=owner_email,
        retailer_name=retailer_name,
        client_id=client_id,
        now_utc=now,
    )
    if inserted < len(candidates):
        # Guard against concurrent activation races on identical claim hashes.
        raced_claims = _find_prior_claims(db, store.id, candidates)
        if raced_claims:
            return _mark_abuse_blocked(raced_claims)

    sub.status = "trialing"
    sub.trial_started_at = now
    sub.trial_ends_at = now + timedelta(days=TRIAL_DURATION_DAYS)
    sub.updated_at = now
    db.add(sub)
    record_security_event(
        db,
        event_type="trial_activated",
        user_id=owner.id if owner is not None else None,
        store_id=store.id,
        details={
            "claim_types": [c_type for c_type, _ in candidates],
            "trial_ends_at": sub.trial_ends_at.isoformat(),
        },
        now_utc=now,
    )
    db.flush()
    return "activated"


def backfill_existing_trial_claims(db: Session, settings: Settings) -> int:
    """Idempotently populate trial_claims for all pre-existing non-pending stores."""
    subs = db.scalars(
        select(Subscription)
        .where(
            or_(
                Subscription.status.in_(("trialing", "active", "expired")),
                Subscription.trial_ends_at.is_not(None),
            )
        )
        .order_by(Subscription.id.asc())
    ).all()
    if not subs:
        return 0

    store_ids = [sub.store_id for sub in subs]
    stores = db.scalars(select(Store).where(Store.id.in_(store_ids))).all()
    stores_by_id = {s.id: s for s in stores}

    owner_ids = {s.owner_id for s in stores if s.owner_id is not None}
    owners = (
        db.scalars(select(User).where(User.id.in_(owner_ids))).all() if owner_ids else []
    )
    owners_by_id = {u.id: u for u in owners}

    pos_conns = db.scalars(
        select(PosConnection).where(PosConnection.store_id.in_(store_ids))
    ).all()
    pos_by_store_id = {conn.store_id: conn for conn in pos_conns}

    total_inserted = 0
    for sub in subs:
        store = stores_by_id.get(sub.store_id)
        if store is None:
            continue
        owner = owners_by_id.get(store.owner_id)
        owner_email = owner.identifier if owner is not None else None

        retailer_name: str | None = None
        client_id: str | None = None
        conn = pos_by_store_id.get(store.id)
        if conn is not None:
            retailer_name = (conn.retailer_name or "").strip() or None
            if (conn.encrypted_credentials or "").strip():
                try:
                    creds = decrypt_credentials(conn.encrypted_credentials, settings)
                    client_id = (creds.get("client_id") or "").strip() or None
                except Exception as exc:
                    logger.warning(
                        "Could not decrypt POS credentials during trial claim backfill for store_id=%s: %s",
                        store.id,
                        exc,
                    )

        total_inserted += record_trial_claims_for_store(
            db,
            settings,
            store.id,
            email=owner_email,
            retailer_name=retailer_name,
            client_id=client_id,
        )

    if total_inserted > 0:
        db.commit()
    return total_inserted
