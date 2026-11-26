"""Human-in-the-Loop (HITL) action proposals service and atomic idempotent executors for Copilot v3."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import math
import re
from typing import Any
import unicodedata
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from api.auth import as_utc
from api.config import get_settings
from api.models import (
    CopilotActionProposal,
    PosConnection,
    Store,
    StoreMemory,
    StoreSkuOverride,
    User,
    utcnow,
)
from api.routers.dashboard import _build_snapshot_dict, _load_active_snapshot_context
from api.schemas import (
    CopilotActionConfirmResponse,
    CopilotActionProposalOut,
    OrderCreateRequest,
)
from api.services import pos_scheduler
from api.services.copilot_security import normalize_role
from api.services.engine_adapter import DEFAULT_SUPPLIER_LABEL, VALID_HORIZONS, scale_horizon_items
from api.services.pos_scheduler import PosSyncExecutionError, execute_store_pos_sync
from api.services.pos_sync_progress import PosSyncAlreadyRunningError
from src.optimizer import ScenarioParams, SkuInputItem, solve_ortools_mip

_DEFAULT_EXEC_POS_SYNC = execute_store_pos_sync

ORDER_DRAFT_TTL = timedelta(hours=24)
CONFIRM_PO_TTL = timedelta(minutes=30)
SKU_OVERRIDE_TTL = timedelta(hours=24)
POS_SYNC_TTL = timedelta(minutes=30)
STORE_MEMORY_TTL = timedelta(hours=24)

MAX_ACTIVE_STORE_MEMORIES = 30
MAX_STORE_MEMORY_LENGTH = 500
VALID_STORE_MEMORY_CATEGORIES = frozenset(
    {"purchasing_rule", "supplier_pref", "budget_pref", "store_note"}
)
_MEMORY_CATEGORY_LABELS: dict[str, str] = {
    "purchasing_rule": "Quy tắc nhập hàng",
    "supplier_pref": "Ưu tiên nhà cung cấp",
    "budget_pref": "Ngân sách & vốn",
    "store_note": "Ghi chú cửa hàng",
}
_SKU_OVERRIDE_FIELD_LABELS: dict[str, str] = {
    "supplier_name": "Nhà cung cấp",
    "purchase_unit_cost": "Giá nhập",
    "pack_size": "Quy cách kiện",
    "minimum_order_qty": "Số lượng đặt tối thiểu",
}

CONFIRM_PO_SAFETY_NOTE = "Chỉ chốt lưu đơn trên RetailPilot AI — chưa tự đẩy phiếu nhập sang KiotViet."
FINGERPRINT_COST_TOL = 1e-4


def _fold_vi(text: str) -> str:
    """Normalize Vietnamese text into lowercase ASCII-folded searchable form."""
    s = str(text or "").strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFKD", s)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip()


def _fmt_vnd(amount: float | int) -> str:
    n = int(round(float(amount or 0)))
    sign = "-" if n < 0 else ""
    return f"{sign}{abs(n):,}".replace(",", ".") + "đ"


def _normalize_supplier(raw_supplier: Any) -> str:
    return str(raw_supplier or DEFAULT_SUPPLIER_LABEL).strip() or DEFAULT_SUPPLIER_LABEL


def _effective_status(row: CopilotActionProposal, ref_now: datetime) -> str:
    eff = str(row.status or "pending")
    exp_utc = as_utc(row.expires_at)
    if eff == "pending" and exp_utc is not None and exp_utc <= ref_now:
        return "expired"
    return eff


def serialize_action_proposal(
    row: CopilotActionProposal,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Serialize a CopilotActionProposal row into an action_proposal UI card data dict."""
    ref_now = as_utc(now) or utcnow()
    eff_status = _effective_status(row, ref_now)
    exp_utc = as_utc(row.expires_at)
    preview = dict(row.preview_json or {})
    result = dict(row.result_json or {})
    safety_note = preview.get("safety_note")
    if not safety_note and row.action_type == "confirm_purchase_order":
        safety_note = CONFIRM_PO_SAFETY_NOTE
    return {
        "proposal_uid": str(row.proposal_uid),
        "action_type": str(row.action_type),
        "title": str(row.title or ""),
        "summary": str(row.summary or ""),
        "status": eff_status,
        "expires_at": exp_utc.isoformat() if exp_utc is not None else None,
        "preview": preview,
        "result": result,
        "safety_note": str(safety_note) if safety_note else None,
    }


def _to_proposal_out(
    row: CopilotActionProposal,
    *,
    now: datetime | None = None,
) -> CopilotActionProposalOut:
    ref_now = as_utc(now) or utcnow()
    eff_status = _effective_status(row, ref_now)
    if eff_status not in {"pending", "processing", "confirmed", "cancelled", "expired", "failed"}:
        eff_status = "pending"
    return CopilotActionProposalOut(
        proposal_uid=str(row.proposal_uid),
        action_type=str(row.action_type),
        title=str(row.title or ""),
        summary=str(row.summary or ""),
        preview=dict(row.preview_json or {}),
        status=eff_status,  # type: ignore[arg-type]
        result=dict(row.result_json or {}),
        expires_at=as_utc(row.expires_at),
        confirmed_at=as_utc(row.confirmed_at),
        created_at=as_utc(row.created_at) or ref_now,
    )


def hydrate_action_proposal_cards(
    db: Session,
    store_id: int,
    cards: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Batch-hydrate persisted action_proposal cards with live DB status/result (including expiry)."""
    if not cards:
        return []

    uids: list[str] = []
    seen: set[str] = set()
    for card in cards:
        if not isinstance(card, dict) or card.get("card_type") != "action_proposal":
            continue
        data = card.get("data")
        if not isinstance(data, dict):
            continue
        uid = str(data.get("proposal_uid") or "").strip()
        if uid and uid not in seen:
            seen.add(uid)
            uids.append(uid)

    if not uids:
        return [dict(c) if isinstance(c, dict) else c for c in cards]

    ref_now = as_utc(now) or utcnow()
    rows = db.scalars(
        select(CopilotActionProposal).where(
            CopilotActionProposal.store_id == store_id,
            CopilotActionProposal.proposal_uid.in_(uids),
        )
    ).all()
    by_uid = {str(r.proposal_uid): r for r in rows}

    hydrated: list[dict[str, Any]] = []
    for card in cards:
        if not isinstance(card, dict):
            hydrated.append(card)
            continue
        card_copy = dict(card)
        if card_copy.get("card_type") == "action_proposal" and isinstance(card_copy.get("data"), dict):
            data_copy = dict(card_copy["data"])
            uid = str(data_copy.get("proposal_uid") or "").strip()
            row = by_uid.get(uid)
            if row is not None:
                live = serialize_action_proposal(row, now=ref_now)
                data_copy["status"] = live["status"]
                data_copy["result"] = live["result"]
                data_copy["expires_at"] = live["expires_at"]
                if live.get("safety_note") is not None:
                    data_copy["safety_note"] = live["safety_note"]
            card_copy["data"] = data_copy
        hydrated.append(card_copy)
    return hydrated


def _deny_staff_creator(action_label: str) -> tuple[bool, dict[str, Any], None]:
    return (
        False,
        {
            "error": f"Chỉ chủ cửa hàng mới có quyền {action_label}.",
            "denied": True,
        },
        None,
    )


def _resolve_sku_key(meta: dict[str, dict[str, Any]], raw_sku: Any) -> str | None:
    sku_clean = str(raw_sku or "").strip()
    if not sku_clean:
        return None
    if sku_clean in meta:
        return sku_clean
    target_fold = _fold_vi(sku_clean)
    matches = [k for k in meta.keys() if _fold_vi(k) == target_fold]
    if len(matches) == 1:
        return matches[0]
    return None


def _parse_positive_budget(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val <= 0:
        return None
    return int(round(val))


def _parse_horizon(raw: Any) -> int | None:
    val = _parse_positive_int(raw)
    return val if val in VALID_HORIZONS else None


def _parse_non_negative_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    try:
        fval = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fval) or fval < 0 or not fval.is_integer():
        return None
    return int(fval)


def _parse_positive_int(raw: Any) -> int | None:
    val = _parse_non_negative_int(raw)
    if val is None or val < 1:
        return None
    return val


def _parse_positive_float(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        fval = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fval) or fval <= 0:
        return None
    return fval


def _make_action_card(row: CopilotActionProposal, ref_now: datetime) -> dict[str, Any]:
    return {
        "card_type": "action_proposal",
        "data": serialize_action_proposal(row, now=ref_now),
    }


def _count_active_store_memories(db: Session, store_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(StoreMemory.id)).where(
                StoreMemory.store_id == store_id,
                StoreMemory.is_active.is_(True),
            )
        )
        or 0
    )


def create_order_draft_proposal(
    db: Session,
    store: Store,
    user: User,
    session_id: int | None,
    *,
    items: list[SkuInputItem],
    meta: dict[str, dict[str, Any]],
    horizon_days: int,
    budget_vnd: float | int,
    supplier_filter: str | None = None,
    item_overrides: list[dict[str, Any]] | dict[str, int] | None = None,
    override_mode: str = "merge",
    mask_cost_for_llm: bool = False,
    now: datetime | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any] | None]:
    """Solve MIP (optionally filtered by supplier) + apply SKU overrides and persist an apply_order_draft proposal."""
    if normalize_role(user.role) != "owner":
        return _deny_staff_creator("tạo đề xuất bản nháp đơn nhập hàng")

    h_days = _parse_horizon(horizon_days)
    if h_days is None:
        return False, {"error": "Khung ngày dự kiến chỉ hỗ trợ 7, 14 hoặc 30 ngày."}, None

    budget_int = _parse_positive_budget(budget_vnd)
    if budget_int is None:
        return False, {"error": "Mức vốn nhập hàng phải lớn hơn 0."}, None

    mode_norm = str(override_mode or "merge").strip().lower()
    if mode_norm not in {"merge", "only_listed"}:
        return (
            False,
            {"error": "Chế độ áp dụng danh sách mặt hàng chỉ hỗ trợ 'merge' hoặc 'only_listed'."},
            None,
        )

    if not items or not meta:
        return False, {"error": "Cửa hàng chưa có dữ liệu mặt hàng hợp lệ để lập bản nháp đơn nhập."}, None

    # Parse optional explicit item overrides
    parsed_overrides: dict[str, int] = {}
    unknown_skus: list[str] = []
    if item_overrides is not None:
        entries: list[tuple[Any, Any]] = []
        if isinstance(item_overrides, dict):
            entries = list(item_overrides.items())
        elif isinstance(item_overrides, list):
            for entry in item_overrides:
                if not isinstance(entry, dict):
                    return False, {"error": "Danh sách mặt hàng tùy chỉnh không đúng định dạng."}, None
                entries.append((entry.get("sku"), entry.get("qty")))
        else:
            return False, {"error": "Danh sách mặt hàng tùy chỉnh không đúng định dạng."}, None

        for raw_sku, raw_qty in entries:
            canonical = _resolve_sku_key(meta, raw_sku)
            if canonical is None:
                sku_lbl = str(raw_sku or "").strip() or "(trống)"
                if sku_lbl not in unknown_skus:
                    unknown_skus.append(sku_lbl)
                continue
            qty_val = _parse_non_negative_int(raw_qty)
            if qty_val is None:
                return (
                    False,
                    {"error": f"Số lượng của mặt hàng {canonical} phải là số nguyên không âm."},
                    None,
                )
            parsed_overrides[canonical] = qty_val

    if unknown_skus:
        return (
            False,
            {
                "error": f"Không tìm thấy mã hàng trong danh mục cửa hàng: {', '.join(unknown_skus)}.",
                "unknown_skus": unknown_skus,
            },
            None,
        )

    if mode_norm == "only_listed" and not parsed_overrides:
        return (
            False,
            {"error": "Chế độ 'only_listed' yêu cầu ít nhất một mặt hàng hợp lệ trong danh sách."},
            None,
        )

    # Supplier filter matching (folded exact match first, then substring match)
    supplier_clean = str(supplier_filter or "").strip() or None
    supplier_display: str | None = None
    matched_supplier_skus: set[str] | None = None
    if supplier_clean is not None:
        sup_fold = _fold_vi(supplier_clean)
        exact_skus = {
            sku for sku, m in meta.items() if _fold_vi(str(m.get("supplier") or "")) == sup_fold
        }
        if exact_skus:
            matched_supplier_skus = exact_skus
        else:
            matched_supplier_skus = {
                sku
                for sku, m in meta.items()
                if sup_fold and sup_fold in _fold_vi(str(m.get("supplier") or ""))
            }
        if not matched_supplier_skus:
            return (
                False,
                {
                    "error": f"Không tìm thấy mặt hàng nào thuộc nhà cung cấp '{supplier_clean}' trong danh mục cửa hàng."
                },
                None,
            )
        canonical_suppliers = sorted(
            {str(meta[s].get("supplier") or DEFAULT_SUPPLIER_LABEL).strip() for s in matched_supplier_skus}
        )
        supplier_display = ", ".join(canonical_suppliers)

    # Resolve full catalog quantities so /app/orders applies draft 1-to-1
    resolved_overrides: dict[str, int]
    if mode_norm == "only_listed":
        if matched_supplier_skus is not None:
            mismatched_skus = [
                sku
                for sku, qty in parsed_overrides.items()
                if qty > 0 and sku not in matched_supplier_skus
            ]
            if mismatched_skus:
                return (
                    False,
                    {
                        "error": (
                            f"Các mã hàng sau không thuộc nhà cung cấp '{supplier_display}': "
                            f"{', '.join(mismatched_skus)}."
                        ),
                        "mismatched_skus": mismatched_skus,
                    },
                    None,
                )
            resolved_overrides = {
                sku: (int(parsed_overrides.get(sku, 0)) if sku in matched_supplier_skus else 0)
                for sku in meta.keys()
            }
        else:
            resolved_overrides = {sku: int(parsed_overrides.get(sku, 0)) for sku in meta.keys()}
    else:
        solve_items = (
            [it for it in items if it.sku in matched_supplier_skus]
            if matched_supplier_skus is not None
            else list(items)
        )
        mip_res = solve_ortools_mip(
            solve_items,
            ScenarioParams(name=f"Bản nháp {h_days} ngày", budget=float(budget_int)),
            time_limit_ms=1500,
        )
        mip_buy_map: dict[str, int] = {}
        if mip_res.valid and not mip_res.plan_df.empty:
            for row in mip_res.plan_df.to_dict(orient="records"):
                mip_buy_map[str(row["sku"])] = max(0, int(row.get("buy_qty") or 0))

        resolved_overrides = {}
        for sku in meta.keys():
            if matched_supplier_skus is not None and sku not in matched_supplier_skus:
                resolved_overrides[sku] = 0
            else:
                resolved_overrides[sku] = int(mip_buy_map.get(sku, 0))
        for sku, qty in parsed_overrides.items():
            resolved_overrides[sku] = int(qty)

    # Build deterministic itemized preview strictly from Python catalog metadata
    preview_items: list[dict[str, Any]] = []
    for sku, qty in resolved_overrides.items():
        if qty <= 0:
            continue
        m = meta[sku]
        unit_cost = float(m.get("purchase_unit_cost") or 0.0)
        subtotal = round(unit_cost * qty, 2)
        preview_items.append(
            {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
                "unit": str(m.get("unit") or "Cái"),
                "supplier": str(m.get("supplier") or DEFAULT_SUPPLIER_LABEL),
                "qty": int(qty),
                "unit_cost_vnd": round(unit_cost, 2),
                "subtotal_vnd": subtotal,
                "pack_size": max(1, int(m.get("pack_size") or 1)),
                "minimum_order_qty": max(1, int(m.get("minimum_order_qty") or 1)),
            }
        )

    preview_items.sort(key=lambda r: (-float(r["subtotal_vnd"]), str(r["sku"])))
    total_cost_vnd = int(round(sum(float(r["subtotal_vnd"]) for r in preview_items)))
    item_count = len(preview_items)
    total_units = sum(int(r["qty"]) for r in preview_items)

    warnings: list[str] = []
    if total_cost_vnd > budget_int:
        over_vnd = total_cost_vnd - budget_int
        warnings.append(
            f"Tổng tiền bản nháp ({_fmt_vnd(total_cost_vnd)}) đang vượt mức vốn {_fmt_vnd(budget_int)} khoảng {_fmt_vnd(over_vnd)}."
        )

    supplier_filter_note = (
        f"Chỉ lọc mặt hàng thuộc nhà cung cấp: {supplier_display}." if supplier_display else None
    )
    if supplier_display:
        source_note = f"Bản nháp từ Trợ lý AI · lọc nhà cung cấp {supplier_display} ({h_days} ngày)"
    elif mode_norm == "only_listed":
        source_note = f"Bản nháp từ Trợ lý AI · chỉ giữ {item_count} mặt hàng đã chọn ({h_days} ngày)"
    else:
        source_note = f"Bản nháp từ Trợ lý AI ({h_days} ngày · vốn {_fmt_vnd(budget_int)})"

    ref_now = as_utc(now) or utcnow()
    proposal = CopilotActionProposal(
        proposal_uid=uuid.uuid4().hex,
        store_id=store.id,
        user_id=user.id,
        session_id=session_id,
        action_type="apply_order_draft",
        title="Áp dụng bản nháp đơn nhập hàng",
        summary=f"{item_count} mặt hàng ({total_units} đơn vị) · {_fmt_vnd(total_cost_vnd)} · {h_days} ngày",
        payload_json={
            "budget_vnd": budget_int,
            "horizon_days": h_days,
            "item_overrides": resolved_overrides,
            "supplier_filter": supplier_display or supplier_clean,
            "override_mode": mode_norm,
            "source_note": source_note,
        },
        preview_json={
            "horizon_days": h_days,
            "budget_vnd": budget_int,
            "total_cost_vnd": total_cost_vnd,
            "item_count": item_count,
            "total_units": total_units,
            "supplier_filter": supplier_display or supplier_clean,
            "supplier_filter_note": supplier_filter_note,
            "override_mode": mode_norm,
            "source_note": source_note,
            "items": preview_items,
            "warnings": warnings,
        },
        status="pending",
        result_json={},
        expires_at=ref_now + ORDER_DRAFT_TTL,
        confirmed_at=None,
        created_at=ref_now,
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    card = _make_action_card(proposal, ref_now)
    if mask_cost_for_llm:
        llm_summary = f"{item_count} mặt hàng ({total_units} đơn vị) · {h_days} ngày"
        llm_warnings = (
            ["Tổng tiền bản nháp đang vượt mức ngân sách đã chọn."] if warnings else []
        )
    else:
        llm_summary = proposal.summary
        llm_warnings = warnings
    llm_payload = {
        "proposal_uid": proposal.proposal_uid,
        "action_type": proposal.action_type,
        "title": proposal.title,
        "summary": llm_summary,
        "status": "pending",
        "expires_at": as_utc(proposal.expires_at).isoformat() if proposal.expires_at else None,
        "item_count": item_count,
        "total_units": total_units,
        "supplier_filter_note": supplier_filter_note,
        "warnings": llm_warnings,
    }
    return True, llm_payload, card


def create_confirm_po_proposal(
    db: Session,
    store: Store,
    user: User,
    session_id: int | None,
    *,
    meta: dict[str, dict[str, Any]],
    horizon_days: int,
    budget_vnd: float | int,
    items_input: list[dict[str, Any]],
    note: str | None = None,
    mask_cost_for_llm: bool = False,
    now: datetime | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any] | None]:
    """Validate SKUs, hard-block negative margins, snap pack/MOQ, recompute financials, and persist confirm_purchase_order proposal."""
    if normalize_role(user.role) != "owner":
        return _deny_staff_creator("đề xuất chốt đơn nhập hàng")

    h_days = _parse_horizon(horizon_days)
    if h_days is None:
        return False, {"error": "Khung ngày dự kiến chỉ hỗ trợ 7, 14 hoặc 30 ngày."}, None

    budget_int = _parse_positive_budget(budget_vnd)
    if budget_int is None:
        return False, {"error": "Mức vốn nhập hàng phải lớn hơn 0."}, None

    if not meta:
        return False, {"error": "Cửa hàng chưa có dữ liệu mặt hàng hợp lệ để chốt đơn nhập."}, None

    if not isinstance(items_input, list) or not items_input:
        return False, {"error": "Vui lòng cung cấp danh sách mặt hàng cần chốt đơn nhập."}, None

    # Step 1: Validate every SKU exists in store meta & collect positive quantities (ignoring LLM prices)
    unknown_skus: list[str] = []
    qty_by_sku: dict[str, int] = {}
    for entry in items_input:
        if not isinstance(entry, dict):
            return False, {"error": "Danh sách mặt hàng không đúng định dạng."}, None
        raw_sku = entry.get("sku")
        canonical = _resolve_sku_key(meta, raw_sku)
        if canonical is None:
            sku_lbl = str(raw_sku or "").strip() or "(trống)"
            if sku_lbl not in unknown_skus:
                unknown_skus.append(sku_lbl)
            continue
        qty_val = _parse_non_negative_int(entry.get("qty"))
        if qty_val is None:
            return (
                False,
                {"error": f"Số lượng đặt của mặt hàng {canonical} phải là số nguyên không âm."},
                None,
            )
        if qty_val > 0:
            qty_by_sku[canonical] = qty_by_sku.get(canonical, 0) + qty_val

    if unknown_skus:
        return (
            False,
            {
                "error": f"Không tìm thấy mã hàng trong danh mục cửa hàng: {', '.join(unknown_skus)}.",
                "unknown_skus": unknown_skus,
            },
            None,
        )

    if not qty_by_sku:
        return (
            False,
            {"error": "Đơn nhập hàng phải có ít nhất 1 mặt hàng với số lượng lớn hơn 0."},
            None,
        )

    # Step 2: HARD-BLOCK negative-margin or missing-price SKUs (unit_cost >= ref_price or invalid ref_price)
    blocked_skus: list[dict[str, Any]] = []
    invalid_cost_skus: list[str] = []
    for sku in qty_by_sku.keys():
        m = meta[sku]
        unit_cost = float(m.get("purchase_unit_cost") or 0.0)
        ref_price = float(m.get("ref_price") or 0.0)
        if not math.isfinite(unit_cost) or unit_cost <= 0:
            invalid_cost_skus.append(sku)
            continue
        if not math.isfinite(ref_price) or unit_cost >= ref_price:
            blocked_entry: dict[str, Any] = {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
            }
            if not mask_cost_for_llm:
                blocked_entry["purchase_unit_cost_vnd"] = round(unit_cost, 2)
                blocked_entry["ref_price_vnd"] = (
                    round(ref_price, 2) if math.isfinite(ref_price) else 0.0
                )
            blocked_skus.append(blocked_entry)

    if invalid_cost_skus:
        return (
            False,
            {
                "error": (
                    "Không thể chốt đơn vì một số mặt hàng chưa có giá nhập hợp lệ (> 0): "
                    + ", ".join(invalid_cost_skus)
                    + "."
                ),
                "invalid_cost_skus": invalid_cost_skus,
            },
            None,
        )

    if blocked_skus:
        names_text = ", ".join(f"{b['product_name']} ({b['sku']})" for b in blocked_skus)
        return (
            False,
            {
                "error": (
                    f"Không thể chốt mặt hàng có giá nhập >= giá bán (biên lợi nhuận âm): {names_text}. "
                    "Vui lòng loại bỏ các mặt hàng này khỏi đơn hoặc cập nhật lại giá nhập trước khi chốt."
                ),
                "blocked_skus": blocked_skus,
            },
            None,
        )

    # Step 3: Auto-snap quantities upward to valid pack_size & MOQ and recompute all financials in Python
    preview_items: list[dict[str, Any]] = []
    snapped_notes: list[str] = []
    supplier_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sku_pricing_fp: dict[str, dict[str, Any]] = {}

    for sku, raw_qty in qty_by_sku.items():
        m = meta[sku]
        product_name = str(m.get("product_name") or sku)
        unit = str(m.get("unit") or "Cái")
        supplier = _normalize_supplier(m.get("supplier"))
        unit_cost = float(m["purchase_unit_cost"])
        ref_price = float(m.get("ref_price") or 0.0)
        pack_size = max(1, int(m.get("pack_size") or 1))
        moq = max(1, int(m.get("minimum_order_qty") or 1))

        snapped_qty = int(math.ceil(max(raw_qty, moq) / pack_size) * pack_size)
        if snapped_qty != raw_qty:
            snapped_notes.append(
                f"{product_name} ({sku}): tự làm tròn từ {raw_qty} lên {snapped_qty} {unit} "
                f"theo quy cách {pack_size} {unit}/kiện và mức đặt tối thiểu {moq} {unit}."
            )

        subtotal_vnd = round(unit_cost * snapped_qty, 2)
        line = {
            "sku": sku,
            "product_name": product_name,
            "unit": unit,
            "supplier": supplier,
            "requested_qty": int(raw_qty),
            "qty": snapped_qty,
            "unit_cost_vnd": round(unit_cost, 2),
            "ref_price_vnd": round(ref_price, 2),
            "subtotal_vnd": subtotal_vnd,
            "pack_size": pack_size,
            "minimum_order_qty": moq,
        }
        preview_items.append(line)
        supplier_map[supplier].append(line)
        sku_pricing_fp[sku] = {
            "cost": round(unit_cost, 4),
            "supplier": supplier,
        }

    preview_items.sort(key=lambda r: (-float(r["subtotal_vnd"]), str(r["sku"])))
    supplier_groups: list[dict[str, Any]] = []
    for sup_name, grp_lines in supplier_map.items():
        grp_sorted = sorted(grp_lines, key=lambda r: (-float(r["subtotal_vnd"]), str(r["sku"])))
        supplier_groups.append(
            {
                "supplier": sup_name,
                "item_count": len(grp_sorted),
                "total_units": sum(int(r["qty"]) for r in grp_sorted),
                "total_vnd": round(sum(float(r["subtotal_vnd"]) for r in grp_sorted), 2),
                "items": grp_sorted,
            }
        )
    supplier_groups.sort(key=lambda g: (-float(g["total_vnd"]), str(g["supplier"])))

    total_cost_vnd = int(round(sum(float(r["subtotal_vnd"]) for r in preview_items)))
    item_count = len(preview_items)
    total_units = sum(int(r["qty"]) for r in preview_items)

    # Step 4: Soft amber warning if over budget
    warnings: list[str] = []
    over_budget_vnd = max(0, total_cost_vnd - budget_int)
    if over_budget_vnd > 0:
        warnings.append(
            f"Tổng tiền chốt đơn ({_fmt_vnd(total_cost_vnd)}) vượt ngân sách {_fmt_vnd(budget_int)} "
            f"chính xác {_fmt_vnd(over_budget_vnd)}."
        )

    fingerprint = {
        "active_upload_id": store.active_upload_id,
        "sku_pricing": sku_pricing_fp,
    }
    clean_note = (str(note).strip()[:500] if note is not None and str(note).strip() else None)
    ref_now = as_utc(now) or utcnow()

    proposal = CopilotActionProposal(
        proposal_uid=uuid.uuid4().hex,
        store_id=store.id,
        user_id=user.id,
        session_id=session_id,
        action_type="confirm_purchase_order",
        title="Xác nhận chốt đơn nhập hàng",
        summary=f"{item_count} mặt hàng ({total_units} đơn vị) · {_fmt_vnd(total_cost_vnd)} · {h_days} ngày",
        payload_json={
            "horizon_days": h_days,
            "budget_vnd": budget_int,
            "items": [{"sku": line["sku"], "qty": int(line["qty"])} for line in preview_items],
            "note": clean_note,
            "fingerprint": fingerprint,
        },
        preview_json={
            "horizon_days": h_days,
            "budget_vnd": budget_int,
            "total_cost_vnd": total_cost_vnd,
            "item_count": item_count,
            "total_units": total_units,
            "items": preview_items,
            "supplier_groups": supplier_groups,
            "snapped_notes": snapped_notes,
            "warnings": warnings,
            "over_budget": over_budget_vnd > 0,
            "over_budget_vnd": over_budget_vnd,
            "note": clean_note,
            "safety_note": CONFIRM_PO_SAFETY_NOTE,
        },
        status="pending",
        result_json={},
        expires_at=ref_now + CONFIRM_PO_TTL,
        confirmed_at=None,
        created_at=ref_now,
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    card = _make_action_card(proposal, ref_now)
    if mask_cost_for_llm:
        llm_summary = f"{item_count} mặt hàng ({total_units} đơn vị) · {h_days} ngày"
        llm_warnings = (
            ["Tổng tiền chốt đơn đang vượt mức ngân sách đã chọn."] if warnings else []
        )
    else:
        llm_summary = proposal.summary
        llm_warnings = warnings
    llm_payload = {
        "proposal_uid": proposal.proposal_uid,
        "action_type": proposal.action_type,
        "title": proposal.title,
        "summary": llm_summary,
        "status": "pending",
        "expires_at": as_utc(proposal.expires_at).isoformat() if proposal.expires_at else None,
        "item_count": item_count,
        "total_units": total_units,
        "snapped_notes": snapped_notes,
        "warnings": llm_warnings,
        "safety_note": CONFIRM_PO_SAFETY_NOTE,
    }
    return True, llm_payload, card


def create_sku_override_proposal(
    db: Session,
    store: Store,
    user: User,
    session_id: int | None,
    *,
    meta: dict[str, dict[str, Any]],
    changes: list[dict[str, Any]],
    mask_cost_for_llm: bool = False,
    now: datetime | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any] | None]:
    """Validate SKU override updates, build before -> after diff preview, and persist update_sku_overrides proposal."""
    if normalize_role(user.role) != "owner":
        return _deny_staff_creator("cập nhật thông số mặt hàng")

    if not meta:
        return False, {"error": "Cửa hàng chưa có danh mục mặt hàng hợp lệ để cập nhật."}, None

    if not isinstance(changes, list) or not changes:
        return False, {"error": "Vui lòng cung cấp ít nhất một mặt hàng cần cập nhật thông số."}, None

    unknown_skus: list[str] = []
    merged_updates: dict[str, dict[str, Any]] = {}

    for entry in changes:
        if not isinstance(entry, dict):
            return False, {"error": "Dữ liệu thay đổi mặt hàng không đúng định dạng."}, None
        canonical = _resolve_sku_key(meta, entry.get("sku"))
        if canonical is None:
            sku_lbl = str(entry.get("sku") or "").strip() or "(trống)"
            if sku_lbl not in unknown_skus:
                unknown_skus.append(sku_lbl)
            continue

        upd = merged_updates.setdefault(canonical, {})
        has_any_field = False

        if "supplier_name" in entry and entry["supplier_name"] is not None:
            sup_clean = str(entry["supplier_name"]).strip()
            if not sup_clean or len(sup_clean) > 255:
                return (
                    False,
                    {"error": f"Tên nhà cung cấp của {canonical} phải từ 1 đến 255 ký tự."},
                    None,
                )
            upd["supplier_name"] = sup_clean
            has_any_field = True

        if "purchase_unit_cost" in entry and entry["purchase_unit_cost"] is not None:
            cost_val = _parse_positive_float(entry["purchase_unit_cost"])
            if cost_val is None:
                return (
                    False,
                    {"error": f"Giá nhập của {canonical} phải là số dương hợp lệ."},
                    None,
                )
            upd["purchase_unit_cost"] = round(cost_val, 2)
            has_any_field = True

        if "pack_size" in entry and entry["pack_size"] is not None:
            pack_val = _parse_positive_int(entry["pack_size"])
            if pack_val is None:
                return (
                    False,
                    {"error": f"Quy cách kiện của {canonical} phải là số nguyên >= 1."},
                    None,
                )
            upd["pack_size"] = pack_val
            has_any_field = True

        if "minimum_order_qty" in entry and entry["minimum_order_qty"] is not None:
            moq_val = _parse_positive_int(entry["minimum_order_qty"])
            if moq_val is None:
                return (
                    False,
                    {"error": f"Số lượng đặt tối thiểu của {canonical} phải là số nguyên >= 1."},
                    None,
                )
            upd["minimum_order_qty"] = moq_val
            has_any_field = True

        if not has_any_field:
            return (
                False,
                {
                    "error": (
                        f"Mặt hàng {canonical} cần ít nhất một trường thay đổi "
                        "(nhà cung cấp, giá nhập, quy cách kiện hoặc số lượng đặt tối thiểu)."
                    )
                },
                None,
            )

    if unknown_skus:
        return (
            False,
            {
                "error": f"Không tìm thấy mã hàng trong danh mục cửa hàng: {', '.join(unknown_skus)}.",
                "unknown_skus": unknown_skus,
            },
            None,
        )

    payload_changes: list[dict[str, Any]] = []
    preview_changes: list[dict[str, Any]] = []
    for sku, upd in merged_updates.items():
        m = meta[sku]
        before = {
            "supplier_name": str(m.get("supplier") or DEFAULT_SUPPLIER_LABEL),
            "purchase_unit_cost": round(float(m.get("purchase_unit_cost") or 0.0), 2),
            "pack_size": max(1, int(m.get("pack_size") or 1)),
            "minimum_order_qty": max(1, int(m.get("minimum_order_qty") or 1)),
        }
        after = dict(before)
        field_diffs: list[dict[str, Any]] = []
        for field_name in ("supplier_name", "purchase_unit_cost", "pack_size", "minimum_order_qty"):
            if field_name in upd:
                after[field_name] = upd[field_name]
                field_diffs.append(
                    {
                        "field": field_name,
                        "label": _SKU_OVERRIDE_FIELD_LABELS[field_name],
                        "before": before[field_name],
                        "after": after[field_name],
                    }
                )
        payload_changes.append({"sku": sku, **upd})
        preview_changes.append(
            {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
                "unit": str(m.get("unit") or "Cái"),
                "before": before,
                "after": after,
                "fields": field_diffs,
            }
        )

    ref_now = as_utc(now) or utcnow()
    proposal = CopilotActionProposal(
        proposal_uid=uuid.uuid4().hex,
        store_id=store.id,
        user_id=user.id,
        session_id=session_id,
        action_type="update_sku_overrides",
        title="Cập nhật thông số mặt hàng",
        summary=f"Cập nhật thông số cho {len(payload_changes)} mặt hàng",
        payload_json={"changes": payload_changes},
        preview_json={"changes": preview_changes, "updated_count": len(payload_changes)},
        status="pending",
        result_json={},
        expires_at=ref_now + SKU_OVERRIDE_TTL,
        confirmed_at=None,
        created_at=ref_now,
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    card = _make_action_card(proposal, ref_now)
    if mask_cost_for_llm:
        llm_changes = [
            {
                "sku": c["sku"],
                "fields": [
                    f
                    for f in ("supplier_name", "purchase_unit_cost", "pack_size", "minimum_order_qty")
                    if f in c
                ],
                **{
                    k: v
                    for k, v in c.items()
                    if k in {"supplier_name", "pack_size", "minimum_order_qty"}
                },
            }
            for c in payload_changes
        ]
    else:
        llm_changes = payload_changes
    llm_payload = {
        "proposal_uid": proposal.proposal_uid,
        "action_type": proposal.action_type,
        "title": proposal.title,
        "summary": proposal.summary,
        "status": "pending",
        "expires_at": as_utc(proposal.expires_at).isoformat() if proposal.expires_at else None,
        "updated_count": len(payload_changes),
        "skus": [c["sku"] for c in payload_changes],
        "changes": llm_changes,
    }
    return True, llm_payload, card


def create_pos_sync_proposal(
    db: Session,
    store: Store,
    user: User,
    session_id: int | None,
    *,
    full_resync: bool = False,
    now: datetime | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any] | None]:
    """Verify store has a configured PosConnection and persist a trigger_pos_sync proposal (TTL 30m)."""
    if normalize_role(user.role) != "owner":
        return _deny_staff_creator("kích hoạt đồng bộ dữ liệu KiotViet")

    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    if conn is None:
        return (
            False,
            {
                "error": (
                    "Cửa hàng chưa thiết lập kết nối KiotViet. "
                    "Vui lòng vào mục Kết nối KiotViet để cấu hình trước khi đồng bộ."
                )
            },
            None,
        )

    if conn.use_test_mode or not (conn.encrypted_credentials or "").strip():
        return (
            False,
            {
                "error": (
                    "Kết nối KiotViet chưa có thông tin xác thực thật (Client ID / Mã bảo mật). "
                    "Vui lòng hoàn tất cấu hình ở mục Cài đặt → Kết nối KiotViet."
                )
            },
            None,
        )

    provider = str(conn.provider or "kiotviet").strip().lower() or "kiotviet"
    provider_label = "KiotViet" if provider == "kiotviet" else provider.upper()
    mode_label = "Gian hàng KiotViet thật"
    sync_scope_label = (
        "Đồng bộ lại toàn bộ lịch sử 12 tháng"
        if full_resync
        else "Đồng bộ dữ liệu bán hàng & tồn kho mới nhất"
    )
    retailer = (conn.retailer_name or store.name or "").strip()
    ref_now = as_utc(now) or utcnow()

    proposal = CopilotActionProposal(
        proposal_uid=uuid.uuid4().hex,
        store_id=store.id,
        user_id=user.id,
        session_id=session_id,
        action_type="trigger_pos_sync",
        title=f"Đồng bộ dữ liệu {provider_label}",
        summary=f"{sync_scope_label} · {retailer}",
        payload_json={
            "full_resync": bool(full_resync),
            "provider": provider,
        },
        preview_json={
            "provider": provider,
            "provider_label": provider_label,
            "retailer_name": retailer,
            "branch_name": str(conn.branch_name or ""),
            "use_test_mode": bool(conn.use_test_mode),
            "mode_label": mode_label,
            "full_resync": bool(full_resync),
            "sync_scope_label": sync_scope_label,
            "last_synced_at": as_utc(conn.last_synced_at).isoformat() if conn.last_synced_at else None,
        },
        status="pending",
        result_json={},
        expires_at=ref_now + POS_SYNC_TTL,
        confirmed_at=None,
        created_at=ref_now,
    )
    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    card = _make_action_card(proposal, ref_now)
    llm_payload = {
        "proposal_uid": proposal.proposal_uid,
        "action_type": proposal.action_type,
        "title": proposal.title,
        "summary": proposal.summary,
        "status": "pending",
        "expires_at": as_utc(proposal.expires_at).isoformat() if proposal.expires_at else None,
        "provider": provider,
        "full_resync": bool(full_resync),
    }
    return True, llm_payload, card


def create_store_memory_proposal(
    db: Session,
    store: Store,
    user: User,
    session_id: int | None,
    *,
    operation: str,
    category: str = "purchasing_rule",
    content: str = "",
    memory_id: int | None = None,
    mask_cost_for_llm: bool = False,
    now: datetime | None = None,
) -> tuple[bool, dict[str, Any], dict[str, Any] | None]:
    """Validate and persist a save_store_memory or delete_store_memory HITL proposal (TTL 24h)."""
    if normalize_role(user.role) != "owner":
        return _deny_staff_creator("lưu hoặc xóa quy tắc cửa hàng")

    op = str(operation or "").strip().lower()
    if op not in {"save", "delete"}:
        return (
            False,
            {"error": "Thao tác quy tắc không hợp lệ (chỉ hỗ trợ 'save' hoặc 'delete')."},
            None,
        )

    ref_now = as_utc(now) or utcnow()

    if op == "save":
        cat_clean = str(category or "purchasing_rule").strip()
        if cat_clean not in VALID_STORE_MEMORY_CATEGORIES:
            return (
                False,
                {
                    "error": (
                        "Nhóm quy tắc không hợp lệ. Chỉ hỗ trợ: "
                        + ", ".join(sorted(VALID_STORE_MEMORY_CATEGORIES))
                        + "."
                    )
                },
                None,
            )
        clean_content = str(content or "").strip()
        if not clean_content:
            return False, {"error": "Nội dung quy tắc cửa hàng không được để trống."}, None
        if len(clean_content) > MAX_STORE_MEMORY_LENGTH:
            return (
                False,
                {
                    "error": f"Nội dung quy tắc cửa hàng không được vượt quá {MAX_STORE_MEMORY_LENGTH} ký tự."
                },
                None,
            )
        if _count_active_store_memories(db, store.id) >= MAX_ACTIVE_STORE_MEMORIES:
            return (
                False,
                {
                    "error": (
                        f"Cửa hàng đã đạt giới hạn tối đa {MAX_ACTIVE_STORE_MEMORIES} quy tắc đang bật. "
                        "Vui lòng tắt hoặc xóa bớt quy tắc cũ trước khi thêm mới."
                    )
                },
                None,
            )
        proposal = CopilotActionProposal(
            proposal_uid=uuid.uuid4().hex,
            store_id=store.id,
            user_id=user.id,
            session_id=session_id,
            action_type="save_store_memory",
            title="Lưu quy tắc cửa hàng",
            summary=clean_content[:160],
            payload_json={
                "operation": "save",
                "category": cat_clean,
                "content": clean_content,
            },
            preview_json={
                "operation": "save",
                "category": cat_clean,
                "category_label": _MEMORY_CATEGORY_LABELS.get(cat_clean, cat_clean),
                "content": clean_content,
            },
            status="pending",
            result_json={},
            expires_at=ref_now + STORE_MEMORY_TTL,
            confirmed_at=None,
            created_at=ref_now,
        )
    else:
        mid = _parse_positive_int(memory_id)
        if mid is None:
            return False, {"error": "Vui lòng chọn đúng mã quy tắc cửa hàng cần xóa."}, None
        mem = db.scalar(
            select(StoreMemory).where(
                StoreMemory.id == mid,
                StoreMemory.store_id == store.id,
            )
        )
        if mem is None:
            return False, {"error": "Không tìm thấy quy tắc cửa hàng cần xóa."}, None
        proposal = CopilotActionProposal(
            proposal_uid=uuid.uuid4().hex,
            store_id=store.id,
            user_id=user.id,
            session_id=session_id,
            action_type="delete_store_memory",
            title="Xóa quy tắc cửa hàng",
            summary=f"Xóa quy tắc: {mem.content[:140]}",
            payload_json={
                "operation": "delete",
                "memory_id": mem.id,
            },
            preview_json={
                "operation": "delete",
                "memory_id": mem.id,
                "category": mem.category,
                "category_label": _MEMORY_CATEGORY_LABELS.get(mem.category, mem.category),
                "content": mem.content,
            },
            status="pending",
            result_json={},
            expires_at=ref_now + STORE_MEMORY_TTL,
            confirmed_at=None,
            created_at=ref_now,
        )

    db.add(proposal)
    db.commit()
    db.refresh(proposal)

    card = _make_action_card(proposal, ref_now)
    if mask_cost_for_llm:
        cat_label = str((proposal.preview_json or {}).get("category_label") or "Quy tắc cửa hàng")
        llm_summary = (
            f"Lưu quy tắc cửa hàng ({cat_label})"
            if op == "save"
            else f"Xóa quy tắc cửa hàng #{proposal.payload_json.get('memory_id')}"
        )
    else:
        llm_summary = proposal.summary
    llm_payload = {
        "proposal_uid": proposal.proposal_uid,
        "action_type": proposal.action_type,
        "title": proposal.title,
        "summary": llm_summary,
        "status": "pending",
        "expires_at": as_utc(proposal.expires_at).isoformat() if proposal.expires_at else None,
    }
    return True, llm_payload, card


def _mark_proposal_expired(
    db: Session,
    proposal_id: int,
    reason: str,
) -> None:
    fresh = db.scalar(select(CopilotActionProposal).where(CopilotActionProposal.id == proposal_id))
    if fresh is not None:
        fresh.status = "expired"
        fresh.result_json = {"reason": reason}
        flag_modified(fresh, "result_json")
        db.add(fresh)
        db.commit()


def _mark_proposal_failed(
    db: Session,
    proposal_id: int,
    error_message: str,
) -> None:
    db.rollback()
    fresh = db.scalar(select(CopilotActionProposal).where(CopilotActionProposal.id == proposal_id))
    if fresh is not None and fresh.status == "processing":
        fresh.status = "failed"
        fresh.result_json = {"error": str(error_message or "Chưa thực hiện được thao tác.")[:500]}
        flag_modified(fresh, "result_json")
        db.add(fresh)
        db.commit()


def _verify_confirm_po_fingerprint(
    db: Session,
    store: Store,
    payload: dict[str, Any],
) -> tuple[bool, Store | None, dict[str, dict[str, Any]]]:
    """Reload live snapshot/overrides and verify active_upload_id + per-SKU cost & supplier match stored fingerprint."""
    fresh_store = db.scalar(select(Store).where(Store.id == store.id))
    if fresh_store is None:
        return False, None, {}
    stored_fp = payload.get("fingerprint")
    if not isinstance(stored_fp, dict):
        return False, fresh_store, {}

    if stored_fp.get("active_upload_id") != fresh_store.active_upload_id:
        return False, fresh_store, {}

    snap, upload, sku_overrides = _load_active_snapshot_context(db, fresh_store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    horizon_days = _parse_horizon(payload.get("horizon_days")) or 7
    _items, live_meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=horizon_days,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )

    stored_pricing = stored_fp.get("sku_pricing")
    if not isinstance(stored_pricing, dict) or not stored_pricing:
        return False, fresh_store, live_meta

    for sku, expected in stored_pricing.items():
        if sku not in live_meta or not isinstance(expected, dict):
            return False, fresh_store, live_meta
        m = live_meta[sku]
        live_cost = round(float(m.get("purchase_unit_cost") or 0.0), 4)
        exp_cost = float(expected.get("cost") or 0.0)
        if abs(live_cost - exp_cost) > FINGERPRINT_COST_TOL:
            return False, fresh_store, live_meta
        live_supplier = _normalize_supplier(m.get("supplier"))
        exp_supplier = _normalize_supplier(expected.get("supplier"))
        if live_supplier != exp_supplier:
            return False, fresh_store, live_meta
        # Defense-in-depth negative margin / missing selling price re-check
        live_ref_price = float(m.get("ref_price") or 0.0)
        if not math.isfinite(live_ref_price) or live_cost <= 0 or live_cost >= live_ref_price:
            return False, fresh_store, live_meta

    return True, fresh_store, live_meta


def confirm_action_proposal(
    db: Session,
    store: Store,
    user: User,
    proposal_uid: str,
    *,
    settings: Any = None,
    now: datetime | None = None,
) -> CopilotActionConfirmResponse:
    """Atomically claim and execute a pending Owner-owned CopilotActionProposal."""
    if normalize_role(user.role) != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ chủ cửa hàng mới có quyền xác nhận hành động này.",
        )

    uid_clean = str(proposal_uid or "").strip()
    proposal = db.scalar(
        select(CopilotActionProposal).where(
            CopilotActionProposal.proposal_uid == uid_clean,
            CopilotActionProposal.store_id == store.id,
            CopilotActionProposal.user_id == user.id,
        )
    )
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đề xuất hành động này.",
        )

    proposal_id = proposal.id
    action_type = str(proposal.action_type)
    payload = dict(proposal.payload_json or {})
    exp_utc = as_utc(proposal.expires_at)

    # Atomic conditional claim (pending -> processing) preventing double-click races
    claim_res = db.execute(
        update(CopilotActionProposal)
        .where(
            CopilotActionProposal.id == proposal_id,
            CopilotActionProposal.store_id == store.id,
            CopilotActionProposal.user_id == user.id,
            CopilotActionProposal.status == "pending",
        )
        .values(status="processing")
    )
    db.commit()
    if (claim_res.rowcount or 0) != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đề xuất này đã được xử lý, đã hủy hoặc đã hết hạn.",
        )

    ref_now = as_utc(now) or utcnow()

    # TTL verification
    if exp_utc is not None and exp_utc <= ref_now:
        _mark_proposal_expired(db, proposal_id, "ttl_expired")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phương án này đã hết hiệu lực. Vui lòng nhờ Trợ lý AI tính lại phương án mới.",
        )

    # Execute target mutation safely
    result_data: dict[str, Any] = {}
    draft_plan_handoff: dict[str, Any] | None = None
    message = "Đã hoàn tất thành công."

    try:
        if action_type == "apply_order_draft":
            handoff_overrides = {
                str(k): int(v) for k, v in (payload.get("item_overrides") or {}).items()
            }
            budget_val = int(payload.get("budget_vnd") or store.default_budget_vnd or 6_000_000)
            horizon_val = _parse_horizon(payload.get("horizon_days")) or 7
            source_note = str(payload.get("source_note") or "Bản nháp từ Trợ lý AI")
            draft_plan_handoff = {
                "budget_vnd": budget_val,
                "horizon_days": horizon_val,
                "item_overrides": handoff_overrides,
                "source_note": source_note,
            }
            result_data = {
                "applied": True,
                "budget_vnd": budget_val,
                "horizon_days": horizon_val,
                "item_count": sum(1 for v in handoff_overrides.values() if v > 0),
            }
            message = "Đã xác nhận bản nháp đơn nhập hàng để áp dụng sang trang Đơn nhập hàng."

        elif action_type == "confirm_purchase_order":
            fp_ok, fresh_store, live_meta = _verify_confirm_po_fingerprint(db, store, payload)
            if not fp_ok or fresh_store is None:
                _mark_proposal_expired(db, proposal_id, "data_drift")
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Dữ liệu tồn kho hoặc giá nhập vừa thay đổi. "
                        "Vui lòng nhờ Trợ lý AI tính lại đơn mới."
                    ),
                )

            from api.routers.orders import persist_confirmed_order

            proposed_qty_map = {
                str(it["sku"]): int(it["qty"])
                for it in (payload.get("items") or [])
                if isinstance(it, dict) and str(it.get("sku") or "").strip()
            }
            # Explicit override for EVERY SKU in live_meta (0 for unlisted, snapped qty for listed)
            manual_overrides = {
                sku: int(proposed_qty_map.get(sku, 0)) for sku in live_meta.keys()
            }
            order_req = OrderCreateRequest(
                horizon_days=_parse_horizon(payload.get("horizon_days")) or 7,  # type: ignore[arg-type]
                preset_mode="custom",
                budget_vnd=float(
                    payload.get("budget_vnd") or fresh_store.default_budget_vnd or 6_000_000
                ),
                risk_level="expected",
                manual_overrides=manual_overrides,
            )
            po = persist_confirmed_order(db, fresh_store, order_req, now=ref_now, commit=False)
            order_code = f"PO-{po.id:05d}"
            result_data = {
                "order_id": int(po.id),
                "order_code": order_code,
                "total_cost_vnd": int(po.total_cost_vnd),
                "item_count": int(po.item_count),
            }
            message = (
                f"Đã chốt lưu đơn nhập #{po.id:05d} trên RetailPilot AI "
                f"({po.item_count} mặt hàng · {_fmt_vnd(po.total_cost_vnd)}). "
                "Đơn chưa tự đẩy sang KiotViet."
            )

        elif action_type == "update_sku_overrides":
            changes = payload.get("changes") or []
            existing_rows = db.scalars(
                select(StoreSkuOverride).where(StoreSkuOverride.store_id == store.id)
            ).all()
            by_sku = {row.sku: row for row in existing_rows}
            updated_skus: list[str] = []
            for change in changes:
                if not isinstance(change, dict):
                    continue
                sku_key = str(change.get("sku") or "").strip()
                if not sku_key:
                    continue
                ov_row = by_sku.get(sku_key)
                if ov_row is None:
                    ov_row = StoreSkuOverride(
                        store_id=store.id,
                        sku=sku_key,
                        updated_at=ref_now,
                    )
                    by_sku[sku_key] = ov_row
                for field_name in (
                    "supplier_name",
                    "purchase_unit_cost",
                    "pack_size",
                    "minimum_order_qty",
                ):
                    if field_name in change and change[field_name] is not None:
                        setattr(ov_row, field_name, change[field_name])
                ov_row.updated_at = ref_now
                db.add(ov_row)
                updated_skus.append(sku_key)
            db.flush()
            result_data = {
                "updated_count": len(updated_skus),
                "updated_skus": updated_skus,
            }
            message = f"Đã cập nhật thông số cho {len(updated_skus)} mặt hàng."

        elif action_type == "trigger_pos_sync":
            conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
            if conn is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Cửa hàng chưa có cấu hình kết nối KiotViet để đồng bộ.",
                )
            cfg = settings if settings is not None else get_settings()
            sync_fn = (
                execute_store_pos_sync
                if execute_store_pos_sync is not _DEFAULT_EXEC_POS_SYNC
                else pos_scheduler.execute_store_pos_sync
            )
            sync_res = sync_fn(
                db=db,
                settings=cfg,
                store=store,
                conn=conn,
                now_utc=ref_now,
                force_full_backfill=bool(payload.get("full_resync", False)),
                trigger_source="manual",
            )
            if isinstance(sync_res, dict):
                result_data = dict(sync_res)
                message = str(result_data.get("message") or "Đã đồng bộ dữ liệu KiotViet thành công.")
            else:
                synced_at_iso = (
                    as_utc(sync_res.synced_at).isoformat()
                    if getattr(sync_res, "synced_at", None)
                    else ref_now.isoformat()
                )
                ready_cnt = int(getattr(sync_res, "ready_skus_count", 0) or 0)
                result_data = {
                    "ok": bool(getattr(sync_res, "ok", True)),
                    "provider": str(getattr(sync_res, "provider", conn.provider)),
                    "mode": str(getattr(sync_res, "mode", "test")),
                    "upload_id": int(getattr(sync_res, "upload_id", 0) or 0),
                    "ready_skus_count": ready_cnt,
                    "synced_skus": ready_cnt,
                    "synced_at": synced_at_iso,
                    "message": str(getattr(sync_res, "message", "")),
                }
                message = str(getattr(sync_res, "message", "") or "Đã đồng bộ dữ liệu KiotViet thành công.")

        elif action_type == "save_store_memory":
            if _count_active_store_memories(db, store.id) >= MAX_ACTIVE_STORE_MEMORIES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Cửa hàng đã đạt giới hạn tối đa {MAX_ACTIVE_STORE_MEMORIES} quy tắc đang bật. "
                        "Vui lòng tắt hoặc xóa bớt quy tắc cũ trước khi thêm mới."
                    ),
                )
            cat_val = str(payload.get("category") or "purchasing_rule")
            if cat_val not in VALID_STORE_MEMORY_CATEGORIES:
                cat_val = "purchasing_rule"
            content_val = str(payload.get("content") or "").strip()[:MAX_STORE_MEMORY_LENGTH]
            if not content_val:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Nội dung quy tắc cửa hàng không hợp lệ.",
                )
            mem = StoreMemory(
                store_id=store.id,
                user_id=user.id,
                category=cat_val,
                content=content_val,
                source="copilot",
                is_active=True,
                created_at=ref_now,
                updated_at=ref_now,
            )
            db.add(mem)
            db.flush()
            result_data = {
                "memory_id": int(mem.id),
                "category": mem.category,
                "content": mem.content,
            }
            message = "Đã lưu quy tắc cửa hàng mới."

        elif action_type == "delete_store_memory":
            mem_id = _parse_positive_int(payload.get("memory_id"))
            mem = (
                db.scalar(
                    select(StoreMemory).where(
                        StoreMemory.id == mem_id,
                        StoreMemory.store_id == store.id,
                    )
                )
                if mem_id is not None
                else None
            )
            if mem is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Quy tắc cửa hàng không còn tồn tại để xóa.",
                )
            deleted_id = int(mem.id)
            deleted_content = str(mem.content)
            db.delete(mem)
            db.flush()
            result_data = {
                "deleted_memory_id": deleted_id,
                "content": deleted_content,
            }
            message = "Đã xóa quy tắc cửa hàng."

        else:
            raise ValueError(f"Loại hành động không được hỗ trợ: {action_type}")

        # Atomically finalize proposal confirmation in the active transaction
        final_proposal = db.scalar(
            select(CopilotActionProposal).where(CopilotActionProposal.id == proposal_id)
        )
        if final_proposal is None:
            raise RuntimeError("Không tìm thấy bản ghi đề xuất hành động để hoàn tất xác nhận.")
        final_proposal.status = "confirmed"
        final_proposal.confirmed_at = ref_now
        final_proposal.result_json = result_data
        flag_modified(final_proposal, "result_json")
        db.add(final_proposal)
        db.commit()
        db.refresh(final_proposal)

    except HTTPException as exc:
        # Preserve already-committed expired status (409 from TTL or fingerprint drift)
        if exc.status_code != status.HTTP_409_CONFLICT:
            _mark_proposal_failed(db, proposal_id, str(exc.detail))
        raise
    except PosSyncAlreadyRunningError as exc:
        _mark_proposal_failed(db, proposal_id, str(exc))
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (PosSyncExecutionError, ValueError) as exc:
        _mark_proposal_failed(db, proposal_id, str(exc))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        _mark_proposal_failed(db, proposal_id, str(exc))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Chưa thực hiện được thao tác này do lỗi hệ thống. Vui lòng thử lại sau.",
        ) from exc

    return CopilotActionConfirmResponse(
        ok=True,
        proposal=_to_proposal_out(final_proposal, now=ref_now),
        message=message,
        result=result_data,
        draft_plan_handoff=draft_plan_handoff,
    )


def cancel_action_proposal(
    db: Session,
    store: Store,
    user: User,
    proposal_uid: str,
    *,
    now: datetime | None = None,
) -> CopilotActionProposalOut:
    """Atomically cancel a pending Owner-owned CopilotActionProposal."""
    if normalize_role(user.role) != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ chủ cửa hàng mới có quyền hủy đề xuất hành động này.",
        )

    uid_clean = str(proposal_uid or "").strip()
    proposal = db.scalar(
        select(CopilotActionProposal).where(
            CopilotActionProposal.proposal_uid == uid_clean,
            CopilotActionProposal.store_id == store.id,
            CopilotActionProposal.user_id == user.id,
        )
    )
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đề xuất hành động này.",
        )

    ref_now = as_utc(now) or utcnow()
    exp_utc = as_utc(proposal.expires_at)
    if proposal.status == "pending" and exp_utc is not None and exp_utc <= ref_now:
        db.execute(
            update(CopilotActionProposal)
            .where(
                CopilotActionProposal.id == proposal.id,
                CopilotActionProposal.store_id == store.id,
                CopilotActionProposal.user_id == user.id,
                CopilotActionProposal.status == "pending",
            )
            .values(status="expired", result_json={"reason": "ttl_expired"})
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đề xuất này đã hết hiệu lực và không thể hủy.",
        )

    upd = db.execute(
        update(CopilotActionProposal)
        .where(
            CopilotActionProposal.id == proposal.id,
            CopilotActionProposal.store_id == store.id,
            CopilotActionProposal.user_id == user.id,
            CopilotActionProposal.status == "pending",
        )
        .values(status="cancelled")
    )
    db.commit()
    if (upd.rowcount or 0) != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đề xuất này đã được xử lý, đã hủy hoặc đã hết hạn.",
        )

    db.refresh(proposal)
    return _to_proposal_out(proposal, now=ref_now)
