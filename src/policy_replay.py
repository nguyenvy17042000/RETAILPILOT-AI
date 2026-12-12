"""
Strictly Causal Offline Policy Replay Engine (End-to-End Decision Backtest):
Evaluates realized business outcomes — NOT just offline forecast accuracy or static plans —
by simulating chronological weekly replenishment decisions against actual daily sales:
- RetailPilot Policy: Causal weekly demand forecast (with ablation-gated weekday profile & trend guard)
  + Google OR-Tools MIP optimizer under budget, pack_size, MOQ, and negative-margin constraints.
- Baseline Policy: Flat 28-day moving average + shortage-proportional greedy allocation under the exact
  same weekly budget cap, opening inventory, and supplier lead time.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any

import numpy as np
import pandas as pd

from src.forecasting import compute_error_metrics, compute_weekday_seasonality_profile
from src.optimizer import ScenarioParams, SkuInputItem, solve_ortools_mip


@dataclass
class PolicyMetrics:
    policy_name: str
    eval_weeks: int
    total_realized_demand_units: float
    total_sold_units: float
    total_unmet_units: float
    realized_fill_rate_pct: float
    realized_stockout_sku_days: int
    realized_lost_sales_vnd: float
    total_purchase_spend_vnd: float
    realized_revenue_vnd: float
    realized_gross_profit_vnd: float
    avg_inventory_capital_vnd: float
    avg_doh_days: float
    forecast_wape_pct: float
    forecast_bias_pct: float


@dataclass
class PolicyReplayReport:
    store_name: str
    eval_weeks: int
    horizon_days: int
    lead_time_days: int
    weekly_budget_vnd: float
    sku_count: int
    retailpilot_mip: PolicyMetrics
    baseline_ma28_greedy: PolicyMetrics
    greedy_same_forecast: PolicyMetrics | None = None
    delta_mip_vs_baseline: dict[str, float] = field(default_factory=dict)
    delta_mip_vs_greedy_same_forecast: dict[str, float] = field(default_factory=dict)
    weekly_trace: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "store_name": self.store_name,
            "eval_weeks": self.eval_weeks,
            "horizon_days": self.horizon_days,
            "lead_time_days": self.lead_time_days,
            "weekly_budget_vnd": self.weekly_budget_vnd,
            "sku_count": self.sku_count,
            "retailpilot_mip": asdict(self.retailpilot_mip),
            "baseline_ma28_greedy": asdict(self.baseline_ma28_greedy),
            "greedy_same_forecast": asdict(self.greedy_same_forecast) if self.greedy_same_forecast else None,
            "delta_mip_vs_baseline": dict(self.delta_mip_vs_baseline),
            "delta_mip_vs_greedy_same_forecast": dict(self.delta_mip_vs_greedy_same_forecast),
            "weekly_trace": list(self.weekly_trace),
        }


def _baseline_greedy_allocate(
    items: list[SkuInputItem],
    budget_vnd: float,
) -> dict[str, int]:
    """Simple shortage-proportional / turnover-ordered greedy baseline under the same budget cap."""
    alloc: dict[str, int] = {it.sku: 0 for it in items}
    remaining = max(0.0, float(budget_vnd))

    # Rank by relative shortage ratio (unmet / demand) without profit/ROI optimization
    candidates: list[tuple[float, SkuInputItem, int]] = []
    for it in items:
        shortage = max(0, int(it.base_demand) - int(round(it.opening_stock)) - int(it.incoming_stock))
        if shortage <= 0 or it.ref_cost <= 0:
            continue
        ratio = shortage / max(1.0, float(it.base_demand))
        candidates.append((ratio, it, shortage))

    candidates.sort(key=lambda x: (-x[0], -x[2], x[1].sku))

    for _, it, shortage in candidates:
        cost = float(it.purchase_unit_cost or it.ref_cost)
        if cost <= 0 or remaining < cost:
            continue
        pack = max(1, int(it.pack_size))
        moq = max(1, int(it.minimum_order_qty))
        desired = max(moq, int(math.ceil(shortage / pack) * pack))
        max_affordable = int(remaining // cost)
        max_packs = (max_affordable // pack) * pack
        buy = min(desired, max_packs)
        if buy < moq:
            continue
        alloc[it.sku] = int(buy)
        remaining -= buy * cost

    return alloc


def _simulate_single_policy(
    *,
    policy_name: str,
    use_mip: bool,
    use_retailpilot_forecast: bool | None = None,
    daily_pivot: pd.DataFrame,
    sku_meta: dict[str, dict[str, Any]],
    init_stock: dict[str, float],
    week_starts: list[pd.Timestamp],
    horizon_days: int,
    lead_time_days: int,
    weekly_budget_vnd: float,
    raw_sales_df: pd.DataFrame,
) -> tuple[PolicyMetrics, list[dict[str, Any]]]:
    skus = sorted(sku_meta.keys())
    use_rp_fc = use_mip if use_retailpilot_forecast is None else bool(use_retailpilot_forecast)
    on_hand: dict[str, float] = {s: float(init_stock[s]) for s in skus}
    # Pending deliveries: list of (arrival_day, sku, qty)
    pipeline: list[tuple[pd.Timestamp, str, float]] = []

    total_realized_demand = 0.0
    total_sold = 0.0
    total_unmet = 0.0
    stockout_sku_days = 0
    lost_sales_vnd = 0.0
    total_spend_vnd = 0.0
    total_rev_vnd = 0.0
    total_gp_vnd = 0.0
    daily_inv_capitals: list[float] = []

    fc_actual_all: list[float] = []
    fc_pred_all: list[float] = []
    weekly_trace: list[dict[str, Any]] = []

    all_days = daily_pivot.index

    for w_idx, w_start in enumerate(week_starts):
        w_end = w_start + pd.Timedelta(days=horizon_days - 1)
        hist_pivot = daily_pivot.loc[daily_pivot.index < w_start]
        hist_28 = hist_pivot.iloc[-28:] if len(hist_pivot) > 0 else hist_pivot
        hist_14 = hist_pivot.iloc[-14:] if len(hist_pivot) > 0 else hist_pivot

        # Weekly weekday seasonality check (strictly causal: < w_start)
        wk_mults = {d: 1.0 for d in range(7)}
        if use_rp_fc:
            causal_raw = raw_sales_df[raw_sales_df["dt"] < w_start]
            wk_diag = compute_weekday_seasonality_profile(causal_raw)
            if wk_diag.get("enabled"):
                wk_mults = {int(k): float(v) for k, v in (wk_diag.get("multipliers") or {}).items()}

        window_days = pd.date_range(w_start, w_end, freq="D")
        window_mult_sum = sum(wk_mults.get(int(d.dayofweek), 1.0) for d in window_days)

        items: list[SkuInputItem] = []
        week_pred_map: dict[str, float] = {}

        for sku in skus:
            meta = sku_meta[sku]
            rate_28 = float(hist_28[sku].mean()) if (len(hist_28) > 0 and sku in hist_28.columns) else 0.0
            rate_14 = float(hist_14[sku].mean()) if (len(hist_14) > 0 and sku in hist_14.columns) else rate_28

            if use_rp_fc:
                # Blend recent 14d momentum with 28d stability + causal weekday scaling
                base_daily_rate = 0.60 * rate_14 + 0.40 * rate_28
                # Guard against short-term stockout/zero dip suppressing replenishment
                base_daily_rate = max(base_daily_rate, 0.85 * rate_28)
                pred_qty = max(0.0, base_daily_rate * window_mult_sum)
            else:
                pred_qty = max(0.0, rate_28 * float(horizon_days))

            week_pred_map[sku] = pred_qty
            incoming = sum(q for arr_d, s, q in pipeline if s == sku and arr_d <= w_end)

            items.append(
                SkuInputItem(
                    sku=sku,
                    product_name=str(meta["product_name"]),
                    base_demand=int(math.ceil(round(pred_qty, 6))) if pred_qty > 0 else 0,
                    opening_stock=float(int(round(on_hand[sku]))),
                    ref_price=float(meta["unit_price"]),
                    ref_cost=float(meta["unit_cost"]),
                    unit=str(meta["unit"]),
                    pack_size=int(meta["pack_size"]),
                    minimum_order_qty=int(meta["moq"]),
                    incoming_stock=int(round(incoming)),
                )
            )

        # Solve replenishment plan
        if use_mip:
            res = solve_ortools_mip(
                items,
                ScenarioParams(name=f"replay_w{w_idx + 1}", budget=weekly_budget_vnd),
                time_limit_ms=1000,
            )
            buy_map: dict[str, int] = {s: 0 for s in skus}
            if res.valid and not res.plan_df.empty:
                for row in res.plan_df.to_dict(orient="records"):
                    buy_map[str(row["sku"])] = int(row.get("buy_qty") or 0)
        else:
            buy_map = _baseline_greedy_allocate(items, weekly_budget_vnd)

        week_spend = 0.0
        arrival_day = w_start + pd.Timedelta(days=max(0, int(lead_time_days)))
        for sku, qty in buy_map.items():
            if qty > 0:
                unit_cost = float(sku_meta[sku]["unit_cost"])
                week_spend += qty * unit_cost
                pipeline.append((arrival_day, sku, float(qty)))
        total_spend_vnd += week_spend

        # Simulate realized daily fulfillment across [w_start, w_end]
        week_realized_by_sku: dict[str, float] = {s: 0.0 for s in skus}
        week_sold_total = 0.0
        week_demand_total = 0.0
        week_gp = 0.0

        for day in window_days:
            # Receive deliveries arriving on or before this day
            still_pending: list[tuple[pd.Timestamp, str, float]] = []
            for arr_d, s, q in pipeline:
                if arr_d <= day:
                    on_hand[s] += q
                else:
                    still_pending.append((arr_d, s, q))
            pipeline = still_pending

            day_exists = day in all_days
            for sku in skus:
                dem = float(daily_pivot.at[day, sku]) if (day_exists and sku in daily_pivot.columns) else 0.0
                week_realized_by_sku[sku] += dem
                avail = on_hand[sku]
                sold = min(avail, dem)
                unmet = max(0.0, dem - avail)
                on_hand[sku] = max(0.0, avail - sold)

                price = float(sku_meta[sku]["unit_price"])
                cost = float(sku_meta[sku]["unit_cost"])

                total_realized_demand += dem
                total_sold += sold
                total_unmet += unmet
                week_demand_total += dem
                week_sold_total += sold
                if unmet > 1e-6:
                    stockout_sku_days += 1
                    lost_sales_vnd += unmet * price
                total_rev_vnd += sold * price
                gp = sold * (price - cost)
                total_gp_vnd += gp
                week_gp += gp

            day_cap = sum(on_hand[s] * float(sku_meta[s]["unit_cost"]) for s in skus)
            daily_inv_capitals.append(day_cap)

        for sku in skus:
            fc_actual_all.append(week_realized_by_sku[sku])
            fc_pred_all.append(week_pred_map[sku])

        weekly_trace.append(
            {
                "week": w_idx + 1,
                "start_date": w_start.date().isoformat(),
                "end_date": w_end.date().isoformat(),
                "spend_vnd": round(week_spend, 0),
                "realized_demand_units": round(week_demand_total, 2),
                "sold_units": round(week_sold_total, 2),
                "fill_rate_pct": round(100.0 * week_sold_total / week_demand_total, 2)
                if week_demand_total > 0
                else 100.0,
                "realized_gross_profit_vnd": round(week_gp, 0),
            }
        )

    fc_metrics = compute_error_metrics(np.asarray(fc_actual_all), np.asarray(fc_pred_all))
    total_actual_fc = float(np.sum(fc_actual_all))
    bias_pct = (
        float((np.sum(fc_pred_all) - total_actual_fc) / total_actual_fc * 100.0)
        if total_actual_fc > 0
        else 0.0
    )
    avg_cap = float(np.mean(daily_inv_capitals)) if daily_inv_capitals else 0.0
    total_days = max(1, len(week_starts) * horizon_days)
    avg_daily_cogs = (
        sum(
            float(daily_pivot.loc[(daily_pivot.index >= week_starts[0]) & (daily_pivot.index <= week_starts[-1] + pd.Timedelta(days=horizon_days - 1)), s].sum())
            * float(sku_meta[s]["unit_cost"])
            for s in skus
            if s in daily_pivot.columns
        )
        / total_days
    )
    avg_doh = (avg_cap / avg_daily_cogs) if avg_daily_cogs > 0 else 0.0
    fill_rate = (100.0 * total_sold / total_realized_demand) if total_realized_demand > 0 else 100.0

    metrics = PolicyMetrics(
        policy_name=policy_name,
        eval_weeks=len(week_starts),
        total_realized_demand_units=round(total_realized_demand, 2),
        total_sold_units=round(total_sold, 2),
        total_unmet_units=round(total_unmet, 2),
        realized_fill_rate_pct=round(fill_rate, 2),
        realized_stockout_sku_days=int(stockout_sku_days),
        realized_lost_sales_vnd=round(lost_sales_vnd, 0),
        total_purchase_spend_vnd=round(total_spend_vnd, 0),
        realized_revenue_vnd=round(total_rev_vnd, 0),
        realized_gross_profit_vnd=round(total_gp_vnd, 0),
        avg_inventory_capital_vnd=round(avg_cap, 0),
        avg_doh_days=round(avg_doh, 1),
        forecast_wape_pct=round(float(fc_metrics["WAPE"]), 2) if np.isfinite(fc_metrics["WAPE"]) else 0.0,
        forecast_bias_pct=round(bias_pct, 2),
    )
    return metrics, weekly_trace


def run_policy_replay(
    sales_df: pd.DataFrame,
    *,
    store_name: str = "Store",
    eval_weeks: int = 8,
    horizon_days: int = 7,
    lead_time_days: int = 1,
    init_cover_days: float = 5.0,
    budget_ratio_of_weekly_cogs: float = 0.80,
    weekly_budget_vnd: float | None = None,
) -> PolicyReplayReport:
    """Run strictly causal chronological weekly policy replay comparing RetailPilot MIP vs MA-28 Greedy."""
    df = sales_df.copy()
    if "use_for_sku" in df.columns:
        df = df[df["use_for_sku"]].copy()
    df["dt"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
    df = df.dropna(subset=["dt", "sku"])
    df["sku"] = df["sku"].astype(str).str.strip()
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0.0)
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce").fillna(0.0)
    if "unit_cost" in df.columns:
        df["unit_cost"] = pd.to_numeric(df["unit_cost"], errors="coerce")
    else:
        df["unit_cost"] = np.nan
    df["unit_cost"] = df["unit_cost"].where(df["unit_cost"] > 0, df["unit_price"] * 0.78)

    start_day = df["dt"].min()
    end_day = df["dt"].max()
    full_days = pd.date_range(start_day, end_day, freq="D")
    n_days = len(full_days)
    actual_eval_weeks = min(eval_weeks, max(2, (n_days - 35) // horizon_days))
    if actual_eval_weeks < 1:
        raise ValueError("Không đủ lịch sử ngày (cần tối thiểu ~42 ngày) để chạy Offline Policy Replay.")

    replay_start = end_day - pd.Timedelta(days=actual_eval_weeks * horizon_days - 1)
    week_starts = [replay_start + pd.Timedelta(days=w * horizon_days) for w in range(actual_eval_weeks)]

    daily_pivot = (
        df.groupby(["dt", "sku"])["quantity"]
        .sum()
        .unstack(fill_value=0.0)
        .reindex(full_days, fill_value=0.0)
    )

    pre_df = df[df["dt"] < replay_start]
    pre_pivot = daily_pivot.loc[daily_pivot.index < replay_start]
    pre_28 = pre_pivot.iloc[-28:] if len(pre_pivot) > 0 else pre_pivot

    sku_meta: dict[str, dict[str, Any]] = {}
    init_stock: dict[str, float] = {}
    weekly_cogs_est = 0.0

    for sku, grp in pre_df.groupby("sku"):
        price = float(grp["unit_price"].median())
        cost = float(grp["unit_cost"].median())
        if price <= 0 or cost <= 0:
            continue
        pname = str(grp["product_name"].iloc[-1]) if "product_name" in grp.columns else str(sku)
        unit = str(grp["unit"].iloc[-1]) if "unit" in grp.columns else "Cái"
        pack_size = int(grp["pack_size"].iloc[-1]) if "pack_size" in grp.columns else 1
        moq = int(grp["minimum_order_qty"].iloc[-1]) if "minimum_order_qty" in grp.columns else 1
        sku_meta[str(sku)] = {
            "product_name": pname,
            "unit": unit,
            "unit_price": price,
            "unit_cost": cost,
            "pack_size": max(1, pack_size),
            "moq": max(1, moq),
        }
        daily_rate = float(pre_28[str(sku)].mean()) if str(sku) in pre_28.columns else 0.0
        init_stock[str(sku)] = float(max(0, int(round(daily_rate * init_cover_days))))
        weekly_cogs_est += daily_rate * horizon_days * cost

    effective_budget = (
        float(weekly_budget_vnd)
        if weekly_budget_vnd is not None and weekly_budget_vnd > 0
        else float(max(500_000.0, round(weekly_cogs_est * budget_ratio_of_weekly_cogs, -3)))
    )

    mip_metrics, mip_trace = _simulate_single_policy(
        policy_name="RetailPilot (Forecast + OR-Tools MIP)",
        use_mip=True,
        daily_pivot=daily_pivot,
        sku_meta=sku_meta,
        init_stock=init_stock,
        week_starts=week_starts,
        horizon_days=horizon_days,
        lead_time_days=lead_time_days,
        weekly_budget_vnd=effective_budget,
        raw_sales_df=df,
    )

    base_metrics, _ = _simulate_single_policy(
        policy_name="Baseline (MA-28 Greedy)",
        use_mip=False,
        use_retailpilot_forecast=False,
        daily_pivot=daily_pivot,
        sku_meta=sku_meta,
        init_stock=init_stock,
        week_starts=week_starts,
        horizon_days=horizon_days,
        lead_time_days=lead_time_days,
        weekly_budget_vnd=effective_budget,
        raw_sales_df=df,
    )

    # Controlled Solver Ablation: EXACT SAME RetailPilot forecast input, Greedy allocator instead of OR-Tools MIP
    greedy_same_fc_metrics, _ = _simulate_single_policy(
        policy_name="Greedy (Same Forecast — Controlled Ablation)",
        use_mip=False,
        use_retailpilot_forecast=True,
        daily_pivot=daily_pivot,
        sku_meta=sku_meta,
        init_stock=init_stock,
        week_starts=week_starts,
        horizon_days=horizon_days,
        lead_time_days=lead_time_days,
        weekly_budget_vnd=effective_budget,
        raw_sales_df=df,
    )

    delta = {
        "fill_rate_pct_diff": round(mip_metrics.realized_fill_rate_pct - base_metrics.realized_fill_rate_pct, 2),
        "stockout_sku_days_diff": int(mip_metrics.realized_stockout_sku_days - base_metrics.realized_stockout_sku_days),
        "lost_sales_vnd_diff": round(mip_metrics.realized_lost_sales_vnd - base_metrics.realized_lost_sales_vnd, 0),
        "gross_profit_vnd_diff": round(mip_metrics.realized_gross_profit_vnd - base_metrics.realized_gross_profit_vnd, 0),
        "avg_inventory_capital_vnd_diff": round(
            mip_metrics.avg_inventory_capital_vnd - base_metrics.avg_inventory_capital_vnd, 0
        ),
    }

    delta_same_fc = {
        "fill_rate_pct_diff": round(
            mip_metrics.realized_fill_rate_pct - greedy_same_fc_metrics.realized_fill_rate_pct, 2
        ),
        "stockout_sku_days_diff": int(
            mip_metrics.realized_stockout_sku_days - greedy_same_fc_metrics.realized_stockout_sku_days
        ),
        "lost_sales_vnd_diff": round(
            mip_metrics.realized_lost_sales_vnd - greedy_same_fc_metrics.realized_lost_sales_vnd, 0
        ),
        "gross_profit_vnd_diff": round(
            mip_metrics.realized_gross_profit_vnd - greedy_same_fc_metrics.realized_gross_profit_vnd, 0
        ),
        "avg_inventory_capital_vnd_diff": round(
            mip_metrics.avg_inventory_capital_vnd - greedy_same_fc_metrics.avg_inventory_capital_vnd, 0
        ),
    }

    return PolicyReplayReport(
        store_name=store_name,
        eval_weeks=actual_eval_weeks,
        horizon_days=horizon_days,
        lead_time_days=lead_time_days,
        weekly_budget_vnd=effective_budget,
        sku_count=len(sku_meta),
        retailpilot_mip=mip_metrics,
        baseline_ma28_greedy=base_metrics,
        greedy_same_forecast=greedy_same_fc_metrics,
        delta_mip_vs_baseline=delta,
        delta_mip_vs_greedy_same_forecast=delta_same_fc,
        weekly_trace=mip_trace,
    )
