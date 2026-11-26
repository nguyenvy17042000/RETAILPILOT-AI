"""Tenant-scoped 17-tool registry (Read/Analytics, What-If Optimization, UX & HITL Proposals) for RetailPilot AI Copilot v3."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
import unicodedata
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import PurchaseOrder, Store
from api.schemas import CopilotCtaOut
from api.services.copilot_knowledge import search_product_guide as _search_knowledge_base
from api.services.copilot_rich import (
    build_comparison_table_payload,
    build_product_insight_payload,
    build_purchase_order_cards,
    build_zalo_draft_payload,
    compute_budget_simulation_payload,
    get_tool_step_label,
    load_store_pos_context,
)
from api.services.copilot_security import ALLOWED_TOOLS_BY_ROLE, normalize_role
from api.services.engine_adapter import VALID_HORIZONS, scale_horizon_items
from src.optimizer import OptimizationResult, ScenarioParams, SkuInputItem, solve_ortools_mip


_NAVIGATE_SCREEN_ROUTES: dict[str, tuple[str, str]] = {
    "home": ("/app", "Mở trang Tổng quan"),
    "orders": ("/app/orders", "Mở trang Lên đơn nhập hàng"),
    "inventory": ("/app/products", "Mở trang Hàng hóa"),
    "forecast": ("/app", "Xem Tổng quan & Dự báo"),
    "account": ("/app/settings", "Mở trang Cài đặt"),
    "connect": ("/app/connect", "Mở trang Kết nối KiotViet"),
}
_ALLOWED_NAV_FILTER_KEYS: tuple[str, ...] = ("status", "q", "tab", "section")

_VALID_QUERY_STATUSES = frozenset({"all", "low", "overstock", "healthy", "negative_margin", "missing_cost"})
_VALID_SORT_FIELDS = frozenset({"days_of_cover", "demand", "capital", "margin_pct", "revenue"})
_FINANCIAL_SORT_FIELDS = frozenset({"capital", "margin_pct", "revenue"})
_VND_TEXT_RE = re.compile(r"(?i)(?<!\w)\d[\d.,]*\s*(?:vnđ|vnd|đồng|dong|₫|đ)(?!\w)")


def fold_vi(text: str) -> str:
    """Normalize Vietnamese text into lowercase ASCII-folded searchable form."""
    s = str(text or "").strip().lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFKD", s)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip()


def _safe_days_of_cover(meta_row: dict[str, Any], default: float = 999.0) -> float:
    raw = meta_row.get("days_of_cover")
    if raw is None:
        return default
    try:
        val = float(raw)
        return val if math.isfinite(val) else default
    except (TypeError, ValueError):
        return default


def _to_float(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _to_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw
    fval = _to_float(raw)
    if fval is None or not fval.is_integer():
        return None
    return int(fval)


def _is_low_stock(meta_row: dict[str, Any]) -> bool:
    monthly = meta_row.get("monthly_demand")
    if monthly is not None and float(monthly) <= 0.0:
        return False
    return _safe_days_of_cover(meta_row, 999.0) < 5.0


def _is_overstock(meta_row: dict[str, Any]) -> bool:
    return (
        _safe_days_of_cover(meta_row, 0.0) > 45.0
        and float(meta_row.get("opening_stock") or 0.0) > 0.0
    )


def _is_negative_margin(meta_row: dict[str, Any]) -> bool:
    ref_price = float(meta_row.get("ref_price") or 0.0)
    unit_cost = float(meta_row.get("purchase_unit_cost") or 0.0)
    return ref_price > 0.0 and unit_cost >= ref_price


def _margin_pct(meta_row: dict[str, Any]) -> float:
    ref_price = float(meta_row.get("ref_price") or 0.0)
    unit_cost = float(meta_row.get("purchase_unit_cost") or 0.0)
    if ref_price <= 0.0:
        return 0.0
    return ((ref_price - unit_cost) / ref_price) * 100.0


def _status_of(meta_row: dict[str, Any]) -> str:
    if _is_low_stock(meta_row):
        return "low"
    if _is_overstock(meta_row):
        return "overstock"
    return "healthy"


def _scale_default_budget(default_budget_vnd: int | None, horizon_days: int) -> float:
    base = max(100_000, int(default_budget_vnd or 6_000_000))
    if horizon_days == 7:
        return float(base)
    return float(max(100_000, round(base * (horizon_days / 7.0), -3)))


_PAST_OR_META_SUFFIX_RE = r"(?!\s*(?:truoc|ngoai|vua\s+qua|gan\s+day|da\s+qua|qua|cu|qua\s+khu|hoa\s+don|lich\s+su|du\s+lieu|day\s+du|hoan\s+chinh)\b)"
_THRESHOLD_PREFIX_RE = re.compile(
    r"(?:duoi|tren|con|giao(?:\s+trong)?|dung\s+thu|ton(?:\s+kho)?|hon|it\s+hon|nhieu\s+hon|toi\s+da|toi\s+thieu|cac)\s*$"
)


def _has_threshold_prefix(folded: str, start_idx: int) -> bool:
    prefix = folded[max(0, start_idx - 22) : start_idx]
    return bool(_THRESHOLD_PREFIX_RE.search(prefix))


def parse_requested_horizon_days(question: str | None) -> int | None:
    """Extract an explicitly requested forecast/planning horizon in days from Vietnamese text.

    Returns None for historical/calendar queries (e.g. 'doanh thu 3 tháng gần đây', 'năm 2025',
    'tháng trước') and inventory/lead-time thresholds (e.g. 'còn dưới 5 ngày bán', 'tồn trên 45 ngày').
    """
    folded = fold_vi(question or "")
    if not folded:
        return None

    # Explicit N years ahead (e.g. "2 năm tới")
    m_nyears = re.search(
        rf"\b(\d{{1,2}})\s*nam\s+(?:toi|sau|tiep(?:\s+theo)?)\b{_PAST_OR_META_SUFFIX_RE}",
        folded,
    )
    if m_nyears and not _has_threshold_prefix(folded, m_nyears.start()):
        n_years = max(1, min(5, int(m_nyears.group(1))))
        return n_years * 365

    # Single year / full year / 12-month horizon ("năm tới", "năm nay", "cả năm", "1 năm", "12 tháng")
    m_year = re.search(
        rf"\b(?:nam\s+(?:toi|sau|nay|tiep(?:\s+theo)?)|(?:ca|mot|1)\s+nam(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?|12\s*thang(?:\s+(?:toi|sau|tiep(?:\s+theo)?))?)\b{_PAST_OR_META_SUFFIX_RE}",
        folded,
    )
    if m_year and not _has_threshold_prefix(folded, m_year.start()):
        return 365

    # Half-year / 6-month horizon
    m_half = re.search(
        rf"\b(?:nua\s+nam|(?:6|sau)\s*thang)(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}",
        folded,
    )
    if m_half and not _has_threshold_prefix(folded, m_half.start()):
        return 180

    # Quarter / 3-month horizon
    m_quarter = re.search(
        rf"\b(?:quy\s+(?:toi|sau|nay|tiep(?:\s+theo)?)|(?:1|mot)\s+quy(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?|(?:3|ba)\s*thang(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?)\b{_PAST_OR_META_SUFFIX_RE}",
        folded,
    )
    if m_quarter and not _has_threshold_prefix(folded, m_quarter.start()):
        return 90

    # Explicit N months (avoid '3 tháng gần đây', '6 tháng hóa đơn', 'tháng 3')
    m_months = re.search(
        rf"\b(\d{{1,2}})\s*thang(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}",
        folded,
    )
    if m_months and not _has_threshold_prefix(folded, m_months.start()):
        n_months = max(1, min(12, int(m_months.group(1))))
        return 365 if n_months >= 12 else n_months * 30

    # Single month horizon ("tháng tới", "tháng này", "1 tháng", "30 ngày")
    m_month = re.search(
        rf"\b(?:(?:thang\s+(?:toi|sau|nay|tiep(?:\s+theo)?)|(?:1|mot)\s*thang(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?)\b{_PAST_OR_META_SUFFIX_RE}|30\s*ngay(?:\s+(?:toi|sau|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}(?!\s*(?:ban|du\s+ban|ton|giao)\b))",
        folded,
    )
    if m_month and not _has_threshold_prefix(folded, m_month.start()):
        return 30

    # Explicit N weeks ahead or 2 weeks
    m_weeks = re.search(
        rf"\b(\d{{1,2}})\s*tuan(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}",
        folded,
    )
    if m_weeks and not _has_threshold_prefix(folded, m_weeks.start()):
        return max(7, min(365, int(m_weeks.group(1)) * 7))

    m_2w = re.search(
        rf"\b(?:hai\s+tuan(?:\s+(?:toi|sau|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}|14\s*ngay(?:\s+(?:toi|sau|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}(?!\s*(?:ban|du\s+ban|ton|giao)\b))",
        folded,
    )
    if m_2w and not _has_threshold_prefix(folded, m_2w.start()):
        return 14

    # Explicit N days (strictly exclude inventory days_of_cover, lead-time, trial, and historical windows)
    m_days = re.search(
        rf"\b(\d{{1,3}})\s*ngay(?:\s+(?:toi|sau|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}(?!\s*(?:ban|du\s+ban|ton|giao|dung\s+thu)\b)",
        folded,
    )
    if m_days and not _has_threshold_prefix(folded, m_days.start()):
        return max(1, min(365, int(m_days.group(1))))

    # Single week horizon ("tuần tới", "tuần này", "1 tuần", "7 ngày")
    m_week = re.search(
        rf"\b(?:(?:tuan\s+(?:toi|sau|nay|tiep(?:\s+theo)?)|(?:1|mot)\s*tuan(?:\s+(?:toi|sau|nay|tiep(?:\s+theo)?))?)\b{_PAST_OR_META_SUFFIX_RE}|7\s*ngay(?:\s+(?:toi|sau|tiep(?:\s+theo)?))?\b{_PAST_OR_META_SUFFIX_RE}(?!\s*(?:ban|du\s+ban|ton|giao)\b))",
        folded,
    )
    if m_week and not _has_threshold_prefix(folded, m_week.start()):
        return 7

    return None


@dataclass(frozen=True)
class HorizonResolution:
    eff_horizon: int
    requested_days: int | None
    is_long_term: bool
    items: list[SkuInputItem]
    meta: dict[str, dict[str, Any]]


def _long_term_multiplier(req_days: int) -> float:
    if req_days >= 360 and (req_days % 365 == 0 or req_days == 360):
        return float(max(1, round(req_days / 365.0)) * 12)
    return float(req_days) / 30.0


def _long_term_limitation_note(req_days: int) -> str:
    return (
        f"Hệ thống dự báo của RetailPilot AI được tối ưu chính xác cho khung ngắn hạn 7, 14 hoặc 30 ngày "
        f"để phục vụ nhập hàng. Không có mô hình dự báo chính xác cho {req_days} ngày tới; "
        f"con số quy đổi dài hạn chỉ là ước tính tham khảo theo mức bán trung bình 30 ngày gần nhất "
        f"(chưa tính mùa vụ, lễ Tết hay biến động danh mục)."
    )


def _resolve_requested_horizon(
    ctx: CopilotToolContext,
    arg_horizon: int | None,
    *,
    risk_level: str = "expected",
) -> HorizonResolution:
    """Resolve effective {7, 14, 30} horizon + long-term flag from tool arg and latest_question."""
    parsed_q_h = parse_requested_horizon_days(ctx.latest_question)
    if parsed_q_h is not None:
        q_folded = fold_vi(ctx.latest_question)
        multi_horizon_hits = re.findall(r"\b\d{1,3}\s*(?:ngay|tuan|thang|nam)\b", q_folded)
        is_compare_multi = ("so sanh" in q_folded or "vs" in q_folded) and len(set(multi_horizon_hits)) >= 2
        if arg_horizon is None:
            requested_h: int | None = parsed_q_h
        elif parsed_q_h > 30 and arg_horizon <= 30 and not is_compare_multi:
            requested_h = parsed_q_h
        elif arg_horizon == ctx.horizon_days and parsed_q_h != ctx.horizon_days and not is_compare_multi:
            requested_h = parsed_q_h
        else:
            requested_h = arg_horizon
    else:
        requested_h = arg_horizon

    if requested_h is not None and requested_h > 30:
        req_days = min(1825, int(requested_h))
        eff_horizon, eff_items, eff_meta = _resolve_horizon_context(ctx, 30, risk_level=risk_level)
        return HorizonResolution(
            eff_horizon=eff_horizon,
            requested_days=req_days,
            is_long_term=True,
            items=eff_items,
            meta=eff_meta,
        )

    target_h: int | None = None
    if requested_h is not None:
        if requested_h <= 10:
            target_h = 7
        elif requested_h <= 21:
            target_h = 14
        else:
            target_h = 30
    eff_horizon, eff_items, eff_meta = _resolve_horizon_context(ctx, target_h, risk_level=risk_level)
    return HorizonResolution(
        eff_horizon=eff_horizon,
        requested_days=requested_h,
        is_long_term=False,
        items=eff_items,
        meta=eff_meta,
    )


def _resolve_horizon_context(
    ctx: CopilotToolContext,
    target_horizon: int | None,
    *,
    risk_level: str = "expected",
) -> tuple[int, list[SkuInputItem], dict[str, dict[str, Any]]]:
    eff_horizon = int(target_horizon) if target_horizon in VALID_HORIZONS else ctx.horizon_days
    norm_risk = "expected" if risk_level == "balanced" else str(risk_level or "expected").strip().lower()
    if norm_risk not in {"conservative", "expected", "optimistic"}:
        norm_risk = "expected"

    if (eff_horizon != ctx.horizon_days or norm_risk != "expected") and ctx.snapshot_dict:
        try:
            scaled_items, scaled_meta = scale_horizon_items(
                ctx.snapshot_dict,
                horizon_days=eff_horizon,
                risk_level=norm_risk,
                sku_overrides=ctx.sku_overrides,
            )
            if scaled_meta:
                return eff_horizon, scaled_items, scaled_meta
        except ValueError:
            pass
    return ctx.horizon_days, list(ctx.items), dict(ctx.meta)


def _score_sku_matches(meta: dict[str, dict[str, Any]], query: str) -> list[tuple[int, str, dict[str, Any]]]:
    q_fold = fold_vi(query)
    if not q_fold:
        return []
    tokens = [tok for tok in re.split(r"[^a-z0-9]+", q_fold) if len(tok) >= 2]
    scored: list[tuple[int, str, dict[str, Any]]] = []

    for sku, m in meta.items():
        hay = fold_vi(f"{sku} {m.get('product_name', '')} {m.get('supplier', '')}")
        sku_f = fold_vi(sku)
        name_f = fold_vi(str(m.get("product_name") or ""))
        score = 0
        if q_fold == sku_f:
            score += 140
        elif q_fold in name_f:
            score += 100
        elif q_fold in hay:
            score += 60
        for tok in tokens:
            if tok == sku_f or tok in name_f:
                score += 15
            elif tok in hay:
                score += 5
        if score > 0:
            scored.append((score, sku, m))

    scored.sort(key=lambda r: (-r[0], _safe_days_of_cover(r[2], 999.0), r[1]))
    return scored


def _resolve_sku_identifier(meta: dict[str, dict[str, Any]], raw_ref: Any) -> str | None:
    ref_clean = str(raw_ref or "").strip()
    if not ref_clean:
        return None
    if ref_clean in meta:
        return ref_clean
    ref_fold = fold_vi(ref_clean)
    exact_code = [k for k in meta.keys() if fold_vi(k) == ref_fold]
    if len(exact_code) == 1:
        return exact_code[0]
    scored = _score_sku_matches(meta, ref_clean)
    if scored and scored[0][0] >= 100:
        return scored[0][1]
    return None


def _match_supplier_skus(meta: dict[str, dict[str, Any]], supplier_query: str) -> tuple[set[str], str | None]:
    sup_clean = str(supplier_query or "").strip()
    if not sup_clean:
        return set(), None
    sup_fold = fold_vi(sup_clean)
    exact = {sku for sku, m in meta.items() if fold_vi(str(m.get("supplier") or "")) == sup_fold}
    matched = exact or {
        sku for sku, m in meta.items() if sup_fold and sup_fold in fold_vi(str(m.get("supplier") or ""))
    }
    if not matched:
        return set(), None
    canonical_names = sorted({str(meta[s].get("supplier") or "Nhà cung cấp chung").strip() for s in matched})
    return matched, ", ".join(canonical_names)


def _scrub_vnd_text(text: str) -> str:
    return _VND_TEXT_RE.sub("[SO_TIEN_ẨN]", str(text or ""))


@dataclass
class CopilotToolContext:
    """Server-side authenticated execution context injected into every DB tool (never from LLM)."""

    db: Session
    store: Store
    user_role: str
    items: list[SkuInputItem]
    meta: dict[str, dict[str, Any]]
    snapshot_dict: dict[str, Any]
    horizon_days: int
    mask_cost_for_llm: bool = True
    user: Any = None
    session_id: int | None = None
    sku_overrides: dict[str, Any] | None = None
    pos_ctx: dict[str, Any] | None = None
    latest_question: str = ""
    current_budget_vnd: float | None = None

    @property
    def can_view_financials(self) -> bool:
        return normalize_role(self.user_role) == "owner"


@dataclass
class ToolExecResult:
    """Structured execution envelope for Copilot v3 tools."""

    allowed: bool
    llm_payload: dict[str, Any]
    cards: list[dict[str, Any]] = field(default_factory=list)
    actions: list[CopilotCtaOut] = field(default_factory=list)
    stop_loop: bool = False
    step_label: str = ""


def get_openai_tool_schemas(
    user_role: str,
    *,
    allow_masked_tokens: bool = False,
) -> list[dict[str, Any]]:
    """Return OpenAI-compatible function schemas for all 17 v3 tools strictly filtered by RBAC role.

    Notice NO tool ever accepts `store_id`, `user_id`, or raw SQL parameters.
    """
    role = normalize_role(user_role)
    allowed = ALLOWED_TOOLS_BY_ROLE[role]
    is_owner = role == "owner"

    def _money_prop(base_desc: str) -> dict[str, Any]:
        if allow_masked_tokens:
            return {
                "type": ["number", "string"],
                "description": (
                    f"{base_desc} Có thể truyền chuỗi mã ẩn dạng '[TIEN_1]', '[TIEN_2]' "
                    "khi cửa hàng đang bật chế độ Che giá vốn."
                ),
            }
        return {
            "type": "number",
            "description": base_desc,
        }

    query_status_enum = (
        ["all", "low", "overstock", "healthy", "negative_margin", "missing_cost"]
        if is_owner
        else ["all", "low", "overstock", "healthy", "missing_cost"]
    )
    query_sort_enum = (
        ["days_of_cover", "demand", "capital", "margin_pct", "revenue"]
        if is_owner
        else ["days_of_cover", "demand"]
    )
    query_props: dict[str, Any] = {
        "status": {
            "type": "string",
            "enum": query_status_enum,
            "description": "Nhóm trạng thái tồn kho hoặc dữ liệu cần lọc.",
            "default": "all",
        },
        "supplier": {
            "type": "string",
            "description": "Tên nhà cung cấp cần lọc (tùy chọn).",
        },
        "only_no_incoming": {
            "type": "boolean",
            "description": "Chỉ lấy các mặt hàng hiện chưa có hàng đang về (incoming_stock = 0).",
            "default": False,
        },
        "max_days_of_cover": {
            "type": "number",
            "description": "Số ngày đủ bán tối đa (ví dụ 5 để lấy hàng sắp hết trong 5 ngày).",
        },
        "min_days_of_cover": {
            "type": "number",
            "description": "Số ngày đủ bán tối thiểu (ví dụ 45 để lấy hàng tồn lâu).",
        },
        "sort_by": {
            "type": "string",
            "enum": query_sort_enum,
            "description": "Tiêu chí sắp xếp danh sách mặt hàng.",
            "default": "days_of_cover",
        },
        "sort_dir": {
            "type": "string",
            "enum": ["asc", "desc"],
            "description": "Chiều sắp xếp: 'asc' (tăng dần) hoặc 'desc' (giảm dần).",
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 20,
            "description": "Số lượng mặt hàng tối đa trả về (1 đến 20, mặc định 10).",
            "default": 10,
        },
        "horizon_days": {
            "type": "integer",
            "minimum": 7,
            "maximum": 365,
            "description": (
                "Khung ngày dự báo nhu cầu/doanh thu (7, 14, 30 cho dự báo chính xác; "
                "90, 180, 365 khi người dùng hỏi theo quý/6 tháng/năm để lấy mốc 30 ngày kèm ước tính tham khảo)."
            ),
        },
    }
    if is_owner:
        query_props["min_margin_pct"] = {
            "type": "number",
            "description": "Lọc mặt hàng có biên lợi nhuận tối thiểu theo % (chỉ Chủ cửa hàng).",
        }

    zalo_props: dict[str, Any] = {
        "supplier": {
            "type": "string",
            "description": "Tên nhà cung cấp nhận tin nhắn đặt hàng qua Zalo.",
        },
        "items": {
            "type": "array",
            "description": "Danh sách mặt hàng và số lượng cần đặt (tùy chọn; bỏ trống sẽ lấy các món sắp hết của nhà cung cấp).",
            "items": {
                "type": "object",
                "properties": {
                    "sku": {"type": "string", "description": "Mã hàng hoặc tên mặt hàng."},
                    "qty": {"type": "integer", "minimum": 1, "description": "Số lượng cần đặt."},
                },
                "required": ["sku", "qty"],
            },
        },
        "note": {
            "type": "string",
            "description": "Ghi chú giao hàng thêm vào cuối tin nhắn (tùy chọn).",
        },
    }
    if is_owner:
        zalo_props["order_code"] = {
            "type": "string",
            "description": "Mã đơn nhập đã chốt (ví dụ '#00001') để soạn tin từ đúng đơn đó (chỉ Chủ cửa hàng).",
        }

    all_schemas: dict[str, dict[str, Any]] = {
        # --- Group 1: Read & Analytics (8 tools) ---
        "lookup_sku": {
            "type": "function",
            "function": {
                "name": "lookup_sku",
                "description": (
                    "Tra cứu chi tiết 1 hoặc vài mặt hàng cụ thể trong kho của cửa hàng theo tên hoặc mã hàng "
                    "(tồn kho hiện tại, số ngày đủ bán, hàng đang về, sức bán dự kiến, nhà cung cấp, quy cách)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Tên mặt hàng hoặc mã hàng cần tìm, ví dụ: 'Mì Hảo Hảo', 'Sữa tươi Vinamilk'.",
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 15,
                            "description": "Số lượng kết quả tối đa (mặc định 5).",
                            "default": 5,
                        },
                        "horizon_days": {
                            "type": "integer",
                            "minimum": 7,
                            "maximum": 365,
                            "description": (
                                "Khung ngày dự báo sức bán của mặt hàng (7, 14, 30 cho dự báo chính xác; "
                                "90, 180, 365 khi người dùng hỏi theo quý/6 tháng/năm)."
                            ),
                        },
                    },
                    "required": ["query"],
                },
            },
        },
        "query_products": {
            "type": "function",
            "function": {
                "name": "query_products",
                "description": (
                    "Lọc và xếp hạng linh hoạt danh mục mặt hàng của cửa hàng theo trạng thái tồn kho, nhà cung cấp, "
                    "hàng đang về, số ngày đủ bán, hàng thiếu giá vốn hoặc tiêu chí sắp xếp."
                ),
                "parameters": {
                    "type": "object",
                    "properties": query_props,
                },
            },
        },
        "compare_skus": {
            "type": "function",
            "function": {
                "name": "compare_skus",
                "description": (
                    "So sánh song song 2 đến 5 mặt hàng trên cùng khung ngày kế hoạch "
                    "(tồn kho, hàng đang về, số ngày đủ bán, nhu cầu dự kiến, nhà cung cấp và chỉ số lãi với Chủ cửa hàng)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "queries": {
                            "type": "array",
                            "minItems": 2,
                            "maxItems": 5,
                            "items": {"type": "string"},
                            "description": "Danh sách 2 đến 5 tên mặt hàng hoặc mã hàng cần so sánh.",
                        },
                        "horizon_days": {
                            "type": "integer",
                            "minimum": 7,
                            "maximum": 365,
                            "description": "Khung ngày đối chiếu (7, 14 hoặc 30 ngày; nếu vượt 30 ngày hệ thống đối chiếu ở mốc 30 ngày kèm lưu ý).",
                        },
                    },
                    "required": ["queries"],
                },
            },
        },
        "get_monthly_sales": {
            "type": "function",
            "function": {
                "name": "get_monthly_sales",
                "description": (
                    "Tổng hợp doanh thu lịch sử theo tháng và doanh thu/sản lượng dự báo của cửa hàng. "
                    "Bắt buộc truyền `horizon_days` khớp với khoảng thời gian người dùng hỏi "
                    "(7 = tuần tới, 14 = 2 tuần tới, 30 = tháng tới, 90 = quý tới, 180 = 6 tháng tới, 365 = năm tới)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "month": {
                            "type": "string",
                            "description": "Tháng cụ thể dạng YYYY-MM (tùy chọn, bỏ trống để lấy các tháng gần nhất).",
                        },
                        "horizon_days": {
                            "type": "integer",
                            "minimum": 7,
                            "maximum": 365,
                            "description": (
                                "Số ngày dự báo người dùng hỏi (7, 14, 30 cho dự báo chính xác; "
                                "90, 180, 365 cho quý/6 tháng/năm để nhận mốc 30 ngày kèm ước tính quy đổi tham khảo)."
                            ),
                        },
                        "include_forecast_bar": {
                            "type": "boolean",
                            "description": "Có hiển thị thêm cột doanh thu dự báo trên biểu đồ hay không.",
                            "default": True,
                        },
                    },
                },
            },
        },
        "get_purchase_orders": {
            "type": "function",
            "function": {
                "name": "get_purchase_orders",
                "description": (
                    "Tra cứu lịch sử các đơn nhập hàng đã chốt trên RetailPilot (theo mã đơn #00001 hoặc các đơn gần nhất) "
                    "gồm danh sách nhà cung cấp, tổng tiền và trạng thái phiếu tạm KiotViet."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "order_code": {
                            "type": "string",
                            "description": "Mã đơn nhập hàng, ví dụ '#00001' (tùy chọn).",
                        },
                        "status": {
                            "type": "string",
                            "description": "Lọc theo trạng thái đơn nhập (ví dụ 'confirmed', 'received').",
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 10,
                            "description": "Số đơn gần nhất cần lấy (mặc định 5).",
                            "default": 5,
                        },
                    },
                },
            },
        },
        "get_store_suppliers": {
            "type": "function",
            "function": {
                "name": "get_store_suppliers",
                "description": (
                    "Thống kê danh sách nhà cung cấp hiện có của cửa hàng kèm số mặt hàng, số món sắp hết, "
                    "số món đang ôm vốn và thời gian giao hàng."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        "get_data_quality_and_sync": {
            "type": "function",
            "function": {
                "name": "get_data_quality_and_sync",
                "description": (
                    "Kiểm tra thời điểm đồng bộ KiotViet gần nhất, chi nhánh, lịch đồng bộ tự động, "
                    "số mặt hàng đang phân tích / tổng danh mục, danh sách mã thiếu giá vốn và phương pháp dự báo."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                },
            },
        },
        "search_product_guide": {
            "type": "function",
            "function": {
                "name": "search_product_guide",
                "description": (
                    "Tra cứu hướng dẫn sử dụng RetailPilot AI và kết nối KiotViet "
                    "(lấy Client ID/Mã bảo mật, xử lý mã thiếu giá vốn, dự báo, chốt đơn, xuất Excel/phiếu tạm PN, phân quyền, bảo mật AI, gói cước)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Câu hỏi hoặc từ khóa cần tìm trong kho hướng dẫn.",
                        },
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 5,
                            "description": "Số bài hướng dẫn tối đa trả về (mặc định 3).",
                            "default": 3,
                        },
                    },
                    "required": ["query"],
                },
            },
        },
        # --- Group 2: What-If Optimization (1 tool) ---
        "simulate_scenario": {
            "type": "function",
            "function": {
                "name": "simulate_scenario",
                "description": (
                    "Chạy mô phỏng tối ưu chia vốn nhập hàng theo mức ngân sách, khung ngày, mức dự phòng, "
                    "biến động giả định giá nhập/giá bán/sức mua và bộ lọc nhà cung cấp hoặc mã hàng."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "budget_vnd": _money_prop("Số tiền vốn dự kiến tính bằng VNĐ, ví dụ 4000000."),
                        "horizon_days": {
                            "type": "integer",
                            "enum": [7, 14, 30],
                            "description": "Khung kế hoạch nhập hàng (7, 14 hoặc 30 ngày).",
                        },
                        "cost_delta_pct": {
                            "type": "number",
                            "minimum": -50,
                            "maximum": 100,
                            "description": "Giả định giá nhập tăng/giảm theo % (từ -50 đến 100, ví dụ 5 là tăng 5%).",
                            "default": 0,
                        },
                        "price_delta_pct": {
                            "type": "number",
                            "minimum": -50,
                            "maximum": 100,
                            "description": "Giả định giá bán tăng/giảm theo % (từ -50 đến 100).",
                            "default": 0,
                        },
                        "demand_delta_pct": {
                            "type": "number",
                            "minimum": -80,
                            "maximum": 200,
                            "description": "Giả định sức mua tăng/giảm theo % (từ -80 đến 200, ví dụ 20 là tăng 20%).",
                            "default": 0,
                        },
                        "risk_level": {
                            "type": "string",
                            "enum": ["conservative", "expected", "optimistic"],
                            "description": "Mức dự phòng nhu cầu: thận trọng, trung bình hoặc lạc quan.",
                            "default": "expected",
                        },
                        "supplier_filter": {
                            "type": "string",
                            "description": "Chỉ chạy mô phỏng cho các mặt hàng thuộc một nhà cung cấp cụ thể (tùy chọn).",
                        },
                        "exclude_skus": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Danh sách mã hàng cần loại trừ khỏi đợt mô phỏng (tùy chọn).",
                        },
                        "include_only_skus": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Chỉ chạy mô phỏng trong danh sách mã hàng được chỉ định (tùy chọn).",
                        },
                    },
                    "required": ["budget_vnd"],
                },
            },
        },
        # --- Group 3: Smart UX & HITL Action Proposals (8 tools) ---
        "ask_clarification": {
            "type": "function",
            "function": {
                "name": "ask_clarification",
                "description": (
                    "CHỈ gọi khi yêu cầu tra cứu/nhập hàng/so sánh hoặc mô phỏng ngân sách thực sự bị mơ hồ "
                    "(ví dụ có nhiều mặt hàng trùng tên hoặc chưa rõ mức tiền). "
                    "TUYỆT ĐỐI KHÔNG gọi cho lời chào, câu hỏi về tên người dùng/tên cửa hàng, hoặc tư vấn bán lẻ chung."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                            "description": "Câu hỏi làm rõ ngắn gọn bằng tiếng Việt.",
                        },
                        "options": {
                            "type": "array",
                            "minItems": 2,
                            "maxItems": 4,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "label": {"type": "string", "description": "Nhãn hiển thị trên nút chọn."},
                                    "value": {"type": "string", "description": "Nội dung tin nhắn gửi đi khi bấm chọn."},
                                },
                                "required": ["label", "value"],
                            },
                            "description": "Danh sách 2 đến 4 lựa chọn nhanh.",
                        },
                    },
                    "required": ["question", "options"],
                },
            },
        },
        "navigate_screen": {
            "type": "function",
            "function": {
                "name": "navigate_screen",
                "description": (
                    "Tạo nút mở nhanh đúng màn hình chức năng nội bộ của RetailPilot AI kèm bộ lọc an toàn."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "screen": {
                            "type": "string",
                            "enum": ["home", "orders", "inventory", "forecast", "account", "connect"],
                            "description": "Tên màn hình nội bộ cần mở.",
                        },
                        "filters": {
                            "type": "object",
                            "description": "Bộ lọc tùy chọn an toàn gắn vào đường dẫn.",
                            "properties": {
                                "status": {"type": "string"},
                                "q": {"type": "string"},
                                "tab": {"type": "string"},
                                "section": {"type": "string"},
                            },
                        },
                        "label": {
                            "type": "string",
                            "description": "Nhãn tiếng Việt hiển thị trên nút điều hướng.",
                        },
                    },
                    "required": ["screen"],
                },
            },
        },
        "draft_zalo_message": {
            "type": "function",
            "function": {
                "name": "draft_zalo_message",
                "description": (
                    "Soạn tin nhắn đặt hàng tiếng Việt gọn, lịch sự sẵn gửi Zalo cho nhà cung cấp "
                    "(tự động ẩn hoàn toàn giá tiền đối với tài khoản Nhân viên)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": zalo_props,
                    "required": ["supplier"],
                },
            },
        },
        "propose_order_draft": {
            "type": "function",
            "function": {
                "name": "propose_order_draft",
                "description": (
                    "Tạo thẻ xem trước đề xuất áp dụng bản nháp đơn nhập sang trang Lên đơn (/app/orders) "
                    "để Chủ cửa hàng kiểm tra và bấm Xác nhận."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "budget_vnd": _money_prop("Ngân sách nhập hàng tính bằng VNĐ."),
                        "horizon_days": {
                            "type": "integer",
                            "enum": [7, 14, 30],
                            "description": "Khung kế hoạch nhập hàng (7, 14 hoặc 30 ngày).",
                        },
                        "supplier_filter": {
                            "type": "string",
                            "description": "Lọc chỉ lập bản nháp cho một nhà cung cấp cụ thể (tùy chọn).",
                        },
                        "item_overrides": {
                            "type": "array",
                            "description": "Danh sách mã hàng và số lượng chỉnh tay tùy chọn.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sku": {"type": "string"},
                                    "qty": {"type": "integer", "minimum": 0},
                                },
                                "required": ["sku", "qty"],
                            },
                        },
                        "override_mode": {
                            "type": "string",
                            "enum": ["merge", "only_listed"],
                            "description": "'merge' để gộp lên phương án tối ưu; 'only_listed' để chỉ lấy đúng các mã nêu ra.",
                            "default": "merge",
                        },
                    },
                    "required": ["budget_vnd", "horizon_days"],
                },
            },
        },
        "propose_confirm_purchase_order": {
            "type": "function",
            "function": {
                "name": "propose_confirm_purchase_order",
                "description": (
                    "Tạo thẻ xem trước chốt lưu đơn nhập hàng trên RetailPilot AI (chưa đẩy sang KiotViet). "
                    "Hệ thống tự kiểm tra biên lãi âm, làm tròn quy cách đóng gói và số lượng đặt tối thiểu, đồng thời tính lại toàn bộ số tiền."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "horizon_days": {
                            "type": "integer",
                            "enum": [7, 14, 30],
                            "description": "Khung kế hoạch nhập hàng (7, 14 hoặc 30 ngày).",
                        },
                        "budget_vnd": _money_prop("Ngân sách mục tiêu tính bằng VNĐ."),
                        "items": {
                            "type": "array",
                            "minItems": 1,
                            "description": "Danh sách mã hàng và số lượng cần chốt đơn.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sku": {"type": "string", "description": "Mã hàng của mặt hàng."},
                                    "qty": {"type": "integer", "minimum": 1, "description": "Số lượng muốn đặt."},
                                },
                                "required": ["sku", "qty"],
                            },
                        },
                        "note": {
                            "type": "string",
                            "description": "Ghi chú ngắn lưu kèm đơn nhập (tùy chọn).",
                        },
                    },
                    "required": ["horizon_days", "budget_vnd", "items"],
                },
            },
        },
        "propose_sku_override": {
            "type": "function",
            "function": {
                "name": "propose_sku_override",
                "description": (
                    "Tạo thẻ xem trước đối chiếu Trước -> Sau để Chủ cửa hàng xác nhận cập nhật thông số mặt hàng "
                    "(nhà cung cấp, giá nhập, quy cách đóng gói hoặc số lượng đặt tối thiểu)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "changes": {
                            "type": "array",
                            "minItems": 1,
                            "description": "Danh sách mặt hàng và các thông số cần cập nhật.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sku": {"type": "string", "description": "Mã hàng cần cập nhật."},
                                    "supplier_name": {"type": "string", "description": "Tên nhà cung cấp mới (tùy chọn)."},
                                    "purchase_unit_cost": _money_prop("Giá nhập mới trên mỗi đơn vị tính bằng VNĐ (tùy chọn)."),
                                    "pack_size": {
                                        "type": "integer",
                                        "minimum": 1,
                                        "description": "Quy cách đóng gói / bội số đặt hàng (tùy chọn).",
                                    },
                                    "minimum_order_qty": {
                                        "type": "integer",
                                        "minimum": 1,
                                        "description": "Số lượng đặt tối thiểu (tùy chọn).",
                                    },
                                },
                                "required": ["sku"],
                            },
                        },
                    },
                    "required": ["changes"],
                },
            },
        },
        "propose_pos_sync": {
            "type": "function",
            "function": {
                "name": "propose_pos_sync",
                "description": (
                    "Tạo thẻ xem trước kích hoạt đồng bộ lại dữ liệu bán hàng và tồn kho từ KiotViet để Chủ cửa hàng xác nhận."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "full_resync": {
                            "type": "boolean",
                            "description": "True để đồng bộ lại toàn bộ lịch sử 12 tháng; False để đồng bộ dữ liệu mới nhất.",
                            "default": False,
                        },
                    },
                },
            },
        },
        "propose_store_memory": {
            "type": "function",
            "function": {
                "name": "propose_store_memory",
                "description": (
                    "Tạo thẻ xem trước để Chủ cửa hàng xác nhận lưu mới hoặc xóa một quy tắc riêng của cửa hàng."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "operation": {
                            "type": "string",
                            "enum": ["save", "delete"],
                            "description": "'save' để lưu quy tắc mới, 'delete' để xóa quy tắc theo mã.",
                        },
                        "category": {
                            "type": "string",
                            "enum": ["purchasing_rule", "supplier_pref", "budget_pref", "store_note"],
                            "description": "Nhóm quy tắc cửa hàng.",
                            "default": "purchasing_rule",
                        },
                        "content": {
                            "type": "string",
                            "description": "Nội dung quy tắc ngắn gọn (tối đa 500 ký tự, bắt buộc khi operation='save').",
                        },
                        "memory_id": {
                            "type": "integer",
                            "description": "Mã quy tắc cần xóa (bắt buộc khi operation='delete').",
                        },
                    },
                    "required": ["operation"],
                },
            },
        },
    }
    return [schema for name, schema in all_schemas.items() if name in allowed]


def _serialize_sku_row(
    sku: str,
    m: dict[str, Any],
    *,
    include_financials: bool,
    include_margin: bool = False,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "sku": sku,
        "product_name": str(m.get("product_name") or sku),
        "unit": str(m.get("unit") or "Đơn vị"),
        "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
        "status": _status_of(m),
        "opening_stock": round(float(m.get("opening_stock") or 0.0), 2),
        "incoming_stock": round(float(m.get("incoming_stock") or 0.0), 2),
        "days_of_cover": round(_safe_days_of_cover(m, 0.0), 1),
        "scaled_demand": round(float(m.get("scaled_demand") or 0.0), 1),
        "pack_size": int(m.get("pack_size") or 1),
        "minimum_order_qty": int(m.get("minimum_order_qty") or 1),
        "lead_time_days": int(m.get("lead_time_days") or 2),
        "reason": str(m.get("reason") or ""),
    }
    if include_margin:
        row["margin_pct"] = round(_margin_pct(m), 1)
        row["is_negative_margin"] = _is_negative_margin(m)
    if include_financials:
        row["purchase_unit_cost_vnd"] = round(float(m.get("purchase_unit_cost") or 0.0), 0)
        row["ref_price_vnd"] = round(float(m.get("ref_price") or 0.0), 0)
        row["capital_vnd"] = round(float(m.get("capital_vnd") or 0.0), 0)
        row["projected_revenue_vnd"] = round(
            float(m.get("scaled_demand") or 0.0) * float(m.get("ref_price") or 0.0), 0
        )
    return row


# ---------------------------------------------------------------------------
# Group 1 — Read & Analytics Tools
# ---------------------------------------------------------------------------


def tool_lookup_sku(
    ctx: CopilotToolContext,
    query: str,
    limit: int = 5,
    horizon_days: int | None = None,
    *,
    for_llm: bool = False,
) -> dict[str, Any]:
    include_fin = ctx.can_view_financials and not (for_llm and ctx.mask_cost_for_llm)
    hr = _resolve_requested_horizon(ctx, horizon_days)
    active_meta = hr.meta
    scored = _score_sku_matches(active_meta, query)
    if scored and scored[0][0] >= 100:
        min_score = max(100, int(scored[0][0] * 0.6))
        scored = [r for r in scored if r[0] >= min_score]
    cap = max(1, min(int(limit or 5), 15))
    matches: list[dict[str, Any]] = []
    mult = _long_term_multiplier(hr.requested_days) if (hr.is_long_term and hr.requested_days) else 1.0
    for _, sku, m in scored[:cap]:
        row = _serialize_sku_row(
            sku,
            m,
            include_financials=include_fin,
            include_margin=include_fin,
        )
        if hr.is_long_term and hr.requested_days is not None:
            d30 = float(row.pop("scaled_demand", 0.0))
            row["exact_30d_scaled_demand"] = round(d30, 1)
            row["rough_extrapolated_demand"] = round(d30 * mult, 1)
            if include_fin and "projected_revenue_vnd" in row:
                r30 = float(row.pop("projected_revenue_vnd", 0.0))
                row["exact_30d_projected_revenue_vnd"] = round(r30)
                row["rough_extrapolated_revenue_vnd"] = round(r30 * mult)
        matches.append(row)

    out: dict[str, Any] = {
        "query": query,
        "horizon_days": hr.eff_horizon,
        "forecast_horizon_days": hr.eff_horizon,
        "is_long_term_extrapolation": hr.is_long_term,
        "match_count": len(matches),
        "items": matches,
    }
    if hr.is_long_term and hr.requested_days is not None:
        out["requested_horizon_days"] = hr.requested_days
        out["model_limitation_note"] = _long_term_limitation_note(hr.requested_days)
    return out


def tool_get_inventory_summary(
    ctx: CopilotToolContext,
    status: str = "all",
    supplier: str | None = None,
    limit: int = 10,
    *,
    for_llm: bool = False,
) -> dict[str, Any]:
    status_norm = status if status in {"all", "low", "overstock", "healthy"} else "all"
    sup_fold = fold_vi(supplier or "")
    include_fin = ctx.can_view_financials and not (for_llm and ctx.mask_cost_for_llm)

    counts = {"all": len(ctx.meta), "low": 0, "overstock": 0, "healthy": 0}
    filtered: list[tuple[str, dict[str, Any]]] = []
    total_overstock_cap = 0.0

    for sku, m in ctx.meta.items():
        st = _status_of(m)
        counts[st] += 1
        if st == "overstock":
            total_overstock_cap += float(m.get("capital_vnd") or 0.0)
        if status_norm != "all" and st != status_norm:
            continue
        if sup_fold and sup_fold not in fold_vi(str(m.get("supplier") or "")):
            continue
        filtered.append((sku, m))

    if status_norm == "overstock":
        filtered.sort(
            key=lambda r: (
                -float(r[1].get("capital_vnd") or 0.0),
                -_safe_days_of_cover(r[1], 0.0),
                r[0],
            )
        )
    else:
        filtered.sort(
            key=lambda r: (
                _safe_days_of_cover(r[1], 999.0),
                -float(r[1].get("scaled_demand") or 0.0),
                r[0],
            )
        )

    cap = max(1, min(int(limit or 10), 20))
    out: dict[str, Any] = {
        "status_filter": status_norm,
        "supplier_filter": supplier or None,
        "counts": counts,
        "matched_count": len(filtered),
        "items": [
            _serialize_sku_row(
                sku,
                m,
                include_financials=include_fin,
                include_margin=include_fin,
            )
            for sku, m in filtered[:cap]
        ],
    }
    if include_fin:
        out["overstock_capital_vnd"] = round(total_overstock_cap, 0)
    return out


def tool_query_products(
    ctx: CopilotToolContext,
    *,
    status: str = "all",
    supplier: str | None = None,
    only_no_incoming: bool = False,
    min_margin_pct: float | None = None,
    max_days_of_cover: float | None = None,
    min_days_of_cover: float | None = None,
    sort_by: str = "days_of_cover",
    sort_dir: str | None = None,
    limit: int = 10,
    horizon_days: int | None = None,
    for_llm: bool = False,
) -> ToolExecResult:
    """Filter and rank store catalog across inventory, supplier, margin, and missing-cost dimensions."""
    can_fin = ctx.can_view_financials
    include_fin_llm = can_fin and not (for_llm and ctx.mask_cost_for_llm)
    status_norm = str(status or "all").strip().lower()
    if status_norm not in _VALID_QUERY_STATUSES:
        status_norm = "all"
    cap = max(1, min(int(_to_int(limit) or 10), 20))

    # Staff RBAC: never reveal negative-margin SKUs
    if not can_fin and status_norm == "negative_margin":
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "status_filter": "negative_margin",
                "matched_count": 0,
                "items": [],
                "note": "Tài khoản nhân viên không có quyền lọc mặt hàng theo biên lợi nhuận.",
            },
            cards=[],
            actions=[],
            step_label=get_tool_step_label("query_products"),
        )

    # Special missing_cost branch reading pos_ctx["missing_cost_skus"]
    if status_norm == "missing_cost":
        pos_ctx = ctx.pos_ctx if ctx.pos_ctx is not None else load_store_pos_context(ctx.db, ctx.store)
        missing_rows = list(pos_ctx.get("missing_cost_skus") or [])
        sup_fold = fold_vi(supplier or "")
        if sup_fold:
            missing_rows = [
                r for r in missing_rows
                if sup_fold in fold_vi(str(r.get("supplier") or ""))
            ]
        sliced = missing_rows[:cap]
        llm_items = [
            {
                "sku": str(r.get("sku") or ""),
                "product_name": str(r.get("product_name") or r.get("sku") or ""),
                "reason": str(r.get("reason") or "Thiếu giá vốn trên KiotViet"),
            }
            for r in sliced
        ]
        card_rows = [
            {
                "sku": it["sku"],
                "product_name": it["product_name"],
                "unit": "",
                "supplier": "",
                "badge": "Thiếu giá vốn",
                "note": it["reason"],
            }
            for it in llm_items
        ]
        cards = (
            [
                {
                    "card_type": "product_ranking",
                    "data": {
                        "title": f"Mặt hàng thiếu giá vốn trên KiotViet ({len(missing_rows)})",
                        "subtitle": "Cập nhật giá vốn > 0đ trên KiotViet rồi đồng bộ lại để đưa vào phân tích.",
                        "ranking_kind": "missing_cost",
                        "rows": card_rows,
                        "can_view_financials": can_fin,
                    },
                }
            ]
            if card_rows
            else []
        )
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "status_filter": "missing_cost",
                "matched_count": len(missing_rows),
                "items": llm_items,
            },
            cards=cards,
            actions=[
                CopilotCtaOut(
                    type="navigate",
                    label="Mở báo cáo chất lượng dữ liệu",
                    path="/app/settings?section=kiotviet",
                    variant="primary",
                )
            ],
            step_label=f"Đã lọc {len(missing_rows)} mặt hàng thiếu giá vốn",
        )

    # Normal catalog multi-filter + sort
    hr = _resolve_requested_horizon(ctx, horizon_days)
    active_meta = hr.meta
    eff_horizon = hr.eff_horizon
    sup_fold = fold_vi(supplier or "")
    eff_min_margin = _to_float(min_margin_pct) if can_fin else None
    eff_max_doc = _to_float(max_days_of_cover)
    eff_min_doc = _to_float(min_days_of_cover)

    eff_sort_by = str(sort_by or "days_of_cover").strip().lower()
    if eff_sort_by not in _VALID_SORT_FIELDS:
        eff_sort_by = "days_of_cover"
    if not can_fin and eff_sort_by in _FINANCIAL_SORT_FIELDS:
        eff_sort_by = "days_of_cover"

    raw_dir = str(sort_dir or "").strip().lower()
    if raw_dir in {"asc", "desc"}:
        eff_sort_dir = raw_dir
        # If Staff requested a financial sort that fell back to days_of_cover, prefer urgent asc unless explicitly days_of_cover
        if not can_fin and str(sort_by or "").strip().lower() in _FINANCIAL_SORT_FIELDS:
            eff_sort_dir = "asc"
    else:
        eff_sort_dir = "asc" if eff_sort_by == "days_of_cover" else "desc"

    counts = {"all": len(active_meta), "low": 0, "overstock": 0, "healthy": 0}
    if can_fin:
        counts["negative_margin"] = 0
    total_overstock_cap = 0.0
    filtered: list[tuple[str, dict[str, Any]]] = []

    for sku, m in active_meta.items():
        st = _status_of(m)
        counts[st] += 1
        neg = _is_negative_margin(m)
        if can_fin and neg:
            counts["negative_margin"] += 1
        if st == "overstock":
            total_overstock_cap += float(m.get("capital_vnd") or 0.0)

        if status_norm == "negative_margin":
            if not neg:
                continue
        elif status_norm != "all" and st != status_norm:
            continue

        if sup_fold and sup_fold not in fold_vi(str(m.get("supplier") or "")):
            continue
        if bool(only_no_incoming) and int(m.get("incoming_stock") or 0) > 0:
            continue

        doc = _safe_days_of_cover(m, 999.0)
        if eff_max_doc is not None and doc > eff_max_doc:
            continue
        if eff_min_doc is not None and doc < eff_min_doc:
            continue
        if eff_min_margin is not None and _margin_pct(m) < eff_min_margin:
            continue

        filtered.append((sku, m))

    def _metric_val(pair: tuple[str, dict[str, Any]]) -> float:
        _sku, row_m = pair
        if eff_sort_by == "days_of_cover":
            return _safe_days_of_cover(row_m, 999.0)
        if eff_sort_by == "demand":
            return float(row_m.get("scaled_demand") or 0.0)
        if eff_sort_by == "capital":
            return float(row_m.get("capital_vnd") or 0.0)
        if eff_sort_by == "margin_pct":
            return _margin_pct(row_m)
        if eff_sort_by == "revenue":
            return float(row_m.get("scaled_demand") or 0.0) * float(row_m.get("ref_price") or 0.0)
        return _safe_days_of_cover(row_m, 999.0)

    asc = eff_sort_dir == "asc"
    filtered.sort(
        key=lambda pair: (
            _metric_val(pair) if asc else -_metric_val(pair),
            _safe_days_of_cover(pair[1], 999.0),
            pair[0],
        )
    )

    sliced = filtered[:cap]
    mult = _long_term_multiplier(hr.requested_days) if (hr.is_long_term and hr.requested_days) else 1.0
    llm_items: list[dict[str, Any]] = []
    for sku, m in sliced:
        row = _serialize_sku_row(
            sku,
            m,
            include_financials=include_fin_llm,
            include_margin=include_fin_llm,
        )
        if hr.is_long_term and hr.requested_days is not None:
            d30 = float(row.pop("scaled_demand", 0.0))
            row["exact_30d_scaled_demand"] = round(d30, 1)
            row["rough_extrapolated_demand"] = round(d30 * mult, 1)
            if include_fin_llm and "projected_revenue_vnd" in row:
                r30 = float(row.pop("projected_revenue_vnd", 0.0))
                row["exact_30d_projected_revenue_vnd"] = round(r30)
                row["rough_extrapolated_revenue_vnd"] = round(r30 * mult)
        llm_items.append(row)

    # Build product_ranking UI card
    if status_norm == "overstock" or eff_sort_by == "capital":
        ranking_kind = "overstock"
    elif eff_sort_by in {"demand", "revenue"}:
        ranking_kind = "high_demand"
    else:
        ranking_kind = "low_stock"

    title_map = {
        "low": f"Mặt hàng sắp hết ({len(filtered)})",
        "overstock": f"Mặt hàng đang ôm vốn ({len(filtered)})",
        "healthy": f"Mặt hàng tồn kho ổn định ({len(filtered)})",
        "negative_margin": f"Mặt hàng biên lợi nhuận âm ({len(filtered)})",
        "all": f"Danh sách mặt hàng phù hợp ({len(filtered)})",
    }
    card_title = title_map.get(status_norm, f"Danh sách mặt hàng ({len(filtered)})")
    if supplier and supplier.strip():
        card_title = f"{card_title} · {supplier.strip()}"

    subtitle_by_sort = {
        "days_of_cover": "Sắp xếp theo số ngày đủ bán.",
        "demand": f"Sắp xếp theo sức bán dự kiến {eff_horizon} ngày.",
        "capital": "Sắp xếp theo giá trị vốn tồn kho.",
        "margin_pct": "Sắp xếp theo biên lợi nhuận (%).",
        "revenue": f"Sắp xếp theo doanh thu dự kiến {eff_horizon} ngày.",
    }
    card_rows: list[dict[str, Any]] = []
    for sku, m in sliced:
        st = _status_of(m)
        neg = _is_negative_margin(m)
        inc = int(m.get("incoming_stock") or 0)
        proj_rev = float(m.get("scaled_demand") or 0.0) * float(m.get("ref_price") or 0.0)
        cap_vnd = float(m.get("capital_vnd") or 0.0)
        val_vnd: int | None = None
        if can_fin:
            val_vnd = round(proj_rev) if eff_sort_by in {"revenue", "demand"} else round(cap_vnd)

        if can_fin and neg:
            badge = "Biên lãi âm"
        elif can_fin and eff_sort_by == "margin_pct":
            badge = f"Biên lãi {_margin_pct(m):.1f}%"
        elif st == "low":
            badge = "Chưa có hàng về" if (only_no_incoming or inc == 0) else f"Đang về +{inc}"
        elif st == "overstock":
            badge = "Đang ôm vốn"
        else:
            badge = "Ổn định"

        card_rows.append(
            {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
                "unit": str(m.get("unit") or "Cái"),
                "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
                "current_stock": round(float(m.get("opening_stock") or 0.0), 1),
                "incoming_stock": inc,
                "days_of_cover": round(_safe_days_of_cover(m, 0.0), 1),
                "forecast_demand": round(float(m.get("scaled_demand") or 0.0), 1),
                "value_vnd": val_vnd,
                "badge": badge,
            }
        )

    card_data: dict[str, Any] = {
        "title": card_title,
        "subtitle": subtitle_by_sort.get(eff_sort_by, ""),
        "ranking_kind": ranking_kind,
        "rows": card_rows,
        "can_view_financials": can_fin,
    }
    if status_norm == "overstock" and can_fin:
        card_data["total_metric_label"] = "Tổng vốn đang đọng"
        card_data["total_metric_vnd"] = round(total_overstock_cap)

    llm_out: dict[str, Any] = {
        "status_filter": status_norm,
        "supplier_filter": supplier or None,
        "only_no_incoming": bool(only_no_incoming),
        "sort_by": eff_sort_by,
        "sort_dir": eff_sort_dir,
        "horizon_days": eff_horizon,
        "forecast_horizon_days": eff_horizon,
        "is_long_term_extrapolation": hr.is_long_term,
        "counts": counts,
        "matched_count": len(filtered),
        "items": llm_items,
    }
    if hr.is_long_term and hr.requested_days is not None:
        llm_out["requested_horizon_days"] = hr.requested_days
        llm_out["model_limitation_note"] = _long_term_limitation_note(hr.requested_days)
    if include_fin_llm:
        llm_out["overstock_capital_vnd"] = round(total_overstock_cap, 0)

    nav_path = "/app/products"
    if status_norm in {"low", "overstock"}:
        nav_path = f"/app/products?status={status_norm}"
    actions = [
        CopilotCtaOut(
            type="navigate",
            label="Mở danh mục Hàng hóa",
            path=nav_path,
            variant="secondary",
        )
    ]
    cards = [{"card_type": "product_ranking", "data": card_data}] if card_rows else []
    return ToolExecResult(
        allowed=True,
        llm_payload=llm_out,
        cards=cards,
        actions=actions,
        step_label=f"Đã lọc {len(filtered)} mặt hàng phù hợp",
    )


def tool_compare_skus(
    ctx: CopilotToolContext,
    queries: list[str],
    horizon_days: int | None = None,
    *,
    for_llm: bool = False,
) -> ToolExecResult:
    """Resolve 2-5 SKU queries and return a structured side-by-side comparison_table card."""
    can_fin = ctx.can_view_financials
    include_fin_llm = can_fin and not (for_llm and ctx.mask_cost_for_llm)

    raw_queries = [str(q or "").strip() for q in (queries or []) if str(q or "").strip()]
    if len(raw_queries) < 2:
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "error": "Vui lòng cung cấp từ 2 đến 5 tên hoặc mã mặt hàng để so sánh.",
                "matched_count": 0,
                "products": [],
            },
            step_label=get_tool_step_label("compare_skus"),
        )

    hr = _resolve_requested_horizon(ctx, horizon_days)
    eff_horizon = hr.eff_horizon
    active_meta = hr.meta
    matched_skus: list[str] = []
    seen: set[str] = set()
    unmatched_queries: list[str] = []

    for q in raw_queries[:5]:
        scored = _score_sku_matches(active_meta, q)
        if not scored:
            unmatched_queries.append(q)
            continue
        top_sku = scored[0][1]
        if top_sku in seen:
            # Deduplicate identical queries; only pick alternate if distinct match has high score
            alt = next((sku for sc, sku, _ in scored[1:] if sku not in seen and sc >= 100), None)
            if alt is not None:
                seen.add(alt)
                matched_skus.append(alt)
            continue
        seen.add(top_sku)
        matched_skus.append(top_sku)

    if len(matched_skus) < 2:
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "error": "Chưa tìm thấy đủ ít nhất 2 mặt hàng khác nhau trong danh mục cửa hàng để so sánh.",
                "horizon_days": eff_horizon,
                "matched_count": len(matched_skus),
                "matched_skus": matched_skus,
                "unmatched_queries": unmatched_queries,
                "products": [],
            },
            step_label=get_tool_step_label("compare_skus"),
        )

    card_data = build_comparison_table_payload(
        skus=matched_skus,
        meta=active_meta,
        horizon_days=eff_horizon,
        can_view_financials=can_fin,
    )

    llm_products: list[dict[str, Any]] = []
    for sku in matched_skus:
        m = active_meta[sku]
        entry: dict[str, Any] = {
            "sku": sku,
            "product_name": str(m.get("product_name") or sku),
            "unit": str(m.get("unit") or "Cái"),
            "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
            "status": _status_of(m),
            "opening_stock": round(float(m.get("opening_stock") or 0.0), 1),
            "incoming_stock": int(m.get("incoming_stock") or 0),
            "days_of_cover": round(_safe_days_of_cover(m, 0.0), 1),
            "scaled_demand": round(float(m.get("scaled_demand") or 0.0), 1),
            "pack_size": max(1, int(m.get("pack_size") or 1)),
            "minimum_order_qty": max(1, int(m.get("minimum_order_qty") or 1)),
        }
        if include_fin_llm:
            entry["margin_pct"] = round(_margin_pct(m), 1)
            entry["is_negative_margin"] = _is_negative_margin(m)
            unit_cost = float(m.get("purchase_unit_cost") or 0.0)
            ref_price = float(m.get("ref_price") or 0.0)
            unit_profit = ref_price - unit_cost
            entry["purchase_unit_cost_vnd"] = round(unit_cost)
            entry["ref_price_vnd"] = round(ref_price)
            entry["unit_profit_vnd"] = round(unit_profit)
            entry["projected_gross_profit_vnd"] = round(
                float(m.get("scaled_demand") or 0.0) * unit_profit
            )
        llm_products.append(entry)

    cmp_payload: dict[str, Any] = {
        "horizon_days": eff_horizon,
        "forecast_horizon_days": eff_horizon,
        "is_long_term_extrapolation": hr.is_long_term,
        "matched_count": len(matched_skus),
        "unmatched_queries": unmatched_queries,
        "products": llm_products,
    }
    if hr.is_long_term and hr.requested_days is not None:
        cmp_payload["requested_horizon_days"] = hr.requested_days
        cmp_payload["model_limitation_note"] = _long_term_limitation_note(hr.requested_days)

    return ToolExecResult(
        allowed=True,
        llm_payload=cmp_payload,
        cards=[{"card_type": "comparison_table", "data": card_data}],
        actions=[
            CopilotCtaOut(
                type="navigate",
                label="Xem chi tiết Hàng hóa",
                path="/app/products",
                variant="secondary",
            )
        ],
        step_label=f"Đã so sánh {len(matched_skus)} mặt hàng",
    )


def tool_get_monthly_sales(
    ctx: CopilotToolContext,
    month: str | None = None,
    *,
    for_llm: bool = False,
) -> dict[str, Any]:
    include_fin = ctx.can_view_financials and not (for_llm and ctx.mask_cost_for_llm)
    raw_monthly = ctx.snapshot_dict.get("monthly_summary") or []
    overview = ctx.snapshot_dict.get("overview") or {}
    fc = ctx.snapshot_dict.get("forecast") or {}
    complete_months = fc.get("complete_months") or []

    rows: list[dict[str, Any]] = []
    for entry in raw_monthly:
        if not isinstance(entry, dict):
            continue
        ym = str(entry.get("year_month") or entry.get("month") or "")
        if month and month.strip() and month.strip() not in ym:
            continue
        row: dict[str, Any] = {
            "month": ym,
            "units_sold": round(float(entry.get("qty") or entry.get("units") or 0.0), 1),
            "invoice_count": int(entry.get("invoices") or entry.get("invoice_count") or 0),
        }
        if include_fin:
            row["revenue_vnd"] = round(float(entry.get("revenue") or entry.get("revenue_vnd") or 0.0), 0)
        rows.append(row)

    out: dict[str, Any] = {
        "complete_months_count": len(complete_months) or len(rows),
        "sales_through": ctx.snapshot_dict.get("sales_through"),
        "months": rows[-12:],
    }
    if include_fin and overview:
        out["total_revenue_vnd"] = round(float(overview.get("total_revenue") or 0.0), 0)
        out["total_units"] = round(float(overview.get("total_qty") or 0.0), 1)
    return out


def tool_get_purchase_orders(
    ctx: CopilotToolContext,
    order_code: str | None = None,
    limit: int = 5,
    *,
    status: str | None = None,
    for_llm: bool = False,
) -> dict[str, Any]:
    include_fin = ctx.can_view_financials and not (for_llm and ctx.mask_cost_for_llm)
    order_code_clean = str(order_code or "").strip() or None
    target_id: int | None = None
    invalid_order_code = False
    if order_code_clean is not None:
        m = re.search(r"(\d+)", order_code_clean)
        if m:
            target_id = int(m.group(1))
        else:
            invalid_order_code = True

    cap = max(1, min(int(limit or 5), 10))
    if invalid_order_code:
        orders: list[PurchaseOrder] = []
    else:
        stmt = (
            select(PurchaseOrder)
            .where(PurchaseOrder.store_id == ctx.store.id)
            .order_by(PurchaseOrder.id.desc())
        )
        if status and status.strip():
            stmt = stmt.where(PurchaseOrder.status == status.strip().lower())
        if target_id is not None:
            stmt = stmt.where(PurchaseOrder.id == target_id)
        orders = list(ctx.db.scalars(stmt.limit(cap)).all())
    serialized: list[dict[str, Any]] = []
    for po in orders:
        groups_out: list[dict[str, Any]] = []
        for grp in (po.supplier_groups_json or []):
            if not isinstance(grp, dict):
                continue
            g_row: dict[str, Any] = {
                "supplier": str(grp.get("supplier") or "Nhà cung cấp chung"),
                "item_count": int(grp.get("item_count") or len(grp.get("items") or [])),
                "total_units": int(grp.get("total_units") or 0),
                "items": [
                    {
                        "product_name": str(it.get("product_name") or it.get("sku") or ""),
                        "order_qty": int(it.get("order_qty") or 0),
                        "unit": str(it.get("unit") or ""),
                    }
                    for it in (grp.get("items") or [])[:8]
                    if isinstance(it, dict)
                ],
            }
            if include_fin:
                g_row["total_vnd"] = round(float(grp.get("total_vnd") or 0.0), 0)
            groups_out.append(g_row)

        po_row: dict[str, Any] = {
            "order_code": f"PO-{po.id:05d}",
            "horizon_days": int(po.horizon_days),
            "item_count": int(po.item_count),
            "status": po.status,
            "approval_stamp": po.approval_stamp,
            "created_at": po.created_at.strftime("%d/%m/%Y %H:%M") if po.created_at else "",
            "suppliers": groups_out,
        }
        if include_fin:
            po_row["budget_vnd"] = int(po.budget_vnd)
            po_row["total_cost_vnd"] = int(po.total_cost_vnd)
        serialized.append(po_row)

    return {
        "order_code_filter": order_code or None,
        "status_filter": status or None,
        "order_count": len(serialized),
        "orders": serialized,
    }


def tool_get_store_suppliers(
    ctx: CopilotToolContext,
    *,
    for_llm: bool = False,
) -> dict[str, Any]:
    by_sup: dict[str, dict[str, Any]] = {}
    for sku, m in ctx.meta.items():
        sup = str(m.get("supplier") or "Nhà cung cấp chung")
        entry = by_sup.setdefault(
            sup,
            {
                "supplier": sup,
                "sku_count": 0,
                "low_stock_count": 0,
                "overstock_count": 0,
                "lead_time_days": int(m.get("lead_time_days") or 2),
                "sample_products": [],
            },
        )
        entry["sku_count"] += 1
        st = _status_of(m)
        if st == "low":
            entry["low_stock_count"] += 1
        elif st == "overstock":
            entry["overstock_count"] += 1
        if len(entry["sample_products"]) < 3:
            entry["sample_products"].append(str(m.get("product_name") or sku))

    suppliers = sorted(by_sup.values(), key=lambda r: (-r["low_stock_count"], -r["sku_count"], r["supplier"]))
    return {
        "supplier_count": len(suppliers),
        "suppliers": suppliers,
    }


def tool_get_data_quality_and_sync(
    ctx: CopilotToolContext,
    *,
    for_llm: bool = False,
) -> ToolExecResult:
    """Report KiotViet sync freshness, data coverage, missing-cost SKUs, and plain-Vietnamese forecast method."""
    pos_ctx = ctx.pos_ctx if ctx.pos_ctx is not None else load_store_pos_context(ctx.db, ctx.store)
    fc = ctx.snapshot_dict.get("forecast") or {}
    complete_months = fc.get("complete_months") or []
    complete_months_count = int(pos_ctx.get("complete_months_count") or len(complete_months))
    short_history = bool(ctx.snapshot_dict.get("short_history_fallback", False))
    seasonal_model = bool(fc.get("ml_available", False))

    if short_history or complete_months_count == 0:
        forecast_method = "Ước tính nhanh từ tốc độ bán ngắn ngày gần đây (chưa đủ 1 tháng hóa đơn hoàn chỉnh)."
    elif seasonal_model:
        forecast_method = (
            f"Dự báo tự động theo chu kỳ bán hàng dựa trên {complete_months_count} tháng hóa đơn hoàn chỉnh, "
            "kết hợp tốc độ bán trung bình gần đây cho các mặt hàng ít biến động."
        )
    else:
        forecast_method = (
            f"Ước lượng sức bán theo trung bình tốc độ bán của {complete_months_count} tháng gần đây."
        )

    missing_raw = list(pos_ctx.get("missing_cost_skus") or [])
    missing_skus = [
        {
            "sku": str(r.get("sku") or ""),
            "product_name": str(r.get("product_name") or r.get("sku") or ""),
            "reason": str(r.get("reason") or "Thiếu giá vốn trên KiotViet"),
        }
        for r in missing_raw[:15]
        if isinstance(r, dict)
    ]
    missing_count = int(pos_ctx.get("missing_cost_count") or len(missing_raw))
    unsold_count = int(pos_ctx.get("unsold_count") or 0)
    analyzed_skus = int(pos_ctx.get("analyzed_skus") or len(ctx.meta))
    total_catalog_skus = int(
        pos_ctx.get("total_catalog_skus")
        or max(len(ctx.meta), analyzed_skus + missing_count + unsold_count)
    )
    branch_name = str(
        pos_ctx.get("branch_name") or ctx.snapshot_dict.get("branch") or "Chi nhánh trung tâm"
    )

    payload: dict[str, Any] = {
        "store_name": ctx.store.name,
        "branch_name": branch_name,
        "last_synced_at": pos_ctx.get("last_synced_at"),
        "auto_sync_enabled": bool(pos_ctx.get("auto_sync_enabled")),
        "sync_hour_vn": int(pos_ctx.get("sync_hour_vn") or 22),
        "analyzed_skus": analyzed_skus,
        "total_catalog_skus": total_catalog_skus,
        "missing_cost_count": missing_count,
        "missing_cost_skus": missing_skus,
        "unsold_count": unsold_count,
        "complete_months_count": complete_months_count,
        "sales_through": ctx.snapshot_dict.get("sales_through"),
        "stock_date": ctx.snapshot_dict.get("stock_date"),
        "forecast_method": forecast_method,
    }

    cards: list[dict[str, Any]] = []
    if missing_count > 0 and missing_skus:
        cards.append(
            {
                "card_type": "product_ranking",
                "data": {
                    "title": f"Mặt hàng thiếu giá vốn trên KiotViet ({missing_count})",
                    "subtitle": "Cập nhật giá vốn > 0đ trên KiotViet rồi đồng bộ lại để đưa vào phân tích.",
                    "ranking_kind": "missing_cost",
                    "rows": [
                        {
                            "sku": it["sku"],
                            "product_name": it["product_name"],
                            "unit": "",
                            "supplier": "",
                            "badge": "Thiếu giá vốn",
                            "note": it["reason"],
                        }
                        for it in missing_skus
                    ],
                    "can_view_financials": ctx.can_view_financials,
                },
            }
        )

    actions = [
        CopilotCtaOut(
            type="navigate",
            label="Mở báo cáo chất lượng dữ liệu",
            path="/app/settings?section=kiotviet",
            variant="primary",
        )
    ]
    return ToolExecResult(
        allowed=True,
        llm_payload=payload,
        cards=cards,
        actions=actions,
        step_label=get_tool_step_label("get_data_quality_and_sync"),
    )


def tool_search_product_guide(
    ctx: CopilotToolContext,
    query: str,
    limit: int = 3,
    *,
    for_llm: bool = False,
) -> ToolExecResult:
    """Search the curated Vietnamese RetailPilot & KiotViet knowledge base."""
    cap = max(1, min(int(_to_int(limit) or 3), 5))
    res = _search_knowledge_base(str(query or ""), limit=cap)
    actions: list[CopilotCtaOut] = []
    articles = res.get("articles") or []
    if articles:
        rel_path = str(articles[0].get("related_path") or "")
        if rel_path.startswith("/app"):
            actions.append(
                CopilotCtaOut(
                    type="navigate",
                    label="Mở mục hướng dẫn liên quan",
                    path=rel_path,
                    variant="secondary",
                )
            )
    return ToolExecResult(
        allowed=True,
        llm_payload=res,
        cards=[],
        actions=actions,
        step_label=get_tool_step_label("search_product_guide"),
    )


# ---------------------------------------------------------------------------
# Group 2 — What-If Optimization Tools
# ---------------------------------------------------------------------------


def tool_simulate_budget_plan(
    ctx: CopilotToolContext,
    budget_vnd: float,
    horizon_days: int | None = None,
    *,
    for_llm: bool = False,
) -> tuple[dict[str, Any], OptimizationResult | None]:
    if not ctx.items or budget_vnd <= 0:
        return {"valid": False, "items": [], "message": "Chưa đủ dữ liệu để mô phỏng kế hoạch nhập."}, None

    include_fin = ctx.can_view_financials and not (for_llm and ctx.mask_cost_for_llm)
    effective_horizon, eff_items, eff_meta = _resolve_horizon_context(ctx, horizon_days)
    res = solve_ortools_mip(
        eff_items,
        ScenarioParams(name="CopilotToolSim", budget=float(budget_vnd)),
        time_limit_ms=1500,
    )
    ordered_rows: list[dict[str, Any]] = []
    if res.valid and not res.plan_df.empty:
        df = res.plan_df[res.plan_df["buy_qty"] > 0].copy()
        df = df.sort_values(by=["gross_profit", "purchase_cost"], ascending=[False, False])
        for _, row in df.iterrows():
            sku = str(row["sku"])
            m = eff_meta.get(sku, {})
            item_out: dict[str, Any] = {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
                "unit": str(m.get("unit") or ""),
                "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
                "buy_qty": int(round(float(row["buy_qty"]))),
                "opening_stock": round(float(m.get("opening_stock") or 0.0), 1),
                "days_of_cover": round(_safe_days_of_cover(m, 0.0), 1),
                "scaled_demand": round(float(m.get("scaled_demand") or 0.0), 1),
            }
            if include_fin:
                item_out["roi_pct"] = round(float(row["roi_pct"]), 1)
                item_out["subtotal_vnd"] = round(float(row["purchase_cost"]), 0)
                item_out["gross_profit_vnd"] = round(float(row["gross_profit"]), 0)
            ordered_rows.append(item_out)

    k = res.kpis
    util_pct = (k["purchase_cost"] / k["budget"] * 100.0) if k.get("budget", 0) > 0 else 0.0
    payload: dict[str, Any] = {
        "valid": bool(res.valid),
        "horizon_days": effective_horizon,
        "item_count": len(ordered_rows),
        "total_units": int(k.get("total_buy") or 0),
        "budget_utilization_pct": round(util_pct, 1),
        "fill_rate_pct": round(float(k.get("fill_rate_pct") or 0.0), 1),
        "items": ordered_rows[:10],
    }
    if include_fin:
        payload["budget_vnd"] = round(float(budget_vnd), 0)
        payload["total_cost_vnd"] = round(float(k.get("purchase_cost") or 0.0), 0)
        payload["gross_margin_pct"] = round(float(k.get("gross_margin_pct") or 0.0), 1)
    return payload, res


def tool_simulate_scenario(
    ctx: CopilotToolContext,
    *,
    budget_vnd: float | int,
    horizon_days: int | None = None,
    cost_delta_pct: float = 0.0,
    price_delta_pct: float = 0.0,
    demand_delta_pct: float = 0.0,
    risk_level: str = "expected",
    supplier_filter: str | None = None,
    exclude_skus: list[str] | None = None,
    include_only_skus: list[str] | None = None,
    for_llm: bool = False,
) -> ToolExecResult:
    """Owner-only generalized What-If MIP simulator supporting shocks, horizon rescale, and SKU/supplier filters."""
    if not ctx.can_view_financials:
        return ToolExecResult(
            allowed=False,
            llm_payload={
                "error": "Chỉ chủ cửa hàng mới có quyền chạy mô phỏng kịch bản chia vốn nhập hàng.",
                "denied": True,
            },
            step_label=get_tool_step_label("simulate_scenario"),
        )

    budget_val = _to_float(budget_vnd)
    if budget_val is None or budget_val <= 0:
        return ToolExecResult(
            allowed=True,
            llm_payload={"valid": False, "error": "Mức vốn mô phỏng phải là số dương hợp lệ (> 0đ)."},
            step_label=get_tool_step_label("simulate_scenario"),
        )

    cost_pct = 0.0 if cost_delta_pct is None else _to_float(cost_delta_pct)
    price_pct = 0.0 if price_delta_pct is None else _to_float(price_delta_pct)
    demand_pct = 0.0 if demand_delta_pct is None else _to_float(demand_delta_pct)
    if cost_pct is None or not (-50.0 <= cost_pct <= 100.0):
        return ToolExecResult(
            allowed=True,
            llm_payload={"valid": False, "error": "Mức giả định giá nhập phải nằm trong khoảng -50% đến +100%."},
            step_label=get_tool_step_label("simulate_scenario"),
        )
    if price_pct is None or not (-50.0 <= price_pct <= 100.0):
        return ToolExecResult(
            allowed=True,
            llm_payload={"valid": False, "error": "Mức giả định giá bán phải nằm trong khoảng -50% đến +100%."},
            step_label=get_tool_step_label("simulate_scenario"),
        )
    if demand_pct is None or not (-80.0 <= demand_pct <= 200.0):
        return ToolExecResult(
            allowed=True,
            llm_payload={"valid": False, "error": "Mức giả định sức mua phải nằm trong khoảng -80% đến +200%."},
            step_label=get_tool_step_label("simulate_scenario"),
        )

    norm_risk = "expected" if risk_level == "balanced" else str(risk_level or "expected").strip().lower()
    if norm_risk not in {"conservative", "expected", "optimistic"}:
        norm_risk = "expected"

    hr = _resolve_requested_horizon(ctx, horizon_days, risk_level=norm_risk)
    eff_horizon, base_items, base_meta = hr.eff_horizon, hr.items, hr.meta
    if not base_items or not base_meta:
        return ToolExecResult(
            allowed=True,
            llm_payload={"valid": False, "items": [], "error": "Chưa có dữ liệu mặt hàng hợp lệ để mô phỏng."},
            step_label=get_tool_step_label("simulate_scenario"),
        )

    all_catalog_skus = list(base_meta.keys())
    allowed_skus = set(all_catalog_skus)
    filter_parts: list[str] = []

    sup_clean = str(supplier_filter or "").strip()
    if sup_clean:
        matched_sup, sup_display = _match_supplier_skus(base_meta, sup_clean)
        if not matched_sup:
            return ToolExecResult(
                allowed=True,
                llm_payload={
                    "valid": False,
                    "error": f"Không tìm thấy mặt hàng nào thuộc nhà cung cấp '{sup_clean}'.",
                },
                step_label=get_tool_step_label("simulate_scenario"),
            )
        allowed_skus &= matched_sup
        filter_parts.append(f"nhà cung cấp {sup_display or sup_clean}")

    if include_only_skus:
        resolved_inc: set[str] = set()
        for raw_ref in include_only_skus:
            key = _resolve_sku_identifier(base_meta, raw_ref)
            if key is not None:
                resolved_inc.add(key)
        if not resolved_inc:
            return ToolExecResult(
                allowed=True,
                llm_payload={"valid": False, "error": "Không tìm thấy mã hàng hợp lệ nào trong danh sách cần lọc."},
                step_label=get_tool_step_label("simulate_scenario"),
            )
        allowed_skus &= resolved_inc
        filter_parts.append(f"chỉ tính {len(allowed_skus)} mặt hàng")

    if exclude_skus:
        resolved_exc: set[str] = set()
        for raw_ref in exclude_skus:
            key = _resolve_sku_identifier(base_meta, raw_ref)
            if key is not None:
                resolved_exc.add(key)
        if resolved_exc:
            allowed_skus -= resolved_exc
            filter_parts.append(f"loại trừ {len(resolved_exc)} mã")

    if not allowed_skus:
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "valid": False,
                "error": "Không còn mặt hàng nào sau khi áp dụng các điều kiện lọc.",
            },
            step_label=get_tool_step_label("simulate_scenario"),
        )

    filtered_items = [it for it in base_items if it.sku in allowed_skus]
    filtered_meta = {sku: m for sku, m in base_meta.items() if sku in allowed_skus}
    filter_note = " · ".join(filter_parts) if filter_parts else None
    scaled_default_budget = _scale_default_budget(ctx.store.default_budget_vnd, eff_horizon)

    sim_data, _action, sim_actions, sim_res = compute_budget_simulation_payload(
        items=filtered_items,
        meta=filtered_meta,
        horizon_days=eff_horizon,
        budget_vnd=int(round(budget_val)),
        store_default_budget=scaled_default_budget,
        can_view_financials=True,
        cost_delta_pct=cost_pct,
        price_delta_pct=price_pct,
        demand_delta_pct=demand_pct,
        risk_level=norm_risk,
        full_catalog_skus=all_catalog_skus,
        filter_note=filter_note,
    )

    include_fin_llm = not (for_llm and ctx.mask_cost_for_llm)
    llm_items: list[dict[str, Any]] = []
    for it in sim_data["items"]:
        row = {
            "sku": it["sku"],
            "product_name": it["product_name"],
            "unit": it["unit"],
            "supplier": it["supplier"],
            "buy_qty": it["buy_qty"],
            "days_of_cover": it["days_of_cover"],
            "urgent": it["urgent"],
        }
        if include_fin_llm:
            row["purchase_cost_vnd"] = it["purchase_cost_vnd"]
        llm_items.append(row)

    llm_payload: dict[str, Any] = {
        "valid": bool(sim_res.valid),
        "horizon_days": eff_horizon,
        "is_long_term_extrapolation": hr.is_long_term,
        "risk_level": norm_risk,
        "is_hypothetical_shock": sim_data["is_hypothetical_shock"],
        "shock_summary": sim_data["shock_summary"],
        "cost_delta_pct": sim_data["cost_delta_pct"],
        "price_delta_pct": sim_data["price_delta_pct"],
        "demand_delta_pct": sim_data["demand_delta_pct"],
        "filter_note": filter_note,
        "item_count": sim_data["item_count"],
        "total_units": int(sim_res.kpis.get("total_buy") or 0),
        "budget_utilization_pct": sim_data["budget_utilization_pct"],
        "fill_rate_pct": sim_data["fill_rate_pct"],
        "unselected_low_count": sim_data["unselected_low_count"],
        "items": llm_items[:10],
    }
    if hr.is_long_term and hr.requested_days is not None:
        llm_payload["requested_horizon_days"] = hr.requested_days
        llm_payload["horizon_clamped_note"] = (
            f"RetailPilot AI tối ưu đơn nhập theo chu kỳ ngắn hạn 7, 14 hoặc 30 ngày "
            f"(không lập đơn nhập một lần cho {hr.requested_days} ngày). "
            f"Phương án mô phỏng dưới đây được tính cho chu kỳ tối đa 30 ngày."
        )
    if include_fin_llm:
        llm_payload["budget_vnd"] = sim_data["budget_vnd"]
        llm_payload["total_cost_vnd"] = sim_data["total_cost_vnd"]
        llm_payload["remaining_budget_vnd"] = sim_data["remaining_budget_vnd"]
        llm_payload["projected_gross_profit_vnd"] = sim_data["projected_gross_profit_vnd"]
        llm_payload["new_purchase_gross_profit_vnd"] = sim_data["new_purchase_gross_profit_vnd"]
        llm_payload["full_need_vnd"] = sim_data["full_need_vnd"]

    return ToolExecResult(
        allowed=True,
        llm_payload=llm_payload,
        cards=[{"card_type": "budget_simulation", "data": sim_data}],
        actions=sim_actions,
        step_label=get_tool_step_label("simulate_scenario"),
    )


# ---------------------------------------------------------------------------
# Group 3 — Smart UX & Communication Tools
# ---------------------------------------------------------------------------


def tool_ask_clarification(
    question: str,
    options: list[dict[str, Any]],
) -> ToolExecResult:
    """Emit a 2-4 option quick-select clarification card and pause the agentic loop."""
    q_clean = str(question or "").strip()
    clean_options: list[dict[str, str]] = []
    seen_values: set[str] = set()

    if isinstance(options, list):
        for opt in options:
            if not isinstance(opt, dict):
                continue
            lbl = str(opt.get("label") or "").strip()[:120]
            val = str(opt.get("value") or lbl).strip()[:300]
            if not lbl or not val or val in seen_values:
                continue
            seen_values.add(val)
            clean_options.append({"label": lbl, "value": val})
            if len(clean_options) >= 4:
                break

    if not q_clean or len(clean_options) < 2:
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "error": "Cần có câu hỏi làm rõ và từ 2 đến 4 lựa chọn hợp lệ (gồm label và value).",
            },
            cards=[],
            actions=[],
            stop_loop=False,
            step_label=get_tool_step_label("ask_clarification"),
        )

    card_data = {"question": q_clean, "options": clean_options}
    return ToolExecResult(
        allowed=True,
        llm_payload=card_data,
        cards=[{"card_type": "clarification", "data": card_data}],
        actions=[],
        stop_loop=True,
        step_label=get_tool_step_label("ask_clarification"),
    )


def tool_navigate_screen(
    screen: str,
    filters: dict[str, Any] | None = None,
    label: str | None = None,
) -> ToolExecResult:
    """Strictly validate an internal RetailPilot screen route + safe query params and return a CTA."""
    screen_key = str(screen or "").strip().lower()
    if screen_key not in _NAVIGATE_SCREEN_ROUTES:
        return ToolExecResult(
            allowed=False,
            llm_payload={
                "error": f"Đường dẫn '{screen}' không thuộc danh sách màn hình nội bộ hợp lệ.",
                "denied": True,
            },
            cards=[],
            actions=[],
            step_label=get_tool_step_label("navigate_screen"),
        )

    base_path, default_label = _NAVIGATE_SCREEN_ROUTES[screen_key]
    safe_params: list[tuple[str, str]] = []
    if isinstance(filters, dict):
        for key in _ALLOWED_NAV_FILTER_KEYS:
            raw_val = filters.get(key)
            if raw_val is None:
                continue
            val_clean = re.sub(r"[\x00-\x1f\x7f]+", "", str(raw_val)).strip()[:100]
            if val_clean:
                safe_params.append((key, val_clean))

    path = base_path + (f"?{urlencode(safe_params)}" if safe_params else "")
    cta_label = str(label or "").strip()[:80] or default_label
    cta = CopilotCtaOut(
        type="navigate",
        label=cta_label,
        path=path,
        variant="primary",
    )
    return ToolExecResult(
        allowed=True,
        llm_payload={"screen": screen_key, "path": path, "label": cta_label},
        cards=[],
        actions=[cta],
        step_label=get_tool_step_label("navigate_screen"),
    )


def tool_draft_zalo_message(
    ctx: CopilotToolContext,
    *,
    supplier: str,
    order_code: str | None = None,
    items: list[dict[str, Any]] | None = None,
    note: str | None = None,
    for_llm: bool = False,
) -> ToolExecResult:
    """Draft a Vietnamese Zalo order message for a supplier (strict Staff RBAC: no order_code, zero prices/VND)."""
    can_fin = ctx.can_view_financials
    order_code_clean = str(order_code or "").strip() or None

    # STRICT STAFF RBAC: reject order_code immediately
    if not can_fin and order_code_clean is not None:
        return ToolExecResult(
            allowed=False,
            llm_payload={
                "error": "Tài khoản nhân viên không có quyền tra cứu mã đơn nhập đã chốt.",
                "denied": True,
            },
            cards=[],
            actions=[],
            step_label=get_tool_step_label("draft_zalo_message"),
        )

    supplier_clean = str(supplier or "").strip()
    supplier_display = supplier_clean or "Nhà cung cấp"
    resolved_items: list[dict[str, Any]] = []
    canonical_order_code: str | None = None

    # Source 1: Owner drafting from a persisted tenant PurchaseOrder
    if order_code_clean is not None and can_fin:
        m = re.search(r"(\d+)", order_code_clean)
        if not m:
            return ToolExecResult(
                allowed=True,
                llm_payload={"error": f"Mã đơn nhập '{order_code_clean}' không đúng định dạng (ví dụ #00001)."},
                step_label=get_tool_step_label("draft_zalo_message"),
            )
        po = ctx.db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.store_id == ctx.store.id,
                PurchaseOrder.id == int(m.group(1)),
            )
        )
        if po is None:
            return ToolExecResult(
                allowed=True,
                llm_payload={"error": f"Không tìm thấy đơn nhập {order_code_clean} trong cửa hàng hiện tại."},
                step_label=get_tool_step_label("draft_zalo_message"),
            )
        canonical_order_code = f"PO-{po.id:05d}"
        groups = [g for g in (po.supplier_groups_json or []) if isinstance(g, dict)]
        sup_fold = fold_vi(supplier_clean)
        selected_grp: dict[str, Any] | None = None
        if sup_fold:
            selected_grp = next(
                (g for g in groups if fold_vi(str(g.get("supplier") or "")) == sup_fold),
                None,
            ) or next(
                (g for g in groups if sup_fold in fold_vi(str(g.get("supplier") or ""))),
                None,
            )
        elif len(groups) == 1:
            selected_grp = groups[0]

        if selected_grp is None:
            avail = [str(g.get("supplier") or "") for g in groups]
            return ToolExecResult(
                allowed=True,
                llm_payload={
                    "error": f"Đơn {canonical_order_code} không có nhà cung cấp khớp '{supplier_clean}'.",
                    "available_suppliers": avail,
                },
                step_label=get_tool_step_label("draft_zalo_message"),
            )
        supplier_display = str(selected_grp.get("supplier") or supplier_display)
        for line in (selected_grp.get("items") or []):
            if not isinstance(line, dict):
                continue
            qty = max(0, int(line.get("order_qty") or line.get("qty") or 0))
            if qty <= 0:
                continue
            unit_cost = float(line.get("unit_cost") or line.get("purchase_unit_cost") or 0.0)
            subtotal = float(line.get("subtotal_vnd") or line.get("line_total_vnd") or (unit_cost * qty))
            resolved_items.append(
                {
                    "sku": str(line.get("sku") or ""),
                    "product_name": str(line.get("product_name") or line.get("sku") or ""),
                    "unit": str(line.get("unit") or "Cái"),
                    "qty": qty,
                    "unit_cost_vnd": round(unit_cost),
                    "subtotal_vnd": round(subtotal),
                }
            )

    # Source 2: Explicit items list
    elif isinstance(items, list) and items:
        inferred_sup: str | None = None
        for entry in items:
            if not isinstance(entry, dict):
                continue
            raw_sku = entry.get("sku") or entry.get("product_name")
            qty_val = _to_int(entry.get("qty") if entry.get("qty") is not None else entry.get("order_qty"))
            if qty_val is None or qty_val <= 0:
                continue
            canonical = _resolve_sku_identifier(ctx.meta, raw_sku)
            if canonical is not None:
                m = ctx.meta[canonical]
                if inferred_sup is None and m.get("supplier"):
                    inferred_sup = str(m["supplier"])
                item_row: dict[str, Any] = {
                    "sku": canonical,
                    "product_name": str(m.get("product_name") or canonical),
                    "unit": str(m.get("unit") or "Cái"),
                    "qty": qty_val,
                }
                if can_fin:
                    uc = float(m.get("purchase_unit_cost") or 0.0)
                    item_row["unit_cost_vnd"] = round(uc)
                    item_row["subtotal_vnd"] = round(uc * qty_val)
                resolved_items.append(item_row)
            elif str(raw_sku or "").strip():
                resolved_items.append(
                    {
                        "sku": "",
                        "product_name": str(raw_sku).strip(),
                        "unit": str(entry.get("unit") or "Cái"),
                        "qty": qty_val,
                    }
                )
        if not supplier_clean and inferred_sup:
            supplier_display = inferred_sup

    # Source 3: Fallback to low-stock SKUs of that supplier
    elif supplier_clean:
        matched_skus, canonical_sup = _match_supplier_skus(ctx.meta, supplier_clean)
        if canonical_sup:
            supplier_display = canonical_sup
        candidates = [
            (sku, ctx.meta[sku])
            for sku in matched_skus
            if _is_low_stock(ctx.meta[sku])
        ]
        if not candidates:
            candidates = [
                (sku, ctx.meta[sku])
                for sku in matched_skus
                if float(ctx.meta[sku].get("scaled_demand") or 0.0) > float(ctx.meta[sku].get("opening_stock") or 0.0)
            ]
        candidates.sort(key=lambda pair: (_safe_days_of_cover(pair[1], 999.0), pair[0]))
        for sku, m in candidates[:10]:
            pack = max(1, int(m.get("pack_size") or 1))
            moq = max(1, int(m.get("minimum_order_qty") or 1))
            shortfall = max(1.0, float(m.get("scaled_demand") or 0.0) - float(m.get("opening_stock") or 0.0))
            qty_val = int(math.ceil(max(shortfall, float(moq)) / pack) * pack)
            item_row = {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
                "unit": str(m.get("unit") or "Cái"),
                "qty": qty_val,
            }
            if can_fin:
                uc = float(m.get("purchase_unit_cost") or 0.0)
                item_row["unit_cost_vnd"] = round(uc)
                item_row["subtotal_vnd"] = round(uc * qty_val)
            resolved_items.append(item_row)

    if not resolved_items:
        return ToolExecResult(
            allowed=True,
            llm_payload={
                "error": (
                    f"Chưa tìm thấy mặt hàng cụ thể để soạn tin nhắn Zalo cho '{supplier_display}'. "
                    "Vui lòng cung cấp danh sách mặt hàng và số lượng cần đặt."
                )
            },
            step_label=get_tool_step_label("draft_zalo_message"),
        )

    card_data = build_zalo_draft_payload(
        supplier=supplier_display,
        store_name=ctx.store.name,
        items=resolved_items,
        order_code=canonical_order_code if can_fin else None,
        can_view_financials=can_fin,
        note=note,
    )

    include_fin_llm = can_fin and not (for_llm and ctx.mask_cost_for_llm)
    llm_payload: dict[str, Any] = {
        "supplier": card_data["supplier"],
        "order_code": card_data["order_code"],
        "item_count": card_data["item_count"],
        "message_text": (
            card_data["message_text"]
            if (include_fin_llm or not can_fin)
            else _scrub_vnd_text(card_data["message_text"])
        ),
    }
    return ToolExecResult(
        allowed=True,
        llm_payload=llm_payload,
        cards=[{"card_type": "zalo_draft", "data": card_data}],
        actions=[],
        step_label=get_tool_step_label("draft_zalo_message"),
    )


# ---------------------------------------------------------------------------
# Internal Rich Card Helpers for Legacy Read Tools in v3 Dispatcher
# ---------------------------------------------------------------------------


def _build_monthly_sales_chart_card(
    ctx: CopilotToolContext,
    sales_full: dict[str, Any],
    *,
    month: str | None,
    include_forecast_bar: bool,
    horizon_days: int | None = None,
    meta_override: dict[str, dict[str, Any]] | None = None,
    extra_trend_note: str | None = None,
    explicit_forecast_query: bool = False,
) -> tuple[list[dict[str, Any]], list[CopilotCtaOut], float, float]:
    can_fin = ctx.can_view_financials
    eff_horizon = int(horizon_days or ctx.horizon_days)
    active_meta = meta_override if meta_override is not None else ctx.meta
    months = sales_full.get("months") or []
    projected_rev = sum(
        float(m.get("scaled_demand") or 0.0) * float(m.get("ref_price") or 0.0)
        for m in active_meta.values()
    )
    projected_units = sum(float(m.get("scaled_demand") or 0.0) for m in active_meta.values())

    # Keep Y-axis bars strictly apples-to-apples:
    # - 7d / 14d forecast queries compare against horizon-normalized baselines (TB toàn kỳ, TB 3 tháng), NEVER raw 30d monthly bars.
    # - Historical monthly queries (explicit_forecast_query=False with months available) display real monthly history bars.
    # - 30d forecast queries display real monthly bars + Dự báo 30N (or normalized baselines if monthly_summary is unavailable).
    use_normalized_period_bars = bool(
        explicit_forecast_query and include_forecast_bar and not month and eff_horizon in (7, 14)
    )
    is_pure_historical_view = bool(months and (month or not explicit_forecast_query))

    points: list[dict[str, Any]] = []
    if not use_normalized_period_bars:
        recent_slice = months[-5:] if (explicit_forecast_query and include_forecast_bar and not month) else months[-6:]
        for m_row in recent_slice:
            ym = str(m_row.get("month") or "")
            lbl = f"{ym[5:]}/{ym[:4]}" if len(ym) >= 7 else ym
            points.append(
                {
                    "label": lbl,
                    "revenue_vnd": round(float(m_row.get("revenue_vnd") or 0.0)) if can_fin else None,
                    "units_sold": round(float(m_row.get("units_sold") or 0.0), 1),
                    "invoice_count": int(m_row.get("invoice_count") or 0),
                    "is_forecast": False,
                }
            )

    # Synthesize horizon-normalized historical baseline bars whenever 7d/14d forecast is requested
    # OR monthly_summary is absent in snapshot so the user always sees an apples-to-apples comparison.
    if not points and include_forecast_bar and not month:
        overview_blk = (ctx.snapshot_dict or {}).get("overview") or {}
        forecast_blk = (ctx.snapshot_dict or {}).get("forecast") or {}
        sku_sum_blk = (ctx.snapshot_dict or {}).get("sku_summary") or []
        complete_months = forecast_blk.get("complete_months") or []
        active_days = max(int(forecast_blk.get("active_days") or 1), 1)
        total_hist_rev = float(overview_blk.get("total_revenue") or 0.0)
        hist_period_rev = (
            (total_hist_rev / active_days) * eff_horizon if total_hist_rev > 0 else 0.0
        )
        recent_3m_monthly = sum(
            float(row.get("baseline_v1_avg") or 0.0) * float(row.get("ref_price") or 0.0)
            for row in sku_sum_blk
            if isinstance(row, dict) and str(row.get("sku") or "") in active_meta
        )
        recent_3m_period = recent_3m_monthly * (eff_horizon / 30.0)
        if hist_period_rev > 0:
            points.append(
                {
                    "label": "TB toàn kỳ",
                    "revenue_vnd": round(hist_period_rev) if can_fin else None,
                    "units_sold": 0.0,
                    "invoice_count": 0,
                    "is_forecast": False,
                }
            )
        if len(complete_months) >= 3 and recent_3m_period > 0:
            points.append(
                {
                    "label": "TB 3 tháng",
                    "revenue_vnd": round(recent_3m_period) if can_fin else None,
                    "units_sold": 0.0,
                    "invoice_count": 0,
                    "is_forecast": False,
                }
            )

    show_forecast_bar = bool(include_forecast_bar and not month and projected_rev > 0 and not is_pure_historical_view)
    if show_forecast_bar:
        points.append(
            {
                "label": f"Dự báo {eff_horizon}N",
                "revenue_vnd": round(projected_rev) if can_fin else None,
                "units_sold": round(projected_units, 1),
                "invoice_count": 0,
                "is_forecast": True,
            }
        )

    trend_note: str | None = extra_trend_note
    if (
        trend_note is None
        and len(months) >= 2
        and can_fin
        and not use_normalized_period_bars
        and "revenue_vnd" in months[-1]
        and "revenue_vnd" in months[-2]
    ):
        prev_rev = float(months[-2]["revenue_vnd"] or 0.0)
        last_rev = float(months[-1]["revenue_vnd"] or 0.0)
        if prev_rev > 0:
            pct = (last_rev - prev_rev) / prev_rev * 100.0
            trend_note = (
                f"Tháng {months[-1]['month']} {'tăng' if pct >= 0 else 'giảm'} "
                f"{abs(pct):.1f}% so với tháng {months[-2]['month']}."
            )

    cards: list[dict[str, Any]] = []
    if points:
        cards.append(
            {
                "card_type": "revenue_chart",
                "data": {
                    "horizon_days": eff_horizon,
                    "total_revenue_vnd": round(float(sales_full.get("total_revenue_vnd") or 0.0))
                    if can_fin and "total_revenue_vnd" in sales_full
                    else None,
                    "months_count": len(months) or int(sales_full.get("complete_months_count") or 0),
                    "sales_through": str(sales_full.get("sales_through") or ""),
                    "projected_revenue_vnd": round(projected_rev) if (can_fin and show_forecast_bar) else None,
                    "points": points,
                    "trend_note": trend_note,
                    "can_view_financials": can_fin,
                },
            }
        )
    actions = [
        CopilotCtaOut(
            type="navigate",
            label="Xem Tổng quan & Dự báo",
            path="/app",
            variant="primary",
        )
    ]
    return cards, actions, projected_rev, projected_units


def _mask_proposal_llm_payload(payload: dict[str, Any]) -> dict[str, Any]:
    masked = dict(payload)
    if "summary" in masked and isinstance(masked["summary"], str):
        masked["summary"] = _scrub_vnd_text(masked["summary"])
    if "warnings" in masked and isinstance(masked["warnings"], list):
        masked["warnings"] = [_scrub_vnd_text(str(w)) for w in masked["warnings"]]
    if "blocked_skus" in masked and isinstance(masked["blocked_skus"], list):
        masked["blocked_skus"] = [
            {
                "sku": b.get("sku"),
                "product_name": b.get("product_name"),
            }
            for b in masked["blocked_skus"]
            if isinstance(b, dict)
        ]
    return masked


# ---------------------------------------------------------------------------
# V3 Unified Dispatcher (All 17 Tools + v2 Alias)
# ---------------------------------------------------------------------------


def execute_copilot_tool_v3(
    tool_name: str,
    arguments: dict[str, Any],
    ctx: CopilotToolContext,
    *,
    for_llm: bool = True,
) -> ToolExecResult:
    """Validate RBAC whitelist and execute any of the 17 Copilot v3 tools with structured card output."""
    role = normalize_role(ctx.user_role)
    step_label = get_tool_step_label(tool_name)
    if tool_name not in ALLOWED_TOOLS_BY_ROLE[role]:
        return ToolExecResult(
            allowed=False,
            llm_payload={
                "error": f"Công cụ '{tool_name}' không được phép sử dụng với quyền hiện tại.",
                "denied": True,
            },
            step_label=step_label,
        )

    args = arguments if isinstance(arguments, dict) else {}

    # --- Group 1: Read & Analytics ---
    if tool_name == "lookup_sku":
        query = str(args.get("query") or "")
        limit = int(_to_int(args.get("limit")) or 5)
        req_h_arg = _to_int(args.get("horizon_days"))
        hr = _resolve_requested_horizon(ctx, req_h_arg)
        payload = tool_lookup_sku(
            ctx, query=query, limit=limit, horizon_days=req_h_arg, for_llm=for_llm
        )
        cards: list[dict[str, Any]] = []
        actions: list[CopilotCtaOut] = []
        matches = payload.get("items") or []
        if len(matches) == 1 and matches[0].get("sku") in hr.meta:
            matched_sku = str(matches[0]["sku"])
            eff_budget = _scale_default_budget(ctx.store.default_budget_vnd, hr.eff_horizon)
            plan_res: OptimizationResult | None = None
            if hr.items:
                plan_res = solve_ortools_mip(
                    hr.items,
                    ScenarioParams(name=f"Tra cứu {hr.eff_horizon} ngày", budget=eff_budget),
                    time_limit_ms=1000,
                )
            insight_data, insight_actions = build_product_insight_payload(
                sku=matched_sku,
                meta=hr.meta,
                plan_res=plan_res,
                horizon_days=hr.eff_horizon,
                effective_budget=eff_budget,
                can_view_financials=ctx.can_view_financials,
            )
            cards.append({"card_type": "product_insight", "data": insight_data})
            actions.extend(insight_actions)
        return ToolExecResult(
            allowed=True,
            llm_payload=payload,
            cards=cards,
            actions=actions,
            step_label=step_label,
        )

    if tool_name == "query_products":
        return tool_query_products(
            ctx,
            status=str(args.get("status") or "all"),
            supplier=str(args.get("supplier") or "") or None,
            only_no_incoming=bool(args.get("only_no_incoming", False)),
            min_margin_pct=args.get("min_margin_pct"),
            max_days_of_cover=args.get("max_days_of_cover"),
            min_days_of_cover=args.get("min_days_of_cover"),
            sort_by=str(args.get("sort_by") or "days_of_cover"),
            sort_dir=str(args.get("sort_dir") or "") or None,
            limit=int(_to_int(args.get("limit")) or 10),
            horizon_days=_to_int(args.get("horizon_days")),
            for_llm=for_llm,
        )

    if tool_name == "compare_skus":
        raw_queries = args.get("queries")
        queries_list = list(raw_queries) if isinstance(raw_queries, list) else []
        return tool_compare_skus(
            ctx,
            queries=queries_list,
            horizon_days=_to_int(args.get("horizon_days")),
            for_llm=for_llm,
        )

    if tool_name == "get_monthly_sales":
        month_arg = str(args.get("month") or "") or None
        raw_inc_fc = args.get("include_forecast_bar")
        include_fc = True if raw_inc_fc is None else bool(raw_inc_fc)
        hr = _resolve_requested_horizon(ctx, _to_int(args.get("horizon_days")))

        sales_full = tool_get_monthly_sales(ctx, month=month_arg, for_llm=False)
        sales_llm = (
            tool_get_monthly_sales(ctx, month=month_arg, for_llm=True)
            if (for_llm and ctx.mask_cost_for_llm)
            else dict(sales_full)
        )

        include_fin_llm = ctx.can_view_financials and not (for_llm and ctx.mask_cost_for_llm)
        sales_llm["supported_exact_horizons_days"] = [7, 14, 30]
        is_explicit_fc = hr.requested_days is not None

        if hr.is_long_term and hr.requested_days is not None:
            req_days = hr.requested_days
            eff_horizon = hr.eff_horizon
            eff_meta = hr.meta
            extrap_note = (
                f"Biểu đồ hiển thị mốc dự báo chính xác 30 ngày. "
                f"Dự báo dài hạn {req_days} ngày chỉ là ước tính quy đổi tham khảo theo mức bán trung bình "
                f"(chưa tính mùa vụ, lễ Tết)."
            )
            cards, actions, rev_30d, units_30d = _build_monthly_sales_chart_card(
                ctx,
                sales_full,
                month=month_arg,
                include_forecast_bar=include_fc,
                horizon_days=eff_horizon,
                meta_override=eff_meta,
                extra_trend_note=extrap_note,
                explicit_forecast_query=True,
            )
            mult = _long_term_multiplier(req_days)
            sales_llm["requested_horizon_days"] = req_days
            sales_llm["forecast_horizon_days"] = eff_horizon
            sales_llm["is_long_term_extrapolation"] = True
            sales_llm["model_limitation_note"] = _long_term_limitation_note(req_days)
            sales_llm["exact_30d_projected_units"] = round(units_30d, 1)
            sales_llm["rough_extrapolated_units"] = round(units_30d * mult, 1)
            if include_fin_llm:
                sales_llm["exact_30d_projected_revenue_vnd"] = round(rev_30d)
                sales_llm["rough_extrapolated_revenue_vnd"] = round(rev_30d * mult)
                overview_blk = (ctx.snapshot_dict or {}).get("overview") or {}
                forecast_blk = (ctx.snapshot_dict or {}).get("forecast") or {}
                active_days = max(int(forecast_blk.get("active_days") or 1), 1)
                total_hist_rev = float(overview_blk.get("total_revenue") or 0.0)
                if total_hist_rev > 0:
                    sales_llm["historical_monthly_avg_vnd"] = round(
                        (total_hist_rev / active_days) * 30.0
                    )
        else:
            eff_horizon = hr.eff_horizon
            eff_meta = hr.meta
            cards, actions, proj_rev, proj_units = _build_monthly_sales_chart_card(
                ctx,
                sales_full,
                month=month_arg,
                include_forecast_bar=include_fc,
                horizon_days=eff_horizon,
                meta_override=eff_meta,
                explicit_forecast_query=is_explicit_fc,
            )
            sales_llm["forecast_horizon_days"] = eff_horizon
            sales_llm["is_long_term_extrapolation"] = False
            sales_llm["projected_units"] = round(proj_units, 1)
            if include_fin_llm:
                sales_llm["projected_revenue_vnd"] = round(proj_rev)

        return ToolExecResult(
            allowed=True,
            llm_payload=sales_llm,
            cards=cards,
            actions=actions,
            step_label=step_label,
        )

    if tool_name == "get_purchase_orders":
        order_code = str(args.get("order_code") or "") or None
        status_filter = str(args.get("status") or "") or None
        limit_val = int(_to_int(args.get("limit")) or 5)
        payload = tool_get_purchase_orders(
            ctx,
            order_code=order_code,
            status=status_filter,
            limit=limit_val,
            for_llm=for_llm,
        )
        po_data, po_actions, _ = build_purchase_order_cards(
            ctx.db,
            ctx.store.id,
            order_code,
            ctx.can_view_financials,
            status_filter=status_filter,
            limit=min(limit_val, 5),
        )
        cards = [{"card_type": "purchase_order", "data": po_data}] if po_data.get("orders") else []
        return ToolExecResult(
            allowed=True,
            llm_payload=payload,
            cards=cards,
            actions=po_actions,
            step_label=step_label,
        )

    if tool_name == "get_store_suppliers":
        payload = tool_get_store_suppliers(ctx, for_llm=for_llm)
        suppliers = payload.get("suppliers") or []
        cards = []
        if suppliers:
            cards.append(
                {
                    "card_type": "product_ranking",
                    "data": {
                        "title": f"Nhà cung cấp cửa hàng ({len(suppliers)})",
                        "subtitle": "Số lượng mặt hàng và tình trạng sắp hết theo từng nhà cung cấp.",
                        "ranking_kind": "suppliers",
                        "rows": [
                            {
                                "sku": str(r.get("supplier") or ""),
                                "product_name": str(r.get("supplier") or ""),
                                "unit": "mặt hàng",
                                "supplier": f"Giao ~{int(r.get('lead_time_days') or 2)} ngày",
                                "current_stock": int(r.get("sku_count") or 0),
                                "badge": f"{int(r.get('low_stock_count') or 0)} sắp hết",
                            }
                            for r in suppliers[:10]
                        ],
                        "can_view_financials": ctx.can_view_financials,
                    },
                }
            )
        return ToolExecResult(
            allowed=True,
            llm_payload=payload,
            cards=cards,
            actions=[
                CopilotCtaOut(
                    type="navigate",
                    label="Mở danh mục Hàng hóa",
                    path="/app/products",
                    variant="secondary",
                )
            ],
            step_label=step_label,
        )

    if tool_name == "get_data_quality_and_sync":
        return tool_get_data_quality_and_sync(ctx, for_llm=for_llm)

    if tool_name == "search_product_guide":
        return tool_search_product_guide(
            ctx,
            query=str(args.get("query") or ""),
            limit=int(_to_int(args.get("limit")) or 3),
            for_llm=for_llm,
        )

    # --- Group 2: What-If Optimization ---
    if tool_name in {"simulate_scenario", "simulate_budget_plan"}:
        hr_sim = _resolve_requested_horizon(ctx, _to_int(args.get("horizon_days")))
        budget_arg = args.get("budget_vnd")
        if budget_arg is None:
            if (
                ctx.current_budget_vnd is not None
                and ctx.current_budget_vnd > 0
                and hr_sim.eff_horizon == ctx.horizon_days
            ):
                budget_arg = float(ctx.current_budget_vnd)
            else:
                budget_arg = _scale_default_budget(ctx.store.default_budget_vnd, hr_sim.eff_horizon)
        return tool_simulate_scenario(
            ctx,
            budget_vnd=budget_arg,
            horizon_days=_to_int(args.get("horizon_days")),
            cost_delta_pct=args.get("cost_delta_pct", 0.0) if tool_name == "simulate_scenario" else 0.0,
            price_delta_pct=args.get("price_delta_pct", 0.0) if tool_name == "simulate_scenario" else 0.0,
            demand_delta_pct=args.get("demand_delta_pct", 0.0) if tool_name == "simulate_scenario" else 0.0,
            risk_level=str(args.get("risk_level") or "expected"),
            supplier_filter=str(args.get("supplier_filter") or "") or None,
            exclude_skus=args.get("exclude_skus") if isinstance(args.get("exclude_skus"), list) else None,
            include_only_skus=(
                args.get("include_only_skus") if isinstance(args.get("include_only_skus"), list) else None
            ),
            for_llm=for_llm,
        )

    # --- Group 3: Smart UX & Communication ---
    if tool_name == "ask_clarification":
        return tool_ask_clarification(
            question=str(args.get("question") or ""),
            options=args.get("options") if isinstance(args.get("options"), list) else [],
        )

    if tool_name == "navigate_screen":
        return tool_navigate_screen(
            screen=str(args.get("screen") or ""),
            filters=args.get("filters") if isinstance(args.get("filters"), dict) else None,
            label=str(args.get("label") or "") or None,
        )

    if tool_name == "draft_zalo_message":
        return tool_draft_zalo_message(
            ctx,
            supplier=str(args.get("supplier") or ""),
            order_code=str(args.get("order_code") or "") or None,
            items=args.get("items") if isinstance(args.get("items"), list) else None,
            note=str(args.get("note") or "") or None,
            for_llm=for_llm,
        )

    # --- Group 3 (HITL): Action Proposals (lazy import to prevent circular imports) ---
    if tool_name in {
        "propose_order_draft",
        "propose_confirm_purchase_order",
        "propose_sku_override",
        "propose_pos_sync",
        "propose_store_memory",
    }:
        if ctx.user is None:
            return ToolExecResult(
                allowed=False,
                llm_payload={
                    "error": "Thiếu thông tin người dùng xác thực để tạo đề xuất hành động.",
                    "denied": True,
                },
                step_label=step_label,
            )

        from api.services import copilot_actions

        ok: bool = False
        payload_out: dict[str, Any] = {}
        card: dict[str, Any] | None = None

        mask_llm = bool(for_llm and ctx.mask_cost_for_llm)
        if tool_name == "propose_order_draft":
            hr_draft = _resolve_requested_horizon(ctx, _to_int(args.get("horizon_days")))
            eff_h, eff_items, eff_meta = hr_draft.eff_horizon, hr_draft.items, hr_draft.meta
            budget_arg = args.get("budget_vnd")
            if budget_arg is None:
                budget_arg = _scale_default_budget(ctx.store.default_budget_vnd, eff_h)
            ok, payload_out, card = copilot_actions.create_order_draft_proposal(
                ctx.db,
                ctx.store,
                ctx.user,
                ctx.session_id,
                items=eff_items,
                meta=eff_meta,
                horizon_days=eff_h,
                budget_vnd=budget_arg,
                supplier_filter=str(args.get("supplier_filter") or "") or None,
                item_overrides=args.get("item_overrides"),
                override_mode=str(args.get("override_mode") or "merge"),
                mask_cost_for_llm=mask_llm,
            )
            if ok and hr_draft.is_long_term and hr_draft.requested_days is not None:
                payload_out["is_long_term_extrapolation"] = True
                payload_out["requested_horizon_days"] = hr_draft.requested_days
                payload_out["horizon_clamped_note"] = (
                    f"RetailPilot AI lập bản nháp theo chu kỳ tối đa 30 ngày (không lập một đơn cho {hr_draft.requested_days} ngày)."
                )
        elif tool_name == "propose_confirm_purchase_order":
            hr_po = _resolve_requested_horizon(ctx, _to_int(args.get("horizon_days")))
            eff_h, eff_meta = hr_po.eff_horizon, hr_po.meta
            budget_arg = args.get("budget_vnd")
            if budget_arg is None:
                budget_arg = _scale_default_budget(ctx.store.default_budget_vnd, eff_h)
            ok, payload_out, card = copilot_actions.create_confirm_po_proposal(
                ctx.db,
                ctx.store,
                ctx.user,
                ctx.session_id,
                meta=eff_meta,
                horizon_days=eff_h,
                budget_vnd=budget_arg,
                items_input=args.get("items") if isinstance(args.get("items"), list) else [],
                note=str(args.get("note") or "") or None,
                mask_cost_for_llm=mask_llm,
            )
            if ok and hr_po.is_long_term and hr_po.requested_days is not None:
                payload_out["is_long_term_extrapolation"] = True
                payload_out["requested_horizon_days"] = hr_po.requested_days
                payload_out["horizon_clamped_note"] = (
                    f"RetailPilot AI chốt đơn nhập theo chu kỳ tối đa 30 ngày (không chốt một đơn cho {hr_po.requested_days} ngày)."
                )
        elif tool_name == "propose_sku_override":
            ok, payload_out, card = copilot_actions.create_sku_override_proposal(
                ctx.db,
                ctx.store,
                ctx.user,
                ctx.session_id,
                meta=ctx.meta,
                changes=args.get("changes") if isinstance(args.get("changes"), list) else [],
                mask_cost_for_llm=mask_llm,
            )
        elif tool_name == "propose_pos_sync":
            ok, payload_out, card = copilot_actions.create_pos_sync_proposal(
                ctx.db,
                ctx.store,
                ctx.user,
                ctx.session_id,
                full_resync=bool(args.get("full_resync", False)),
            )
        elif tool_name == "propose_store_memory":
            ok, payload_out, card = copilot_actions.create_store_memory_proposal(
                ctx.db,
                ctx.store,
                ctx.user,
                ctx.session_id,
                operation=str(args.get("operation") or "save"),
                category=str(args.get("category") or "purchasing_rule"),
                content=str(args.get("content") or ""),
                memory_id=_to_int(args.get("memory_id")),
                mask_cost_for_llm=mask_llm,
            )

        if for_llm and ctx.mask_cost_for_llm:
            payload_out = _mask_proposal_llm_payload(payload_out)

        return ToolExecResult(
            allowed=ok,
            llm_payload=payload_out,
            cards=[card] if card is not None else [],
            actions=[],
            step_label=step_label,
        )

    return ToolExecResult(
        allowed=False,
        llm_payload={"error": "Công cụ không tồn tại.", "denied": True},
        step_label=step_label,
    )


# ---------------------------------------------------------------------------
# Legacy v2 Backward-Compatible Dispatcher
# ---------------------------------------------------------------------------


def execute_copilot_tool(
    tool_name: str,
    arguments: dict[str, Any],
    ctx: CopilotToolContext,
    *,
    for_llm: bool = False,
) -> tuple[bool, dict[str, Any]]:
    """Backward-compatible v2 tool executor returning (allowed, payload)."""
    role = normalize_role(ctx.user_role)
    # Keep legacy read-only v2 alias `get_inventory_summary` working when role can query_products
    if tool_name == "get_inventory_summary" and "query_products" in ALLOWED_TOOLS_BY_ROLE[role]:
        args = arguments if isinstance(arguments, dict) else {}
        return True, tool_get_inventory_summary(
            ctx,
            status=str(args.get("status") or "all"),
            supplier=str(args.get("supplier") or "") or None,
            limit=int(_to_int(args.get("limit")) or 10),
            for_llm=for_llm,
        )

    if tool_name not in ALLOWED_TOOLS_BY_ROLE[role]:
        return (
            False,
            {
                "error": f"Công cụ '{tool_name}' không được phép sử dụng với quyền hiện tại.",
                "denied": True,
            },
        )

    args = arguments if isinstance(arguments, dict) else {}
    if tool_name == "lookup_sku":
        return True, tool_lookup_sku(
            ctx,
            query=str(args.get("query") or ""),
            limit=int(_to_int(args.get("limit")) or 5),
            for_llm=for_llm,
        )
    if tool_name == "get_monthly_sales":
        return True, tool_get_monthly_sales(
            ctx,
            month=str(args.get("month") or "") or None,
            for_llm=for_llm,
        )
    if tool_name == "get_purchase_orders":
        return True, tool_get_purchase_orders(
            ctx,
            order_code=str(args.get("order_code") or "") or None,
            status=str(args.get("status") or "") or None,
            limit=int(_to_int(args.get("limit")) or 5),
            for_llm=for_llm,
        )
    if tool_name == "get_store_suppliers":
        return True, tool_get_store_suppliers(ctx, for_llm=for_llm)
    if tool_name == "simulate_budget_plan":
        budget_val = float(_to_float(args.get("budget_vnd")) or ctx.store.default_budget_vnd or 6_000_000)
        horizon_val = _to_int(args.get("horizon_days"))
        payload, _ = tool_simulate_budget_plan(
            ctx,
            budget_vnd=budget_val,
            horizon_days=horizon_val,
            for_llm=for_llm,
        )
        return True, payload

    # Delegate any v3 tool calls cleanly via execute_copilot_tool_v3
    res = execute_copilot_tool_v3(tool_name, args, ctx, for_llm=for_llm)
    return res.allowed, res.llm_payload


# ---------------------------------------------------------------------------
# Deterministic Grounding Helpers (Overstock Q4 & Swap/Reallocation Q5)
# ---------------------------------------------------------------------------

_OVERSTOCK_QUESTION_RE = re.compile(
    r"\b(?:"
    r"ton\s+(?:kho\s+)?nhieu|om\s+von|ban\s+cham|ton\s+(?:kho\s+)?lau|"
    r"ton\s+(?:kho\s+)?cao(?:\s+nhat)?|ton\s+dong|xa\s+hang|dong\s+von|u\s+dong|cham\s+ban"
    r")\b"
)

_STRONG_SWAP_PHRASE_RE = re.compile(
    r"\b(?:"
    r"de\s+danh\s+von|chuyen\s+(?:von|tien)|phan\s+bo\s+lai|chia\s+lai\s+von|"
    r"thay\s+bang|thay\s+cho|thay\s+vi|"
    r"(?:bot|giam|cat|bo)\b.{0,45}\b(?:de\s+nhap|nhap\s+them|sang\s+nhap|sang\s+lay|them\s+tien|de\s+danh\s+von|chuyen\s+sang|thay\s+bang)|"
    r"(?:doi|chuyen)\b.{0,40}\b(?:sang|lay|thanh|bang)|"
    r"(?:them\s+tien|uu\s+tien\s+nhap|nhap\s+them)\b.{0,45}\b(?:bot|giam|cat|bo|thay|doi|chuyen|tu)"
    r")\b"
)

_SWAP_ADJUST_CUE_RE = re.compile(
    r"\b(?:bot|giam|cat|chuyen|doi|de\s+danh\s+von|them\s+tien|uu\s+tien\s+nhap|thay\s+bang|nhap\s+them)\b"
)

_SWAP_NON_PRODUCT_WORDS = frozenset(
    {
        "toi", "minh", "em", "anh", "chi", "shop", "cua", "hang", "tiem", "ban", "cho",
        "hoi", "xem", "muon", "can", "nen", "duoc", "khong", "ko", "giup", "nhe", "nha",
        "giam", "cat", "chuyen", "doi", "thay", "bang", "sang", "lay", "them", "it",
        "nhieu", "hon", "nhat", "vao", "ra", "len", "xuong", "lai", "nhap", "mua", "dat",
        "don", "ton", "kho", "von", "tien", "ngan", "sach", "uu", "tien", "de", "danh", "vi",
        "ma", "va", "hay", "hoac", "neu", "thi", "la", "co", "chua", "da", "dang", "se",
        "trong", "ngoai", "nay", "do", "kia", "het", "sap", "con", "bao", "may", "tu", "den",
        "ngay", "tuan", "thang", "nam", "trieu", "nghin", "ngan", "tram", "dong", "vnd",
        "thung", "loc", "goi", "chai", "lon", "hop", "tui", "kg", "gam", "lit", "ml",
        "cai", "chiec", "qua", "trai", "day", "hu", "tuyp", "bi", "kien", "phan",
        "phuong", "an", "ke", "hoach", "chia", "tinh", "thu", "gi", "nao", "sao",
        "the", "oi", "voi", "cung", "nhu", "tai", "du", "thieu", "mot", "hai",
        "bon", "sau", "bay", "tam", "chin", "muoi", "tang", "khac", "nua", "chut",
        "xiu", "dung", "luon", "roi", "di", "ve", "a", "loai", "mon", "hieu", "nhan",
        "ben", "ay", "hien", "truoc", "nhung", "cac", "nha", "cap", "tat", "ca",
        "phu", "hop", "hon", "qua", "so", "luong", "gia", "von", "lai", "nhuan",
    }
)

_ACCENTED_NON_PRODUCT_NFC = frozenset(
    {
        "bớt", "bỏ", "bộ", "để", "cả", "đầu", "đã", "năm", "mặt", "vì", "vỉ",
        "lại", "này", "đó", "ấy", "bên", "cần", "cân", "tăng", "đổi", "cắt",
        "giảm", "chuyển", "nhập", "thêm", "vốn", "tiền", "đơn", "hàng", "bán",
        "mới", "cũ", "tốt", "hơn", "nhất", "nào", "sao", "được", "không", "giúp",
    }
)

_GENERIC_PRODUCT_MODIFIERS = frozenset(
    {
        "tuoi", "sach", "ngon", "re", "dat", "moi", "cu", "nho", "lon", "dac",
        "ngot", "cay", "chua", "man", "xanh", "do", "vang", "trang", "den", "thuong",
        "tam", "dac", "biet", "nguyen", "chat", "khong", "duong", "co", "vi",
    }
)


def is_overstock_question(question: str) -> bool:
    """Return True when the user asks about overstock, slow-moving, or capital-tied products."""
    folded = fold_vi(question or "")
    if not folded:
        return False
    return bool(_OVERSTOCK_QUESTION_RE.search(folded))


def _extract_swap_candidates(
    question: str,
    meta: dict[str, dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """Extract unambiguous product tokens and bigrams from a Vietnamese question."""
    nfc_low = unicodedata.normalize("NFC", str(question or "")).lower()
    raw_words = re.findall(r"[^\W\d_]+|\d+", nfc_low)
    all_names_folded = [fold_vi(str(m.get("product_name") or "")) for m in meta.values()]

    kept_folded: list[str] = []
    for idx, orig in enumerate(raw_words):
        if orig.isdigit():
            continue
        f_tok = fold_vi(orig)
        if len(f_tok) < 2:
            continue
        if orig in _ACCENTED_NON_PRODUCT_NFC:
            continue
        if f_tok in _SWAP_NON_PRODUCT_WORDS:
            continue
        # Handle unaccented ambiguous "bot" (bớt vs bột) and "bo" (bỏ vs bò/bơ) via catalog bigrams
        if orig == "bot":
            nxt = fold_vi(raw_words[idx + 1]) if idx + 1 < len(raw_words) else ""
            if nxt and any(f"bot {nxt}" in nm for nm in all_names_folded):
                kept_folded.append("bot")
            continue
        if orig == "bo":
            prv = fold_vi(raw_words[idx - 1]) if idx - 1 >= 0 else ""
            nxt = fold_vi(raw_words[idx + 1]) if idx + 1 < len(raw_words) else ""
            has_bg = (prv and any(f"{prv} bo" in nm for nm in all_names_folded)) or (
                nxt and any(f"bo {nxt}" in nm for nm in all_names_folded)
            )
            if has_bg:
                kept_folded.append("bo")
            continue
        kept_folded.append(f_tok)

    # Deduplicate tokens preserving order
    unique_tokens = list(dict.fromkeys(kept_folded))
    bigrams: list[str] = []
    for i in range(len(kept_folded) - 1):
        bg = f"{kept_folded[i]} {kept_folded[i + 1]}"
        if bg not in bigrams:
            bigrams.append(bg)
    return unique_tokens, bigrams


def match_catalog_skus_for_question(
    question: str,
    meta: dict[str, dict[str, Any]],
    *,
    current_plan_qtys: dict[str, int] | None = None,
    include_financials: bool = True,
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Match all real catalog SKUs corresponding to product words in the question."""
    if not meta:
        return [], [], []

    tokens, bigrams = _extract_swap_candidates(question, meta)
    q_fold = fold_vi(question or "")
    plan_qtys = current_plan_qtys or {}

    sku_scores: dict[str, int] = {}
    sku_matched_tokens: dict[str, list[str]] = {}
    token_hits: dict[str, list[str]] = {tok: [] for tok in tokens}

    for sku, m in meta.items():
        name_f = fold_vi(str(m.get("product_name") or ""))
        sku_f = fold_vi(sku)
        name_token_set = set(re.findall(r"[a-z0-9]+", name_f))
        score = 0
        hit_toks: list[str] = []

        if len(sku_f) >= 4 and re.search(rf"(?<![a-z0-9]){re.escape(sku_f)}(?![a-z0-9])", q_fold):
            score += 120

        for tok in tokens:
            matched_tok = False
            if tok in name_token_set or tok == sku_f:
                score += 20
                matched_tok = True
            elif len(tok) >= 4 and (tok in name_f or tok in sku_f):
                score += 10
                matched_tok = True
            if matched_tok:
                hit_toks.append(tok)
                token_hits[tok].append(sku)

        for bg in bigrams:
            if bg in name_f:
                score += 35

        if score > 0:
            sku_scores[sku] = score
            sku_matched_tokens[sku] = hit_toks

    # Ensure every matched product keyword gets representation (in-plan SKUs prioritized)
    selected_skus: list[str] = []
    seen_skus: set[str] = set()

    def _sort_key(sku_id: str) -> tuple[Any, ...]:
        qty_in_plan = int(plan_qtys.get(sku_id, 0) or 0)
        return (
            0 if qty_in_plan > 0 else 1,
            -sku_scores.get(sku_id, 0),
            _safe_days_of_cover(meta[sku_id], 999.0),
            sku_id,
        )

    for tok in tokens:
        hits = sorted(token_hits.get(tok) or [], key=_sort_key)
        for sku_id in hits[:5]:
            if sku_id not in seen_skus:
                seen_skus.add(sku_id)
                selected_skus.append(sku_id)

    for sku_id in sorted(sku_scores.keys(), key=_sort_key):
        if len(selected_skus) >= 16:
            break
        if sku_id not in seen_skus:
            seen_skus.add(sku_id)
            selected_skus.append(sku_id)

    selected_skus.sort(key=_sort_key)
    matched_terms = [tok for tok in tokens if token_hits.get(tok)]
    unmatched_terms = [
        tok
        for tok in tokens
        if not token_hits.get(tok)
        and len(tok) >= 3
        and tok not in _GENERIC_PRODUCT_MODIFIERS
    ]

    entries: list[dict[str, Any]] = []
    for sku_id in selected_skus[:16]:
        m = meta[sku_id]
        curr_qty = int(plan_qtys.get(sku_id, 0) or 0)
        unit_cost = float(m.get("purchase_unit_cost") or 0.0)
        entry: dict[str, Any] = {
            "sku": sku_id,
            "product_name": str(m.get("product_name") or sku_id),
            "unit": str(m.get("unit") or "Đơn vị"),
            "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
            "opening_stock": round(float(m.get("opening_stock") or 0.0), 1),
            "incoming_stock": int(m.get("incoming_stock") or 0),
            "days_of_cover": round(_safe_days_of_cover(m, 0.0), 1),
            "scaled_demand": round(float(m.get("scaled_demand") or 0.0), 1),
            "pack_size": max(1, int(m.get("pack_size") or 1)),
            "minimum_order_qty": max(1, int(m.get("minimum_order_qty") or 1)),
            "current_order_qty": curr_qty,
            "in_current_plan": curr_qty > 0,
            "is_overstock": _is_overstock(m),
            "is_negative_margin": _is_negative_margin(m),
            "matched_keywords": sku_matched_tokens.get(sku_id, []),
        }
        if include_financials:
            entry["purchase_unit_cost_vnd"] = round(unit_cost)
            entry["current_plan_cost_vnd"] = round(unit_cost * curr_qty)
        entries.append(entry)

    return entries, matched_terms, unmatched_terms


def is_swap_reallocation_question(question: str, meta: dict[str, dict[str, Any]]) -> bool:
    """Return True when the user asks to reduce/swap one product to allocate budget to another."""
    folded = fold_vi(question or "")
    if not folded:
        return False
    if _STRONG_SWAP_PHRASE_RE.search(folded):
        return True
    if not _SWAP_ADJUST_CUE_RE.search(folded):
        return False
    matched_entries, matched_terms, _ = match_catalog_skus_for_question(question, meta)
    return bool(matched_entries and matched_terms)


def _fmt_vnd_dot(amount: float | int) -> str:
    n = int(round(float(amount or 0)))
    sign = "-" if n < 0 else ""
    return f"{sign}{abs(n):,}".replace(",", ".") + "đ"


def build_swap_reallocation_grounding(
    ctx: CopilotToolContext,
    *,
    question: str,
    budget_vnd: float,
    horizon_days: int,
    sim_data: dict[str, Any] | None,
    include_financials: bool,
) -> dict[str, Any]:
    """Build deterministic catalog + budget-plan grounding facts for product swap/reallocation turns."""
    item_quantities: dict[str, int] = {}
    if isinstance(sim_data, dict) and isinstance(sim_data.get("item_quantities"), dict):
        item_quantities = {
            str(k): int(v or 0) for k, v in sim_data["item_quantities"].items()
        }

    matched_entries, matched_terms, unmatched_terms = match_catalog_skus_for_question(
        question,
        ctx.meta,
        current_plan_qtys=item_quantities,
        include_financials=include_financials,
    )

    plan_active: list[dict[str, Any]] = []
    if isinstance(sim_data, dict) and isinstance(sim_data.get("items"), list):
        for it in sim_data["items"]:
            if not isinstance(it, dict):
                continue
            row = {
                "sku": str(it.get("sku") or ""),
                "product_name": str(it.get("product_name") or ""),
                "unit": str(it.get("unit") or ""),
                "buy_qty": int(it.get("buy_qty") or 0),
                "days_of_cover": it.get("days_of_cover"),
            }
            if include_financials:
                row["purchase_cost_vnd"] = it.get("purchase_cost_vnd")
            plan_active.append(row)

    in_plan_matched = [e for e in matched_entries if e["in_current_plan"]]
    zero_plan_matched = [e for e in matched_entries if not e["in_current_plan"]]
    remaining_vnd = (
        float(sim_data.get("remaining_budget_vnd") or 0.0)
        if isinstance(sim_data, dict) and sim_data.get("remaining_budget_vnd") is not None
        else 0.0
    )

    feasibility_facts: list[str] = []
    if unmatched_terms:
        feasibility_facts.append(
            "Từ khóa KHÔNG có trong danh mục cửa hàng: "
            + ", ".join(unmatched_terms)
            + ". Tuyệt đối KHÔNG nhắc tên thương hiệu không có trong danh mục hoặc bịa số liệu cho chúng."
        )
    if not matched_entries:
        feasibility_facts.append(
            "Không tìm thấy mặt hàng nào trong danh mục cửa hàng khớp trực tiếp với các từ khóa sản phẩm trong câu hỏi."
        )
    else:
        if in_plan_matched:
            desc = "; ".join(
                (
                    f"{e['product_name']} ({e['current_order_qty']} {e['unit']}, trị giá {_fmt_vnd_dot(e['current_plan_cost_vnd'])})"
                    if include_financials
                    else f"{e['product_name']} ({e['current_order_qty']} {e['unit']})"
                )
                for e in in_plan_matched
            )
            feasibility_facts.append(f"Mặt hàng liên quan ĐANG CÓ trong phương án nhập hiện tại: {desc}.")
        else:
            feasibility_facts.append(
                "Tất cả mặt hàng khớp từ khóa đều đang có số lượng = 0 trong phương án nhập hiện tại."
            )

        if zero_plan_matched:
            zero_desc = "; ".join(
                f"{e['product_name']} (số lượng hiện tại = 0, tồn {e['opening_stock']} {e['unit']}, đủ ~{e['days_of_cover']} ngày"
                + (", đang tồn nhiều >45 ngày" if e["is_overstock"] else "")
                + (", biên lãi âm" if e["is_negative_margin"] else "")
                + ")"
                for e in zero_plan_matched[:8]
            )
            feasibility_facts.append(f"Mặt hàng khớp từ khóa nhưng ĐANG BẰNG 0 trong phương án hiện tại: {zero_desc}.")

        # Concrete swap math between an in-plan item and an eligible target item
        eligible_targets = [
            e
            for e in matched_entries
            if not e["is_overstock"] and not e["is_negative_margin"]
        ]
        # Prefer zero-plan target first, or second item in matched_entries
        target_item = next(
            (e for e in zero_plan_matched if not e["is_overstock"] and not e["is_negative_margin"]),
            eligible_targets[-1] if len(eligible_targets) >= 2 else None,
        )
        source_item = next(
            (e for e in in_plan_matched if target_item is None or e["sku"] != target_item["sku"]),
            None,
        )
        if source_item is not None and target_item is not None and include_financials:
            src_cost = float(source_item.get("purchase_unit_cost_vnd") or 0.0)
            src_pack = max(1, int(source_item.get("pack_size") or 1))
            cut_qty = min(int(source_item.get("current_order_qty") or 0), src_pack)
            freed_one_step = src_cost * cut_qty
            tgt_cost = float(target_item.get("purchase_unit_cost_vnd") or 0.0)
            tgt_pack = max(1, int(target_item.get("pack_size") or 1))
            tgt_moq = max(1, int(target_item.get("minimum_order_qty") or 1))
            tgt_already_in_plan = int(target_item.get("current_order_qty") or 0) > 0
            tgt_min_add = tgt_pack if tgt_already_in_plan else int(math.ceil(tgt_moq / tgt_pack) * tgt_pack)
            tgt_min_cost = tgt_cost * tgt_min_add
            if freed_one_step > 0 and tgt_cost > 0:
                avail_after_cut = remaining_vnd + freed_one_step
                can_afford_min = avail_after_cut >= tgt_min_cost
                max_packs = int(avail_after_cut // (tgt_cost * tgt_pack)) if tgt_cost * tgt_pack > 0 else 0
                add_qty = max_packs * tgt_pack if max_packs * tgt_pack >= tgt_min_add else 0
                feasibility_facts.append(
                    f"Tính thử chuyển vốn: giảm {cut_qty} {source_item['unit']} {source_item['product_name']} "
                    f"(giải phóng {_fmt_vnd_dot(freed_one_step)}, cộng vốn dư {_fmt_vnd_dot(remaining_vnd)} thành {_fmt_vnd_dot(avail_after_cut)}) "
                    + (
                        f"có thể nhập thêm tối đa {add_qty} {target_item['unit']} {target_item['product_name']} "
                        f"(tối thiểu thêm {tgt_min_add} {target_item['unit']} = {_fmt_vnd_dot(tgt_min_cost)})."
                        if can_afford_min and add_qty > 0
                        else f"vẫn chưa đủ mức nhập tối thiểu thêm {tgt_min_add} {target_item['unit']} {target_item['product_name']} ({_fmt_vnd_dot(tgt_min_cost)}); cần cắt thêm hoặc tăng ngân sách."
                    )
                )

    payload: dict[str, Any] = {
        "horizon_days": horizon_days,
        "catalog_total_skus": len(ctx.meta),
        "matched_keywords": matched_terms,
        "unmatched_terms_not_in_store": unmatched_terms,
        "matched_catalog_products": matched_entries,
        "current_plan_active_items": plan_active[:12],
        "swap_feasibility_facts": feasibility_facts,
    }
    if include_financials:
        payload["budget_vnd"] = int(round(budget_vnd))
        if isinstance(sim_data, dict):
            payload["total_cost_vnd"] = sim_data.get("total_cost_vnd")
            payload["remaining_budget_vnd"] = sim_data.get("remaining_budget_vnd")
    return payload
