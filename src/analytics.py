"""Business analytics, SKU readiness tiering, anomaly detection, and scope selection."""
from __future__ import annotations

from collections import defaultdict
import numpy as np
import pandas as pd

from src.cleaner import CleanDataset
from src.config import TIER_A_MIN_MONTHS, TIER_B_MIN_MONTHS

UNIT_NORMALIZATION_MAP = {
    "cái": "Cái",
    "caí": "Cái",
    "cai1": "Cái",
    "bộ": "Bộ",
    "bô": "Bộ",
    "bõ": "Bộ",
    "chiếc": "Chiếc",
    "trọn bộ": "Trọn bộ",
    "cặp": "Cặp",
    "tấm": "Tấm",
    "sợi": "Sợi",
    "bình": "Bình",
    "gói": "Gói",
    "bao": "Bao",
    "vỹ": "Vỉ",
    "ống": "Ống",
    "kg": "Kg",
}


def normalize_unit_display(unit_val: str | None) -> str:
    if unit_val is None or pd.isna(unit_val):
        return "—"
    s = str(unit_val).strip()
    if not s:
        return "—"
    return UNIT_NORMALIZATION_MAP.get(s.lower(), s)


def forecast_unit_key(unit_val: str | None) -> str:
    """Normalize spelling and interchangeable single-piece units, without pack conversion."""
    label = normalize_unit_display(unit_val).casefold()
    return "cái" if label == "chiếc" else label


def get_effective_sku_column(clean_df: pd.DataFrame, merge_case: bool = False) -> pd.Series:
    """Return effective SKU identifier (raw original SKU or case-merged canonical spelling)."""
    if not merge_case or len(clean_df) == 0:
        return clean_df["sku"].copy()
    valid = clean_df[clean_df["use_for_sku"] & clean_df["sku"].notna()]
    # Pick most frequent original casing for each lowercased key (deterministic tie-break)
    canon_map: dict[str, str] = {}
    for norm_k, grp in valid.groupby("sku_norm", sort=True):
        counts = grp["sku"].value_counts()
        top_count = counts.iloc[0]
        winners = sorted(counts[counts == top_count].index.tolist())
        canon_map[str(norm_k)] = winners[0]
    return clean_df["sku_norm"].map(canon_map).where(clean_df["use_for_sku"], None)


def detect_anomalies(dataset: CleanDataset) -> dict:
    """Identify data-quality anomalies: below-cost sales, >75% margin, zero-cost, and SKU case collisions."""
    df = dataset.clean_df
    if len(df) == 0:
        return {
            "below_cost_df": pd.DataFrame(),
            "high_margin_df": pd.DataFrame(),
            "zero_cost_df": pd.DataFrame(),
            "case_collisions": {},
        }

    below_cost_df = df[df["warning_flags"].str.contains("BAN_DUOI_GIA_VON", na=False)].copy()
    high_margin_df = df[df["warning_flags"].str.contains("BIEN_LAI_BAT_THUONG", na=False)].copy()
    zero_cost_df = df[df["warning_flags"].str.contains("GIA_VON_BANG_0", na=False)].copy()

    sku_rows = df[df["use_for_sku"] & df["sku"].notna()]
    lower_map: dict[str, set[str]] = defaultdict(set)
    for raw_s, norm_s in zip(sku_rows["sku"], sku_rows["sku_norm"]):
        lower_map[str(norm_s)].add(str(raw_s))
    case_collisions = {k: sorted(v) for k, v in sorted(lower_map.items()) if len(v) > 1}

    return {
        "below_cost_df": below_cost_df,
        "high_margin_df": high_margin_df,
        "zero_cost_df": zero_cost_df,
        "case_collisions": case_collisions,
    }


def _revenue_mask(df: pd.DataFrame) -> pd.Series:
    if len(df) == 0:
        return pd.Series(dtype=bool)
    if "use_for_revenue" in df.columns:
        return df["use_for_revenue"].astype(bool)
    return pd.Series(True, index=df.index, dtype=bool)


def build_monthly_summary(dataset: CleanDataset, merge_case: bool = False) -> pd.DataFrame:
    """Build monthly KPI table with incomplete-period marker."""
    df = dataset.clean_df.copy()
    if len(df) == 0:
        return pd.DataFrame()
    df["eff_sku"] = get_effective_sku_column(df, merge_case=merge_case)
    rev_flag = _revenue_mask(df)

    rows = []
    for ym, g in df.groupby("year_month", sort=True):
        g_rev = g[rev_flag.loc[g.index]]
        g_sku = g_rev[g_rev["use_for_sku"]]
        g_prof = g_rev[g_rev["use_for_profit"]]
        rev_all = float(g_rev["revenue"].sum())
        rev_prof = float(g_prof["revenue"].sum())
        gp = float(g_prof["gross_profit"].sum())
        rows.append({
            "year_month": str(ym),
            "is_complete_period": bool(g["is_complete_period"].iloc[0]),
            "valid_rows": int(len(g_rev)),
            "sku_rows": int(len(g_sku)),
            "unique_skus": int(g_sku["eff_sku"].nunique()),
            "total_qty": float(g_rev["quantity"].sum()),
            "revenue": round(rev_all, 2),
            "profit_revenue": round(rev_prof, 2),
            "gross_profit": round(gp, 2),
            "coverage_pct": round((rev_prof / rev_all * 100.0) if rev_all > 0 else 0.0, 2),
            "margin_pct": round((gp / rev_prof * 100.0) if rev_prof > 0 else 0.0, 2),
        })
    return pd.DataFrame(rows)


def build_sku_summary(dataset: CleanDataset, merge_case: bool = False) -> pd.DataFrame:
    """
    Summarize every SKU across complete & partial periods:
    - Reference price/cost medians are computed over ALL use_for_profit==True rows
      (including partial last month, matching Round 1 Sheets 04 & 06 exactly).
    - Readiness tiers (A/B/C/T11_ONLY) are graded strictly on complete months.
    - Sorted by (active_complete_months desc, total_revenue desc, sku asc).
    """
    df = dataset.clean_df.copy()
    if len(df) == 0:
        return pd.DataFrame()
    df["eff_sku"] = get_effective_sku_column(df, merge_case=merge_case)
    df_sku = df[_revenue_mask(df) & df["use_for_sku"] & df["eff_sku"].notna()].copy()

    complete_months = sorted(df.loc[df["is_complete_period"], "year_month"].unique().tolist())
    partial_months = sorted(df.loc[~df["is_complete_period"], "year_month"].unique().tolist())
    last_3_complete = complete_months[-3:] if len(complete_months) >= 3 else complete_months
    n_base_months = max(1, len(last_3_complete))

    rows = []
    for sku, g in df_sku.groupby("eff_sku", sort=False):
        g_comp = g[g["year_month"].isin(complete_months)]
        g_part = g[g["year_month"].isin(partial_months)]
        g_prof = g[g["use_for_profit"]]

        active_comp = int(g_comp["year_month"].nunique())
        active_all = int(g["year_month"].nunique())

        # Deterministic mode for product name & unit display
        name_counts = g["product_name"].value_counts()
        mode_name = str(name_counts.index[0]) if len(name_counts) > 0 else str(sku)
        unit_series = g["unit"].dropna().apply(normalize_unit_display)
        mode_unit = str(unit_series.value_counts().index[0]) if len(unit_series) > 0 else "—"

        has_valid_cost = len(g_prof) > 0
        ref_price = float(g_prof["unit_price"].median()) if has_valid_cost else float(g["unit_price"].median())
        ref_cost = float(g_prof["unit_cost"].median()) if has_valid_cost else np.nan
        roi_pct = ((ref_price - ref_cost) / ref_cost * 100.0) if (has_valid_cost and ref_cost > 0) else np.nan

        if active_comp >= TIER_A_MIN_MONTHS:
            tier_code = "A"
            tier_label = "Nhóm A — Bán đều (≥6T, đủ học AI)"
        elif active_comp >= TIER_B_MIN_MONTHS:
            tier_code = "B"
            tier_label = "Nhóm B — Bán thưa (2–5T, dùng cơ sở)"
        elif active_comp == 1:
            tier_code = "C"
            tier_label = "Nhóm C — Siêu thưa (1T, quan sát)"
        else:
            tier_code = "T11_ONLY"
            tier_label = "Mới phát sinh kỳ chưa đủ"

        # Baseline V1: average monthly sales over last 3 complete months (rounded up for integer demand)
        last3_sum = float(g[g["year_month"].isin(last_3_complete)]["quantity"].sum())
        base_v1_avg = last3_sum / float(n_base_months)
        base_v1_dem = int(np.ceil(round(base_v1_avg, 9)))

        rows.append({
            "sku": str(sku),
            "product_name": mode_name,
            "unit": mode_unit,
            "tier_code": tier_code,
            "tier_label": tier_label,
            "active_complete_months": active_comp,
            "active_all_months": active_all,
            "n_rows": int(len(g)),
            "total_qty": float(g["quantity"].sum()),
            "total_revenue": round(float(g["revenue"].sum()), 2),
            "profit_rows": int(len(g_prof)),
            "total_gross_profit": round(float(g_prof["gross_profit"].sum()), 2) if has_valid_cost else np.nan,
            "ref_price": ref_price,
            "ref_cost": ref_cost,
            "roi_pct": roi_pct,
            "has_valid_cost": has_valid_cost,
            "cost_flag": "" if has_valid_cost else "THIEU_GIA_VON_THAM_CHIEU",
            "baseline_v1_avg": base_v1_avg,
            "baseline_v1_demand": base_v1_dem,
            "partial_month_actual": float(g_part["quantity"].sum()),
        })

    out = pd.DataFrame(rows)
    if len(out) > 0:
        out = out.sort_values(
            ["active_complete_months", "total_revenue", "sku"],
            ascending=[False, False, True],
        ).reset_index(drop=True)
    return out


def get_scope_skus(sku_summary: pd.DataFrame, scope: str = "top8", require_valid_cost: bool = False) -> list[str]:
    """Return the SKU list for the selected planning scope."""
    if len(sku_summary) == 0:
        return []
    df = sku_summary.copy()
    if require_valid_cost:
        df = df[df["has_valid_cost"]]

    if scope == "m8":
        return df.loc[df["active_complete_months"] >= 8, "sku"].tolist()
    if scope == "tier_a":
        return df.loc[df["tier_code"] == "A", "sku"].tolist()
    return df.head(8)["sku"].tolist()


def build_overview_stats(
    dataset: CleanDataset,
    monthly_df: pd.DataFrame,
    sku_df: pd.DataFrame,
    anomalies: dict,
    merge_case: bool = False,
) -> tuple[dict, pd.DataFrame]:
    """Compute executive summary KPI dictionary and human-readable overview DataFrame."""
    df = dataset.clean_df
    exc = dataset.exceptions_df

    rev_mask = _revenue_mask(df)
    rev_df = df[rev_mask] if len(df) > 0 else df
    total_rev = round(float(rev_df["revenue"].sum()), 2) if len(rev_df) > 0 else 0.0
    prof_df = rev_df[rev_df["use_for_profit"]] if len(rev_df) > 0 else rev_df
    prof_rev = round(float(prof_df["revenue"].sum()), 2) if len(prof_df) > 0 else 0.0
    total_gp = round(float(prof_df["gross_profit"].sum()), 2) if len(prof_df) > 0 else 0.0
    margin_pct = round((total_gp / prof_rev * 100.0) if prof_rev > 0 else 0.0, 2)
    cov_pct = round((prof_rev / total_rev * 100.0) if total_rev > 0 else 0.0, 2)

    sku_raw_n = int(rev_df.loc[rev_df["use_for_sku"], "sku"].nunique()) if len(rev_df) > 0 else 0
    sku_norm_n = int(rev_df.loc[rev_df["use_for_sku"], "sku_norm"].nunique()) if len(rev_df) > 0 else 0
    complete_months = sorted(rev_df.loc[rev_df["is_complete_period"], "year_month"].unique().tolist()) if len(rev_df) > 0 else []
    partial_months = sorted(rev_df.loc[~rev_df["is_complete_period"], "year_month"].unique().tolist()) if len(rev_df) > 0 else []

    tier_counts = sku_df["tier_code"].value_counts().to_dict() if len(sku_df) > 0 else {}
    tier_a_sub = sku_df[sku_df["tier_code"] == "A"] if len(sku_df) > 0 else pd.DataFrame()
    tier_a_rev_share = (
        round(float(tier_a_sub["total_revenue"].sum()) / total_rev * 100.0, 2)
        if len(tier_a_sub) > 0 and total_rev > 0
        else 0.0
    )
    tier_a_prof_share = (
        round(float(tier_a_sub["total_gross_profit"].fillna(0.0).sum()) / total_gp * 100.0, 2)
        if len(tier_a_sub) > 0 and total_gp > 0
        else 0.0
    )
    exc_soft = int(exc["included_in_clean"].sum()) if len(exc) > 0 and "included_in_clean" in exc.columns else 0
    exc_hard = int(len(exc) - exc_soft)

    stats = {
        "source_file_count": len(dataset.source_files),
        "raw_candidates": dataset.raw_candidate_count,
        "valid_rows": int(len(rev_df)),
        "revenue_rows": int(len(rev_df)),
        "sku_rows": int(rev_df["use_for_sku"].sum()) if len(rev_df) > 0 else 0,
        "profit_rows": int(rev_df["use_for_profit"].sum()) if len(rev_df) > 0 else 0,
        "exceptions_total": int(len(exc)),
        "exceptions_soft": exc_soft,
        "exceptions_excluded": exc_hard,
        "suspected_duplicate_count": int(getattr(dataset, "suspected_duplicate_count", 0)),
        "ambiguous_number_count": int(getattr(dataset, "ambiguous_number_count", 0)),
        "total_revenue": total_rev,
        "profit_covered_revenue": prof_rev,
        "total_gross_profit": total_gp,
        "gross_margin_pct": margin_pct,
        "profit_coverage_pct": cov_pct,
        "trading_days": int(rev_df["date"].nunique()) if len(rev_df) > 0 else 0,
        "date_min": str(rev_df["date"].min()) if len(rev_df) > 0 else "—",
        "date_max": str(rev_df["date"].max()) if len(rev_df) > 0 else "—",
        "unique_skus_raw": sku_raw_n,
        "unique_skus_norm": sku_norm_n,
        "unique_skus_active": int(len(sku_df)),
        "complete_months": complete_months,
        "partial_months": partial_months,
        "tier_a_count": int(tier_counts.get("A", 0)),
        "tier_a_revenue_share_pct": tier_a_rev_share,
        "tier_a_profit_share_pct": tier_a_prof_share,
        "tier_b_count": int(tier_counts.get("B", 0)),
        "tier_c_count": int(tier_counts.get("C", 0)),
        "tier_partial_only_count": int(tier_counts.get("T11_ONLY", 0)),
        "below_cost_count": int(len(anomalies["below_cost_df"])),
        "high_margin_count": int(len(anomalies["high_margin_df"])),
        "zero_cost_count": int(len(anomalies["zero_cost_df"])),
        "case_collision_count": int(len(anomalies["case_collisions"])),
        "dropped_columns": dataset.dropped_columns,
        "merge_case": merge_case,
    }

    overview_df = pd.DataFrame([
        ("Số file nguồn đầu vào", stats["source_file_count"], ", ".join(dataset.source_files[:3]) + ("..." if len(dataset.source_files) > 3 else "")),
        ("Tổng dòng ứng viên đọc được", stats["raw_candidates"], "Đã bỏ dòng trống, tiêu đề, Tổng cộng & Dòng kiểm tra"),
        ("Dòng tính doanh thu (use_for_revenue)", stats["revenue_rows"], "Đạt điều kiện ngày, SL, đơn giá, thành tiền (hỗ trợ chiết khấu/thuế) và trạng thái đối soát trùng"),
        ("Dòng đủ mã hàng (use_for_sku)", stats["sku_rows"], "Phạm vi phân tích sản lượng theo SKU"),
        ("Dòng tính lãi gộp (use_for_profit)", stats["profit_rows"], "Có mã hàng và giá vốn dương (> 0)"),
        ("Tổng giá trị bán ghi nhận (VND)", stats["total_revenue"], f"Giai đoạn {stats['date_min']} đến {stats['date_max']} ({stats['trading_days']} ngày GD)"),
        ("Tổng lãi gộp phần đủ giá vốn (VND)", stats["total_gross_profit"], f"Biên gộp {stats['gross_margin_pct']:.2f}% | Bao phủ {stats['profit_coverage_pct']:.2f}% doanh thu"),
        ("Số SKU (mã gốc / bỏ hoa-thường)", f"{stats['unique_skus_raw']} / {stats['unique_skus_norm']}", f"{stats['case_collision_count']} cặp mã chỉ khác chữ hoa/thường"),
        ("Phân hạng SKU (A / B / C / Mới kỳ chưa đủ)",
         f"{stats['tier_a_count']} / {stats['tier_b_count']} / {stats['tier_c_count']} / {stats['tier_partial_only_count']}",
         f"Tổng = {stats['unique_skus_active']} SKU"),
        ("Tổng dòng ngoại lệ cần xác minh", stats["exceptions_total"], f"{stats['exceptions_soft']} dòng còn giữ một phần, {stats['exceptions_excluded']} dòng loại khỏi phân tích"),
        ("Cảnh báo bất thường (lãi âm / biên >75% / vốn = 0)",
         f"{stats['below_cost_count']} / {stats['high_margin_count']} / {stats['zero_cost_count']}",
         "Tự động gắn cờ warning_flags để quản lý đối chiếu"),
    ], columns=["Chỉ tiêu kiểm soát", "Giá trị", "Giải thích & Phạm vi"])

    return stats, overview_df


def format_monthly_for_export(monthly_df: pd.DataFrame) -> pd.DataFrame:
    if len(monthly_df) == 0:
        return pd.DataFrame()
    return pd.DataFrame({
        "Tháng": monthly_df["year_month"],
        "Đủ tháng?": np.where(monthly_df["is_complete_period"], "CÓ", "KHÔNG"),
        "Dòng hợp lệ": monthly_df["valid_rows"],
        "Dòng đủ mã": monthly_df["sku_rows"],
        "Số SKU gốc": monthly_df["unique_skus"],
        "Tổng SL": monthly_df["total_qty"],
        "Giá trị bán (VND)": monthly_df["revenue"],
        "Giá trị bán đủ giá vốn (VND)": monthly_df["profit_revenue"],
        "Lãi gộp đủ giá vốn (VND)": monthly_df["gross_profit"],
        "Biên lãi gộp (%)": monthly_df["margin_pct"],
    })


def format_sku_for_export(sku_df: pd.DataFrame) -> pd.DataFrame:
    if len(sku_df) == 0:
        return pd.DataFrame()
    return pd.DataFrame({
        "Mã SKU": sku_df["sku"],
        "Tên đại diện": sku_df["product_name"],
        "ĐVT": sku_df["unit"],
        "Phân hạng sẵn sàng": sku_df["tier_label"],
        "Số tháng đủ": sku_df["active_complete_months"],
        "Tổng số tháng": sku_df["active_all_months"],
        "Số dòng GD": sku_df["n_rows"],
        "Tổng SL bán": sku_df["total_qty"],
        "Doanh thu (VND)": sku_df["total_revenue"],
        "Lãi gộp đủ vốn (VND)": sku_df["total_gross_profit"],
        "Trung vị giá bán (VND)": sku_df["ref_price"],
        "Trung vị giá vốn (VND)": sku_df["ref_cost"],
        "Tỷ suất lãi/vốn (%)": sku_df["roi_pct"],
    })
