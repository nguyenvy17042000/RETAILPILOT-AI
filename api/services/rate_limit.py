"""Thread-safe in-memory and PostgreSQL sliding-window rate limiter for API endpoints."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import ipaddress
import logging
import math
import threading
import time
from typing import Any

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from api.models import RateLimitBucket, utcnow

logger = logging.getLogger("retailpilot.rate_limit")


_TRUSTED_PROXY_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
)


def _is_trusted_proxy_peer(host: str) -> bool:
    clean = (host or "").strip().lower()
    if not clean:
        return False
    if clean in {"127.0.0.1", "::1", "localhost", "testclient"}:
        return True
    try:
        addr = ipaddress.ip_address(clean)
        return any(addr in net for net in _TRUSTED_PROXY_NETWORKS)
    except ValueError:
        return False


def extract_client_ip(request: Request) -> str:
    """Resolve client IP; only trust forwarded headers when arriving via a local/private reverse proxy."""
    peer_host = str(request.client.host).strip() if (request.client and request.client.host) else ""
    if _is_trusted_proxy_peer(peer_host):
        cf_ip = (request.headers.get("CF-Connecting-IP") or "").strip()
        if cf_ip:
            return cf_ip
        xff = (request.headers.get("X-Forwarded-For") or "").strip()
        if xff:
            first = xff.split(",", 1)[0].strip()
            if first:
                return first
        real_ip = (request.headers.get("X-Real-IP") or "").strip()
        if real_ip:
            return real_ip
    return peer_host or "unknown"


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    limit: int
    remaining: int
    reset_epoch: int
    retry_after: int = 0

    def to_headers(self, *, include_retry_after: bool = False) -> dict[str, str]:
        headers = {
            "X-RateLimit-Limit": str(max(0, int(self.limit))),
            "X-RateLimit-Remaining": str(max(0, int(self.remaining))),
            "X-RateLimit-Reset": str(max(0, int(self.reset_epoch))),
        }
        if include_retry_after or not self.allowed:
            headers["Retry-After"] = str(max(1, int(self.retry_after)))
        return headers


def _normalize_bucket_key(raw_key: str) -> str:
    clean = (raw_key or "").strip()
    if len(clean) <= 240:
        return clean
    return f"{clean[:170]}:{hashlib.sha256(clean.encode('utf-8')).hexdigest()}"


class SlidingWindowRateLimiter:
    """Bounded in-memory sliding-window rate limiter safe for multi-threaded FastAPI workers."""

    def __init__(self, *, max_keys: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._max_keys = max(256, int(max_keys))

    def _prune_locked(self, now: float, max_window: float) -> None:
        if len(self._buckets) < self._max_keys:
            return
        stale_cutoff = now - max_window
        stale_keys = [
            key
            for key, hits in self._buckets.items()
            if not hits or hits[-1] < stale_cutoff
        ]
        for key in stale_keys:
            self._buckets.pop(key, None)

    def is_limited(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Read-only sliding-window check; return (is_limited, retry_after_seconds) without hitting."""
        if limit <= 0 or window_seconds <= 0:
            return False, 0

        now = time.monotonic()
        cutoff = now - float(window_seconds)

        with self._lock:
            self._prune_locked(now, max(float(window_seconds), 900.0))
            hits = self._buckets.get(key)
            if hits is None:
                return False, 0
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if not hits:
                self._buckets.pop(key, None)
                return False, 0
            if len(hits) >= limit:
                retry_after = max(1, int(math.ceil(hits[0] + float(window_seconds) - now)))
                return True, retry_after
            return False, 0

    def check_and_hit_detailed(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        """Record a hit if under limit and return a full RateLimitDecision."""
        if limit <= 0 or window_seconds <= 0:
            return RateLimitDecision(
                allowed=True,
                limit=max(0, limit),
                remaining=max(0, limit),
                reset_epoch=int(math.ceil(time.time())),
                retry_after=0,
            )

        now = time.monotonic()
        wall_now = time.time()
        cutoff = now - float(window_seconds)

        with self._lock:
            self._prune_locked(now, max(float(window_seconds), 900.0))
            hits = self._buckets.get(key)
            if hits is None:
                hits = deque()
                self._buckets[key] = hits
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= limit:
                retry_after = max(1, int(math.ceil(hits[0] + float(window_seconds) - now)))
                reset_epoch = int(math.ceil(wall_now + float(retry_after)))
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_epoch=reset_epoch,
                    retry_after=retry_after,
                )
            hits.append(now)
            remaining = max(0, limit - len(hits))
            reset_epoch = int(
                math.ceil(wall_now + max(1.0, (hits[0] + float(window_seconds) - now)))
            )
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=remaining,
                reset_epoch=reset_epoch,
                retry_after=0,
            )

    def check_and_hit(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Record a hit if under limit; return (allowed, retry_after_seconds)."""
        dec = self.check_and_hit_detailed(
            key, limit=limit, window_seconds=window_seconds
        )
        return dec.allowed, dec.retry_after


class DatabaseRateLimiter:
    """Database-backed sliding-window approximation rate limiter with in-memory fallback."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        fallback: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._fallback = fallback or SlidingWindowRateLimiter()

    @staticmethod
    def _evaluate_window(
        row_window_seconds: int,
        row_window_start_ts: float,
        row_hit_count: int,
        row_prev_count: int,
        *,
        now_ts: float,
        limit: int,
        window_seconds: int,
    ) -> tuple[float, int, int, float, float, int]:
        w = float(window_seconds)
        current_window_start = math.floor(now_ts / w) * w
        if int(row_window_seconds) != int(window_seconds):
            window_start_ts = current_window_start
            hit_count = 0
            prev_count = 0
        else:
            elapsed = now_ts - float(row_window_start_ts)
            if elapsed < 0:
                window_start_ts = float(row_window_start_ts)
                hit_count = int(row_hit_count)
                prev_count = int(row_prev_count)
            elif elapsed >= 2.0 * w:
                window_start_ts = current_window_start
                prev_count = 0
                hit_count = 0
            elif elapsed >= w:
                window_start_ts = current_window_start
                prev_count = int(row_hit_count)
                hit_count = 0
            else:
                window_start_ts = float(row_window_start_ts)
                prev_count = int(row_prev_count)
                hit_count = int(row_hit_count)

        sub_elapsed = max(0.0, min(w, now_ts - window_start_ts))
        prev_weight = max(0.0, (w - sub_elapsed) / w)
        effective = float(hit_count) + float(prev_count) * prev_weight
        if prev_count > 0 and hit_count < limit:
            w_needed = max(
                0.0, (float(limit) - float(hit_count) - 0.001) / float(prev_count)
            )
            target_sub = w * (1.0 - w_needed)
            dt = max(1.0, target_sub - sub_elapsed)
        else:
            dt = max(1.0, w - sub_elapsed)
        retry_after = max(1, int(math.ceil(dt)))
        return (window_start_ts, hit_count, prev_count, prev_weight, effective, retry_after)

    def is_limited(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Read-only database sliding-window check; return (is_limited, retry_after_seconds)."""
        if limit <= 0 or window_seconds <= 0:
            return False, 0

        norm_key = _normalize_bucket_key(key)
        db: Session | None = None
        try:
            db = self._session_factory()
            row = db.scalar(
                select(RateLimitBucket).where(RateLimitBucket.bucket_key == norm_key)
            )
            if row is None:
                return False, 0
            _, _, _, _, effective, retry_after = self._evaluate_window(
                row.window_seconds,
                row.window_start_ts,
                row.hit_count,
                row.prev_count,
                now_ts=time.time(),
                limit=limit,
                window_seconds=window_seconds,
            )
            if effective >= float(limit):
                return True, retry_after
            return False, 0
        except Exception as exc:
            if db is not None:
                try:
                    db.rollback()
                except Exception:
                    pass
            logger.warning(
                "Database rate limit read failed, falling back to memory: %s", exc
            )
            return self._fallback.is_limited(
                key, limit=limit, window_seconds=window_seconds
            )
        finally:
            if db is not None:
                db.close()

    def check_and_hit_detailed(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> RateLimitDecision:
        """Atomically record a hit in the database if under limit and return RateLimitDecision."""
        if limit <= 0 or window_seconds <= 0:
            return RateLimitDecision(
                allowed=True,
                limit=max(0, limit),
                remaining=max(0, limit),
                reset_epoch=int(math.ceil(time.time())),
                retry_after=0,
            )

        norm_key = _normalize_bucket_key(key)
        now_ts = time.time()
        now_dt = utcnow()
        w = float(window_seconds)
        current_window_start = math.floor(now_ts / w) * w
        next_expires_at = now_dt + timedelta(seconds=int(window_seconds) * 2 + 60)

        db: Session | None = None
        try:
            db = self._session_factory()
            bind = db.get_bind()
            dialect_name = bind.dialect.name.lower() if bind is not None else ""
            is_pg = dialect_name.startswith("postgres")
            is_sqlite = dialect_name.startswith("sqlite")

            init_vals = {
                "bucket_key": norm_key,
                "window_seconds": int(window_seconds),
                "window_start_ts": current_window_start,
                "hit_count": 0,
                "prev_count": 0,
                "expires_at": next_expires_at,
                "updated_at": now_dt,
            }
            if is_pg:
                from sqlalchemy.dialects.postgresql import insert as pg_insert

                db.execute(
                    pg_insert(RateLimitBucket)
                    .values(**init_vals)
                    .on_conflict_do_nothing(index_elements=["bucket_key"])
                )
            elif is_sqlite:
                from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                db.execute(
                    sqlite_insert(RateLimitBucket)
                    .values(**init_vals)
                    .on_conflict_do_nothing(index_elements=["bucket_key"])
                )
            else:
                if db.get(RateLimitBucket, norm_key) is None:
                    try:
                        with db.begin_nested():
                            db.add(RateLimitBucket(**init_vals))
                            db.flush()
                    except IntegrityError:
                        pass

            stmt = select(RateLimitBucket).where(RateLimitBucket.bucket_key == norm_key)
            if is_pg:
                stmt = stmt.with_for_update()
            row = db.scalar(stmt)
            if row is None:
                db.rollback()
                raise RuntimeError(f"Rate limit bucket missing after upsert: {norm_key}")

            (
                window_start_ts,
                hit_count,
                prev_count,
                prev_weight,
                effective,
                retry_after,
            ) = self._evaluate_window(
                row.window_seconds,
                row.window_start_ts,
                row.hit_count,
                row.prev_count,
                now_ts=now_ts,
                limit=limit,
                window_seconds=window_seconds,
            )

            if effective >= float(limit):
                if (
                    row.window_seconds != int(window_seconds)
                    or row.window_start_ts != window_start_ts
                    or row.hit_count != hit_count
                    or row.prev_count != prev_count
                ):
                    row.window_seconds = int(window_seconds)
                    row.window_start_ts = window_start_ts
                    row.hit_count = hit_count
                    row.prev_count = prev_count
                    row.expires_at = next_expires_at
                    row.updated_at = now_dt
                db.commit()
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    reset_epoch=int(math.ceil(now_ts + retry_after)),
                    retry_after=retry_after,
                )

            hit_count += 1
            row.window_seconds = int(window_seconds)
            row.window_start_ts = window_start_ts
            row.hit_count = hit_count
            row.prev_count = prev_count
            row.expires_at = next_expires_at
            row.updated_at = now_dt
            db.commit()

            new_effective = float(hit_count) + float(prev_count) * prev_weight
            remaining = max(0, int(math.floor(float(limit) - new_effective)))
            reset_epoch = int(math.ceil(window_start_ts + w))
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=remaining,
                reset_epoch=reset_epoch,
                retry_after=0,
            )
        except Exception as exc:
            if db is not None:
                try:
                    db.rollback()
                except Exception:
                    pass
            logger.warning(
                "Database rate limit check failed, falling back to memory: %s", exc
            )
            return self._fallback.check_and_hit_detailed(
                key, limit=limit, window_seconds=window_seconds
            )
        finally:
            if db is not None:
                db.close()

    def check_and_hit(
        self,
        key: str,
        *,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int]:
        """Record a hit if under limit; return (allowed, retry_after_seconds)."""
        dec = self.check_and_hit_detailed(
            key, limit=limit, window_seconds=window_seconds
        )
        return dec.allowed, dec.retry_after


def create_rate_limiter(
    settings: Any,
    session_factory: sessionmaker[Session] | None,
) -> DatabaseRateLimiter | SlidingWindowRateLimiter:
    """Create the configured rate limiter backend (auto, db, or memory)."""
    backend = (getattr(settings, "rate_limit_backend", "auto") or "auto").strip().lower()
    if backend == "memory" or session_factory is None:
        return SlidingWindowRateLimiter()
    if backend == "db":
        return DatabaseRateLimiter(session_factory)
    if bool(getattr(settings, "is_postgres", False)):
        return DatabaseRateLimiter(session_factory)
    return SlidingWindowRateLimiter()


def record_rate_limit_headers(request: Request, decision: RateLimitDecision) -> None:
    """Record the tightest rate-limit headers for the current request on request.state."""
    tightness = (int(decision.remaining), int(decision.limit))
    existing_tightness = getattr(request.state, "_rate_limit_tightness", None)
    if existing_tightness is None or tightness <= existing_tightness:
        request.state._rate_limit_tightness = tightness
        request.state.rate_limit_headers = decision.to_headers(include_retry_after=False)


def _resolve_active_limiter(
    request: Request,
) -> DatabaseRateLimiter | SlidingWindowRateLimiter | None:
    settings = getattr(request.app.state, "settings", None)
    if settings is not None and not getattr(settings, "auth_rate_limit_enabled", True):
        return None
    limiter: DatabaseRateLimiter | SlidingWindowRateLimiter | None = getattr(
        request.app.state, "auth_rate_limiter", None
    )
    if limiter is None:
        session_factory = getattr(request.app.state, "session_factory", None)
        limiter = create_rate_limiter(settings, session_factory)
        request.app.state.auth_rate_limiter = limiter
    return limiter


def check_rate_limit(
    request: Request,
    *,
    bucket: str,
    subject: str,
    limit: int,
    window_seconds: int = 60,
) -> RateLimitDecision:
    """Check and record a rate-limit hit, recording response headers on request.state."""
    limiter = _resolve_active_limiter(request)
    if limiter is None:
        return RateLimitDecision(
            allowed=True,
            limit=max(0, limit),
            remaining=max(0, limit),
            reset_epoch=int(math.ceil(time.time() + max(1, window_seconds))),
            retry_after=0,
        )
    if hasattr(limiter, "check_and_hit_detailed"):
        decision = limiter.check_and_hit_detailed(
            f"{bucket}:{subject}",
            limit=limit,
            window_seconds=window_seconds,
        )
    else:
        allowed, retry_after = limiter.check_and_hit(
            f"{bucket}:{subject}",
            limit=limit,
            window_seconds=window_seconds,
        )
        decision = RateLimitDecision(
            allowed=allowed,
            limit=max(0, limit),
            remaining=max(0, limit - 1) if allowed else 0,
            reset_epoch=int(
                math.ceil(
                    time.time()
                    + (retry_after if not allowed else max(1, window_seconds))
                )
            ),
            retry_after=retry_after,
        )
    record_rate_limit_headers(request, decision)
    return decision


def is_rate_limit_exceeded(
    request: Request,
    *,
    bucket: str,
    subject: str,
    limit: int,
    window_seconds: int = 60,
) -> tuple[bool, int]:
    """Read-only rate-limit check respecting app settings; return (limited, retry_after_seconds)."""
    limiter = _resolve_active_limiter(request)
    if limiter is None:
        return False, 0
    return limiter.is_limited(
        f"{bucket}:{subject}",
        limit=limit,
        window_seconds=window_seconds,
    )


def enforce_rate_limit(
    request: Request,
    *,
    bucket: str,
    subject: str,
    limit: int,
    window_seconds: int = 60,
    detail: str = "Bạn thao tác quá nhiều lần. Vui lòng thử lại sau ít phút.",
) -> RateLimitDecision | None:
    """Enforce a per-app sliding-window rate limit, raising HTTP 429 with Retry-After when exceeded."""
    if _resolve_active_limiter(request) is None:
        return None

    decision = check_rate_limit(
        request,
        bucket=bucket,
        subject=subject,
        limit=limit,
        window_seconds=window_seconds,
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers=decision.to_headers(include_retry_after=True),
        )
    return decision


def purge_expired_rate_limit_buckets(
    db: Session,
    *,
    now_utc: datetime | None = None,
) -> int:
    """Delete expired rate-limit bucket rows and return deleted row count."""
    cutoff = now_utc or utcnow()
    result = db.execute(
        delete(RateLimitBucket).where(RateLimitBucket.expires_at < cutoff)
    )
    db.commit()
    return int(result.rowcount or 0)
