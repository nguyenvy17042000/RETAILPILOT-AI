"""Milestone 2 unit tests: honest month coverage, internal gap detection, zero-day note, and 4-tier readiness."""
from __future__ import annotations

import io
from pathlib import Path
import re

import openpyxl
import pytest

from api.routers.dashboard import _BANNED_TERMS_RE, _build_reliability
from api.services.engine_adapter import evaluate_forecast_readiness, run_upload_analysis
from src.analytics import build_sku_summary
from src.cleaner import build_coverage_metadata, ingest_files
from src.forecasting import run_forecasting_pipeline


def _make_sales_csv(rows: list[tuple[str, str, str, float, float, float]]) -> tuple[str, bytes]:
    header = "Ngày bán,Mã hóa đơn,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn\n"
    lines = [
        f"{dt},{inv},{sku},Sản phẩm {sku},Cái,{qty},{price},{rev},{cost}"
        for dt, inv, sku, qty, price, rev, cost in rows
    ]
    return ("sales.csv", ("\ufeff" + header + "\n".join(lines)).encode("utf-8"))


def _make_stock_xlsx(rows: list[tuple[str, str, float, str | None]]) -> tuple[str, bytes]:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "TonKho"
    ws.append(["Mã hàng", "Tên hàng", "ĐVT", "Có thể bán", "Ngày chốt tồn"])
    for sku, unit, qty, dt in rows:
        ws.append([sku, f"Sản phẩm {sku}", unit, qty, dt])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return ("stock.xlsx", buf.getvalue())


def _assert_no_banned_jargon(text: str) -> None:
    assert not _BANNED_TERMS_RE.search(text or ""), f"Banned jargon leaked in: {text!r}"


def test_partial_first_month_is_excluded_and_prevents_distorted_baseline():
    # Oct 31 only (1 day, qty=2) + full Nov 1..30 (30 days, qty=10/day -> 300 total)
    sales_rows = [("2026-10-31", "HD_OCT_31", "SKU1", 2, 10000, 20000, 7000)]
    for day in range(1, 31):
        sales_rows.append((f"2026-11-{day:02d}", f"HD_NOV_{day:02d}", "SKU1", 10, 10000, 100000, 7000))

    sales_file = _make_sales_csv(sales_rows)
    ds = ingest_files(sales_file, keep_suspected_duplicates=True)

    # 2026-10 starts on day 31 -> MUST be incomplete (partial_start), never treated as complete month!
    oct_flags = ds.clean_df.loc[ds.clean_df["year_month"] == "2026-10", "is_complete_period"]
    nov_flags = ds.clean_df.loc[ds.clean_df["year_month"] == "2026-11", "is_complete_period"]
    assert not oct_flags.any()
    assert nov_flags.all()
    assert ds.coverage_metadata["complete_months"] == ["2026-11"]
    assert ds.coverage_metadata["partial_months"] == ["2026-10"]
    assert ds.coverage_metadata["zero_day_fabrication"] is False
    assert "không tự động tạo bản ghi doanh thu" in ds.coverage_metadata["zero_day_note"].casefold()

    fc = run_forecasting_pipeline(ds, build_sku_summary(ds))
    assert fc.complete_months == ["2026-11"]
    nov_total = sum(10 for day in range(1, 31))
    row = fc.sku_forecasts_df.set_index("sku").loc["SKU1"]
    # Monthly baseline comes from Nov (300) cleanly without 2026-10 (qty=2) dragging average down
    assert float(row["demand_expected"]) == pytest.approx(nov_total, rel=1e-6)


def test_sparse_internal_gap_vs_natural_quiet_days_and_verified_bounds():
    # Case A: Natural quiet days spanning 1..30 in Nov (unverified bounds -> observed_span_complete)
    case_a_days = [1, 2, 3, 5, 8, 10, 12, 14, 16, 19, 21, 24, 26, 28, 30]
    ds_a = ingest_files(
        _make_sales_csv(
            [(f"2026-11-{d:02d}", f"HDA_{d:02d}", "SKU1", 2, 10000, 20000, 7000) for d in case_a_days]
        ),
        keep_suspected_duplicates=True,
    )
    meta_a = ds_a.coverage_metadata
    assert meta_a["coverage_status"] == "observed_span_complete"
    assert meta_a["complete_months"] == ["2026-11"]
    assert meta_a["months"][0]["status"] == "observed_span_complete"
    assert meta_a["months"][0]["observed_sales_days"] == len(case_a_days)
    assert len(ds_a.clean_df) == len(case_a_days)  # No fake zero-sale rows injected

    # Case B: Missing large middle gap (days 1..3 and 25..30 => gap = 21 days >= 18), unverified
    case_b_days = [1, 2, 3, 25, 26, 27, 28, 29, 30]
    ds_b = ingest_files(
        _make_sales_csv(
            [(f"2026-11-{d:02d}", f"HDB_{d:02d}", "SKU1", 2, 10000, 20000, 7000) for d in case_b_days]
        ),
        keep_suspected_duplicates=True,
    )
    meta_b = ds_b.coverage_metadata
    assert meta_b["complete_months"] == []
    assert meta_b["partial_months"] == ["2026-11"]
    assert meta_b["coverage_status"] == "insufficient"  # 9 observed days < 14 and 0 complete months
    assert meta_b["months"][0]["status"] == "suspected_incomplete"
    assert meta_b["months"][0]["suspected_incomplete_gap"] is True
    assert meta_b["months"][0]["max_internal_gap_days"] == 21

    # Case C: Same sparse Case B days WITH verified sales_coverage_start & sales_coverage_end
    ds_c = ingest_files(
        _make_sales_csv(
            [(f"2026-11-{d:02d}", f"HDC_{d:02d}", "SKU1", 2, 10000, 20000, 7000) for d in case_b_days]
        ),
        keep_suspected_duplicates=True,
        sales_coverage_start="2026-11-01",
        sales_coverage_end="2026-11-30",
    )
    meta_c = ds_c.coverage_metadata
    assert meta_c["verified_bounds"] is True
    assert meta_c["coverage_status"] == "verified_complete"
    assert meta_c["complete_months"] == ["2026-11"]
    assert meta_c["months"][0]["status"] == "verified_complete"
    assert len(ds_c.clean_df) == len(case_b_days)
    assert meta_c["zero_day_fabrication"] is False

    # Case D: Verified bounds starting mid-month -> partial_start
    ds_d = ingest_files(
        _make_sales_csv(
            [(f"2026-11-{d:02d}", f"HDD_{d:02d}", "SKU1", 2, 10000, 20000, 7000) for d in range(10, 31)]
        ),
        keep_suspected_duplicates=True,
        sales_coverage_start="2026-11-10",
        sales_coverage_end="2026-11-30",
    )
    assert ds_d.coverage_metadata["complete_months"] == []
    assert ds_d.coverage_metadata["months"][0]["partial_start"] is True
    assert ds_d.coverage_metadata["coverage_status"] == "partial"


def test_four_tier_forecast_readiness_and_no_banned_jargon():
    # Tier 1: insufficient (< 14 observed days, unverified)
    rows_7d = [(f"2026-11-{d:02d}", f"H1_{d}", "SKU1", 2, 10000, 20000, 7000) for d in range(20, 27)]
    b1 = run_upload_analysis(_make_sales_csv(rows_7d), _make_stock_xlsx([("SKU1", "Cái", 10, "2026-11-26")]))
    assert b1.readiness_status == "insufficient"

    # Tier 2: short_history (>= 14 observed days, 0 complete months)
    rows_20d = [(f"2026-11-{d:02d}", f"H2_{d}", "SKU1", 2, 10000, 20000, 7000) for d in range(5, 25)]
    b2 = run_upload_analysis(_make_sales_csv(rows_20d), _make_stock_xlsx([("SKU1", "Cái", 10, "2026-11-24")]))
    assert b2.readiness_status == "short_history"
    assert b2.snapshot_dict["forecast_readiness"]["by_sku"]["SKU1"]["readiness_status"] == "short_history"

    # Tier 3: statistical_baseline (2 complete months: Sep + Oct)
    rows_2m = []
    for m, days in [("2026-09", 30), ("2026-10", 31)]:
        for d in range(1, days + 1):
            rows_2m.append((f"{m}-{d:02d}", f"H3_{m}_{d}", "SKU1", 3, 10000, 30000, 7000))
    b3 = run_upload_analysis(_make_sales_csv(rows_2m), _make_stock_xlsx([("SKU1", "Cái", 15, "2026-10-31")]))
    assert b3.readiness_status == "statistical_baseline"
    assert b3.coverage_status == "observed_span_complete"
    assert b3.snapshot_dict["forecast_readiness"]["by_sku"]["SKU1"]["readiness_status"] == "statistical_baseline"

    # Tier 4: full_model (>= 6 complete months + ml_available on StandaloneDemo)
    demo_dir = Path(__file__).resolve().parents[2] / "outputs" / "retailpilot-tap-hoa-kiotviet-demo"
    b4 = run_upload_analysis(
        ("01_hoa_don_chi_tiet.xlsx", (demo_dir / "01_hoa_don_chi_tiet.xlsx").read_bytes()),
        ("02_danh_sach_hang_hoa_ton_kho.xlsx", (demo_dir / "02_danh_sach_hang_hoa_ton_kho.xlsx").read_bytes()),
        terms_file=("03_dieu_kien_nhap_hang.xlsx", (demo_dir / "03_dieu_kien_nhap_hang.xlsx").read_bytes()),
    )
    assert b4.readiness_status == "full_model"
    assert b4.snapshot_dict["forecast"]["ml_available"] is True
    tier_counts = b4.snapshot_dict["forecast_readiness"]["sku_tier_counts"]
    assert tier_counts.get("full_model", 0) >= 1

    # Verify plain Vietnamese readiness & reliability have ZERO banned technical jargon
    for bundle in (b1, b2, b3, b4):
        fr = bundle.snapshot_dict["forecast_readiness"]
        _assert_no_banned_jargon(fr.get("readiness_label", ""))
        _assert_no_banned_jargon(fr.get("readiness_reason", ""))
        _assert_no_banned_jargon(fr.get("verification_note", ""))
        for w in bundle.warnings:
            _assert_no_banned_jargon(w)
        rel = _build_reliability(
            bundle.snapshot_dict,
            horizon_days=7,
            analyzed_sku_count=len(bundle.ready_skus),
        )
        assert rel.readiness_status == bundle.readiness_status
        assert rel.coverage_status == bundle.coverage_status
        assert rel.observed_sales_days == bundle.observed_sales_days
        _assert_no_banned_jargon(rel.method_label)
        _assert_no_banned_jargon(rel.note)
        _assert_no_banned_jargon(rel.readiness_label)
        for mb in rel.model_breakdown:
            _assert_no_banned_jargon(mb.model_name)

    # Also test verified < 14 quiet days in full month -> qualifies for statistical_baseline
    r_verified_quiet = evaluate_forecast_readiness(
        complete_months_count=1,
        observed_sales_days=9,
        coverage_status="verified_complete",
        ml_available=False,
        sku_rows=[{"sku": "S1", "active_complete_months": 1}],
        fc_rows=[{"sku": "S1", "active_complete_months": 1, "tier_code": "C", "selected_source": "Baseline"}],
    )
    assert r_verified_quiet["readiness_status"] == "statistical_baseline"
