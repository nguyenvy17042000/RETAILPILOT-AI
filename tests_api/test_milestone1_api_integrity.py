"""Milestone 1 API integration tests: merge preservation, zero PII on disk, locks, audit logs & S3."""
from __future__ import annotations

import io
from pathlib import Path
import urllib.request

import openpyxl
import pytest


def _xlsx_bytes(headers: list[str], rows: list[list], sheet_name: str = "Lich_su_ban_hang") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _csv_bytes(headers: list[str], rows: list[list]) -> bytes:
    lines = [",".join(headers)]
    for r in rows:
        lines.append(",".join("" if v is None else str(v) for v in r))
    return ("\ufeff" + "\n".join(lines)).encode("utf-8")


_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_api_repeat_upload_merges_history_preserves_partial_invoice_and_strips_pii(
    client, db_session, auth_headers_factory, test_settings
) -> None:
    from api.models import AnalysisSnapshot, DatasetAuditLog, DatasetUpload
    from api.services.pii_audit_service import scan_persisted_files_for_pii

    headers = auth_headers_factory("0981112233", "Tạp hóa Đồng Nhất")

    # Upload 1 (.csv) includes customer PII columns + HD001 with 3 SKUs
    sales_1_csv = _csv_bytes(
        [
            "Ngày tạo đơn",
            "Mã đơn hàng",
            "Mã SKU",
            "Tên sản phẩm",
            "Đơn vị",
            "SL bán",
            "Đơn giá",
            "Thành tiền sau CK",
            "Đơn giá vốn",
            "Tên khách hàng",
            "Số điện thoại",
            "Địa chỉ",
            "Ghi chú",
        ],
        [
            ["2026-11-01", "HD001", "COCA", "Coca-Cola", "Lon", 5, 10000, 50000, 7500, "Chị Hoa", "0909888777", "10 Lê Lợi", "Ghi nợ"],
            ["2026-11-01", "HD001", "VNM", "Vinamilk", "Hộp", 3, 8000, 24000, 6000, "Chị Hoa", "0909888777", "10 Lê Lợi", "Ghi nợ"],
            ["2026-11-01", "HD001", "HAOHAO", "Hảo Hảo", "Gói", 10, 4000, 40000, 3000, "Chị Hoa", "0909888777", "10 Lê Lợi", "Ghi nợ"],
            ["2026-11-15", "HD002", "COCA", "Coca-Cola", "Lon", 4, 10000, 40000, 7500, "Anh Nam", "0911222333", "20 Hai Bà Trưng", ""],
        ],
    )
    stock_1 = _xlsx_bytes(
        ["Mã SKU", "Đơn vị", "Tồn cuối", "Ngày chốt tồn", "Chi nhánh"],
        [
            ["COCA", "Lon", 12, "2026-11-15", "Kho Trung Tâm"],
            ["VNM", "Hộp", 8, "2026-11-15", "Kho Trung Tâm"],
            ["HAOHAO", "Gói", 20, "2026-11-15", "Kho Trung Tâm"],
        ],
    )

    r1 = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "Kho Trung Tâm"},
        files={
            "sales_file": ("sapo_w1.csv", sales_1_csv, "text/csv"),
            "stock_file": ("sapo_stock_w1.xlsx", stock_1, _XLSX_MIME),
        },
    )
    assert r1.status_code == 200, r1.text
    up1 = r1.json()
    assert up1["status"] == "ready"
    assert up1["filenames_json"]["sales"] == "sapo_w1.csv"

    # Strict PII verification on disk: saved sales file must have ZERO PII columns or values
    db_up1 = db_session.query(DatasetUpload).filter(DatasetUpload.id == up1["id"]).one()
    persisted_sales_path = Path(db_up1.storage_dir) / "sales_sapo_w1.csv"
    assert persisted_sales_path.is_file()
    persisted_raw_bytes = persisted_sales_path.read_bytes()
    for secret_pii in (b"0909888777", b"Ch\xe1\xbb\x8b Hoa", b"Hai B\xc3\xa0 Tr\xc6\xb0ng", b"Ghi n\xe1\xbb\xa3"):
        assert secret_pii not in persisted_raw_bytes
    assert scan_persisted_files_for_pii(settings=test_settings, db=db_session) == []

    # Upload 2: overlapping window (15/11 repeated) + partial HD001 (Coca only) + new HD003 + return RT01
    sales_2_xlsx = _xlsx_bytes(
        ["Ngày tạo đơn", "Mã đơn hàng", "Mã SKU", "Tên sản phẩm", "Đơn vị", "SL bán", "Đơn giá", "Thành tiền sau CK", "Đơn giá vốn", "Trạng thái"],
        [
            ["2026-11-01", "HD001", "COCA", "Coca-Cola", "Lon", 5, 10000, 50000, 7500, "Hoàn thành"],
            ["2026-11-15", "HD002", "COCA", "Coca-Cola", "Lon", 4, 10000, 40000, 7500, "Hoàn thành"],
            ["2026-11-26", "HD003", "VNM", "Vinamilk", "Hộp", 5, 8000, 40000, 6000, "Hoàn thành"],
            ["2026-11-26", "RT001", "VNM", "Vinamilk", "Hộp", -7, 8000, -56000, 6000, "Trả hàng"],
        ],
    )
    stock_2 = _xlsx_bytes(
        ["Mã SKU", "Đơn vị", "Tồn cuối", "Ngày chốt tồn", "Chi nhánh"],
        [
            ["COCA", "Lon", 10, "2026-11-26", "Kho Trung Tâm"],
            ["VNM", "Hộp", 6, "2026-11-26", "Kho Trung Tâm"],
            ["HAOHAO", "Gói", 20, "2026-11-26", "Kho Trung Tâm"],
        ],
    )
    r2 = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "Kho Trung Tâm"},
        files={
            "sales_file": ("sapo_w2.xlsx", sales_2_xlsx, _XLSX_MIME),
            "stock_file": ("sapo_stock_w2.xlsx", stock_2, _XLSX_MIME),
        },
    )
    assert r2.status_code == 200, r2.text
    up2 = r2.json()
    assert up2["status"] == "ready"
    assert up2["import_mode"] == "merge_history"
    summary = up2["import_summary_json"]
    assert summary["partial_invoice_export_detected"] is True
    assert summary["preserved_partial_invoice_lines"] == 2
    assert summary["duplicate_unchanged_rows"] == 2
    assert summary["return_rows_added"] == 1

    # Verify unclamped accounting & preserved history in snapshot
    snap2 = db_session.query(AnalysisSnapshot).filter(AnalysisSnapshot.upload_id == up2["id"]).one()
    totals = snap2.overview_json["sales_accounting"]
    # Gross: HD001(50+24+40=114k) + HD002(40k) + HD003(40k) = 194k; Return RT001 = 56k; Net = 138k
    assert totals["gross_revenue"] == pytest.approx(194_000.0)
    assert totals["return_amount"] == pytest.approx(56_000.0)
    assert totals["net_revenue"] == pytest.approx(138_000.0)

    # Check VNM on 2026-11-26 was NOT clamped to 0 (+5 - 7 = -2)
    vnm_26 = next(
        d for d in snap2.overview_json["sales_accounting_by_sku_date"] if d["date"] == "2026-11-26" and d["sku_norm"] == "vnm"
    )
    assert vnm_26["net_sales_qty"] == pytest.approx(-2.0)

    # Verify audit trail logged for both uploads
    audits = (
        db_session.query(DatasetAuditLog)
        .filter(DatasetAuditLog.store_id == up1["store_id"])
        .order_by(DatasetAuditLog.id.asc())
        .all()
    )
    assert len(audits) == 2
    assert [a.action for a in audits] == ["upload_commit", "upload_commit"]
    assert audits[1].previous_upload_id == up1["id"]
    assert audits[1].upload_id == up2["id"]


def test_api_blocks_cross_source_and_branch_switch_and_preserves_active_upload(
    client, db_session, auth_headers_factory
) -> None:
    from api.models import DatasetAuditLog

    headers = auth_headers_factory("0982223344", "Tạp hóa Chuyển Nguồn")
    sales = _xlsx_bytes(
        ["Ngày tạo đơn", "Mã đơn hàng", "Mã SKU", "Tên sản phẩm", "Đơn vị", "SL bán", "Thành tiền sau CK", "Chi nhánh"],
        [["2026-11-10", "S1", "SP1", "Bánh", "Gói", 10, 100000, "CN1"]],
    )
    stock = _xlsx_bytes(
        ["Mã SKU", "Đơn vị", "Tồn cuối", "Ngày chốt tồn", "Chi nhánh"],
        [["SP1", "Gói", 5, "2026-11-10", "CN1"]],
    )

    r1 = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "CN1"},
        files={"sales_file": ("s1.xlsx", sales, _XLSX_MIME), "stock_file": ("k1.xlsx", stock, _XLSX_MIME)},
    )
    assert r1.status_code == 200
    orig_id = r1.json()["id"]

    # 1. Cross-source MISA upload without confirmation -> 409 Conflict & orig_id untouched
    misa_sales = _xlsx_bytes(
        ["Ngày chứng từ", "Số chứng từ", "Mã hàng hóa", "Tên hàng hóa", "Đơn vị tính", "Số lượng", "Thành tiền", "Chi nhánh"],
        [["2026-11-12", "M1", "SP1", "Bánh", "Gói", 4, 40000, "CN1"]],
    )
    r_cross_src = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "misa", "branch": "CN1"},
        files={"sales_file": ("m1.xlsx", misa_sales, _XLSX_MIME), "stock_file": ("k1.xlsx", stock, _XLSX_MIME)},
    )
    assert r_cross_src.status_code == 409
    assert client.get("/api/v1/store", headers=headers).json()["active_upload_id"] == orig_id

    # 2. Same source Sapo but switched branch CN2 without confirmation -> 409 Conflict
    sales_cn2 = _xlsx_bytes(
        ["Ngày tạo đơn", "Mã đơn hàng", "Mã SKU", "Tên sản phẩm", "Đơn vị", "SL bán", "Thành tiền sau CK", "Chi nhánh"],
        [["2026-11-12", "S2", "SP1", "Bánh", "Gói", 4, 40000, "CN2"]],
    )
    stock_cn2 = _xlsx_bytes(
        ["Mã SKU", "Đơn vị", "Tồn cuối", "Ngày chốt tồn", "Chi nhánh"],
        [["SP1", "Gói", 5, "2026-11-12", "CN2"]],
    )
    r_cross_branch = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "CN2"},
        files={"sales_file": ("s2.xlsx", sales_cn2, _XLSX_MIME), "stock_file": ("k2.xlsx", stock_cn2, _XLSX_MIME)},
    )
    assert r_cross_branch.status_code == 409
    assert client.get("/api/v1/store", headers=headers).json()["active_upload_id"] == orig_id

    # 3. Confirmed replace_all + source/branch switch succeeds and records audit log
    misa_sales_cn2 = _xlsx_bytes(
        ["Ngày chứng từ", "Số chứng từ", "Mã hàng hóa", "Tên hàng hóa", "Đơn vị tính", "Số lượng", "Thành tiền", "Chi nhánh"],
        [["2026-11-12", "M1", "SP1", "Bánh", "Gói", 4, 40000, "CN2"]],
    )
    r_confirm = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={
            "pos_source": "misa",
            "branch": "CN2",
            "import_mode": "replace_all",
            "confirm_source_switch": "true",
            "confirm_branch_switch": "true",
        },
        files={"sales_file": ("m2.xlsx", misa_sales_cn2, _XLSX_MIME), "stock_file": ("k2.xlsx", stock_cn2, _XLSX_MIME)},
    )
    assert r_confirm.status_code == 200, r_confirm.text
    assert r_confirm.json()["pos_source"] == "misa"
    latest_audit = (
        db_session.query(DatasetAuditLog)
        .filter(DatasetAuditLog.upload_id == r_confirm.json()["id"])
        .one()
    )
    assert latest_audit.action == "source_switch"


def test_api_demo_to_excel_does_not_mix_demo_skus(
    client, db_session, auth_headers_factory
) -> None:
    from api.models import AnalysisSnapshot

    headers = auth_headers_factory("0983334455", "Tiệm Thoát Demo")
    demo_resp = client.post("/api/v1/datasets/demo", headers=headers)
    assert demo_resp.status_code == 200, demo_resp.text
    assert client.get("/api/v1/store", headers=headers).json()["is_demo_mode"] is True

    real_sales = _xlsx_bytes(
        ["Ngày bán", "Mã hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền", "Giá vốn"],
        [["2026-11-18", "REAL01", "MY_REAL_SKU", "Hàng thật", "Cái", 10, 500000, 35000]],
    )
    real_stock = _xlsx_bytes(
        ["Mã hàng", "ĐVT", "Có thể bán", "Ngày chốt tồn"],
        [["MY_REAL_SKU", "Cái", 4, "2026-11-18"]],
    )
    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "excel"},
        files={"sales_file": ("real_sales.xlsx", real_sales, _XLSX_MIME), "stock_file": ("real_stock.xlsx", real_stock, _XLSX_MIME)},
    )
    assert up_resp.status_code == 200, up_resp.text
    body = up_resp.json()
    assert body["is_demo_mode"] is False

    snap = db_session.query(AnalysisSnapshot).filter(AnalysisSnapshot.upload_id == body["id"]).one()
    skus = {r["sku"] for r in snap.sku_summary_json}
    assert skus == {"MY_REAL_SKU"}


def test_api_concurrent_upload_guard_and_storage_s3_roundtrip(
    client, auth_headers_factory, monkeypatch
) -> None:
    from api.config import Settings
    from api.routers import datasets as datasets_router
    from api.services.storage_service import put_object_s3_compatible, read_persisted_upload_file

    h1 = auth_headers_factory("0984445566", "Tiệm Khóa A")
    h2 = auth_headers_factory("0985556677", "Tiệm Không Bị Khóa B")
    store1_id = client.get("/api/v1/store", headers=h1).json()["id"]

    sales = _xlsx_bytes(
        ["Ngày bán", "Mã hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền"],
        [["2026-11-20", "H1", "S1", "Hàng 1", "Cái", 5, 50000]],
    )
    stock = _xlsx_bytes(
        ["Mã hàng", "ĐVT", "Có thể bán", "Ngày chốt tồn"],
        [["S1", "Cái", 3, "2026-11-20"]],
    )

    # Simulate an active in-flight upload on Store 1 -> Store 1 gets 409, Store 2 still succeeds (200)
    with datasets_router._STORE_UPLOAD_LOCK:
        datasets_router._STORE_UPLOAD_IN_FLIGHT.add(store1_id)
    try:
        r_busy = client.post(
            "/api/v1/datasets/upload",
            headers=h1,
            data={"pos_source": "excel"},
            files={"sales_file": ("s.xlsx", sales, _XLSX_MIME), "stock_file": ("k.xlsx", stock, _XLSX_MIME)},
        )
        assert r_busy.status_code == 409

        r_other = client.post(
            "/api/v1/datasets/upload",
            headers=h2,
            data={"pos_source": "excel"},
            files={"sales_file": ("s.xlsx", sales, _XLSX_MIME), "stock_file": ("k.xlsx", stock, _XLSX_MIME)},
        )
        assert r_other.status_code == 200
    finally:
        with datasets_router._STORE_UPLOAD_LOCK:
            datasets_router._STORE_UPLOAD_IN_FLIGHT.discard(store1_id)

    # Verify S3 read roundtrip works cleanly via AWS SigV4 helper (mocked HTTP transport)
    mem_bucket: dict[str, bytes] = {}

    class _FakeResp:
        def __init__(self, body: bytes = b"") -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=20.0):
        method = req.get_method()
        url = req.full_url
        if method == "PUT":
            mem_bucket[url] = req.data or b""
            return _FakeResp(b"")
        return _FakeResp(mem_bucket.get(url, b""))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    s3_settings = Settings(
        storage_backend="s3",
        s3_endpoint_url="https://s3.example.test",
        s3_bucket="my-bucket",
        s3_access_key_id="ak",
        s3_secret_access_key="sk",
    )
    loc = put_object_s3_compatible(
        settings=s3_settings,
        object_key="retailpilot/uploads/1/10/sales_hist.xlsx",
        content=b"PK\x03\x04dummy",
    )
    assert loc == "s3://my-bucket/retailpilot/uploads/1/10/sales_hist.xlsx"
    loaded = read_persisted_upload_file(
        settings=s3_settings,
        storage_dir="s3://my-bucket/retailpilot/uploads/1/10",
        orig_name="hist.xlsx",
        kind="sales",
    )
    assert loaded == b"PK\x03\x04dummy"
