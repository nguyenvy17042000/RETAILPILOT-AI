"""Generate the static UI fixture from the three RetailPilot demo workbooks."""

import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from src.analytics import build_monthly_summary, build_overview_stats, build_sku_summary, detect_anomalies, get_scope_skus
from src.cleaner import ingest_files
from src.forecasting import get_demand_map, run_forecasting_pipeline
from src.optimizer import ScenarioParams, solve_ortools_mip
from src.planning_inputs import read_planning_file, reconcile_planning_inputs
from src.simulator import resolve_purchase_context


def records(frame, columns):
    return json.loads(frame[columns].to_json(orient="records", force_ascii=False))


def main():
    paths = sorted((HERE.parents[1] / "outputs" / "retailpilot-kiotviet-demo-chuan").glob("*.xlsx"))
    sales, stock, terms = paths
    ds = ingest_files(sales)
    summary = build_sku_summary(ds)
    months = build_monthly_summary(ds)
    stats, _ = build_overview_stats(ds, months, summary, detect_anomalies(ds))
    review = reconcile_planning_inputs(
        ds, read_planning_file((stock.name, stock.read_bytes()), "stock"),
        read_planning_file((terms.name, terms.read_bytes()), "terms"), "Hồ Chí Minh",
    )
    forecast = run_forecasting_pipeline(ds, summary)
    summary = forecast.planning_sku_df
    scope = get_scope_skus(summary, "top8", require_valid_cost=True)
    purchase = resolve_purchase_context(
        summary, scope, review=review, stock_map=review.stock_values, known_stock=set(review.stock_values),
        stock_date=review.stock_date, uses_review_stock=True, target_period=forecast.target_period,
        sales_through=stats["date_max"], has_partial=bool(forecast.partial_reference_period),
    )
    presets = [
        ("base", "Cơ sở · 75 triệu", "Giữ nguyên báo giá và dự báo trung tâm", 75_000_000, "expected", 0, 0, 0),
        ("cap50", "Tiết kiệm vốn · 50 triệu", "Giữ nguyên giá và dự báo trung tâm", 50_000_000, "expected", 0, 0, 0),
        ("cap45", "Giới hạn vốn · 45 triệu", "Giữ nguyên giá và dự báo trung tâm", 45_000_000, "expected", 0, 0, 0),
        ("cautious", "Nhu cầu thấp · 75 triệu", "Dùng dự báo ở kịch bản Thấp", 75_000_000, "conservative", 0, 0, 0),
        ("shock", "Sốc giá · 90 triệu", "Giá nhập +5%, giá bán −5%, nhu cầu +20%", 90_000_000, "expected", .05, -.05, .2),
        ("demand10", "Giảm nhu cầu 10% · 75 triệu", "Giữ nguyên giá và giảm lượng bán dự kiến", 75_000_000, "expected", 0, 0, -.1),
    ]
    scenarios = {}
    for key, name, note, budget, risk, cost, price, demand in presets:
        items = purchase.build_items(get_demand_map(summary, forecast, "ai", risk), purchase.default_horizon)
        result = solve_ortools_mip(items, ScenarioParams(
            name, budget, risk_level=risk, cost_delta=cost, price_delta=price, demand_delta=demand,
        ))
        assert result.valid and result.kpis["budget_compliant"]
        scenarios[key] = {
            "name": name, "note": note, "totals": result.kpis,
            "lines": records(result.plan_df, ["sku", "product_name", "buy_qty", "purchase_cost", "unmet_qty"]),
        }
        if key == "base":
            base = result.plan_df

    demo = {
        "summary": {key: stats[key] for key in (
            "valid_rows", "unique_skus_active", "exceptions_total", "total_revenue",
            "total_gross_profit", "gross_margin_pct", "date_min", "date_max",
        )},
        "branch": review.branch, "stockDate": review.stock_date, "period": forecast.target_period,
        "scope": "Top 8 SKU",
        "months": records(months, ["year_month", "revenue", "gross_profit", "is_complete_period"]),
        "conflicts": forecast.unit_conflicts, "totals": scenarios["base"]["totals"],
        "lines": records(base, [
            "sku", "product_name", "unit", "demand", "opening_stock", "incoming_stock", "buy_qty",
            "purchase_cost", "gross_profit", "adj_cost", "adj_price", "pack_size", "minimum_order_qty",
            "order_arrival", "unmet_qty",
        ]),
        "files": [path.name for path in paths],
        "fileDigests": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths},
        "reconciliation": {
            "inventory": len(review.stock_values), "terms": len(review.matched_terms),
            "ready": len(review.ready_skus), "issues": review.issues,
        },
        "forecast": {
            "cutoff": forecast.partial_cutoff_date, "evaluationMonths": forecast.eval_months,
            "rows": records(forecast.sku_forecasts_df, [
                "sku", "product_name", "selected_source", "selected_model", "active_complete_months",
                "demand_conservative", "demand_expected", "demand_optimistic", "partial_month_actual",
                "ml_wape_pct", "base_wape_pct", "explanation_vi",
            ]),
            "history": records(forecast.monthly_history_df, ["sku", "year_month", "quantity"]),
        },
        "scenarios": scenarios,
    }
    (HERE / "demo-data.js").write_text(
        "// Generated by build_demo.py from the RetailPilot KiotViet demo bundle.\n"
        "window.retailPilotDemo = " + json.dumps(demo, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
