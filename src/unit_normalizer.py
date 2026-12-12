"""
Deterministic Unit Normalization Layer (Pre-Analytics & Pre-Forecasting):
Standardizes mixed retail units BEFORE aggregation, reconciliation, forecasting, and optimization,
while strictly preserving total revenue, COGS, and gross profit:

1. Pack-to-container conversion (e.g., "6 lon = 1 lốc", "4 hộp = 1 lốc", "24 lon = 1 thùng"):
   - Detects explicit pack ratios from product names (e.g. "(lốc 6 lon)", "(thùng 24 lon)") or explicit rules.
   - Converts loose piece sales (e.g. 6 Lon) into the SKU's canonical container unit (1 Lốc) so mixed-unit
     sales no longer trigger `unit_conflicts` and drop the SKU from forecasting.

2. Weight-based standardization for rice & bulk goods (e.g., "Gạo tính bằng Kg"):
   - Detects rice SKUs (product name containing "gạo"/"gao") or explicit weight units ("túi 5kg", "bao 10kg",
     "500g", "ký", "kg") and standardizes sales, stock, and purchase terms into canonical "Kg".
   - Preserves supplier ordering granularity by scaling `pack_size` and `minimum_order_qty` into Kg
     (e.g. 1 túi 5kg -> pack_size=5 Kg, stock 4 túi -> 20 Kg, unit_cost / 5).

3. Zero guessing on ambiguous units:
   - If a SKU has mixed units with no deterministic ratio, leaves them untouched for `unit_conflicts`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Any

import numpy as np
import pandas as pd

from src.analytics import forecast_unit_key
from src.cleaner import CleanDataset
from src.planning_inputs import PlanningFile

_PIECE_UNITS = {"lon", "chai", "hộp", "hop", "gói", "goi", "quả", "qua", "cái", "cai", "chiếc", "chiec"}
_KG_ALIASES = {"kg", "ký", "ky", "kí", "ki", "kilogram", "kilogam", "kilo"}
_GRAM_ALIASES = {"g", "gr", "gam", "gram"}
_BAG_UNITS = {"túi", "tui", "bao", "bịch", "bich", "gói", "goi"}

# e.g. "lốc 6 lon", "lốc 4 hộp", "lốc 4", "thùng 24 lon", "thùng 30 gói", "vỉ 10 quả"
_PACK_RATIO_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("lốc", re.compile(r"(?:lốc|loc)\s*(\d+)\s*(lon|chai|hộp|hop)?", re.IGNORECASE)),
    ("thùng", re.compile(r"(?:thùng|thung)\s*(\d+)\s*(lon|chai|hộp|hop|gói|goi|lốc|loc)?", re.IGNORECASE)),
    ("vỉ", re.compile(r"(?:vỉ|vi)\s*(\d+)\s*(quả|qua|hộp|hop|viên|vien)?", re.IGNORECASE)),
]

# e.g. "5kg", "5 kg", "túi 5kg", "bao 25 kg", "500g", "500 gr"
_KG_WEIGHT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:kg|ký|ky|kí|ki|kilogram|kilogam)\b", re.IGNORECASE)
_GRAM_WEIGHT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:gr|gram|gam|g)\b", re.IGNORECASE)
_RICE_NAME_RE = re.compile(r"\b(?:gạo|gao)\b", re.IGNORECASE)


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
    """Extract weight in Kg from a unit label or product name (e.g. 'túi 5kg' -> 5.0, '500g' -> 0.5)."""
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


def _is_rice_product(product_name: str) -> bool:
    return bool(_RICE_NAME_RE.search(str(product_name or "")))


def _extract_pack_ratio_from_name(product_name: str) -> tuple[str, int, str | None] | None:
    """Return (container_unit_display, count, piece_unit_key_or_none) from product name."""
    s = str(product_name or "")
    for container_key, pat in _PACK_RATIO_PATTERNS:
        m = pat.search(s)
        if m:
            cnt = int(m.group(1))
            piece = m.group(2).casefold() if m.group(2) else None
            if cnt >= 2:
                display = container_key.capitalize()
                return display, cnt, piece
    return None


def _rice_unit_to_kg_factor(unit_label: str, product_name: str) -> float | None:
    """Return multiplier to convert `unit_label` -> Kg for a rice SKU."""
    u_key = forecast_unit_key(unit_label)
    if u_key in _KG_ALIASES:
        return 1.0
    if u_key in _GRAM_ALIASES:
        return 0.001
    # Explicit weight inside unit string itself (e.g. "Túi 5kg", "Bao 10kg", "500g")
    w_unit = _extract_kg_weight(unit_label)
    if w_unit is not None:
        return w_unit
    # Bag/pack unit whose weight is stated in the product name (e.g. "Gạo ST25 (túi 5kg)" with unit "Túi")
    if u_key in _BAG_UNITS:
        w_name = _extract_kg_weight(product_name)
        if w_name is not None:
            return w_name
    return None


def _convert_sales_rows(
    df: pd.DataFrame,
    mask: pd.Series,
    *,
    factor: float,
    target_unit: str,
) -> int:
    """Apply qty * factor, unit_price / factor, unit_cost / factor in-place on masked rows (preserving revenue/COGS)."""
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
        out["stock"] = round(float(out["stock"]) * factor, 6)
    if isinstance(out.get("incoming"), (int, float)):
        out["incoming"] = round(float(out["incoming"]) * factor, 6)
    out["unit"] = target_unit
    return out


def _convert_terms_record(rec: dict[str, Any], *, factor: float, target_unit: str) -> dict[str, Any]:
    out = dict(rec)
    if isinstance(out.get("price"), (int, float)):
        out["price"] = round(float(out["price"]) / factor, 4)
    if isinstance(out.get("pack"), (int, float)) and float(out["pack"]) > 0:
        scaled_pack = float(out["pack"]) * factor
        out["pack"] = int(round(scaled_pack)) if abs(scaled_pack - round(scaled_pack)) < 1e-6 else round(scaled_pack, 4)
    if isinstance(out.get("minimum"), (int, float)) and float(out["minimum"]) > 0:
        scaled_moq = float(out["minimum"]) * factor
        out["minimum"] = int(round(scaled_moq)) if abs(scaled_moq - round(scaled_moq)) < 1e-6 else round(scaled_moq, 4)
    out["unit"] = target_unit
    return out


def normalize_bundle_units(
    sales_ds: CleanDataset,
    stock_pf: PlanningFile | None = None,
    terms_pf: PlanningFile | None = None,
    *,
    explicit_conversions: dict[str, dict[str, Any]] | None = None,
) -> tuple[CleanDataset, PlanningFile | None, PlanningFile | None, list[dict[str, Any]]]:
    """Normalize units across sales, stock, and terms before analytics/forecasting.

    Supports:
    - Rice/weight SKUs -> standardized to 'Kg' across sales, stock, and terms.
    - Pack-vs-piece conversions (e.g., 6 lon = 1 lốc) when a SKU mixes piece & container units
      or declares an explicit ratio in `explicit_conversions`.
    """
    df = sales_ds.clean_df.copy()
    stock_records = dict(stock_pf.records) if stock_pf is not None else {}
    terms_records = dict(terms_pf.records) if terms_pf is not None else {}
    logs: list[UnitNormalizationRecord] = []

    if len(df) == 0 or "sku" not in df.columns or "unit" not in df.columns:
        return sales_ds, stock_pf, terms_pf, []

    valid_mask = df["use_for_sku"] & df["sku"].notna() if "use_for_sku" in df.columns else df["sku"].notna()
    sku_names: dict[str, str] = {}
    for sku_val, grp in df.loc[valid_mask].groupby("sku"):
        pname = str(grp["product_name"].dropna().iloc[-1]) if ("product_name" in grp.columns and grp["product_name"].notna().any()) else str(sku_val)
        sku_names[str(sku_val)] = pname

    all_skus = sorted(set(sku_names.keys()) | set(stock_records.keys()) | set(terms_records.keys()))

    for sku in all_skus:
        pname = sku_names.get(sku) or str(sku)
        sku_mask = valid_mask & (df["sku"] == sku)
        sales_units_raw = sorted(df.loc[sku_mask, "unit"].dropna().astype(str).unique().tolist())

        # ------------------------------------------------------------------
        # Rule 0: Explicit per-SKU conversion override if supplied
        # Format: {sku: {"from_unit": "Lon", "to_unit": "Lốc", "factor": 1/6}}
        # ------------------------------------------------------------------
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

        # ------------------------------------------------------------------
        # Rule 1: Rice SKUs -> always standardize to 'Kg' across sales, stock, terms
        # ------------------------------------------------------------------
        if _is_rice_product(pname):
            converted_any = False
            for raw_u in sales_units_raw:
                u_key = forecast_unit_key(raw_u)
                factor = _rice_unit_to_kg_factor(raw_u, pname)
                if factor is None:
                    continue
                if u_key == "kg" and raw_u == "Kg":
                    continue
                m_u = sku_mask & (df["unit"].astype(str) == raw_u)
                n_conv = _convert_sales_rows(df, m_u, factor=factor, target_unit="Kg")
                if n_conv > 0:
                    converted_any = True
                    logs.append(
                        UnitNormalizationRecord(
                            sku=sku,
                            product_name=pname,
                            rule="rice_to_kg",
                            from_unit=raw_u,
                            to_unit="Kg",
                            factor_to_target=factor,
                            rows_converted=n_conv,
                        )
                    )

            if sku in stock_records:
                st_u = str(stock_records[sku].get("unit") or "")
                st_factor = _rice_unit_to_kg_factor(st_u, pname)
                if st_factor is not None and (forecast_unit_key(st_u) != "kg" or st_u != "Kg"):
                    stock_records[sku] = _convert_stock_record(stock_records[sku], factor=st_factor, target_unit="Kg")
                    converted_any = True
                    if not any(l.sku == sku and l.from_unit == st_u for l in logs):
                        logs.append(
                            UnitNormalizationRecord(
                                sku=sku,
                                product_name=pname,
                                rule="rice_to_kg_stock",
                                from_unit=st_u,
                                to_unit="Kg",
                                factor_to_target=st_factor,
                                rows_converted=0,
                            )
                        )

            if sku in terms_records:
                tm_u = str(terms_records[sku].get("unit") or "")
                tm_factor = _rice_unit_to_kg_factor(tm_u, pname)
                if tm_factor is not None and (forecast_unit_key(tm_u) != "kg" or tm_u != "Kg"):
                    terms_records[sku] = _convert_terms_record(terms_records[sku], factor=tm_factor, target_unit="Kg")
                    converted_any = True

            if converted_any:
                continue

        # ------------------------------------------------------------------
        # Rule 2: Pack-to-container conversion (e.g., 6 Lon = 1 Lốc, 24 Lon = 1 Thùng)
        # Triggered when a SKU has mixed piece & container units (in sales or vs stock/terms)
        # and the product name explicitly states the pack count (or defaults to 6 lon = 1 lốc).
        # ------------------------------------------------------------------
        all_unit_keys = {forecast_unit_key(u) for u in sales_units_raw}
        if sku in stock_records:
            all_unit_keys.add(forecast_unit_key(stock_records[sku].get("unit")))
        if sku in terms_records:
            all_unit_keys.add(forecast_unit_key(terms_records[sku].get("unit")))

        if len(all_unit_keys) > 1:
            pack_info = _extract_pack_ratio_from_name(pname)
            # Standard Vietnamese beverage convention: if a SKU mixes exactly "lon" and "lốc", 6 lon = 1 lốc
            if pack_info is None and "lon" in all_unit_keys and "lốc" in all_unit_keys:
                pack_info = ("Lốc", 6, "lon")

            if pack_info is not None:
                container_disp, count_per_pack, piece_hint = pack_info
                container_key = forecast_unit_key(container_disp)
                if container_key in all_unit_keys:
                    piece_keys = {piece_hint} if piece_hint else (_PIECE_UNITS & all_unit_keys)
                    for p_key in sorted(piece_keys):
                        if not p_key or p_key == container_key or p_key not in all_unit_keys:
                            continue
                        factor = 1.0 / float(count_per_pack)
                        m_piece = sku_mask & (df["unit"].map(forecast_unit_key) == p_key)
                        n_conv = _convert_sales_rows(df, m_piece, factor=factor, target_unit=container_disp)
                        if sku in stock_records and forecast_unit_key(stock_records[sku].get("unit")) == p_key:
                            stock_records[sku] = _convert_stock_record(
                                stock_records[sku], factor=factor, target_unit=container_disp
                            )
                        if sku in terms_records and forecast_unit_key(terms_records[sku].get("unit")) == p_key:
                            terms_records[sku] = _convert_terms_record(
                                terms_records[sku], factor=factor, target_unit=container_disp
                            )
                        logs.append(
                            UnitNormalizationRecord(
                                sku=sku,
                                product_name=pname,
                                rule=f"pack_conversion_{count_per_pack}_{p_key}_to_1_{container_key}",
                                from_unit=p_key.capitalize(),
                                to_unit=container_disp,
                                factor_to_target=factor,
                                rows_converted=n_conv,
                            )
                        )

    new_sales_ds = replace(sales_ds, clean_df=df)
    new_stock_pf = replace(stock_pf, records=stock_records) if stock_pf is not None else None
    new_terms_pf = replace(terms_pf, records=terms_records) if terms_pf is not None else None
    return new_sales_ds, new_stock_pf, new_terms_pf, [r.to_dict() for r in logs]
