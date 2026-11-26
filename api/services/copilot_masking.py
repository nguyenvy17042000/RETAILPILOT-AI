"""Reversible per-turn monetary tokenization and PII redaction for Copilot v3 Cloud LLM privacy."""
from __future__ import annotations

import re
from typing import Any

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]+")
_BOUNDARY_TAG_RE = re.compile(r"</?untrusted_business_data>", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<![\d.])(?:"
    # International +84 with optional space/dot/hyphen separators
    r"\+84[.\s-]?(?:[1-9]\d{1,2}[.\s-]\d{3,4}[.\s-]\d{3,4}|[1-9]\d{7,9})"
    r"|"
    # Compact 84 without '+' (strict VN mobile 84[35789]+8d or landline 842+9d; never matches 84.000.000.000)
    r"84(?:[35789]\d{8}|2\d{9})"
    r"|"
    # Domestic 0-prefixed mobile or landline (e.g. 0912.345.678, 028 3822 1234, 0912345678)
    r"0(?:[1-9]\d{1,2}[.\s-]\d{3,4}[.\s-]\d{3,4}|[1-9]\d{7,9})"
    r")(?!\d)"
)

# Quantities followed by measurement or count units must NEVER be masked as VND currency.
_UNIT_EXCLUSION = (
    r"(?!\s*(?:ml|g|gr|gram|kg|l|lít|lit|cm|mm|m|km|"
    r"ngày|ngay|tháng|thang|năm|nam|tuần|tuan|giờ|gio|phút|phut|"
    r"thùng|thung|gói|goi|lon|chai|lốc|loc|hộp|hop|cái|cai|chiếc|chiec|"
    r"túi|tui|bịch|bich|hũ|hu|viên|vien|cây|cay|cuộn|cuon|bộ|bo|đôi|doi|"
    r"lượt|luot|đơn|don|mã|ma|sku|%)(?!\w))"
)

_CURRENCY_OPT = r"(?:\s*(?:vnđ|vnd|đồng|dong|₫|đ))?"

# Single-pass left-to-right monetary matcher ordered from most specific to least specific.
_MONETARY_RE = re.compile(
    r"(?:"
    # 0. Compound Vietnamese phrasing: "1 tỷ 200 triệu", "1tỷ200tr", "4 triệu 500 nghìn", "4tr500k"
    r"(?<![\w.,])(?P<comp_b_whole>\d+)\s*(?:tỷ|ty|tỉ|ti)\s*(?P<comp_b_m>\d{1,3})\s*(?:triệu|trieu|tr)"
    + _CURRENCY_OPT
    + r"(?!\w)"
    r"|"
    r"(?<![\w.,])(?P<comp_m_whole>\d+)\s*(?:triệu|trieu|tr)\s*(?P<comp_m_k>\d{1,3})\s*(?:k|nghìn|nghin|ngàn|ngan)"
    + _CURRENCY_OPT
    + r"(?!\w)"
    r"|"
    # 1. Attached Vietnamese shorthand: "4tr5", "4tr500", "1tỷ2", "120k5"
    r"(?<![\w.,])(?P<attached_whole>\d+)\s*(?P<attached_unit>tỷ|ty|tỉ|ti|triệu|trieu|tr|k)(?P<attached_frac>\d+)"
    + _CURRENCY_OPT
    + r"(?!\w)"
    r"|"
    # 2. Half-unit phrasing: "4 triệu rưỡi", "4tr rưỡi", "1 tỷ rưỡi", "50 nghìn rưỡi"
    r"(?<![\w.,])(?P<half_whole>\d+)\s*(?P<half_unit>tỷ|ty|tỉ|ti|triệu|trieu|tr|k|nghìn|nghin|ngàn|ngan)\s*(?:rưỡi|ruoi)"
    + _CURRENCY_OPT
    + r"(?!\w)"
    r"|"
    # 3. Scaled billion / million: "4 triệu", "4,5tr", "4.5tr", "1,2 tỷ"
    r"(?<![\w.,])(?P<bm_num>\d+(?:[.,]\d+)?)\s*(?P<bm_unit>tỷ|ty|tỉ|ti|triệu|trieu|tr)"
    + _CURRENCY_OPT
    + r"(?!\w)"
    r"|"
    # 4. Scaled thousand: "120k", "500 nghìn", "500 ngàn", "4.500k"
    r"(?<![\w.,])(?P<k_num>\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(?:k|nghìn|nghin|ngàn|ngan)"
    + _CURRENCY_OPT
    + r"(?!\w)"
    r"|"
    # 5. Explicit currency suffix: "4.000.000đ", "4,000,000 vnd", "4000000đ", "96000 đồng"
    r"(?<![\w.,])(?P<curr_num>\d{1,3}(?:(?:\.\d{3})+|(?:,\d{3})+)|\d+)\s*(?:vnđ|vnd|đồng|dong|₫|đ)(?!\w)"
    r"|"
    # 6. Thousand-grouped number without currency suffix: "4.000.000", "4.000.000-5.000.000", "96.000"
    r"(?<![A-Za-z]-)(?<![\w.,/])(?P<grp_num>\d{1,3}(?:(?:\.\d{3})+|(?:,\d{3})+))(?![\w%]|-[A-Za-z]|[.,]\d|/\d)"
    + _UNIT_EXCLUSION
    + r"|"
    # 7. Bare ungrouped integer >= 10,000 (preserving letter-attached codes like PO-00001, SKU-99999, 12345-ABC)
    r"(?<![A-Za-z]-)(?<![\w.,/])(?P<bare_num>\d{5,12})(?![\w%]|-[A-Za-z]|[.,]\d|/\d)"
    + _UNIT_EXCLUSION
    + r")",
    re.IGNORECASE,
)

_EXACT_TOKEN_RE = re.compile(
    r"^\s*\[?TIEN_(\d+)\]?\s*(?:vnđ|vnd|đồng|dong|₫|đ)?\s*$",
    re.IGNORECASE,
)
_EMBEDDED_TOKEN_RE = re.compile(r"\[TIEN_(\d+)\]", re.IGNORECASE)
_PURE_NUMERIC_RE = re.compile(r"^\s*[+-]?\d+(?:\.\d+)?\s*$")

_PROSE_KEYS = frozenset(
    {
        "note",
        "content",
        "question",
        "query",
        "label",
        "summary",
        "title",
        "message",
        "message_text",
        "reason",
        "description",
    }
)
_MONETARY_KEYS = frozenset(
    {
        "budget_vnd",
        "budget",
        "purchase_unit_cost",
        "purchase_unit_cost_vnd",
        "unit_cost",
        "unit_cost_vnd",
        "cost_vnd",
        "price_vnd",
        "ref_price",
        "ref_price_vnd",
        "amount_vnd",
        "total_vnd",
        "min_cost_vnd",
        "max_cost_vnd",
    }
)


def format_vnd(amount: int | float) -> str:
    """Format an integer VND value using Vietnamese dot-grouped currency (e.g. 4.500.000đ)."""
    n = int(round(float(amount)))
    sign = "-" if n < 0 else ""
    return f"{sign}{abs(n):,}".replace(",", ".") + "đ"


def _unit_multiplier(unit: str) -> int:
    u = unit.lower()
    if u in {"tỷ", "ty", "tỉ", "ti"}:
        return 1_000_000_000
    if u in {"triệu", "trieu", "tr"}:
        return 1_000_000
    return 1_000


def _match_to_vnd(m: re.Match[str]) -> int | None:
    """Convert a _MONETARY_RE regex match into an exact positive integer VND amount, or None to preserve."""
    if m.group("comp_b_whole") is not None:
        val = int(m.group("comp_b_whole")) * 1_000_000_000 + int(m.group("comp_b_m")) * 1_000_000
        return val if val > 0 else None

    if m.group("comp_m_whole") is not None:
        val = int(m.group("comp_m_whole")) * 1_000_000 + int(m.group("comp_m_k")) * 1_000
        return val if val > 0 else None

    if m.group("attached_whole") is not None:
        whole = int(m.group("attached_whole"))
        frac_str = m.group("attached_frac")
        mult = _unit_multiplier(m.group("attached_unit"))
        val = int(round((whole + int(frac_str) / (10 ** len(frac_str))) * mult))
        return val if val > 0 else None

    if m.group("half_whole") is not None:
        whole = int(m.group("half_whole"))
        mult = _unit_multiplier(m.group("half_unit"))
        val = whole * mult + mult // 2
        return val if val > 0 else None

    if m.group("bm_num") is not None:
        num = float(m.group("bm_num").replace(",", "."))
        mult = _unit_multiplier(m.group("bm_unit"))
        val = int(round(num * mult))
        return val if val > 0 else None

    if m.group("k_num") is not None:
        raw_num = m.group("k_num")
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw_num):
            num = float(re.sub(r"[.,]", "", raw_num))
        else:
            num = float(raw_num.replace(",", "."))
        val = int(round(num * 1_000))
        return val if val > 0 else None

    if m.group("curr_num") is not None:
        digits = re.sub(r"[.,]", "", m.group("curr_num"))
        val = int(digits)
        return val if val > 0 else None

    if m.group("grp_num") is not None:
        raw_grp = m.group("grp_num")
        if raw_grp.startswith("0"):
            return None
        digits = re.sub(r"[.,]", "", raw_grp)
        val = int(digits)
        return val if val >= 1_000 else None

    if m.group("bare_num") is not None:
        raw_bare = m.group("bare_num")
        if raw_bare.startswith("0"):
            return None
        val = int(raw_bare)
        if 1990 <= val <= 2099 or val < 10_000:
            return None
        return val

    return None


def parse_vietnamese_amount(text: str) -> int | None:
    """Parse a standalone Vietnamese monetary string (e.g. '4tr5', '120k', '4.000.000đ') into exact int VND."""
    s = str(text or "").strip()
    if not s:
        return None
    m = _MONETARY_RE.fullmatch(s)
    if not m:
        return None
    return _match_to_vnd(m)


class MonetaryTokenizer:
    """Per-turn RAM-only tokenizer replacing Vietnamese monetary amounts with [TIEN_N] tokens.

    Ensures Cloud LLMs never see raw VND numbers when `ai_mask_cost=True`, while Python tools
    deterministically resolve `[TIEN_N]` tokens back to exact integer VND amounts.
    """

    def __init__(self) -> None:
        self.token_to_vnd: dict[str, int] = {}
        self._vnd_to_token: dict[int, str] = {}

    def _allocate_token(self, amount_vnd: int) -> str:
        existing = self._vnd_to_token.get(amount_vnd)
        if existing is not None:
            return existing
        token = f"[TIEN_{len(self.token_to_vnd) + 1}]"
        self.token_to_vnd[token] = amount_vnd
        self._vnd_to_token[amount_vnd] = token
        return token

    def mask_text(self, text: str) -> str:
        """Sanitize control chars/boundary tags, mask PII, and tokenize VND amounts into [TIEN_N]."""
        s = _CONTROL_CHARS_RE.sub(" ", str(text or ""))
        s = _BOUNDARY_TAG_RE.sub("", s)
        s = _EMAIL_RE.sub("[EMAIL_ẨN]", s)
        s = _PHONE_RE.sub("[SDT_ẨN]", s)

        def _replace_amount(m: re.Match[str]) -> str:
            vnd = _match_to_vnd(m)
            if vnd is None:
                return m.group(0)
            return self._allocate_token(vnd)

        s = _MONETARY_RE.sub(_replace_amount, s)
        s = re.sub(r"[ \t]{2,}", " ", s)
        return s.strip()

    def _inline_replace_tokens(self, text: str) -> str:
        def _sub(m: re.Match[str]) -> str:
            key = f"[TIEN_{int(m.group(1))}]"
            if key in self.token_to_vnd:
                return format_vnd(self.token_to_vnd[key])
            return m.group(0)

        return _EMBEDDED_TOKEN_RE.sub(_sub, text)

    def resolve_value(self, value: Any) -> Any:
        """Resolve a [TIEN_N] token, numeric value, or standalone Vietnamese monetary string into exact VND."""
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value
        if not isinstance(value, str):
            return value

        s = value.strip()
        if not s:
            return value

        # 1. Exact token match (e.g. "[TIEN_1]", "[tien_1]", "[TIEN_1]đ")
        m_exact = _EXACT_TOKEN_RE.match(s)
        if m_exact:
            key = f"[TIEN_{int(m_exact.group(1))}]"
            if key in self.token_to_vnd:
                return self.token_to_vnd[key]
            return value

        # 2. Embedded token(s) (e.g. "vốn [TIEN_1]" -> 4500000; "[TIEN_1] đến [TIEN_2]" -> inline text)
        embedded_ids = _EMBEDDED_TOKEN_RE.findall(s)
        if embedded_ids:
            resolved_ids = [f"[TIEN_{int(i)}]" for i in embedded_ids if f"[TIEN_{int(i)}]" in self.token_to_vnd]
            if len(embedded_ids) == 1 and len(resolved_ids) == 1:
                return self.token_to_vnd[resolved_ids[0]]
            if resolved_ids:
                return self._inline_replace_tokens(value)
            return value

        # 3. Standalone Vietnamese monetary shorthand (e.g. "4tr5", "120k", "4.000.000đ")
        parsed_vnd = parse_vietnamese_amount(s)
        if parsed_vnd is not None:
            return parsed_vnd

        # 4. Standalone plain numeric string (e.g. "4500000", "12.5")
        if _PURE_NUMERIC_RE.match(s):
            if "." in s:
                return float(s)
            return int(s)

        return value

    def resolve_args(self, args: Any) -> Any:
        """Recursively resolve [TIEN_N] tokens inside tool argument dicts and lists."""
        return self._resolve_node(args, key=None)

    def _resolve_node(self, node: Any, key: str | None) -> Any:
        if isinstance(node, dict):
            return {k: self._resolve_node(v, str(k).lower()) for k, v in node.items()}
        if isinstance(node, list):
            return [self._resolve_node(item, key) for item in node]
        if isinstance(node, tuple):
            return tuple(self._resolve_node(item, key) for item in node)
        if isinstance(node, str):
            if _EXACT_TOKEN_RE.match(node.strip()):
                if key in _PROSE_KEYS:
                    return self._inline_replace_tokens(node)
                return self.resolve_value(node)
            if _EMBEDDED_TOKEN_RE.search(node):
                if key in _MONETARY_KEYS:
                    return self.resolve_value(node)
                return self._inline_replace_tokens(node)
            if key in _MONETARY_KEYS:
                return self.resolve_value(node)
            return node
        return node
