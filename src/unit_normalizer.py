"""
Deterministic Base-Unit Normalization Layer (Pre-Analytics & Pre-Forecasting):
Standardizes retail units to clear base selling units BEFORE aggregation, reconciliation,
forecasting, and optimization — while strictly preserving total revenue, COGS, gross profit,
and supplier pack/case ordering rules (`pack_size`, `minimum_order_qty`):

Standardized Base Units:
  1. Bia & Nước ngọt (beer / soft drinks / energy drinks) -> 'Lon'
     (e.g. 1 Lốc 6 lon -> 6 Lon, pack_size=6; 1 Thùng 24 lon -> 24 Lon, pack_size=24)
  2. Gạo đóng túi 5kg -> 'Túi' (keeps 5kg bags as 'Túi'; converts kg rows -> qty/5 'Túi')
  3. Đường (sugar) -> 'Kg' (e.g. gói 500g -> 0.5 Kg, túi 1kg -> 1 Kg, ký -> Kg)
  4. Dầu ăn (cooking oil) -> 'Chai' (e.g. thùng 12 chai -> 12 Chai, pack_size=12)
  5. Sữa (milk) -> 'Hộp' (e.g. 1 Lốc 4 hộp -> 4 Hộp, pack_size=4; 1 Thùng 48 hộp -> 48 Hộp, pack_size=48)

Zero guessing on ambiguous SKUs without known ratios: leaves them untouched for `unit_conflicts`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any

import pandas as pd

from src.analytics import forecast_unit_key
from src.cleaner import CleanDataset
from src.planning_inputs import PlanningFile

_KG_ALIASES = {"kg", "ký", "ky", "kí", "ki", "kilogram", "kilogam", "kilo"}
_GRAM_ALIASES = {"g", "gr", "gam", "gram"}
_BAG_UNITS = {"túi", "tui", "bao", "bịch", "bich", "gói", "goi"}

_BEER_SODA_RE = re.compile(
    r"\b(?:bia|nước\s*ngọt|nuoc\s*ngot|coca|pepsi|7up|sprite|fanta|sting|red\s*bull|bò\s*húc|nước\s*tăng\s*lực)\b",
    re.IGNORECASE,
)
_RICE_5KG_RE = re.compile(r"\b(?:gạo|gao)\b.*(?:5\s*kg|túi\s*5)", re.IGNORECASE)
_SUGAR_RE = re.compile(r"\b(?:đường|duong)\b", re.IGNORECASE)
_OIL_RE = re.compile(r"\b(?:dầu\s*ăn|dau\s*an)\b", re.IGNORECASE)
_MILK_RE = re.compile(r"\b(?:sữa|sua)\b", re.IGNORECASE)

_LOC_COUNT_RE = re.compile(r"(?:lốc|loc)\s*(\d+)", re.IGNORECASE)
_THUNG_COUNT_RE = re.compile(r"(?:thùng|thung)\s*(\d+)", re.IGNORECASE)
_KG_WEIGHT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:kg|ký|ky|kí|ki|kilogram|kilogam)\b", re.IGNORECASE)
_GRAM_WEIGHT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:gr|gram|gam|g)\b", re.IGNORECASE)


@dataclass
class UnitNormalizationRecord:
    sku: str
    product_name: str
    rule: str
    from_unit: str
    to_unit: str
    factor_to_target: float  # target_qty = source_qty * factor_to_target
    rows_converted: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "sku": self.sku,
            "product_name": self.product_name,
            "rule": self.rule,
            "from_unit": self.from_unit,
            "to_unit": self.to_unit,
            "factor_to_target": round(self.factor_to_target, 6),
            "rows_converted": int(self.rows_converted),
        }


def _parse_float(raw: str) -> float:
    return float(raw.replace(",", "."))


def _extract_kg_weight(text: str) -> float | None:
    s = str(text or "").strip()
    if not s:
        return None
    m_kg = _KG_WEIGHT_RE.search(s)
    if m_kg:
        val = _parse_float(m_kg.group(1))
        if val > 0:
            return val
    m_g = _GRAM_WEIGHT_RE.search(s)
    if m_g:
        val = _parse_float(m_g.group(1))
        if val > 0:
            return val / 1000.0
    return None


def _pack_count(text: str, container_key: str, default_count: int) -> int:
    pat = _THUNG_COUNT_RE if container_key == "thùng" else _LOC_COUNT_RE
    m = pat.search(str(text or ""))
    if m:
        val = int(m.group(1))
        if val >= 2:
            return val
    return default_count


def _resolve_base_unit_conversion(
    product_name: str,
    unit_label: str,
) -> tuple[str, float, str] | None:
    """Return (target_base_unit, factor_to_target, rule_name) or None if unchanged/unknown."""
    u_key = forecast_unit_key(unit_label)
    pname = str(product_name or "")

    # 1. Bia & Nước ngọt -> Lon (giữ quy cách thùng 24 / lốc 6 vào pack_size)
    if _BEER_SODA_RE.search(pname):
        if u_key == "lon":
            return ("Lon", 1.0, "beverage_base_lon") if unit_label != "Lon" else None
        if u_key == "lốc":
            cnt = _pack_count(pname, "lốc", 6)
            return "Lon", float(cnt), f"beverage_loc_{cnt}_to_lon"
        if u_key == "thùng":
            cnt = _pack_count(pname, "thùng", 24)
            return "Lon", float(cnt), f"beverage_thung_{cnt}_to_lon"
        return None

    # 2. Gạo đóng túi 5kg -> Túi
    if _RICE_5KG_RE.search(pname):
        if u_key in ("túi", "tui"):
            return ("Túi", 1.0, "rice_5kg_base_tui") if unit_label != "Túi" else None
        if u_key in _KG_ALIASES:
            return "Túi", 0.2, "rice_5kg_kg_to_tui"
        return None

    # 3. Đường -> Kg
    if _SUGAR_RE.search(pname):
        if u_key in _KG_ALIASES:
            return ("Kg", 1.0, "sugar_base_kg") if unit_label != "Kg" else None
        if u_key in _GRAM_ALIASES:
            return "Kg", 0.001, "sugar_gram_to_kg"
        w = _extract_kg_weight(unit_label) or (_extract_kg_weight(pname) if u_key in _BAG_UNITS else None)
        if w is not None and w > 0:
            return "Kg", float(w), "sugar_pack_to_kg"
        return None

    # 4. Dầu ăn -> Chai
    if _OIL_RE.search(pname):
        if u_key == "chai":
            return ("Chai", 1.0, "oil_base_chai") if unit_label != "Chai" else None
        if u_key == "thùng":
            cnt = _pack_count(pname, "thùng", 12)
            return "Chai", float(cnt), f"oil_thung_{cnt}_to_chai"
        if u_key == "lốc":
            cnt = _pack_count(pname, "lốc", 6)
            return "Chai", float(cnt), f"oil_loc_{cnt}_to_chai"
        return None

    # 5. Sữa -> Hộp
    if _MILK_RE.search(pname):
        if u_key in ("hộp", "hop"):
            return ("Hộp", 1.0, "milk_base_hop") if unit_label != "Hộp" else None
        if u_key == "lốc":
            cnt = _pack_count(pname, "lốc", 4)
            return "Hộp", float(cnt), f"milk_loc_{cnt}_to_hop"
        if u_key == "thùng":
            cnt = _pack_count(pname, "thùng", 48)
            return "Hộp", float(cnt), f"milk_thung_{cnt}_to_hop"
        return None

    return None


def _convert_sales_rows(
    df: pd.DataFrame,
    mask: pd.Series,
    *,
    factor: float,
    target_unit: str,
) -> int:
    """Apply qty * factor, unit_price / factor, unit_cost / factor (strictly preserving revenue & COGS)."""
    count = int(mask.sum())
    if count == 0 or factor <= 0:
        return 0
    df.loc[mask, "quantity"] = pd.to_numeric(df.loc[mask, "quantity"], errors="coerce") * factor
    if "unit_price" in df.columns:
        df.loc[mask, "unit_price"] = pd.to_numeric(df.loc[mask, "unit_price"], errors="coerce") / factor
    if "unit_cost" in df.columns:
        df.loc[mask, "unit_cost"] = pd.to_numeric(df.loc[mask, "unit_cost"], errors="coerce") / factor
    df.loc[mask, "unit"] = target_unit
    return count


def _convert_stock_record(rec: dict[str, Any], *, factor: float, target_unit: str) -> dict[str, Any]:
    out = dict(rec)
    if isinstance(out.get("stock"), (int, float)):
        scaled = float(out["stock"]) * factor
        out["stock"] = float(int(round(scaled))) if abs(scaled - round(scaled)) < 1e-6 else round(scaled, 6)
    if isinstance(out.get("incoming"), (int, float)):
        scaled_inc = float(out["incoming"]) * factor
        out["incoming"] = float(int(round(scaled_inc))) if abs(scaled_inc - round(scaled_inc)) < 1e-6 else round(scaled_inc, 6)
    out["unit"] = target_unit
    return out


def _convert_terms_record(rec: dict[str, Any], *, factor: float, target_unit: str) -> dict[str, Any]:
    out = dict(rec)
    if isinstance(out.get("price"), (int, float)):
        out["price"] = round(float(out["price"]) / factor, 4)
    if isinstance(out.get("pack"), (int, float)) and float(out["pack"]) > 0:
        scaled_pack = float(out["pack"]) * factor
        out["pack"] = int(round(scaled_pack)) if abs(scaled_pack - round(scaled_pack)) < 1e-6 else max(1, int(round(scaled_pack)))
    if isinstance(out.get("minimum"), (int, float)) and float(out["minimum"]) > 0:
        scaled_moq = float(out["minimum"]) * factor
        out["minimum"] = int(round(scaled_moq)) if abs(scaled_moq - round(scaled_moq)) < 1e-6 else max(1, int(round(scaled_moq)))
    out["unit"] = target_unit
    return out


def normalize_bundle_units(
    sales_ds: CleanDataset,
    stock_pf: PlanningFile | None = None,
    terms_pf: PlanningFile | None = None,
    *,
    explicit_conversions: dict[str, dict[str, Any]] | None = None,
) -> tuple[CleanDataset, PlanningFile | None, PlanningFile | None, list[dict[str, Any]]]:
    """Normalize units across sales, stock, and terms to base retail units before analytics & forecasting."""
    df = sales_ds.clean_df.copy()
    stock_records = dict(stock_pf.records) if stock_pf is not None else {}
    terms_records = dict(terms_pf.records) if terms_pf is not None else {}
    logs: list[UnitNormalizationRecord] = []

    if len(df) == 0 or "sku" not in df.columns or "unit" not in df.columns:
        return sales_ds, stock_pf, terms_pf, []

    valid_mask = df["use_for_sku"] & df["sku"].notna() if "use_for_sku" in df.columns else df["sku"].notna()
    sku_names: dict[str, str] = {}
    for sku_val, grp in df.loc[valid_mask].groupby("sku"):
        pname = (
            str(grp["product_name"].dropna().iloc[-1])
            if ("product_name" in grp.columns and grp["product_name"].notna().any())
            else str(sku_val)
        )
        sku_names[str(sku_val)] = pname

    all_skus = sorted(set(sku_names.keys()) | set(stock_records.keys()) | set(terms_records.keys()))

    for sku in all_skus:
        pname = sku_names.get(sku) or str(sku)
        sku_mask = valid_mask & (df["sku"] == sku)
        sales_units_raw = sorted(df.loc[sku_mask, "unit"].dropna().astype(str).unique().tolist())

        # Rule 0: Explicit override
        if explicit_conversions and sku in explicit_conversions:
            cfg = explicit_conversions[sku]
            from_u = forecast_unit_key(str(cfg.get("from_unit") or ""))
            to_u_disp = str(cfg.get("to_unit") or "").strip()
            factor = float(cfg.get("factor") or 0.0)
            if from_u and to_u_disp and factor > 0:
                m_sales = sku_mask & (df["unit"].map(forecast_unit_key) == from_u)
                n_conv = _convert_sales_rows(df, m_sales, factor=factor, target_unit=to_u_disp)
                if sku in stock_records and forecast_unit_key(stock_records[sku].get("unit")) == from_u:
                    stock_records[sku] = _convert_stock_record(stock_records[sku], factor=factor, target_unit=to_u_disp)
                if sku in terms_records and forecast_unit_key(terms_records[sku].get("unit")) == from_u:
                    terms_records[sku] = _convert_terms_record(terms_records[sku], factor=factor, target_unit=to_u_disp)
                if n_conv > 0:
                    logs.append(
                        UnitNormalizationRecord(
                            sku=sku,
                            product_name=pname,
                            rule="explicit_conversion",
                            from_unit=str(cfg.get("from_unit")),
                            to_unit=to_u_disp,
                            factor_to_target=factor,
                            rows_converted=n_conv,
                        )
                    )
                continue

        # Standard base-unit rules across sales, stock, and terms
        for raw_u in sales_units_raw:
            conv = _resolve_base_unit_conversion(pname, raw_u)
            if conv is None:
                continue
            target_u, factor, rule_name = conv
            m_u = sku_mask & (df["unit"].astype(str) == raw_u)
            n_conv = _convert_sales_rows(df, m_u, factor=factor, target_unit=target_u)
            if n_conv > 0:
                logs.append(
                    UnitNormalizationRecord(
                        sku=sku,
                        product_name=pname,
                        rule=rule_name,
                        from_unit=raw_u,
                        to_unit=target_u,
                        factor_to_target=factor,
                        rows_converted=n_conv,
                    )
                )

        if sku in stock_records:
            st_u = str(stock_records[sku].get("unit") or "")
            st_conv = _resolve_base_unit_conversion(pname, st_u)
            if st_conv is not None:
                target_u, factor, rule_name = st_conv
                stock_records[sku] = _convert_stock_record(stock_records[sku], factor=factor, target_unit=target_u)
                if not any(l.sku == sku and l.from_unit == st_u for l in logs):
                    logs.append(
                        UnitNormalizationRecord(
                            sku=sku,
                            product_name=pname,
                            rule=f"{rule_name}_stock",
                            from_unit=st_u,
                            to_unit=target_u,
                            factor_to_target=factor,
                            rows_converted=0,
                        )
                    )

        if sku in terms_records:
            tm_u = str(terms_records[sku].get("unit") or "")
            tm_conv = _resolve_base_unit_conversion(pname, tm_u)
            if tm_conv is not None:
                target_u, factor, _ = tm_conv
                terms_records[sku] = _convert_terms_record(terms_records[sku], factor=factor, target_unit=target_u)

    new_sales_ds = replace(sales_ds, clean_df=df)
    new_stock_pf = replace(stock_pf, records=stock_records) if stock_pf is not None else None
    new_terms_pf = replace(terms_pf, records=terms_records) if terms_pf is not None else None
    return new_sales_ds, new_stock_pf, new_terms_pf, [r.to_dict() for r in logs]
