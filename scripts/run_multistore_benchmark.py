"""
Multi-Store 24-Month Forecasting, Seasonality Ablation & Offline Policy Replay Benchmark Harness.

Usage:
  python scripts/run_multistore_benchmark.py --synthetic-24m
  python scripts/run_multistore_benchmark.py --data-dir ./path/to/real_store_csvs

Evaluates each store independently under the exact same strictly causal protocol:
  1. Monthly Walk-Forward Forecasting (ML vs MA-3 vs Exp-Mean vs Seasonal Naive y_{t-12})
  2. 2-Tier Seasonality Ablation Gate (Weekly Day-of-Week >= 8w & Annual >= 18m)
  3. End-to-End Offline Policy Replay (RetailPilot Forecast + OR-Tools MIP vs MA-28 Greedy)
     measuring realized Fill Rate, Stockout SKU-days, Lost Sales, Inventory Capital, and Realized Gross Profit.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.analytics import build_sku_summary
from src.cleaner import CleanDataset, build_coverage_metadata
from src.forecasting import run_forecasting_pipeline
from src.policy_replay import run_policy_replay


@dataclass
class StoreSpec:
    store_id: str
    store_name: str
    archetype: str
    annual_profile: dict[int, float]  # month 1..12 -> multiplier
    dow_profile: dict[int, float]     # weekday 0..6 -> multiplier
    seed: int


SYNTHETIC_24M_ARCHETYPES: list[StoreSpec] = [
    StoreSpec(
        store_id="store_01_urban_grocery",
        store_name="Tạp hóa Khu dân cư (Tết & cuối tuần)",
        archetype="urban_tet_weekend",
        annual_profile={
            1: 1.55, 2: 1.30, 3: 0.90, 4: 0.95, 5: 1.00, 6: 0.98,
            7: 0.95, 8: 0.96, 9: 1.02, 10: 1.00, 11: 1.08, 12: 1.35,
        },
        dow_profile={0: 0.84, 1: 0.86, 2: 0.90, 3: 0.92, 4: 1.06, 5: 1.24, 6: 1.18},
        seed=101,
    ),
    StoreSpec(
        store_id="store_02_school_minimart",
        store_name="Siêu thị Mini Gần trường (Khai giảng T9, giảm hè)",
        archetype="school_zone",
        annual_profile={
            1: 1.15, 2: 0.85, 3: 1.08, 4: 1.10, 5: 1.05, 6: 0.65,
            7: 0.62, 8: 0.88, 9: 1.42, 10: 1.22, 11: 1.12, 12: 1.10,
        },
        dow_profile={0: 1.12, 1: 1.10, 2: 1.08, 3: 1.06, 4: 1.14, 5: 0.78, 6: 0.72},
        seed=202,
    ),
    StoreSpec(
        store_id="store_03_beverage_heavy",
        store_name="Tạp hóa Nước giải khát (Mùa nóng T4–T8)",
        archetype="summer_beverage",
        annual_profile={
            1: 0.85, 2: 0.82, 3: 0.98, 4: 1.28, 5: 1.42, 6: 1.48,
            7: 1.40, 8: 1.25, 9: 0.98, 10: 0.88, 11: 0.80, 12: 0.78,
        },
        dow_profile={0: 0.86, 1: 0.88, 2: 0.92, 3: 0.94, 4: 1.08, 5: 1.20, 6: 1.12},
        seed=303,
    ),
    StoreSpec(
        store_id="store_04_flat_stable_control",
        store_name="Cửa hàng Nhu yếu phẩm Ổn định (Negative Control — không mùa vụ)",
        archetype="flat_negative_control",
        annual_profile={m: 1.0 for m in range(1, 13)},
        dow_profile={d: 1.0 for d in range(7)},
        seed=404,
    ),
]

CATALOG_TEMPLATE = [
    ("SKU-01", "Sữa tươi 180ml (lốc 4)", "Lốc", 34000, 26500, 5.2, 1, 1),
    ("SKU-02", "Nước ngọt lon (lốc 6)", "Lốc", 58000, 45500, 3.8, 1, 1),
    ("SKU-03", "Mì ăn liền (thùng 30 gói)", "Thùng", 118000, 96000, 2.4, 1, 1),
    ("SKU-04", "Trứng gà tươi (vỉ 10)", "Vỉ", 35000, 28000, 4.5, 1, 1),
    ("SKU-05", "Gạo thơm ST25 (túi 5kg)", "Túi", 178000, 148000, 1.3, 1, 1),
    ("SKU-06", "Nước suối (thùng 24 chai)", "Thùng", 96000, 74000, 2.2, 1, 1),
    ("SKU-07", "Dầu ăn thực vật 1L", "Chai", 56000, 44000, 1.9, 1, 1),
    ("SKU-08", "Nước mắm 500ml", "Chai", 49000, 38500, 1.6, 1, 1),
    ("SKU-09", "Cà phê hòa tan (hộp 18 gói)", "Hộp", 68000, 51000, 1.8, 1, 1),
    ("SKU-10", "Bánh quy bơ (hộp)", "Hộp", 52000, 37000, 2.1, 1, 1),
    ("SKU-11", "Nước tăng lực (lốc 6)", "Lốc", 62000, 48000, 3.1, 1, 1),
    ("SKU-12", "Bột giặt 800g (túi)", "Túi", 46000, 39000, 1.1, 1, 1),
]


def _generate_24m_store_df(spec: StoreSpec, start_date: date = date(2024, 1, 1), n_months: int = 24) -> pd.DataFrame:
    rng = np.random.default_rng(spec.seed)
    end_period = pd.Period(start_date.strftime("%Y-%m"), freq="M") + (n_months - 1)
    end_date = end_period.end_time.date()
    days = pd.date_range(start_date, end_date, freq="D")

    rows: list[dict[str, Any]] = []
    inv_counter = 1
    for d_ts in days:
        d = d_ts.date()
        ym = d.strftime("%Y-%m")
        m_mult = spec.annual_profile[d.month]
        dow_mult = spec.dow_profile[d.weekday()]

        for sku, name, unit, price, cost, base_daily, pack, moq in CATALOG_TEMPLATE:
            # Slight SKU-specific seasonal sensitivity so panel isn't trivial constant scaling
            sku_noise = float(rng.normal(1.0, 0.12))
            lam = max(0.05, base_daily * m_mult * dow_mult * sku_noise)
            qty = int(rng.poisson(lam))
            if qty <= 0:
                continue
            rows.append(
                {
                    "date": d.isoformat(),
                    "year_month": ym,
                    "sku": sku,
                    "sku_norm": sku.upper(),
                    "product_name": name,
                    "unit": unit,
                    "quantity": float(qty),
                    "unit_price": float(price),
                    "unit_cost": float(cost),
                    "revenue": float(qty * price),
                    "gross_profit": float(qty * (price - cost)),
                    "invoice_id": f"{spec.store_id[:8]}-{inv_counter:06d}",
                    "is_complete_period": True,
                    "use_for_sku": True,
                    "use_for_revenue": True,
                    "use_for_profit": True,
                    "pack_size": pack,
                    "minimum_order_qty": moq,
                }
            )
            inv_counter += 1

    return pd.DataFrame(rows)


def _load_real_store_csv(csv_path: Path) -> tuple[str, str, pd.DataFrame]:
    df = pd.read_csv(csv_path)
    required = {"date", "sku", "quantity", "unit_price"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{csv_path.name} thiếu cột bắt buộc: {sorted(missing)}")
    dt = pd.to_datetime(df["date"], errors="coerce")
    df = df.loc[dt.notna()].copy()
    df["date"] = dt.loc[dt.notna()].dt.strftime("%Y-%m-%d")
    df["year_month"] = df["date"].str.slice(0, 7)
    if "product_name" not in df.columns:
        df["product_name"] = df["sku"].astype(str)
    if "unit" not in df.columns:
        df["unit"] = "Cái"
    if "unit_cost" not in df.columns:
        df["unit_cost"] = pd.to_numeric(df["unit_price"], errors="coerce").fillna(0.0) * 0.78
    df["sku_norm"] = df["sku"].astype(str).str.strip().str.upper()
    df["revenue"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0.0) * pd.to_numeric(
        df["unit_price"], errors="coerce"
    ).fillna(0.0)
    df["gross_profit"] = df["revenue"] - pd.to_numeric(df["quantity"], errors="coerce").fillna(0.0) * pd.to_numeric(
        df["unit_cost"], errors="coerce"
    ).fillna(0.0)
    df["is_complete_period"] = True
    df["use_for_sku"] = True
    df["use_for_revenue"] = True
    df["use_for_profit"] = True
    return csv_path.stem, csv_path.stem, df


def _evaluate_store(store_id: str, store_name: str, archetype: str, df: pd.DataFrame, eval_weeks: int = 12) -> dict[str, Any]:
    cov_start = str(df["date"].min())
    cov_end = str(df["date"].max())
    cov_meta = build_coverage_metadata(df, sales_coverage_start=cov_start, sales_coverage_end=cov_end)
    ds = CleanDataset(
        clean_df=df,
        exceptions_df=df.iloc[0:0].copy(),
        raw_candidate_count=len(df),
        source_files=[store_id],
        has_unit_cost=True,
        sales_coverage_start=cov_start,
        sales_coverage_end=cov_end,
        coverage_metadata=cov_meta,
    )
    sku_summary = build_sku_summary(ds)
    fc = run_forecasting_pipeline(ds, sku_summary)
    replay = run_policy_replay(
        df,
        store_name=store_name,
        eval_weeks=eval_weeks,
        horizon_days=7,
        lead_time_days=1,
        init_cover_days=5.0,
        budget_ratio_of_weekly_cogs=0.80,
    )

    lb_top = fc.leaderboard_df.to_dict(orient="records") if not fc.leaderboard_df.empty else []
    best_ml_wape = next((r["WAPE (%)"] for r in lb_top if r.get("is_ml")), None)
    best_base_wape = next((r["WAPE (%)"] for r in lb_top if not r.get("is_ml")), None)

    return {
        "store_id": store_id,
        "store_name": store_name,
        "archetype": archetype,
        "complete_months": len(fc.complete_months),
        "best_ml_model": fc.best_ml_name,
        "best_ml_wape_pct": best_ml_wape,
        "best_base_wape_pct": best_base_wape,
        "holdout_eval_summary": fc.holdout_eval_summary,
        "seasonality_diagnostics": fc.seasonality_diagnostics,
        "policy_replay": replay.to_dict(),
    }


def _run_seed_stability(df: pd.DataFrame, store_id: str, seeds: list[int]) -> dict[str, Any]:
    cov_start = str(df["date"].min())
    cov_end = str(df["date"].max())
    cov_meta = build_coverage_metadata(df, sales_coverage_start=cov_start, sales_coverage_end=cov_end)
    ds = CleanDataset(
        clean_df=df,
        exceptions_df=df.iloc[0:0].copy(),
        raw_candidate_count=len(df),
        source_files=[store_id],
        has_unit_cost=True,
        sales_coverage_start=cov_start,
        sales_coverage_end=cov_end,
        coverage_metadata=cov_meta,
    )
    sku_summary = build_sku_summary(ds)
    wapes: list[float] = []
    covs: list[float] = []
    for seed in seeds:
        fc = run_forecasting_pipeline(ds, sku_summary, random_state=seed)
        hs = fc.holdout_eval_summary or {}
        if hs.get("pooled_hybrid_wape_pct") is not None:
            wapes.append(float(hs["pooled_hybrid_wape_pct"]))
        if hs.get("interval_coverage_pct") is not None:
            covs.append(float(hs["interval_coverage_pct"]))
    return {
        "store_id": store_id,
        "seeds": seeds,
        "wape_mean_pct": round(float(np.mean(wapes)), 2) if wapes else None,
        "wape_std_pct": round(float(np.std(wapes)), 3) if wapes else None,
        "coverage_mean_pct": round(float(np.mean(covs)), 1) if covs else None,
        "coverage_std_pct": round(float(np.std(covs)), 2) if covs else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-Store 24M Seasonality & Policy Replay Benchmark")
    parser.add_argument("--synthetic-24m", action="store_true", help="Run reproducible 4-store x 24-month benchmark")
    parser.add_argument("--data-dir", type=str, default="", help="Directory of real store CSV files")
    parser.add_argument("--eval-weeks", type=int, default=12, help="Number of rolling weeks for Offline Policy Replay")
    parser.add_argument(
        "--stability-seeds",
        type=str,
        default="7,21,42,77,123",
        help="Comma-separated random seeds for multi-seed stability check",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(ROOT / "scratch" / "multistore_benchmark_results.json"),
        help="Path to write JSON benchmark report",
    )
    args = parser.parse_args()

    stores_to_run: list[tuple[str, str, str, pd.DataFrame]] = []
    benchmark_mode = "REAL_DATA_DIR"

    if args.data_dir:
        dpath = Path(args.data_dir)
        for csv_p in sorted(dpath.glob("*.csv")):
            sid, sname, sdf = _load_real_store_csv(csv_p)
            stores_to_run.append((sid, sname, "real_store", sdf))
    else:
        benchmark_mode = "SYNTHETIC_24M_BENCHMARK"
        for spec in SYNTHETIC_24M_ARCHETYPES:
            stores_to_run.append((spec.store_id, spec.store_name, spec.archetype, _generate_24m_store_df(spec)))

    if not stores_to_run:
        print("Không tìm thấy dữ liệu cửa hàng nào để chạy benchmark.", file=sys.stderr)
        return 1

    results: list[dict[str, Any]] = []
    for sid, sname, arch, sdf in stores_to_run:
        results.append(_evaluate_store(sid, sname, arch, sdf, eval_weeks=args.eval_weeks))

    seeds = [int(x.strip()) for x in (args.stability_seeds or "").split(",") if x.strip().isdigit()]
    stability_results: list[dict[str, Any]] = []
    if seeds:
        for sid, _sname, _arch, sdf in stores_to_run:
            stability_results.append(_run_seed_stability(sdf, sid, seeds))

    # Print crisp Markdown summary table
    print(f"\n=== MULTI-STORE BENCHMARK ({benchmark_mode}) ===\n")
    print(
        "| Cửa hàng | Holdout N | Pooled WAPE [95% CI] | Conformal 80% Coverage [95% CI] | Annual Ablation | Weekly Ablation | Fill Rate (MIP vs Base) | Realized GP Δ |"
    )
    print("|---|---:|---|---|---|---|---|---:|")
    total_holdout_obs = 0
    weighted_cov_sum = 0.0
    for r in results:
        hs = r.get("holdout_eval_summary") or {}
        ann = r["seasonality_diagnostics"].get("annual", {})
        wk = r["seasonality_diagnostics"].get("weekly", {})
        pr = r["policy_replay"]
        mip = pr["retailpilot_mip"]
        base = pr["baseline_ma28_greedy"]
        delta = pr["delta_mip_vs_baseline"]

        n_obs = int(hs.get("pooled_holdout_observations") or 0)
        cov_pct = float(hs.get("interval_coverage_pct") or 0.0)
        total_holdout_obs += n_obs
        weighted_cov_sum += n_obs * cov_pct

        wape_ci = hs.get("pooled_hybrid_wape_ci95")
        wape_str = (
            f"{hs.get('pooled_hybrid_wape_pct')}% [{wape_ci[0]}–{wape_ci[1]}%]"
            if wape_ci
            else f"{hs.get('pooled_hybrid_wape_pct')}%"
        )
        cov_ci = hs.get("interval_coverage_ci95")
        cov_str = f"{cov_pct}% [{cov_ci[0]}–{cov_ci[1]}%]" if cov_ci else f"{cov_pct}%"

        ann_str = (
            f"Δ{ann.get('delta_wape_pct'):+.2f}% ({'ON' if ann.get('enabled') else 'OFF'}, SN={ann.get('seasonal_naive_wape_pct')}%)"
            if ann.get("eligible")
            else f"OFF ({ann.get('complete_months')}m)"
        )
        wk_str = (
            f"Δ{wk.get('delta_wape_pct'):+.2f}% ({'ON' if wk.get('enabled') else 'OFF'})"
            if wk.get("eligible")
            else "OFF"
        )
        print(
            f"| {r['store_id']} | {n_obs} | {wape_str} | {cov_str} | {ann_str} | {wk_str} | "
            f"{mip['realized_fill_rate_pct']}% vs {base['realized_fill_rate_pct']}% | "
            f"{delta['gross_profit_vnd_diff']:+,.0f}đ |"
        )

    pooled_cov_overall = round(weighted_cov_sum / total_holdout_obs, 1) if total_holdout_obs > 0 else 0.0
    print(f"\nPooled Holdout Total: N={total_holdout_obs} observations | Overall Conformal Coverage={pooled_cov_overall}% (target 80.0%)")

    print("\n=== MODEL COMPARISON ON UNSEEN HOLDOUT (STRICT VALIDATION-ONLY SELECTION) ===\n")
    print("| Cửa hàng | Hybrid WAPE [95% CI] | Best ML | MA-3 | Exp-Mean | Seasonal Naive | Width (units) | Rel. Width [95% CI] |")
    print("|---|---|---|---|---|---|---:|---|")
    for r in results:
        hs = r.get("holdout_eval_summary") or {}
        wape_ci = hs.get("pooled_hybrid_wape_ci95")
        hyb_str = f"{hs.get('pooled_hybrid_wape_pct')}% [{wape_ci[0]}–{wape_ci[1]}%]" if wape_ci else f"{hs.get('pooled_hybrid_wape_pct')}%"
        rw_ci = hs.get("relative_interval_width_ci95")
        rw_str = f"{hs.get('relative_interval_width_pct')}% [{rw_ci[0]}–{rw_ci[1]}%]" if rw_ci else f"{hs.get('relative_interval_width_pct')}%"
        sn_val = hs.get("pooled_seasonal_naive_wape_pct")
        sn_str = f"{sn_val}%" if sn_val is not None else "N/A"
        print(
            f"| {r['store_id']} | {hyb_str} | {hs.get('pooled_ml_wape_pct')}% | "
            f"{hs.get('pooled_ma3_wape_pct')}% | {hs.get('pooled_exp_mean_wape_pct')}% | "
            f"{sn_str} | {hs.get('mean_interval_width_units')} | {rw_str} |"
        )

    print("\n=== CONTROLLED ABLATION: OR-TOOLS MIP vs GREEDY (EXACT SAME FORECAST) ===\n")
    print("| Cửa hàng | Fill Rate (MIP vs Greedy Same-FC) | Stockout Units Δ | Realized GP Δ (MIP vs Greedy Same-FC) |")
    print("|---|---|---:|---:|")
    for r in results:
        pr = r["policy_replay"]
        mip = pr["retailpilot_mip"]
        gsf = pr.get("greedy_same_forecast") or {}
        dsf = pr.get("delta_mip_vs_greedy_same_forecast") or {}
        print(
            f"| {r['store_id']} | {mip['realized_fill_rate_pct']}% vs {gsf.get('realized_fill_rate_pct', 0.0)}% | "
            f"{dsf.get('stockout_units_diff', 0.0):+,.1f} | "
            f"{dsf.get('gross_profit_vnd_diff', 0.0):+,.0f}đ |"
        )

    if stability_results:
        print(f"\n=== MULTI-SEED STABILITY CHECK (seeds={seeds}) ===\n")
        print("| Cửa hàng | WAPE Mean ± Std | Coverage Mean ± Std |")
        print("|---|---|---|")
        for st in stability_results:
            print(
                f"| {st['store_id']} | {st['wape_mean_pct']}% ± {st['wape_std_pct']}% | "
                f"{st['coverage_mean_pct']}% ± {st['coverage_std_pct']}% |"
            )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "benchmark_mode": benchmark_mode,
        "pooled_holdout_observations": total_holdout_obs,
        "pooled_conformal_coverage_pct": pooled_cov_overall,
        "target_coverage_pct": 80.0,
        "seed_stability": stability_results,
        "note": (
            "SYNTHETIC_24M_BENCHMARK — dữ liệu kiểm thử tái lập 4 mô hình cửa hàng x 24 tháng "
            "(gồm 1 cửa hàng negative control không mùa vụ) để kiểm định thuật toán; không phải dữ liệu khách hàng thật."
            if benchmark_mode == "SYNTHETIC_24M_BENCHMARK"
            else "REAL_DATA_DIR — chạy trên tập dữ liệu thực tế do người dùng cung cấp."
        ),
        "stores": results,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSaved JSON report: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
