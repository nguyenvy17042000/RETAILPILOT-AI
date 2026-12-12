"""Isolated read-only public sandbox store (7.5-month grocery dataset) & zero-LLM curated Copilot replies."""
from __future__ import annotations

from datetime import timedelta
import secrets
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import hash_password
from api.config import Settings
from api.models import AnalysisSnapshot, DatasetUpload, Store, Subscription, User, utcnow
from api.services.engine_adapter import scale_horizon_items

PUBLIC_SANDBOX_IDENTIFIER = "sandbox@demo.retailpilot.local"
PUBLIC_SANDBOX_ROLE = "demo_guest"
PUBLIC_SANDBOX_STORE_NAME = "Tạp hóa Minh Tâm"


def is_public_sandbox_user(user: User | None) -> bool:
    """Return True when the given User is the isolated read-only public sandbox account."""
    if user is None:
        return False
    role = (getattr(user, "role", "") or "").strip().lower()
    ident = (getattr(user, "identifier", "") or "").strip().lower()
    return role == PUBLIC_SANDBOX_ROLE or ident == PUBLIC_SANDBOX_IDENTIFIER


def is_public_sandbox_payload(payload: dict[str, Any] | None) -> bool:
    """Return True when a decoded JWT payload belongs to a read-only public sandbox session."""
    return isinstance(payload, dict) and bool(payload.get("sbx"))


def ensure_public_sandbox_workspace(
    db: Session,
    settings: Settings,
) -> tuple[User, Store, Subscription]:
    """Idempotently provision and return the single shared read-only sandbox (User, Store, Subscription).

    Uses the built-in 7.5-month grocery demo dataset, contains zero personal customer data,
    and never creates per-visitor database rows.
    """
    user = db.scalar(select(User).where(User.identifier == PUBLIC_SANDBOX_IDENTIFIER))
    if user is None:
        now = utcnow()
        try:
            user = User(
                identifier=PUBLIC_SANDBOX_IDENTIFIER,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                full_name="Khách xem thử",
                role=PUBLIC_SANDBOX_ROLE,
                store_id=None,
                is_active=True,
                email_verified=True,
                email_verified_at=now,
                created_at=now,
            )
            db.add(user)
            db.flush()
        except IntegrityError:
            db.rollback()
            user = db.scalar(select(User).where(User.identifier == PUBLIC_SANDBOX_IDENTIFIER))
            if user is None:
                raise

    if (user.role or "").strip().lower() != PUBLIC_SANDBOX_ROLE or not user.is_active:
        user.role = PUBLIC_SANDBOX_ROLE
        user.is_active = True
        user.email_verified = True
        db.add(user)
        db.flush()

    store = db.scalar(select(Store).where(Store.owner_id == user.id).order_by(Store.id.asc()))
    if store is None:
        now = utcnow()
        store = Store(
            owner_id=user.id,
            name=PUBLIC_SANDBOX_STORE_NAME,
            business_type="grocery",
            pos_source="kiotviet",
            default_budget_vnd=6_000_000,
            default_horizon_days=7,
            active_upload_id=None,
            dataset_version=1,
            is_demo_mode=True,
            created_at=now,
        )
        db.add(store)
        db.flush()

    if user.store_id != store.id:
        user.store_id = store.id
        db.add(user)
        db.flush()

    if not store.is_demo_mode or store.name != PUBLIC_SANDBOX_STORE_NAME:
        store.is_demo_mode = True
        store.name = PUBLIC_SANDBOX_STORE_NAME
        db.add(store)
        db.flush()

    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    now = utcnow()
    if sub is None:
        sub = Subscription(
            store_id=store.id,
            plan_code="trial",
            status="trialing",
            trial_started_at=now,
            trial_ends_at=now + timedelta(days=3650),
            activation_deadline_at=now + timedelta(days=3650),
        )
        db.add(sub)
        db.flush()
    elif sub.status != "trialing" or (sub.trial_ends_at and sub.trial_ends_at < now + timedelta(days=30)):
        sub.status = "trialing"
        sub.trial_ends_at = now + timedelta(days=3650)
        sub.activation_deadline_at = now + timedelta(days=3650)
        db.add(sub)
        db.flush()

    db.commit()

    # Check whether the 7.5-month demo upload & snapshot are already ready
    has_ready_demo = False
    if store.active_upload_id is not None:
        upload = db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
                DatasetUpload.is_demo.is_(True),
                DatasetUpload.status == "ready",
            )
        )
        if upload is not None:
            snap = db.scalar(
                select(AnalysisSnapshot).where(
                    AnalysisSnapshot.store_id == store.id,
                    AnalysisSnapshot.upload_id == upload.id,
                )
            )
            has_ready_demo = snap is not None

    if not has_ready_demo:
        from api.services.pos_scheduler import activate_store_demo_dataset

        activate_store_demo_dataset(db=db, settings=settings, store=store)
        db.refresh(store)

    db.refresh(user)
    db.refresh(sub)
    return user, store, sub


def _fmt_vnd(amount: float) -> str:
    return f"{round(amount):,}đ".replace(",", ".")


def _fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.1f}".replace(".", ",")


def build_public_sandbox_copilot_reply(
    db: Session,
    store: Store,
    *,
    question: str,
    horizon_days: int = 7,
    budget_vnd: float = 6_000_000,
) -> dict[str, Any]:
    """Generate a deterministic, data-grounded Copilot answer for the public sandbox with ZERO LLM calls and ZERO DB writes."""
    q_norm = (question or "").strip().lower()
    horizon = horizon_days if horizon_days in (7, 14, 30) else 7
    effective_budget = float(budget_vnd if budget_vnd and budget_vnd > 0 else (store.default_budget_vnd or 6_000_000))

    snap = (
        db.scalar(
            select(AnalysisSnapshot).where(
                AnalysisSnapshot.store_id == store.id,
                AnalysisSnapshot.upload_id == store.active_upload_id,
            )
        )
        if store.active_upload_id is not None
        else None
    )
    upload = (
        db.scalar(select(DatasetUpload).where(DatasetUpload.id == store.active_upload_id))
        if store.active_upload_id is not None
        else None
    )

    if snap is None or upload is None:
        return {
            "answer": (
                "Cửa hàng mẫu đang khởi tạo dữ liệu 7,5 tháng. Bạn vui lòng tải lại trang sau vài giây."
            ),
            "mode": "sandbox_cached",
            "matched_topic": "fallback",
            "suggested_questions": [
                "Mặt hàng nào sắp hết hàng?",
                "Nếu tuần này có 4 triệu thì nhập gì?",
                "Hàng nào đang tồn nhiều cần xả?",
                "Tại sao doanh thu tuần này dự kiến thay đổi?",
            ],
        }

    from api.routers.dashboard import _build_snapshot_dict

    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta_by_sku = scale_horizon_items(
        snapshot_dict,
        horizon_days=horizon,
        risk_level="expected",
        sku_overrides={},
    )

    rows = [meta_by_sku[it.sku] for it in items if it.sku in meta_by_sku]
    low_rows = sorted(
        [r for r in rows if float(r.get("days_of_cover", 999)) < horizon and float(r.get("scaled_demand", 0)) > 0],
        key=lambda x: float(x.get("days_of_cover", 999)),
    )
    overstock_rows = sorted(
        [r for r in rows if float(r.get("days_of_cover", 0)) >= 30 and float(r.get("opening_stock", 0)) > 0],
        key=lambda x: float(x.get("capital_vnd", 0)),
        reverse=True,
    )

    # Topic 1: Budget / capital split ("4 triệu", "ngân sách", "nhập gì", "vốn") — exclude "đọng vốn" (overstock)
    if (
        "đọng vốn" not in q_norm
        and "tồn nhiều" not in q_norm
        and "bán chậm" not in q_norm
        and any(kw in q_norm for kw in ("triệu", "ngân sách", "vốn", "nhập gì", "chia vốn", "ưu tiên nhập"))
    ):
        target_budget = (
            4_000_000.0
            if "4 triệu" in q_norm
            else (
                3_000_000.0
                if "3 triệu" in q_norm
                else (5_000_000.0 if "5 triệu" in q_norm else effective_budget)
            )
        )
        from api.routers.orders import _compute_order_plan
        from api.schemas import OrderOptimizeRequest

        computed = _compute_order_plan(
            db,
            store,
            OrderOptimizeRequest(
                horizon_days=horizon,
                preset_mode="custom",
                budget_vnd=target_budget,
            ),
        )
        opt_resp = computed.response
        chosen = [it for it in opt_resp.items if it.order_qty > 0]
        total_spent = float(getattr(opt_resp, "total_cost_vnd", 0.0) or 0.0)
        lines = [
            f"Với số vốn **{_fmt_vnd(target_budget)}** cho **{horizon} ngày tới** trên cửa hàng mẫu, hệ thống ưu tiên nhập **{len(chosen)} mặt hàng** (tổng chi **{_fmt_vnd(total_spent)}**, còn dư **{_fmt_vnd(max(0.0, target_budget - total_spent))}**):",
            "",
        ]
        for idx, it in enumerate(chosen[:5], start=1):
            lines.append(
                f"{idx}. **{it.product_name}** — nhập **{_fmt_num(it.order_qty)} {it.unit}** ({_fmt_vnd(it.subtotal_vnd)}) · tồn hiện tại đủ bán {_fmt_num(it.days_of_cover)} ngày."
            )
        lines.append("")
        lines.append(
            "Bạn có thể chuyển sang tab **Nhập hàng** để tự thay đổi mức vốn (`3 triệu / 5 triệu / 10 triệu`) và bấm **So sánh với phương án khác** ngay trong chế độ xem thử này."
        )
        return {
            "answer": "\n".join(lines),
            "mode": "sandbox_cached",
            "matched_topic": "budget_plan",
            "suggested_questions": [
                "Mặt hàng nào sắp hết hàng?",
                "Hàng nào đang tồn nhiều cần xả?",
                "Tại sao doanh thu tuần này dự kiến thay đổi?",
            ],
        }

    # Topic 2: Low stock / weekend prep
    if any(kw in q_norm for kw in ("sắp hết", "hết hàng", "cuối tuần", "chuẩn bị", "nhập gấp", "thiếu hàng")):
        lines = [
            f"Trên cửa hàng mẫu hiện có **{len(low_rows)} mặt hàng sắp hết** (dự kiến không đủ bán cho {horizon} ngày tới):",
            "",
        ]
        for idx, r in enumerate(low_rows[:5], start=1):
            lines.append(
                f"{idx}. **{r['product_name']}** — còn **{_fmt_num(float(r['opening_stock']))} {r['unit']}**, dự kiến đủ bán **{_fmt_num(float(r['days_of_cover']))} ngày** (nhu cầu {horizon} ngày: {_fmt_num(float(r['scaled_demand']))} {r['unit']})."
            )
        lines.append("")
        lines.append(
            "Gợi ý: Chuyển sang tab **Nhập hàng** để xem số lượng nhập tối ưu theo số vốn bạn có, hoặc mở tab **Hàng hóa** để kiểm tra chi tiết từng mặt hàng."
        )
        return {
            "answer": "\n".join(lines),
            "mode": "sandbox_cached",
            "matched_topic": "low_stock",
            "suggested_questions": [
                "Nếu tuần này có 4 triệu thì nhập gì?",
                "Hàng nào đang tồn nhiều cần xả?",
                "Tại sao doanh thu tuần này dự kiến thay đổi?",
            ],
        }

    # Topic 3: Overstock / clearance
    if any(kw in q_norm for kw in ("tồn nhiều", "tồn lâu", "xả hàng", "đọng vốn", "bán chậm", "giảm giá")):
        total_over_cap = sum(float(r.get("capital_vnd", 0)) for r in overstock_rows)
        lines = [
            f"Cửa hàng mẫu đang có **{len(overstock_rows)} mặt hàng tồn nhiều** với tổng vốn đọng khoảng **{_fmt_vnd(total_over_cap)}**:",
            "",
        ]
        for idx, r in enumerate(overstock_rows[:4], start=1):
            lines.append(
                f"{idx}. **{r['product_name']}** — tồn **{_fmt_num(float(r['opening_stock']))} {r['unit']}** (đủ bán ~{_fmt_num(float(r['days_of_cover']))} ngày, đọng **{_fmt_vnd(float(r['capital_vnd']))}**)."
            )
        lines.append("")
        lines.append(
            "Gợi ý: Tạm dừng nhập thêm các mặt hàng trên. Vào tab **Hàng hóa → Tồn nhiều → Xử lý hàng tồn** để dùng công cụ **Tính giá xả hàng** kiểm tra mức giảm an toàn không bị lỗ."
        )
        return {
            "answer": "\n".join(lines),
            "mode": "sandbox_cached",
            "matched_topic": "overstock",
            "suggested_questions": [
                "Mặt hàng nào sắp hết hàng?",
                "Nếu tuần này có 4 triệu thì nhập gì?",
                "Tại sao doanh thu tuần này dự kiến thay đổi?",
            ],
        }

    # Topic 4: Revenue forecast explanation
    if any(kw in q_norm for kw in ("doanh thu", "dự báo", "thay đổi", "xu hướng", "tăng", "giảm", "bán được")):
        total_rev = sum(float(r.get("scaled_demand", 0)) * float(r.get("ref_price", 0)) for r in rows)
        stock_only_rev = sum(
            min(
                float(r.get("scaled_demand", 0)),
                max(0.0, float(r.get("opening_stock", 0)) + float(r.get("incoming_stock", 0))),
            )
            * float(r.get("ref_price", 0))
            for r in rows
        )
        top_rev = sorted(
            rows,
            key=lambda x: float(x.get("scaled_demand", 0)) * float(x.get("ref_price", 0)),
            reverse=True,
        )[:3]
        lines = [
            f"Dự báo doanh thu **{horizon} ngày tới** của cửa hàng mẫu đạt khoảng **{_fmt_vnd(total_rev)}** (dựa trên lịch sử bán hàng 7,5 tháng):",
            "",
            f"- **Nếu không nhập thêm hàng** (chỉ bán tồn hiện tại): doanh thu tối đa chỉ đạt khoảng **{_fmt_vnd(stock_only_rev)}**, có nguy cơ hụt **{_fmt_vnd(max(0.0, total_rev - stock_only_rev))}** do {len(low_rows)} mặt hàng chủ lực sắp hết.",
            "- **3 nhóm hàng đóng góp doanh thu dự kiến lớn nhất:**",
        ]
        for r in top_rev:
            est = float(r.get("scaled_demand", 0)) * float(r.get("ref_price", 0))
            lines.append(
                f"  - **{r['product_name']}**: dự kiến bán {_fmt_num(float(r['scaled_demand']))} {r['unit']} (~{_fmt_vnd(est)})."
            )
        lines.append("")
        lines.append(
            "Bấm **Xem cách tính** trên màn hình **Dự báo** để xem chi tiết độ tin cậy mô hình và phạm vi dữ liệu."
        )
        return {
            "answer": "\n".join(lines),
            "mode": "sandbox_cached",
            "matched_topic": "revenue_forecast",
            "suggested_questions": [
                "Mặt hàng nào sắp hết hàng?",
                "Nếu tuần này có 4 triệu thì nhập gì?",
                "Hàng nào đang tồn nhiều cần xả?",
            ],
        }

    # Fallback: Polite read-only sandbox reply (ZERO LLM call!)
    return {
        "answer": (
            "Bạn đang ở **chế độ xem thử cửa hàng mẫu** (không cần đăng ký), nên Trợ lý AI hiện trả lời nhanh theo 4 câu hỏi phổ biến nhất từ bộ dữ liệu tạp hóa 7,5 tháng.\n\n"
            "Bạn hãy bấm thử một câu gợi ý bên dưới (về **hàng sắp hết**, **chia vốn 4 triệu**, **hàng tồn nhiều**, hoặc **xu hướng doanh thu**). "
            "Khi tạo tài khoản dùng thử **miễn phí 14 ngày**, bạn có thể hỏi tự do mọi câu hỏi và lưu quy tắc nhập hàng riêng cho cửa hàng của mình."
        ),
        "mode": "sandbox_cached",
        "matched_topic": "sandbox_guidance",
        "suggested_questions": [
            "Mặt hàng nào sắp hết hàng?",
            "Nếu tuần này có 4 triệu thì nhập gì?",
            "Hàng nào đang tồn nhiều cần xả?",
            "Tại sao doanh thu tuần này dự kiến thay đổi?",
        ],
    }
