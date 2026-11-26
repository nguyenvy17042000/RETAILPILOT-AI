"""Feature flag catalog seeding and per-store/per-plan runtime evaluation."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import effective_subscription_status
from api.models import FeatureFlag, Subscription, utcnow

DEFAULT_FEATURE_FLAGS: tuple[dict[str, Any], ...] = (
    {
        "flag_key": "ai_cloud_copilot",
        "name": "Trợ lý AI đám mây (LLM)",
        "description": "Cho phép Trợ lý AI sử dụng mô hình LLM đám mây (khi tắt sẽ hạ êm về chế độ phân tích nội bộ).",
        "is_enabled": True,
        "rollout_mode": "all",
        "allowed_plans_json": [],
        "allowed_store_ids_json": [],
        "blocked_store_ids_json": [],
        "updated_by": "system",
    },
    {
        "flag_key": "morning_digest",
        "name": "Bản tin nhập hàng buổi sáng",
        "description": "Bật hoặc tắt gửi email bản tin cảnh báo tồn kho buổi sáng tự động và gửi thử nghiệm.",
        "is_enabled": True,
        "rollout_mode": "all",
        "allowed_plans_json": [],
        "allowed_store_ids_json": [],
        "blocked_store_ids_json": [],
        "updated_by": "system",
    },
    {
        "flag_key": "kiotviet_po_push",
        "name": "Đẩy phiếu nhập tạm lên KiotViet",
        "description": "Cho phép chủ cửa hàng đẩy phiếu nhập tạm (PO) từ RetailPilot lên KiotViet.",
        "is_enabled": True,
        "rollout_mode": "all",
        "allowed_plans_json": [],
        "allowed_store_ids_json": [],
        "blocked_store_ids_json": [],
        "updated_by": "system",
    },
    {
        "flag_key": "self_serve_refunds",
        "name": "Khách hàng tự gửi yêu cầu hoàn tiền",
        "description": "Cho phép cửa hàng gửi yêu cầu hoàn tiền trực tiếp trong trang Tài khoản & Gói dịch vụ.",
        "is_enabled": True,
        "rollout_mode": "all",
        "allowed_plans_json": [],
        "allowed_store_ids_json": [],
        "blocked_store_ids_json": [],
        "updated_by": "system",
    },
    {
        "flag_key": "support_tickets",
        "name": "Gửi yêu cầu hỗ trợ trong ứng dụng",
        "description": "Cho phép cửa hàng tạo mới và trao đổi trên phiếu hỗ trợ khách hàng ngay trong ứng dụng.",
        "is_enabled": True,
        "rollout_mode": "all",
        "allowed_plans_json": [],
        "allowed_store_ids_json": [],
        "blocked_store_ids_json": [],
        "updated_by": "system",
    },
)


def _to_int_set(raw: Any) -> set[int]:
    out: set[int] = set()
    if not isinstance(raw, (list, tuple, set)):
        return out
    for item in raw:
        try:
            out.add(int(item))
        except (TypeError, ValueError):
            continue
    return out


def _evaluate_flag_row(
    flag: FeatureFlag,
    *,
    store_id: int | None = None,
    plan_code: str | None = None,
) -> bool:
    if not bool(flag.is_enabled):
        return False
    mode = (flag.rollout_mode or "all").strip().lower()
    if mode == "off":
        return False

    if store_id is not None:
        sid = int(store_id)
        if sid in _to_int_set(flag.blocked_store_ids_json):
            return False
        if sid in _to_int_set(flag.allowed_store_ids_json):
            return True

    if mode == "all":
        return True
    if mode == "plans":
        clean_plan = (plan_code or "").strip().lower()
        allowed_plans = {
            str(p).strip().lower()
            for p in (flag.allowed_plans_json or [])
            if str(p).strip()
        }
        return bool(clean_plan and clean_plan in allowed_plans)
    if mode == "stores":
        return False
    return False


def seed_default_feature_flags(db: Session) -> int:
    """Idempotently seed default FeatureFlag rows without overwriting existing admin edits."""
    now = utcnow()
    changed = 0
    for spec in DEFAULT_FEATURE_FLAGS:
        flag_key = str(spec["flag_key"])
        existing = db.scalar(
            select(FeatureFlag).where(FeatureFlag.flag_key == flag_key)
        )
        if existing is None:
            try:
                with db.begin_nested():
                    db.add(
                        FeatureFlag(
                            flag_key=flag_key,
                            name=str(spec["name"]),
                            description=str(spec.get("description") or ""),
                            is_enabled=bool(spec.get("is_enabled", True)),
                            rollout_mode=str(spec.get("rollout_mode", "all")),
                            allowed_plans_json=list(spec.get("allowed_plans_json") or []),
                            allowed_store_ids_json=list(spec.get("allowed_store_ids_json") or []),
                            blocked_store_ids_json=list(spec.get("blocked_store_ids_json") or []),
                            updated_by=str(spec.get("updated_by") or "system"),
                            updated_at=now,
                        )
                    )
                    db.flush()
                changed += 1
            except IntegrityError:
                # Concurrent worker already inserted this flag_key
                pass

    if changed > 0:
        db.commit()
    return changed


def resolve_effective_plan_code(sub: Subscription | None) -> str:
    """Return active/trialing plan_code or 'expired' when subscription is missing or lapsed."""
    if sub is not None and effective_subscription_status(sub) in {"trialing", "active"}:
        return (sub.plan_code or "trial").strip().lower()
    return "expired"


def is_feature_enabled(
    db: Session | None,
    flag_key: str,
    *,
    store_id: int | None = None,
    plan_code: str | None = None,
) -> bool:
    """Evaluate whether a feature flag is enabled for the given store and effective plan."""
    if db is None:
        return True
    clean_key = (flag_key or "").strip()
    if not clean_key:
        return True
    flag = db.scalar(select(FeatureFlag).where(FeatureFlag.flag_key == clean_key))
    if flag is None:
        return True
    return _evaluate_flag_row(flag, store_id=store_id, plan_code=plan_code)


def evaluate_flags_for_store(
    db: Session,
    *,
    store_id: int | None = None,
    plan_code: str | None = None,
) -> dict[str, bool]:
    """Evaluate all default and persisted feature flags for a store/plan context."""
    flags_by_key: dict[str, bool] = {
        str(spec["flag_key"]): bool(spec.get("is_enabled", True))
        and str(spec.get("rollout_mode", "all")) != "off"
        for spec in DEFAULT_FEATURE_FLAGS
    }
    rows = db.scalars(
        select(FeatureFlag).order_by(FeatureFlag.flag_key.asc())
    ).all()
    for row in rows:
        flags_by_key[row.flag_key] = _evaluate_flag_row(
            row, store_id=store_id, plan_code=plan_code
        )
    return flags_by_key
