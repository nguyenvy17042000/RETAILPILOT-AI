"""
Hướng 3 AI Demand Forecasting Engine:
- Strictly causal Global Panel feature engineering (17 historical features lagged < t + known period_idx;
  panel & evaluation SKU eligibility determined strictly before each target period t)
- Invoice-level aggregation (distinct invoice_id counts & max single-invoice quantity when invoice_id exists)
- Pure out-of-sample chronological expanding-window backtest (MAE & WAPE) for 5 models:
  RF-Residual (log-ratio around MA-3), RF-log1p, GBDT-L1 vs MA-3 (V1) & Exp-Mean
- Nested out-of-time holdout verification (selection < test_month, strictly causal SKU cohort)
- Per-SKU Auto-Fallback (ML only when ML WAPE < best baseline WAPE)
- Monotonic 3-level demand sensitivity scenarios (Thấp <= Trung tâm <= Cao), including zero-forecast upside risk
- Deterministic local Vietnamese explanations + graceful degradation when < 6 complete months
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import math
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor

from src.analytics import build_sku_summary, forecast_unit_key, get_effective_sku_column
from src.cleaner import CleanDataset
from src.config import (
    GLOBAL_PANEL_MIN_MONTHS,
    MIN_COMPLETE_MONTHS_FOR_ML,
    RANDOM_STATE,
    TIER_A_MIN_MONTHS,
)

FEATURE_COLS = [
    "lag_1", "lag_2", "lag_3",
    "ma_3", "med_3", "exp_mean", "exp_med", "std_3",
    "tx_lag1", "tx_ma3", "tx_exp_mean",
    "lumpiness_3", "avg_order_size_3", "active_rate",
    "price_log", "cv_3", "spike_ratio", "period_idx",
]

FEATURE_LABELS_VI = {
    "lag_1": "Sản lượng tháng gần nhất",
    "lag_2": "Sản lượng 2 tháng trước",
    "lag_3": "Sản lượng 3 tháng trước",
    "ma_3": "Trung bình 3 tháng gần nhất",
    "med_3": "Trung vị 3 tháng gần nhất",
    "exp_mean": "Trung bình tích lũy từ đầu kỳ",
    "exp_med": "Trung vị tích lũy từ đầu kỳ",
    "std_3": "Độ biến động 3 tháng gần nhất",
    "tx_lag1": "Số hóa đơn/sự kiện bán tháng gần nhất",
    "tx_ma3": "Số hóa đơn/sự kiện bán TB 3 tháng",
    "tx_exp_mean": "Tần suất hóa đơn/sự kiện bán tích lũy",
    "lumpiness_3": "Tỷ trọng hóa đơn lớn nhất (dấu hiệu đơn công trình)",
    "avg_order_size_3": "Quy mô trung bình mỗi hóa đơn",
    "active_rate": "Tỷ lệ tháng phát sinh bán",
    "price_log": "Phân khúc mức giá sản phẩm",
    "cv_3": "Hệ số biến động sức bán",
    "spike_ratio": "Độ đột biến tháng gần nhất so với TB dài hạn",
    "period_idx": "Chỉ số thời gian theo tháng (xu hướng)",
    "month_sin": "Chu kỳ tháng trong năm (sin)",
    "month_cos": "Chu kỳ tháng trong năm (cos)",
    "lag_12": "Sản lượng cùng kỳ 12 tháng trước",
}

ANNUAL_SEASONAL_FEATURE_COLS = ["month_sin", "month_cos", "lag_12"]
ANNUAL_SEASONALITY_MIN_MONTHS = 18
WEEKLY_SEASONALITY_MIN_DAYS = 56
SEASONALITY_ABLATION_MIN_GAIN_PCT = 1.0

ML_MODEL_NAMES = ["RF-Residual (AI)", "RF-log1p (AI)", "GBDT-L1 (AI)"]
BASE_MODEL_NAMES = ["Trung bình 3T (V1)", "Trung bình tích lũy (Exp-Mean)"]
SEASONAL_NAIVE_MODEL_NAME = "Cùng kỳ năm trước (Seasonal Naive)"


@dataclass
class ForecastResult:
    target_period: str
    partial_reference_period: str | None
    complete_months: list[str]
    eval_months: list[str]
    ml_available: bool
    status_message: str
    leaderboard_df: pd.DataFrame
    best_ml_name: str | None
    sku_forecasts_df: pd.DataFrame      # Tier A forecasts (primary planning pool)
    tier_b_forecasts_df: pd.DataFrame   # Tier B baseline reference lookup
    backtest_detail_df: pd.DataFrame    # Per-(sku, month) actual vs ML vs Baseline
    feature_importance_df: pd.DataFrame
    monthly_history_df: pd.DataFrame    # Complete monthly quantity grid for Tier A
    holdout_eval_summary: dict = field(default_factory=dict)  # Nested out-of-time validation (selection < test_month)
    partial_cutoff_date: str | None = None
    gap_months: list[str] = field(default_factory=list)
    unit_conflicts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    planning_sku_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    partial_actuals_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    seasonality_diagnostics: dict = field(default_factory=dict)


def _next_year_month(ym: str) -> str:
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"


def _eligible_skus_before_period(
    panel: pd.DataFrame,
    period_idx: int,
    min_active_months: int,
) -> list[str]:
    """
    Return SKUs eligible at the beginning of a target period.
    Only months strictly before period_idx contribute to active_months_prior.
    The target month's quantity is never used.
    """
    snapshot = panel.loc[
        panel["period_idx"] == period_idx,
        ["eff_sku", "active_months_prior"],
    ]
    eligible = snapshot.loc[
        snapshot["active_months_prior"] >= min_active_months,
        "eff_sku",
    ]
    return sorted(eligible.dropna().unique().tolist())


def compute_error_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    yt = np.asarray(y_true, dtype=float)
    yp = np.maximum(0.0, np.asarray(y_pred, dtype=float))
    abs_err = np.abs(yt - yp)
    mae = float(np.mean(abs_err)) if len(yt) > 0 else np.nan
    denom = float(np.sum(np.abs(yt)))
    wape_pct = float(np.sum(abs_err) / denom * 100.0) if denom > 0 else np.nan
    rmse = float(np.sqrt(np.mean((yt - yp) ** 2))) if len(yt) > 0 else np.nan
    bias = float(np.mean(yp - yt)) if len(yt) > 0 else np.nan
    return {"MAE": mae, "WAPE": wape_pct, "RMSE": rmse, "Bias": bias}


def _aggregate_monthly_invoice_stats(sub: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregate transaction rows to (eff_sku, year_month) respecting distinct invoice_id.
    - Rows WITH non-empty invoice_id: summed per (eff_sku, year_month, invoice_id) first so
      multi-line items on the same invoice count as 1 invoice and max_tx_qty reflects the
      true single-invoice order size.
    - Rows WITHOUT invoice_id: counted individually as unlinked sale events (never falsely merged).
    """
    if len(sub) == 0:
        return pd.DataFrame(columns=["eff_sku", "year_month", "quantity", "n_line_items", "n_tx", "max_tx_qty", "med_price"])

    base_agg = sub.groupby(["eff_sku", "year_month"], as_index=False).agg(
        quantity=("quantity", "sum"),
        n_line_items=("quantity", "count"),
        med_price=("unit_price", "median"),
    )

    if "invoice_id" not in sub.columns:
        row_fallback = sub.groupby(["eff_sku", "year_month"], as_index=False).agg(
            n_tx=("quantity", "count"),
            max_tx_qty=("quantity", "max"),
        )
        return base_agg.merge(row_fallback, on=["eff_sku", "year_month"], how="left")

    inv_clean = sub["invoice_id"].astype("object").where(sub["invoice_id"].notna(), None)
    inv_str = inv_clean.apply(lambda v: str(v).strip() if v is not None and str(v).strip() != "" else None)
    work = sub.copy()
    work["_inv_clean"] = inv_str

    has_inv = work["_inv_clean"].notna()
    known = work[has_inv]
    unknown = work[~has_inv]

    if len(known) > 0:
        inv_level = known.groupby(["eff_sku", "year_month", "_inv_clean"], as_index=False).agg(
            inv_qty=("quantity", "sum"),
        )
        known_agg = inv_level.groupby(["eff_sku", "year_month"], as_index=False).agg(
            n_inv=("_inv_clean", "count"),
            max_inv_qty=("inv_qty", "max"),
        )
    else:
        known_agg = pd.DataFrame(columns=["eff_sku", "year_month", "n_inv", "max_inv_qty"])

    if len(unknown) > 0:
        unk_agg = unknown.groupby(["eff_sku", "year_month"], as_index=False).agg(
            n_unk=("quantity", "count"),
            max_unk_qty=("quantity", "max"),
        )
    else:
        unk_agg = pd.DataFrame(columns=["eff_sku", "year_month", "n_unk", "max_unk_qty"])

    out = base_agg.merge(known_agg, on=["eff_sku", "year_month"], how="left").merge(
        unk_agg, on=["eff_sku", "year_month"], how="left"
    )
    out["n_tx"] = out["n_inv"].fillna(0.0) + out["n_unk"].fillna(0.0)
    out["max_tx_qty"] = np.maximum(
        out["max_inv_qty"].fillna(0.0),
        out["max_unk_qty"].fillna(0.0),
    )
    return out[["eff_sku", "year_month", "quantity", "n_line_items", "n_tx", "max_tx_qty", "med_price"]]


def _build_causal_monthly_panel(
    df_sku: pd.DataFrame,
    skus: list[str],
    months: list[str],
    include_next_period: str | None = None,
) -> pd.DataFrame:
    """
    Build a complete (sku x month) grid and compute strictly causal features:
    - All 17 historical demand/invoice/price features use ONLY observations strictly < t.
    - period_idx is the known calendar month index.
    Vectorized across all SKUs so full-catalog panels run fast without look-ahead filtering.
    """
    all_months = list(months) + ([include_next_period] if include_next_period else [])
    if any(_next_year_month(a) != b for a, b in zip(all_months, all_months[1:])):
        raise ValueError("Forecast panel requires consecutive, observed months.")
    if not skus or not all_months:
        return pd.DataFrame(columns=["eff_sku", "year_month", "period_idx", "quantity", "active_months_prior"] + FEATURE_COLS)

    sub = df_sku[df_sku["eff_sku"].isin(skus) & df_sku["year_month"].isin(months)].copy()
    agg = _aggregate_monthly_invoice_stats(sub)

    grid = pd.MultiIndex.from_product([skus, all_months], names=["eff_sku", "year_month"]).to_frame(index=False)
    panel = grid.merge(agg, on=["eff_sku", "year_month"], how="left")

    is_future = panel["year_month"] == include_next_period if include_next_period else pd.Series(False, index=panel.index)
    panel["quantity"] = np.where(is_future, np.nan, panel["quantity"].fillna(0.0))
    panel["n_line_items"] = np.where(is_future, np.nan, panel["n_line_items"].fillna(0.0))
    panel["n_tx"] = np.where(is_future, np.nan, panel["n_tx"].fillna(0.0))
    panel["max_tx_qty"] = np.where(is_future, np.nan, panel["max_tx_qty"].fillna(0.0))

    month_to_idx = {m: i + 1 for i, m in enumerate(all_months)}
    panel["period_idx"] = panel["year_month"].map(month_to_idx).astype(int)
    month_num = panel["year_month"].str.slice(5, 7).astype(int)
    panel["month_sin"] = np.sin(2.0 * np.pi * month_num / 12.0)
    panel["month_cos"] = np.cos(2.0 * np.pi * month_num / 12.0)
    panel = panel.sort_values(["eff_sku", "period_idx"]).reset_index(drop=True)

    grp = panel.groupby("eff_sku", sort=False)
    panel["_q_s1"] = grp["quantity"].shift(1)
    panel["_ntx_s1"] = grp["n_tx"].shift(1)
    panel["_maxq_s1"] = grp["max_tx_qty"].shift(1)
    panel["_act_s1"] = (panel["_q_s1"] > 0).astype(float)
    panel["_p_s1"] = grp["med_price"].shift(1)

    panel["lag_1"] = panel["_q_s1"]
    panel["lag_2"] = grp["quantity"].shift(2)
    panel["lag_3"] = grp["quantity"].shift(3)
    panel["lag_12"] = grp["quantity"].shift(12)

    g_q = panel.groupby("eff_sku", sort=False)["_q_s1"]
    panel["ma_3"] = g_q.rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
    panel["med_3"] = g_q.rolling(3, min_periods=1).median().reset_index(level=0, drop=True)
    panel["std_3"] = g_q.rolling(3, min_periods=2).std().reset_index(level=0, drop=True).fillna(0.0)
    panel["exp_mean"] = g_q.expanding(min_periods=1).mean().reset_index(level=0, drop=True)
    panel["exp_med"] = g_q.expanding(min_periods=1).median().reset_index(level=0, drop=True)
    sum_q3 = g_q.rolling(3, min_periods=1).sum().reset_index(level=0, drop=True)

    g_tx = panel.groupby("eff_sku", sort=False)["_ntx_s1"]
    panel["tx_lag1"] = panel["_ntx_s1"]
    panel["tx_ma3"] = g_tx.rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
    panel["tx_exp_mean"] = g_tx.expanding(min_periods=1).mean().reset_index(level=0, drop=True)
    sum_tx3 = g_tx.rolling(3, min_periods=1).sum().reset_index(level=0, drop=True)

    g_mx = panel.groupby("eff_sku", sort=False)["_maxq_s1"]
    max_tx3 = g_mx.rolling(3, min_periods=1).max().reset_index(level=0, drop=True)

    g_act = panel.groupby("eff_sku", sort=False)["_act_s1"]
    panel["active_months_prior"] = g_act.expanding(min_periods=1).sum().reset_index(level=0, drop=True).fillna(0.0)
    panel["active_rate"] = g_act.expanding(min_periods=1).mean().reset_index(level=0, drop=True).fillna(0.0)

    price_ffill = panel.groupby("eff_sku", sort=False)["_p_s1"].ffill().fillna(0.0)
    panel["price_log"] = np.log1p(np.maximum(0.0, price_ffill))

    panel["lumpiness_3"] = np.where(sum_q3 > 0, max_tx3 / sum_q3, 0.0)
    panel["avg_order_size_3"] = np.where(sum_tx3 > 0, sum_q3 / sum_tx3, 0.0)
    panel["cv_3"] = np.where(panel["ma_3"] > 0, panel["std_3"] / panel["ma_3"], 0.0)
    panel["spike_ratio"] = np.where(panel["exp_mean"] > 0, panel["lag_1"] / panel["exp_mean"], 0.0)

    panel = panel.drop(columns=["_q_s1", "_ntx_s1", "_maxq_s1", "_act_s1", "_p_s1"])
    return panel


def _create_model(model_name: str, random_state: int = RANDOM_STATE):
    if model_name == "RF-Residual (AI)":
        return RandomForestRegressor(
            criterion="squared_error",
            n_estimators=150,
            max_depth=4,
            min_samples_leaf=5,
            n_jobs=1,
            random_state=random_state,
        )
    if model_name == "RF-log1p (AI)":
        return RandomForestRegressor(
            n_estimators=150,
            max_depth=5,
            min_samples_leaf=4,
            n_jobs=1,
            random_state=random_state,
        )
    if model_name == "GBDT-L1 (AI)":
        return GradientBoostingRegressor(
            loss="absolute_error",
            n_estimators=100,
            max_depth=3,
            learning_rate=0.05,
            min_samples_leaf=5,
            subsample=0.8,
            random_state=random_state,
        )
    raise ValueError(f"Unknown ML model: {model_name}")


def _fit_and_predict(
    model_name: str,
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_cols: list[str] | None = None,
    random_state: int = RANDOM_STATE,
):
    """Fit ML model strictly on train_df and return (point_preds, tree_q20, tree_q80, trained_model)."""
    cols = feature_cols or FEATURE_COLS
    X_tr = train_df[cols].values
    y_tr = train_df["quantity"].values
    X_te = test_df[cols].values

    mdl = _create_model(model_name, random_state=random_state)

    if model_name == "RF-Residual (AI)":
        ma_tr = train_df["ma_3"].values
        ma_te = test_df["ma_3"].values
        y_ratio = np.log((y_tr + 1.0) / (ma_tr + 1.0))
        mdl.fit(X_tr, y_ratio)
        r_pred = mdl.predict(X_te)
        point = np.maximum(0.0, np.exp(r_pred) * (ma_te + 1.0) - 1.0)
        # Extract individual tree uncertainty
        tree_r = np.array([est.predict(X_te) for est in mdl.estimators_])
        tree_y = np.maximum(0.0, np.exp(tree_r) * (ma_te[None, :] + 1.0) - 1.0)
        q20 = np.percentile(tree_y, 20, axis=0)
        q80 = np.percentile(tree_y, 80, axis=0)
        return point, q20, q80, mdl

    if model_name == "RF-log1p (AI)":
        mdl.fit(X_tr, np.log1p(y_tr))
        point = np.maximum(0.0, np.expm1(mdl.predict(X_te)))
        tree_y = np.maximum(0.0, np.expm1(np.array([est.predict(X_te) for est in mdl.estimators_])))
        q20 = np.percentile(tree_y, 20, axis=0)
        q80 = np.percentile(tree_y, 80, axis=0)
        return point, q20, q80, mdl

    # GBDT-L1 (boosting stages are additive, NOT bootstrap samples -> leave tree quantiles as None)
    mdl.fit(X_tr, y_tr)
    point = np.maximum(0.0, mdl.predict(X_te))
    return point, None, None, mdl


def _conformal_quantile(scores: np.ndarray, alpha: float = 0.20) -> float | None:
    """Finite-sample conformal quantile at target coverage (1 - alpha)."""
    arr = np.asarray(scores, dtype=float)
    arr = arr[np.isfinite(arr) & (arr >= 0.0)]
    n = len(arr)
    if n == 0:
        return None
    arr_sorted = np.sort(arr)
    k = min(n, max(1, int(math.ceil((1.0 - alpha) * (n + 1)))))
    return float(arr_sorted[k - 1])


def _compute_conformal_q_from_backtest(
    backtest_slice: pd.DataFrame,
    best_ml_name: str,
    alpha: float = 0.20,
) -> float | None:
    """Compute strictly out-of-sample normalized nonconformity quantile |y - y_hat| / max(y_hat, 1.0).

    Avoids in-sample model-selection optimism bias by using leave-one-month-out
    selection when >=2 validation months exist per SKU, and `best_ml_name` (unselected)
    when only 1 validation month is available.
    """
    if backtest_slice is None or backtest_slice.empty:
        return None
    scores: list[float] = []
    for _, grp in backtest_slice.groupby("sku"):
        if len(grp) >= 2:
            for idx_pos in range(len(grp)):
                row = grp.iloc[idx_pos]
                loo_hist = grp.drop(grp.index[idx_pos])
                row_has_sn = (
                    SEASONAL_NAIVE_MODEL_NAME in grp.columns
                    and pd.notna(row.get(SEASONAL_NAIVE_MODEL_NAME))
                )
                selected, _, _ = _forecast_scores(
                    loo_hist, best_ml_name, allow_seasonal_naive=row_has_sn
                )
                yt = float(row["actual"])
                yp = max(0.0, float(row[selected]))
                s = abs(yt - yp) / max(yp, 1.0)
                if np.isfinite(s):
                    scores.append(s)
        else:
            yt = grp["actual"].to_numpy(dtype=float)
            yp = np.maximum(0.0, grp[best_ml_name].to_numpy(dtype=float))
            scale = np.maximum(yp, 1.0)
            s = np.abs(yt - yp) / scale
            scores.extend(s[np.isfinite(s)].tolist())
    return _conformal_quantile(np.asarray(scores, dtype=float), alpha=alpha)


def _compute_risk_interval(
    point_pred: float,
    signed_errors: np.ndarray,
    tree_q20: float | None,
    tree_q80: float | None,
    conformal_q: float | None = None,
) -> tuple[float, float, float]:
    """
    Derive strictly monotonic, non-negative 3-level demand sensitivity scenarios:
    Thấp (low) <= Trung tâm (mid) <= Cao (high).
    Supports finite-sample normalized Conformal Prediction calibration (target 80% coverage)
    when conformal_q is supplied from strictly prior out-of-sample folds.
    """
    mid = max(0.0, float(point_pred))
    errs = np.asarray(signed_errors, dtype=float)
    errs = errs[np.isfinite(errs)]
    conf_valid = conformal_q is not None and np.isfinite(conformal_q) and float(conformal_q) > 0.0

    if mid <= 1e-9:
        pos_errs = errs[errs > 0]
        if len(errs) >= 2 and len(pos_errs) > 0:
            emp_up = max(0.0, float(np.percentile(errs, 75)))
            if emp_up <= 1e-9:
                emp_up = float(np.median(pos_errs)) * 0.5
        elif len(pos_errs) > 0:
            emp_up = float(np.max(pos_errs)) * 0.5
        else:
            emp_up = 0.0

        tree_up = float(tree_q80) if (tree_q80 is not None and np.isfinite(tree_q80) and float(tree_q80) > 0) else None
        if tree_up is not None and emp_up > 0:
            high = 0.5 * emp_up + 0.5 * tree_up
        elif tree_up is not None:
            high = tree_up
        else:
            high = emp_up
        if conf_valid:
            high = max(high, float(conformal_q))
        return 0.0, 0.0, max(0.0, high)

    if len(errs) >= 2:
        sku_mae = float(np.mean(np.abs(errs)))
        emp_down = max(0.25 * sku_mae, float(max(0.0, -np.percentile(errs, 25))))
        emp_up = max(0.30 * sku_mae, float(max(0.0, np.percentile(errs, 75))))
    else:
        emp_down = 0.25 * mid
        emp_up = 0.30 * mid

    if tree_q20 is not None and tree_q80 is not None and np.isfinite(tree_q20) and np.isfinite(tree_q80):
        tree_down = max(0.0, mid - float(tree_q20))
        tree_up = max(0.0, float(tree_q80) - mid)
        half_down = 0.5 * emp_down + 0.5 * tree_down
        half_up = 0.5 * emp_up + 0.5 * tree_up
    else:
        half_down = emp_down
        half_up = emp_up

    if conf_valid:
        conf_radius = float(conformal_q) * max(mid, 1.0)
        half_down = max(half_down, conf_radius)
        half_up = max(half_up, conf_radius)
    else:
        # Keep uncalibrated fallback intervals practical for cash planning
        half_down = min(half_down, 0.70 * mid)
        half_up = min(half_up, 1.15 * max(mid, 1.0))

    low = max(0.0, mid - half_down)
    high = max(mid, mid + half_up)
    low = min(low, mid)
    return low, mid, high


def _rounded_bounds(bounds: tuple[float, float, float]) -> tuple[int, int, int]:
    low, midpoint, high = bounds
    return math.ceil(round(low, 9)), math.ceil(round(midpoint, 9)), math.ceil(round(high, 9))


def remaining_demand(full_month: int, already_sold: float) -> int:
    return max(0, math.ceil(round(full_month - already_sold, 9)))


def _units_by_sku(sales: pd.DataFrame):
    units = sales.groupby("eff_sku")["unit"].agg(lambda values: tuple(sorted(set(values))))
    has_explicit_units = sales["unit"].ne("—").any()
    conflicts = {
        sku: labels for sku, labels in units.items()
        if len(labels) > 1 or (has_explicit_units and labels == ("—",))
    }
    return units.drop(index=list(conflicts)).str[0], conflicts


def _forecast_scores(history: pd.DataFrame, ml_name: str, allow_seasonal_naive: bool = True):
    actual = history["actual"].to_numpy(dtype=float)
    candidate_bases = list(BASE_MODEL_NAMES)
    if (
        allow_seasonal_naive
        and SEASONAL_NAIVE_MODEL_NAME in history.columns
        and len(history) > 0
        and bool(history[SEASONAL_NAIVE_MODEL_NAME].notna().all())
    ):
        candidate_bases.append(SEASONAL_NAIVE_MODEL_NAME)

    scores = {
        model: compute_error_metrics(actual, history[model].to_numpy(dtype=float))
        for model in [ml_name, *candidate_bases]
    }
    baseline = min(
        candidate_bases,
        key=lambda m: (
            scores[m]["WAPE"] if np.isfinite(scores[m]["WAPE"]) else np.inf,
            scores[m]["MAE"],
            m,
        ),
    )
    use_ml = scores[ml_name]["WAPE"] < scores[baseline]["WAPE"]
    return ml_name if use_ml else baseline, baseline, scores


def _cluster_bootstrap_ci95(
    pooled_df: pd.DataFrame,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, list[float]]:
    """SKU-cluster bootstrap 95% CI for pooled holdout WAPE (%), interval coverage (%), and relative interval width (%)."""
    if pooled_df.empty:
        return {}
    skus = pooled_df["sku"].unique()
    n_skus = len(skus)
    if n_skus < 2:
        return {}
    has_width = "width" in pooled_df.columns
    grouped = {
        s: (
            g["actual"].to_numpy(dtype=float),
            g["pred"].to_numpy(dtype=float),
            g["covered"].to_numpy(dtype=float),
            g["width"].to_numpy(dtype=float) if has_width else np.zeros(len(g), dtype=float),
        )
        for s, g in pooled_df.groupby("sku")
    }
    rng = np.random.default_rng(seed)
    wapes: list[float] = []
    covs: list[float] = []
    rel_widths: list[float] = []
    for _ in range(n_boot):
        sampled = rng.choice(skus, size=n_skus, replace=True)
        abs_err = 0.0
        denom = 0.0
        cov_sum = 0.0
        width_sum = 0.0
        n_obs = 0
        for s in sampled:
            yt, yp, cv, wd = grouped[s]
            abs_err += float(np.sum(np.abs(yt - yp)))
            denom += float(np.sum(np.abs(yt)))
            cov_sum += float(np.sum(cv))
            width_sum += float(np.sum(wd))
            n_obs += len(cv)
        if denom > 0:
            wapes.append(100.0 * abs_err / denom)
            if has_width:
                rel_widths.append(100.0 * width_sum / denom)
        if n_obs > 0:
            covs.append(100.0 * cov_sum / n_obs)

    out: dict[str, list[float]] = {}
    if wapes:
        out["pooled_hybrid_wape_ci95"] = [
            round(float(np.percentile(wapes, 2.5)), 2),
            round(float(np.percentile(wapes, 97.5)), 2),
        ]
    if covs:
        out["interval_coverage_ci95"] = [
            round(float(np.percentile(covs, 2.5)), 1),
            round(float(np.percentile(covs, 97.5)), 1),
        ]
    if rel_widths:
        out["relative_interval_width_ci95"] = [
            round(float(np.percentile(rel_widths, 2.5)), 1),
            round(float(np.percentile(rel_widths, 97.5)), 1),
        ]
    return out


def _evaluate_holdouts(backtest: pd.DataFrame, months: list[str], walkforward_count: int) -> dict:
    """Choose models & conformal 80% calibration from earlier folds and assess on each unseen fold."""
    latest = {}
    covered_total = 0
    observation_total = 0
    coverage_months = []
    coverage_skus = set()
    pooled_records: list[dict] = []
    widths: list[float] = []

    for month in months[1:]:
        earlier = backtest[backtest["year_month"] < month]
        holdout = backtest[(backtest["year_month"] == month) & backtest["is_causal_tier_a"]]
        if earlier.empty or holdout.empty:
            continue
        causal_earlier = earlier[earlier["is_causal_tier_a"]]
        selection = earlier if causal_earlier.empty else causal_earlier
        actual = selection["actual"].to_numpy(dtype=float)

        def rank(model: str):
            metrics = compute_error_metrics(actual, selection[model].to_numpy(dtype=float))
            wape = metrics["WAPE"]
            return (wape if np.isfinite(wape) else np.inf, metrics["MAE"], model)

        best_ml = min(ML_MODEL_NAMES, key=rank)
        conformal_q = _compute_conformal_q_from_backtest(selection, best_ml, alpha=0.20)

        predictions = []
        covered = 0
        ai_count = 0
        per_sku = {sku: group for sku, group in earlier.groupby("sku")}
        for _, row in holdout.iterrows():
            history = per_sku.get(row["sku"], earlier.iloc[0:0])
            row_has_sn = (
                SEASONAL_NAIVE_MODEL_NAME in holdout.columns
                and pd.notna(row.get(SEASONAL_NAIVE_MODEL_NAME))
            )
            selected, _, _ = _forecast_scores(history, best_ml, allow_seasonal_naive=row_has_sn)
            uses_ml = selected == best_ml
            ai_count += int(uses_ml)
            quantiles = (
                (row.get((best_ml, "q20")), row.get((best_ml, "q80"))) if uses_ml else (None, None)
            )
            prediction = float(row[selected])
            bounds = _compute_risk_interval(
                prediction,
                (history["actual"] - history[selected]).to_numpy(),
                *quantiles,
                conformal_q=conformal_q,
            )
            low, _, high = _rounded_bounds(bounds)
            is_cov = int(low <= row["actual"] <= high)
            covered += is_cov
            width_val = float(high - low)
            widths.append(width_val)
            predictions.append(prediction)
            sn_val = float(row[SEASONAL_NAIVE_MODEL_NAME]) if row_has_sn else np.nan
            pooled_records.append(
                {
                    "sku": str(row["sku"]),
                    "year_month": str(month),
                    "actual": float(row["actual"]),
                    "pred": prediction,
                    "ml_pred": float(row[best_ml]),
                    "ma3_pred": float(row[BASE_MODEL_NAMES[0]]),
                    "exp_pred": float(row[BASE_MODEL_NAMES[1]]),
                    "sn_pred": sn_val,
                    "covered": is_cov,
                    "width": width_val,
                }
            )

        y = holdout["actual"].to_numpy()
        predictions_by_type = {
            "hybrid": np.asarray(predictions),
            "ml": holdout[best_ml].to_numpy(),
            "ma3": holdout[BASE_MODEL_NAMES[0]].to_numpy(),
            "exp_mean": holdout[BASE_MODEL_NAMES[1]].to_numpy(),
        }
        latest = {
            "selection_months": sorted(earlier["year_month"].unique()),
            "test_month": month,
            "causal_sku_count": len(holdout),
            "walkforward_obs_count": walkforward_count,
            "selected_ml_model": best_ml,
            "selected_ai_skus": ai_count,
            "selected_base_skus": len(holdout) - ai_count,
        }
        for name, forecast in predictions_by_type.items():
            metrics = compute_error_metrics(y, forecast)
            latest[f"{name}_wape_pct"] = round(metrics["WAPE"], 2)
            latest[f"{name}_mae"] = round(metrics["MAE"], 2)
        covered_total += covered
        observation_total += len(holdout)
        coverage_skus.update(holdout["sku"])
        coverage_months.append(month)

    if observation_total:
        pooled_df = pd.DataFrame(pooled_records)
        actual_all = pooled_df["actual"].to_numpy(dtype=float)
        pooled_metrics = compute_error_metrics(
            actual_all,
            pooled_df["pred"].to_numpy(dtype=float),
        )
        pooled_ml = compute_error_metrics(actual_all, pooled_df["ml_pred"].to_numpy(dtype=float))
        pooled_ma3 = compute_error_metrics(actual_all, pooled_df["ma3_pred"].to_numpy(dtype=float))
        pooled_exp = compute_error_metrics(actual_all, pooled_df["exp_pred"].to_numpy(dtype=float))
        sn_valid = pooled_df["sn_pred"].notna()
        pooled_sn_wape = (
            round(float(compute_error_metrics(actual_all[sn_valid], pooled_df.loc[sn_valid, "sn_pred"].to_numpy(dtype=float))["WAPE"]), 2)
            if bool(sn_valid.all()) and len(pooled_df) > 0
            else None
        )
        denom_actual = float(np.sum(np.abs(actual_all)))
        rel_width_pct = round(100.0 * float(np.sum(widths)) / denom_actual, 1) if denom_actual > 0 else 0.0
        ci95 = _cluster_bootstrap_ci95(pooled_df)
        latest.update(
            selection_protocol="strict_validation_only_before_holdout",
            coverage_months=coverage_months,
            coverage_observations=observation_total,
            coverage_sku_count=len(coverage_skus),
            target_coverage_pct=80.0,
            interval_coverage_pct=round(100 * covered_total / observation_total, 1),
            mean_interval_width_units=round(float(np.mean(widths)), 2) if widths else 0.0,
            relative_interval_width_pct=rel_width_pct,
            pooled_holdout_observations=observation_total,
            pooled_hybrid_wape_pct=round(float(pooled_metrics["WAPE"]), 2),
            pooled_ml_wape_pct=round(float(pooled_ml["WAPE"]), 2),
            pooled_ma3_wape_pct=round(float(pooled_ma3["WAPE"]), 2),
            pooled_exp_mean_wape_pct=round(float(pooled_exp["WAPE"]), 2),
            pooled_seasonal_naive_wape_pct=pooled_sn_wape,
            **ci95,
        )
    return latest


def compute_weekday_seasonality_profile(
    sales_df: pd.DataFrame,
    min_days: int = WEEKLY_SEASONALITY_MIN_DAYS,
    min_gain_pct: float = SEASONALITY_ABLATION_MIN_GAIN_PCT,
) -> dict:
    """Strictly causal day-of-week seasonality diagnostic & shrinkage ablation gate."""
    neutral = {str(d): 1.0 for d in range(7)}
    if sales_df is None or len(sales_df) == 0 or "date" not in sales_df.columns:
        return {
            "tier": "weekly",
            "eligible": False,
            "enabled": False,
            "observed_days": 0,
            "min_days_required": int(min_days),
            "reason": "Chưa có dữ liệu ngày để kiểm định mùa vụ tuần.",
            "multipliers": neutral,
        }

    work = sales_df
    if "use_for_sku" in work.columns:
        work = work[work["use_for_sku"]]
    if len(work) == 0:
        return {
            "tier": "weekly",
            "eligible": False,
            "enabled": False,
            "observed_days": 0,
            "min_days_required": int(min_days),
            "reason": "Chưa có dòng bán hàng hợp lệ để kiểm định mùa vụ tuần.",
            "multipliers": neutral,
        }

    dt_series = pd.to_datetime(work["date"], errors="coerce")
    qty_series = pd.to_numeric(work["quantity"], errors="coerce").fillna(0.0)
    daily_raw = pd.DataFrame({"dt": dt_series, "qty": qty_series}).dropna(subset=["dt"])
    if daily_raw.empty:
        return {
            "tier": "weekly",
            "eligible": False,
            "enabled": False,
            "observed_days": 0,
            "min_days_required": int(min_days),
            "reason": "Không đọc được ngày bán hợp lệ để kiểm định mùa vụ tuần.",
            "multipliers": neutral,
        }

    daily_raw["day"] = daily_raw["dt"].dt.normalize()
    daily_sum = daily_raw.groupby("day")["qty"].sum().sort_index()
    start_day, end_day = daily_sum.index.min(), daily_sum.index.max()
    full_idx = pd.date_range(start_day, end_day, freq="D")
    daily = daily_sum.reindex(full_idx, fill_value=0.0)
    n_days = len(daily)

    if n_days < min_days:
        return {
            "tier": "weekly",
            "eligible": False,
            "enabled": False,
            "observed_days": int(n_days),
            "min_days_required": int(min_days),
            "reason": f"Chưa đủ {min_days} ngày (8 tuần) dữ liệu để kiểm định mùa vụ tuần (hiện có {n_days} ngày).",
            "multipliers": neutral,
        }

    def _shrunk_dow_multipliers(series: pd.Series) -> dict[int, float]:
        overall = float(series.mean())
        if overall <= 0:
            return {d: 1.0 for d in range(7)}
        raw_mult: dict[int, float] = {}
        wds = series.index.day_of_week
        for d in range(7):
            vals = series[wds == d]
            n_wk = len(vals)
            if n_wk == 0:
                raw_mult[d] = 1.0
            else:
                raw_ratio = float(vals.mean()) / overall
                alpha = n_wk / (n_wk + 3.0)
                raw_mult[d] = alpha * raw_ratio + (1.0 - alpha) * 1.0
        mean_m = sum(raw_mult.values()) / 7.0
        if mean_m <= 0:
            return {d: 1.0 for d in range(7)}
        return {d: raw_mult[d] / mean_m for d in range(7)}

    eval_len = min(28, max(14, n_days // 4))
    eval_start = n_days - eval_len
    actuals: list[float] = []
    flat_preds: list[float] = []
    dow_preds: list[float] = []

    for pos in range(eval_start, n_days):
        hist = daily.iloc[:pos]
        if len(hist) < 28:
            continue
        trailing_28 = float(hist.iloc[-28:].mean())
        mults = _shrunk_dow_multipliers(hist)
        wd = int(daily.index[pos].day_of_week)
        actuals.append(float(daily.iloc[pos]))
        flat_preds.append(max(0.0, trailing_28))
        dow_preds.append(max(0.0, trailing_28 * mults[wd]))

    if not actuals:
        return {
            "tier": "weekly",
            "eligible": False,
            "enabled": False,
            "observed_days": int(n_days),
            "min_days_required": int(min_days),
            "reason": "Chưa đủ ngày kiểm định out-of-sample cho mùa vụ tuần.",
            "multipliers": neutral,
        }

    m_flat = compute_error_metrics(np.asarray(actuals), np.asarray(flat_preds))
    m_dow = compute_error_metrics(np.asarray(actuals), np.asarray(dow_preds))
    delta_wape = float(m_flat["WAPE"] - m_dow["WAPE"]) if (np.isfinite(m_flat["WAPE"]) and np.isfinite(m_dow["WAPE"])) else 0.0
    bias_ok = abs(float(m_dow["Bias"])) <= max(abs(float(m_flat["Bias"])) * 1.15, 0.5)
    enabled = bool(delta_wape >= min_gain_pct and bias_ok)

    final_mults = _shrunk_dow_multipliers(daily)
    reason = (
        f"Mùa vụ tuần đạt ngưỡng kiểm định out-of-sample (giảm WAPE {delta_wape:.2f} điểm %)."
        if enabled
        else f"Tự động tắt mùa vụ tuần vì mức cải thiện ({delta_wape:+.2f} điểm %) chưa vượt ngưỡng {min_gain_pct:.1f}% hoặc tăng độ lệch."
    )
    return {
        "tier": "weekly",
        "eligible": True,
        "enabled": enabled,
        "observed_days": int(n_days),
        "eval_days": len(actuals),
        "min_days_required": int(min_days),
        "flat_wape_pct": round(float(m_flat["WAPE"]), 2),
        "dow_wape_pct": round(float(m_dow["WAPE"]), 2),
        "delta_wape_pct": round(delta_wape, 2),
        "flat_bias": round(float(m_flat["Bias"]), 2),
        "dow_bias": round(float(m_dow["Bias"]), 2),
        "reason": reason,
        "multipliers": {str(d): round(final_mults[d], 4) for d in range(7)},
    }


def _evaluate_annual_seasonality_ablation(
    *,
    panel_all: pd.DataFrame,
    sales: pd.DataFrame,
    complete_months: list[str],
    eval_indices: list[int],
    best_ml_name: str,
    min_months: int = ANNUAL_SEASONALITY_MIN_MONTHS,
    min_gain_pct: float = SEASONALITY_ABLATION_MIN_GAIN_PCT,
    random_state: int = RANDOM_STATE,
) -> dict:
    """Strictly causal expanding-window ablation gate for annual seasonality (month_sin/cos + lag_12 vs base)."""
    n_comp = len(complete_months)
    if n_comp < min_months:
        return {
            "tier": "annual",
            "eligible": False,
            "enabled": False,
            "complete_months": int(n_comp),
            "min_months_required": int(min_months),
            "reason": f"Chưa đủ {min_months} tháng lịch sử liên tục để kiểm định mùa vụ năm (hiện có {n_comp} tháng).",
        }

    seasonal_cols = FEATURE_COLS + ANNUAL_SEASONAL_FEATURE_COLS
    y_actual_list: list[float] = []
    pred_no_season: list[float] = []
    pred_with_season: list[float] = []
    pred_snaive: list[float] = []

    for t_idx in eval_indices:
        if t_idx <= 13:
            continue
        month = complete_months[t_idx - 1]
        known_units, _ = _units_by_sku(sales[sales["year_month"] < month])
        eligible_pool = set(_eligible_skus_before_period(panel_all, t_idx, GLOBAL_PANEL_MIN_MONTHS)) & set(known_units.index)
        if not eligible_pool:
            continue
        fold_actual = sales[sales["year_month"] == month]
        incompatible = fold_actual.loc[
            fold_actual["unit"].ne(fold_actual["eff_sku"].map(known_units)), "eff_sku"
        ]
        scored_pool = eligible_pool - set(incompatible)

        train_base = panel_all[
            (panel_all["period_idx"] >= 4)
            & (panel_all["period_idx"] < t_idx)
            & (panel_all["eff_sku"].isin(eligible_pool))
        ].dropna(subset=FEATURE_COLS + ["quantity"])

        train_seas = panel_all[
            (panel_all["period_idx"] >= 13)
            & (panel_all["period_idx"] < t_idx)
            & (panel_all["eff_sku"].isin(eligible_pool))
        ].dropna(subset=seasonal_cols + ["quantity"])

        test_df = panel_all[
            (panel_all["period_idx"] == t_idx)
            & (panel_all["eff_sku"].isin(scored_pool))
        ].dropna(subset=seasonal_cols + ["quantity"])

        if len(train_base) < 5 or len(train_seas) < 5 or len(test_df) == 0:
            continue

        p_base, _, _, _ = _fit_and_predict(
            best_ml_name, train_base, test_df, feature_cols=FEATURE_COLS, random_state=random_state
        )
        p_seas, _, _, _ = _fit_and_predict(
            best_ml_name, train_seas, test_df, feature_cols=seasonal_cols, random_state=random_state
        )
        p_sn = np.maximum(0.0, test_df["lag_12"].to_numpy(dtype=float))

        y_actual_list.extend(test_df["quantity"].to_numpy(dtype=float).tolist())
        pred_no_season.extend(p_base.tolist())
        pred_with_season.extend(p_seas.tolist())
        pred_snaive.extend(p_sn.tolist())

    if len(y_actual_list) < 5:
        return {
            "tier": "annual",
            "eligible": False,
            "enabled": False,
            "complete_months": int(n_comp),
            "min_months_required": int(min_months),
            "reason": "Chưa đủ quan sát có đủ độ trễ 12 tháng (lag_12) để kiểm định mùa vụ năm.",
        }

    yt = np.asarray(y_actual_list, dtype=float)
    m_base = compute_error_metrics(yt, np.asarray(pred_no_season, dtype=float))
    m_seas = compute_error_metrics(yt, np.asarray(pred_with_season, dtype=float))
    m_sn = compute_error_metrics(yt, np.asarray(pred_snaive, dtype=float))

    delta_wape = float(m_base["WAPE"] - m_seas["WAPE"]) if (np.isfinite(m_base["WAPE"]) and np.isfinite(m_seas["WAPE"])) else 0.0
    bias_ok = abs(float(m_seas["Bias"])) <= max(abs(float(m_base["Bias"])) * 1.15, 0.5)
    enabled = bool(delta_wape >= min_gain_pct and bias_ok)

    reason = (
        f"Mùa vụ năm đạt ngưỡng kiểm định out-of-sample (giảm WAPE {delta_wape:.2f} điểm % so với mô hình không mùa vụ)."
        if enabled
        else f"Tự động tắt mùa vụ năm vì mức cải thiện ({delta_wape:+.2f} điểm %) chưa vượt ngưỡng {min_gain_pct:.1f}% hoặc tăng độ lệch."
    )
    return {
        "tier": "annual",
        "eligible": True,
        "enabled": enabled,
        "complete_months": int(n_comp),
        "min_months_required": int(min_months),
        "eval_observations": len(y_actual_list),
        "model_evaluated": best_ml_name,
        "no_season_wape_pct": round(float(m_base["WAPE"]), 2),
        "with_season_wape_pct": round(float(m_seas["WAPE"]), 2),
        "seasonal_naive_wape_pct": round(float(m_sn["WAPE"]), 2),
        "delta_wape_pct": round(delta_wape, 2),
        "no_season_bias": round(float(m_base["Bias"]), 2),
        "with_season_bias": round(float(m_seas["Bias"]), 2),
        "reason": reason,
    }


def _generate_explanation_vi(
    selected_source: str,
    selected_model: str,
    ml_wape: float,
    base_wape: float,
    base_name: str,
    point_pred: float,
    ma3: float,
    exp_mean: float,
    lumpiness_3: float,
    spike_ratio: float,
    active_months: int,
    low: float,
    high: float,
) -> str:
    """Deterministic, plain-Vietnamese local explanation for a single SKU."""
    parts: list[str] = []
    if selected_source == "AI":
        parts.append(
            f"Chọn {selected_model} vì kiểm thử lịch sử chính xác hơn cơ sở "
            f"(sai số WAPE {ml_wape:.1f}% so với {base_wape:.1f}% của {base_name})."
        )
    else:
        if np.isfinite(ml_wape) and np.isfinite(base_wape):
            parts.append(
                f"Tự động dùng {selected_model} (Fallback) vì ổn định hơn AI trên dữ liệu quá khứ "
                f"(WAPE {base_wape:.1f}% so với {ml_wape:.1f}%)."
            )
        else:
            parts.append(f"Dùng {selected_model} do dữ liệu kiểm thử của mã hàng chưa đủ dày ({active_months} tháng có đơn).")

    # Demand dynamics commentary
    if lumpiness_3 >= 0.45:
        parts.append(
            f"Lưu ý: 3 tháng gần đây có đơn hàng đột biến chiếm {lumpiness_3 * 100:.0f}% sản lượng (dấu hiệu đơn công trình), "
            f"nên khoảng rủi ro được nới rộng ({int(np.ceil(low))}–{int(np.ceil(high))} đv)."
        )
    elif spike_ratio >= 1.5 and point_pred < ma3:
        parts.append(
            "Tháng gần nhất tăng mạnh so với mức trung bình dài hạn, nên dự báo điều tiết nhẹ về vùng cân bằng."
        )
    elif ma3 > 0 and abs(point_pred - ma3) / ma3 >= 0.15:
        direction = "cao hơn" if point_pred > ma3 else "thấp hơn"
        parts.append(
            f"Mức kỳ vọng ({point_pred:.1f} đv) {direction} trung bình 3 tháng ({ma3:.1f} đv) "
            f"theo xu hướng dài hạn ({exp_mean:.1f} đv/tháng)."
        )
    else:
        parts.append(
            f"Sức bán tương đối đều qua {active_months} tháng; khoảng dự báo an toàn từ {int(np.ceil(low))} đến {int(np.ceil(high))} đơn vị."
        )
    return " ".join(parts)


def get_demand_map(
    sku_df: pd.DataFrame,
    fc_res: ForecastResult,
    demand_source: str,
    risk_level: str,
) -> dict[str, int]:
    """Return {sku: base_demand_int} from either AI 3-level risk forecast or Round 1 MA-3 baseline."""
    if demand_source == "baseline_v1" or len(fc_res.sku_forecasts_df) == 0:
        return dict(zip(sku_df["sku"], sku_df["baseline_v1_demand"].astype(int)))
    col_map = {
        "conservative": "demand_conservative",
        "expected": "demand_expected",
        "optimistic": "demand_optimistic",
    }
    col = col_map.get(risk_level, "demand_expected")
    dmap = dict(zip(sku_df["sku"], sku_df["baseline_v1_demand"].astype(int)))
    for _, r in fc_res.sku_forecasts_df.iterrows():
        dmap[str(r["sku"])] = int(r[col])
    return dmap


def run_forecasting_pipeline(
    dataset: CleanDataset,
    sku_summary: pd.DataFrame,
    merge_case: bool = False,
    random_state: int = RANDOM_STATE,
) -> ForecastResult:
    """Execute full Hướng 3 forecasting pipeline with strict zero-leakage chronological evaluation."""
    df = dataset.clean_df.copy()
    df["eff_sku"] = get_effective_sku_column(df, merge_case=merge_case)
    observed_months = sorted(df["year_month"].dropna().unique())
    coverage_end = dataset.sales_coverage_end
    latest = coverage_end[:7] if coverage_end else observed_months[-1]
    verified = df.groupby("year_month")["is_complete_period"].all()
    complete = set(verified[verified].index)
    if latest not in observed_months and coverage_end == pd.Period(latest, freq="M").end_time.date().isoformat():
        complete.add(latest)
    target_period = _next_year_month(latest) if latest in complete else latest
    partial_ref = latest if latest not in complete else None
    earlier_months = pd.period_range(observed_months[0], target_period, freq="M").astype(str).tolist()[:-1]
    gap_months = [month for month in earlier_months if month not in complete]
    complete_months = earlier_months[earlier_months.index(gap_months[-1]) + 1:] if gap_months else earlier_months
    cutoff = (coverage_end or df.loc[df["year_month"] == partial_ref, "date"].max()) if partial_ref else None

    # A missing month breaks the training window. Verified months without sales for
    # an individual SKU remain zero in the monthly grid.
    periods = [*complete_months, *([partial_ref] if partial_ref else [])]
    sales = df[df["use_for_sku"] & df["eff_sku"].isin(sku_summary.get("sku", [])) & df["year_month"].isin(periods)].copy()
    sales["unit"] = sales["unit"].map(forecast_unit_key)
    _, unit_conflicts = _units_by_sku(sales)
    df_sku = sales[~sales["eff_sku"].isin(unit_conflicts)].copy()
    df_sku["sku"] = df_sku["eff_sku"]
    partial_actuals = (
        df_sku[df_sku["year_month"] == partial_ref]
        .groupby(["sku", "unit"], as_index=False)["quantity"].sum()
    )
    plan_summary = build_sku_summary(replace(dataset, clean_df=df_sku)) if len(df_sku) else sku_summary.iloc[0:0].copy()
    # build_sku_summary only sees SKU rows. Use the verified store-wide calendar so
    # a complete month with zero sales for this eligible subset still counts.
    if not plan_summary.empty:
        recent = complete_months[-3:]
        recent_sales = df_sku[df_sku["year_month"].isin(recent)].groupby("eff_sku")["quantity"].sum()
        averages = plan_summary["sku"].map(recent_sales).fillna(0) / max(1, len(recent))
        plan_summary["baseline_v1_avg"] = averages
        plan_summary["baseline_v1_demand"] = np.ceil(averages.round(9)).astype(int)
    plan_summary = plan_summary[plan_summary["active_complete_months"] > 0] if len(plan_summary) else plan_summary
    context = {
        "partial_cutoff_date": cutoff,
        "gap_months": gap_months,
        "unit_conflicts": unit_conflicts,
        "planning_sku_df": plan_summary if complete_months else plan_summary.iloc[0:0].copy(),
        "partial_actuals_df": partial_actuals,
    }
    if not complete_months or plan_summary.empty:
        return ForecastResult(
            target_period=target_period, partial_reference_period=partial_ref,
            complete_months=complete_months, eval_months=[], ml_available=False,
            status_message="Chưa đủ tháng liên tiếp có dữ liệu và đơn vị tính đã đối chiếu để dự báo.",
            leaderboard_df=pd.DataFrame(), best_ml_name=None, sku_forecasts_df=pd.DataFrame(),
            tier_b_forecasts_df=pd.DataFrame(), backtest_detail_df=pd.DataFrame(),
            feature_importance_df=pd.DataFrame(), monthly_history_df=pd.DataFrame(),
            **context,
        )
    sku_summary = plan_summary

    tier_a_df = sku_summary[sku_summary["tier_code"] == "A"].copy()
    tier_b_df = sku_summary[sku_summary["tier_code"] == "B"].copy()
    tier_a_skus = tier_a_df["sku"].tolist()
    sku_meta = sku_summary.set_index("sku").to_dict("index")

    # Build Tier B reference baseline lookup (always available, no ML)
    tier_b_rows = []
    for _, r in tier_b_df.iterrows():
        b_avg = float(r["baseline_v1_avg"])
        tier_b_rows.append({
            "sku": r["sku"],
            "product_name": r["product_name"],
            "active_complete_months": int(r["active_complete_months"]),
            "selected_source": "Cơ sở (Dữ liệu thưa)",
            "selected_model": "Trung bình 3T (V1)",
            "forecast_expected": round(b_avg, 2),
            "demand_expected": int(r["baseline_v1_demand"]),
            "partial_month_actual": float(r["partial_month_actual"]),
            "note_vi": f"Chỉ phát sinh đơn ở {int(r['active_complete_months'])}/{len(complete_months)} tháng đủ — không ép AI đoán, chỉ tham khảo mức cơ sở.",
        })
    tier_b_forecasts_df = pd.DataFrame(tier_b_rows)

    # Graceful degradation when < 6 complete months or no Tier A SKUs
    if len(complete_months) < MIN_COMPLETE_MONTHS_FOR_ML or len(tier_a_skus) == 0:
        if len(complete_months) < MIN_COMPLETE_MONTHS_FOR_ML:
            fallback_reason = f"Chỉ có {len(complete_months)} tháng đủ liên tiếp để dự báo."
        else:
            fallback_reason = f"Chưa có mã đã đối chiếu phát sinh bán trong ít nhất {TIER_A_MIN_MONTHS} tháng đủ."
        fallback_message = f"{fallback_reason} Hệ thống dùng dự báo cơ sở."
        fallback_skus = sku_summary.head(min(15, len(sku_summary)))
        rows = []
        for _, r in fallback_skus.iterrows():
            mid = float(r["baseline_v1_avg"])
            low, mid, high = _compute_risk_interval(mid, np.array([]), None, None)
            rows.append({
                "sku": r["sku"],
                "product_name": r["product_name"],
                "tier_code": r["tier_code"],
                "active_complete_months": int(r["active_complete_months"]),
                "selected_source": "Cơ sở (Fallback)",
                "selected_model": "Trung bình 3T (V1)",
                "ml_model_name": "—",
                "ml_wape_pct": np.nan,
                "base_model_name": "Trung bình 3T (V1)",
                "base_wape_pct": np.nan,
                "ml_mae": np.nan,
                "base_mae": np.nan,
                "forecast_conservative": round(low, 2),
                "forecast_expected": round(mid, 2),
                "forecast_optimistic": round(high, 2),
                "demand_conservative": int(np.ceil(round(low, 9))),
                "demand_expected": int(np.ceil(round(mid, 9))),
                "demand_optimistic": int(np.ceil(round(high, 9))),
                "baseline_v1_avg": round(mid, 2),
                "baseline_v1_demand": int(r["baseline_v1_demand"]),
                "partial_month_actual": float(r["partial_month_actual"]),
                "lumpiness_3": 0.0,
                "spike_ratio": 0.0,
                "explanation_vi": fallback_message,
            })
        hist_panel = _build_causal_monthly_panel(df_sku, fallback_skus["sku"].tolist(), complete_months) if len(fallback_skus) > 0 else pd.DataFrame()
        return ForecastResult(
            target_period=target_period,
            partial_reference_period=partial_ref,
            complete_months=complete_months,
            eval_months=[],
            ml_available=False,
            status_message=fallback_message,
            leaderboard_df=pd.DataFrame(),
            best_ml_name=None,
            sku_forecasts_df=pd.DataFrame(rows),
            tier_b_forecasts_df=tier_b_forecasts_df,
            backtest_detail_df=pd.DataFrame(),
            feature_importance_df=pd.DataFrame(),
            monthly_history_df=hist_panel[["eff_sku", "year_month", "quantity"]].rename(columns={"eff_sku": "sku"}) if len(hist_panel) > 0 else pd.DataFrame(),
            **context,
        )

    # Build full causal panel across ALL catalog SKUs (zero full-period filtering; eligibility checked per period t)
    all_candidate_skus = sorted(sales["eff_sku"].dropna().unique().tolist())
    panel_all = _build_causal_monthly_panel(
        df_sku=sales,
        skus=all_candidate_skus,
        months=complete_months,
        include_next_period=target_period,
    )

    n_comp = len(complete_months)
    n_eval = min(4, max(2, n_comp - 4))
    eval_indices = list(range(n_comp - n_eval + 1, n_comp + 1))  # e.g., [7, 8, 9, 10] for 10 complete months
    eval_months = [complete_months[i - 1] for i in eval_indices]

    # Strict zero-selection-leakage Expanding Window backtest
    eval_records: list[dict] = []
    all_model_names = ML_MODEL_NAMES + BASE_MODEL_NAMES

    for t_idx in eval_indices:
        month = complete_months[t_idx - 1]
        known_units, _ = _units_by_sku(sales[sales["year_month"] < month])
        eligible_pool = set(_eligible_skus_before_period(panel_all, t_idx, GLOBAL_PANEL_MIN_MONTHS)) & set(known_units.index)
        if not eligible_pool:
            eligible_pool = set(_eligible_skus_before_period(panel_all, t_idx, 1)) & set(known_units.index)
        if not eligible_pool:
            continue

        fold_actual = sales[sales["year_month"] == month]
        incompatible = fold_actual.loc[
            fold_actual["unit"].ne(fold_actual["eff_sku"].map(known_units)), "eff_sku"
        ]
        scored_pool = eligible_pool - set(incompatible)
        causal_tier_a_skus = set(_eligible_skus_before_period(panel_all, t_idx, TIER_A_MIN_MONTHS)) & scored_pool

        train_df = panel_all[
            (panel_all["period_idx"] >= 4)
            & (panel_all["period_idx"] < t_idx)
            & (panel_all["eff_sku"].isin(eligible_pool))
        ].dropna(subset=FEATURE_COLS + ["quantity"])

        test_df = panel_all[
            (panel_all["period_idx"] == t_idx)
            & (panel_all["eff_sku"].isin(scored_pool))
        ].dropna(subset=FEATURE_COLS + ["quantity"])

        if len(train_df) < 5 or len(test_df) == 0:
            continue

        base_ma3 = np.maximum(0.0, test_df["ma_3"].values)
        base_exp = np.maximum(0.0, test_df["exp_mean"].values)
        base_sn = test_df["lag_12"].to_numpy(dtype=float) if "lag_12" in test_df.columns else np.full(len(test_df), np.nan)

        fold_predictions = {}
        for mname in ML_MODEL_NAMES:
            point, q20, q80, _ = _fit_and_predict(mname, train_df, test_df, random_state=random_state)
            fold_predictions[mname] = point, q20, q80

        for row_i, (_, tr) in enumerate(test_df.iterrows()):
            sn_raw = base_sn[row_i]
            rec = {
                "sku": tr["eff_sku"],
                "year_month": tr["year_month"],
                "period_idx": int(t_idx),
                "is_causal_tier_a": bool(tr["eff_sku"] in causal_tier_a_skus),
                "actual": float(tr["quantity"]),
                "Trung bình 3T (V1)": float(base_ma3[row_i]),
                "Trung bình tích lũy (Exp-Mean)": float(base_exp[row_i]),
                SEASONAL_NAIVE_MODEL_NAME: float(max(0.0, sn_raw)) if np.isfinite(sn_raw) else np.nan,
            }
            for mname, (point, q20, q80) in fold_predictions.items():
                rec[mname] = float(point[row_i])
                if q20 is not None and q80 is not None:
                    rec[mname, "q20"] = float(q20[row_i])
                    rec[mname, "q80"] = float(q80[row_i])
            eval_records.append(rec)

    if not eval_records:
        # Graceful degradation if no fold had enough strictly causal training rows
        rows = []
        for _, r in tier_a_df.iterrows():
            mid = float(r["baseline_v1_avg"])
            low, mid, high = _compute_risk_interval(mid, np.array([]), None, None)
            rows.append({
                "sku": r["sku"],
                "product_name": r["product_name"],
                "tier_code": r["tier_code"],
                "active_complete_months": int(r["active_complete_months"]),
                "selected_source": "Cơ sở (Fallback)",
                "selected_model": "Trung bình 3T (V1)",
                "ml_model_name": "—",
                "ml_wape_pct": np.nan,
                "base_model_name": "Trung bình 3T (V1)",
                "base_wape_pct": np.nan,
                "ml_mae": np.nan,
                "base_mae": np.nan,
                "forecast_conservative": round(low, 2),
                "forecast_expected": round(mid, 2),
                "forecast_optimistic": round(high, 2),
                "demand_conservative": int(np.ceil(round(low, 9))),
                "demand_expected": int(np.ceil(round(mid, 9))),
                "demand_optimistic": int(np.ceil(round(high, 9))),
                "baseline_v1_avg": round(mid, 2),
                "baseline_v1_demand": int(r["baseline_v1_demand"]),
                "partial_month_actual": float(r["partial_month_actual"]),
                "lumpiness_3": 0.0,
                "spike_ratio": 0.0,
                "explanation_vi": "Chưa đủ quan sát huấn luyện nhân quả ở các kỳ kiểm thử trước đó; hệ thống tự động dùng mức cơ sở.",
            })
        monthly_hist = panel_all[
            (panel_all["eff_sku"].isin(tier_a_skus)) & (panel_all["year_month"].isin(complete_months))
        ][["eff_sku", "year_month", "quantity"]].rename(columns={"eff_sku": "sku"}).reset_index(drop=True)
        return ForecastResult(
            target_period=target_period,
            partial_reference_period=partial_ref,
            complete_months=complete_months,
            eval_months=[],
            ml_available=False,
            status_message="Chưa đủ quan sát huấn luyện nhân quả trước các kỳ kiểm định; tự động chuyển về dự báo cơ sở.",
            leaderboard_df=pd.DataFrame(),
            best_ml_name=None,
            sku_forecasts_df=pd.DataFrame(rows),
            tier_b_forecasts_df=tier_b_forecasts_df,
            backtest_detail_df=pd.DataFrame(),
            feature_importance_df=pd.DataFrame(),
            monthly_history_df=monthly_hist,
            **context,
        )

    backtest_df = pd.DataFrame(eval_records)
    # Leaderboard: strictly causal Tier-A observations (only SKUs with >= 6 active months BEFORE each fold t_idx)
    eval_tier_a = backtest_df[backtest_df["is_causal_tier_a"]]
    lb_source = eval_tier_a if len(eval_tier_a) > 0 else backtest_df
    actuals_lb = lb_source["actual"].values

    lb_rows = []
    for mname in all_model_names:
        mt = compute_error_metrics(actuals_lb, lb_source[mname].values)
        lb_rows.append({
            "model": mname,
            "is_ml": mname in ML_MODEL_NAMES,
            "MAE": round(mt["MAE"], 2),
            "WAPE (%)": round(mt["WAPE"], 2),
            "RMSE": round(mt["RMSE"], 2),
            "Bias": round(mt["Bias"], 2),
        })
    leaderboard_df = pd.DataFrame(lb_rows).sort_values(["WAPE (%)", "MAE"]).reset_index(drop=True)
    leaderboard_df.insert(0, "rank", range(1, len(leaderboard_df) + 1))

    # Pick single global-best ML model by strictly causal out-of-sample WAPE
    best_ml_name = str(leaderboard_df[leaderboard_df["is_ml"]].iloc[0]["model"])

    # 2-Tier Seasonality Diagnostics & Strictly Causal Ablation Gate
    weekly_season_diag = compute_weekday_seasonality_profile(dataset.clean_df)
    annual_season_diag = _evaluate_annual_seasonality_ablation(
        panel_all=panel_all,
        sales=sales,
        complete_months=complete_months,
        eval_indices=eval_indices,
        best_ml_name=best_ml_name,
        random_state=random_state,
    )
    seasonality_diagnostics = {
        "weekly": weekly_season_diag,
        "annual": annual_season_diag,
    }

    # Fit global-best ML model on ALL complete months to predict target_period
    future_idx = n_comp + 1
    compatible_skus = set(plan_summary["sku"])
    prod_pool = set(_eligible_skus_before_period(panel_all, future_idx, GLOBAL_PANEL_MIN_MONTHS)) & compatible_skus
    if not prod_pool:
        prod_pool = set(_eligible_skus_before_period(panel_all, future_idx, 1)) & compatible_skus

    prod_train = panel_all[
        (panel_all["period_idx"] >= 4)
        & (panel_all["period_idx"] <= n_comp)
        & (panel_all["eff_sku"].isin(prod_pool))
    ].dropna(subset=FEATURE_COLS + ["quantity"])

    prod_test = panel_all[
        (panel_all["period_idx"] == future_idx)
        & (panel_all["eff_sku"].isin(tier_a_skus))
    ].dropna(subset=FEATURE_COLS).copy()

    active_feature_cols = FEATURE_COLS
    ml_point_all, tree_q20_all, tree_q80_all, prod_mdl = _fit_and_predict(
        best_ml_name, prod_train, prod_test, feature_cols=FEATURE_COLS, random_state=random_state
    )
    prod_test["ml_pred"] = ml_point_all
    prod_test["tree_q20"] = tree_q20_all if tree_q20_all is not None else np.nan
    prod_test["tree_q80"] = tree_q80_all if tree_q80_all is not None else np.nan

    if annual_season_diag.get("enabled"):
        seasonal_cols = FEATURE_COLS + ANNUAL_SEASONAL_FEATURE_COLS
        prod_train_seas = panel_all[
            (panel_all["period_idx"] >= 13)
            & (panel_all["period_idx"] <= n_comp)
            & (panel_all["eff_sku"].isin(prod_pool))
        ].dropna(subset=seasonal_cols + ["quantity"])
        has_lag12_mask = prod_test[seasonal_cols].notna().all(axis=1)
        if len(prod_train_seas) >= 5 and bool(has_lag12_mask.any()):
            seas_test = prod_test.loc[has_lag12_mask].copy()
            s_pt, s_q20, s_q80, s_mdl = _fit_and_predict(
                best_ml_name, prod_train_seas, seas_test, feature_cols=seasonal_cols, random_state=random_state
            )
            prod_test.loc[has_lag12_mask, "ml_pred"] = s_pt
            if s_q20 is not None and s_q80 is not None:
                prod_test.loc[has_lag12_mask, "tree_q20"] = s_q20
                prod_test.loc[has_lag12_mask, "tree_q80"] = s_q80
            prod_mdl = s_mdl
            active_feature_cols = seasonal_cols

    # Feature importance from production ML model
    fi_df = pd.DataFrame({
        "feature": active_feature_cols,
        "feature_vi": [FEATURE_LABELS_VI.get(c, c) for c in active_feature_cols],
        "importance_pct": np.round(prod_mdl.feature_importances_ * 100.0, 2),
    }).sort_values("importance_pct", ascending=False).reset_index(drop=True)

    # Per-SKU out-of-sample comparison & Auto-Fallback + Conformal 80% calibrated sensitivity scenarios
    prod_map = prod_test.set_index("eff_sku")
    bt_groups = {str(k): grp for k, grp in backtest_df.groupby("sku")}
    prod_conformal_q = _compute_conformal_q_from_backtest(lb_source, best_ml_name, alpha=0.20)

    sku_fc_rows = []
    for sku in tier_a_skus:
        meta = sku_meta[sku]
        g_bt = bt_groups.get(str(sku), backtest_df.iloc[0:0])
        pr = prod_map.loc[sku]

        has_prod_sn = "lag_12" in pr.index and pd.notna(pr["lag_12"])
        sel_model, best_base_name, scores = _forecast_scores(
            g_bt, best_ml_name, allow_seasonal_naive=has_prod_sn
        )
        m_ml, m_base = scores[best_ml_name], scores[best_base_name]
        if sel_model == best_ml_name:
            sel_source = "AI"
            point_pred = float(pr["ml_pred"])
            tq20, tq80 = pr["tree_q20"], pr["tree_q80"]
        elif sel_model == SEASONAL_NAIVE_MODEL_NAME and has_prod_sn:
            sel_source = "Cơ sở (Cùng kỳ năm trước)"
            point_pred = float(max(0.0, pr["lag_12"]))
            tq20 = tq80 = None
        else:
            sel_source = "Cơ sở (Fallback)"
            point_pred = float(pr["ma_3"] if sel_model == BASE_MODEL_NAMES[0] else pr["exp_mean"])
            tq20 = tq80 = None
        signed_errs = (g_bt["actual"] - g_bt[sel_model]).to_numpy()
        low, mid, high = _compute_risk_interval(
            point_pred, signed_errs, tq20, tq80, conformal_q=prod_conformal_q
        )
        d_low, d_mid, d_high = _rounded_bounds((low, mid, high))

        expl = _generate_explanation_vi(
            selected_source=sel_source,
            selected_model=sel_model,
            ml_wape=m_ml["WAPE"],
            base_wape=m_base["WAPE"],
            base_name=best_base_name,
            point_pred=mid,
            ma3=float(pr["ma_3"]),
            exp_mean=float(pr["exp_mean"]),
            lumpiness_3=float(pr["lumpiness_3"]),
            spike_ratio=float(pr["spike_ratio"]),
            active_months=int(meta["active_complete_months"]),
            low=low,
            high=high,
        )

        sku_fc_rows.append({
            "sku": sku,
            "product_name": meta["product_name"],
            "tier_code": meta["tier_code"],
            "active_complete_months": int(meta["active_complete_months"]),
            "selected_source": sel_source,
            "selected_model": sel_model,
            "ml_model_name": best_ml_name,
            "ml_wape_pct": round(m_ml["WAPE"], 1) if np.isfinite(m_ml["WAPE"]) else np.nan,
            "base_model_name": best_base_name,
            "base_wape_pct": round(m_base["WAPE"], 1) if np.isfinite(m_base["WAPE"]) else np.nan,
            "ml_mae": round(m_ml["MAE"], 2) if np.isfinite(m_ml["MAE"]) else np.nan,
            "base_mae": round(m_base["MAE"], 2) if np.isfinite(m_base["MAE"]) else np.nan,
            "forecast_conservative": round(low, 2),
            "forecast_expected": round(mid, 2),
            "forecast_optimistic": round(high, 2),
            "demand_conservative": d_low,
            "demand_expected": d_mid,
            "demand_optimistic": d_high,
            "baseline_v1_avg": round(float(meta["baseline_v1_avg"]), 2),
            "baseline_v1_demand": int(meta["baseline_v1_demand"]),
            "partial_month_actual": float(meta["partial_month_actual"]),
            "lumpiness_3": round(float(pr["lumpiness_3"]), 3),
            "spike_ratio": round(float(pr["spike_ratio"]), 2),
            "explanation_vi": expl,
        })

    sku_forecasts_df = pd.DataFrame(sku_fc_rows)

    # Historical monthly quantity series for Tier A (for Tab 2 chart)
    monthly_hist = panel_all[
        (panel_all["eff_sku"].isin(tier_a_skus)) & (panel_all["year_month"].isin(complete_months))
    ][["eff_sku", "year_month", "quantity"]].rename(columns={"eff_sku": "sku"}).reset_index(drop=True)

    holdout_summary = _evaluate_holdouts(backtest_df, eval_months, len(lb_source))
    holdout_summary["seasonality_diagnostics"] = seasonality_diagnostics

    ai_count = int((sku_forecasts_df["selected_source"] == "AI").sum())
    fb_count = int(len(sku_forecasts_df) - ai_count)
    status_msg = (
        f"Kiểm định cuốn chiếu nhân quả (Walk-forward) trên {len(lb_source)} quan sát SKU ≥ {TIER_A_MIN_MONTHS} tháng kỳ {eval_months[0]}–{eval_months[-1]}. "
        f"Mô hình AI tốt nhất: {best_ml_name}. Dự báo kỳ tới ({len(tier_a_skus)} mã Nhóm A): {ai_count} mã dùng AI, {fb_count} mã Fallback cơ sở."
    )

    return ForecastResult(
        target_period=target_period,
        partial_reference_period=partial_ref,
        complete_months=complete_months,
        eval_months=eval_months,
        ml_available=True,
        status_message=status_msg,
        leaderboard_df=leaderboard_df,
        best_ml_name=best_ml_name,
        sku_forecasts_df=sku_forecasts_df,
        tier_b_forecasts_df=tier_b_forecasts_df,
        backtest_detail_df=backtest_df,
        feature_importance_df=fi_df,
        monthly_history_df=monthly_hist,
        holdout_eval_summary=holdout_summary,
        seasonality_diagnostics=seasonality_diagnostics,
        **context,
    )
