from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone

import openpyxl

EXACT_XLS_ERROR = (
    "Định dạng .xls cũ chưa được hỗ trợ. "
    "Hãy mở file bằng Excel → Lưu dưới dạng .xlsx rồi tải lại."
)


def _xlsx_bytes(headers: list[str], rows: list[list], sheet_name: str = "Sheet1") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _csv_bytes(headers: list[str], rows: list[list], encoding: str = "utf-8-sig") -> bytes:
    lines = [",".join(str(h) for h in headers)]
    for row in rows:
        lines.append(",".join("" if v is None else str(v) for v in row))
    return ("\n".join(lines) + "\n").encode(encoding)


def _valid_standard_files() -> tuple[tuple[str, bytes], tuple[str, bytes]]:
    sales = _xlsx_bytes(
        ["Ngày bán", "Mã hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền", "Giá vốn"],
        [
            ["2026-10-05", "HD01", "SP01", "Mì Hảo Hảo", "Thùng", 10, 1150000, 96000],
            ["2026-10-20", "HD02", "SP01", "Mì Hảo Hảo", "Thùng", 12, 1380000, 96000],
        ],
    )
    stock = _xlsx_bytes(
        ["Mã hàng", "ĐVT", "Có thể bán", "Ngày chốt tồn", "Chi nhánh"],
        [["SP01", "Thùng", 3, "2026-10-21", "Tiệm chính"]],
    )
    return ("sales.xlsx", sales), ("stock.xlsx", stock)


def test_register_starts_empty_and_standalone_grocery_upload_activates_store(
    client, db_session, standalone_grocery_files
):
    from api.models import AnalysisSnapshot, DatasetUpload

    resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": "prod.owner@example.com",
            "password": "Password123!",
            "full_name": "Chị Lan",
            "store_name": "Tạp hóa Minh Tâm",
            "business_type": "grocery",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    token = body["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    store = body["store"]

    # Production isolation: newly registered store starts cleanly empty with ZERO demo seed
    assert store["is_demo_mode"] is False
    assert store["active_upload_id"] is None

    ds_resp = client.get("/api/v1/datasets", headers=headers)
    assert ds_resp.status_code == 200, ds_resp.text
    assert ds_resp.json() == []
    assert (
        db_session.query(DatasetUpload).filter(DatasetUpload.store_id == store["id"]).count()
        == 0
    )
    assert (
        db_session.query(AnalysisSnapshot)
        .filter(AnalysisSnapshot.store_id == store["id"])
        .count()
        == 0
    )

    # Removed demo activation endpoint returns 404
    assert client.post("/api/v1/datasets/activate-demo", headers=headers).status_code == 404

    # Real user upload of the 3 standalone KiotViet grocery files activates 39 SKUs cleanly
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": (
                standalone_grocery_files["sales"][0],
                standalone_grocery_files["sales"][1],
                xlsx_mime,
            ),
            "stock_file": (
                standalone_grocery_files["stock"][0],
                standalone_grocery_files["stock"][1],
                xlsx_mime,
            ),
            "terms_file": (
                standalone_grocery_files["terms"][0],
                standalone_grocery_files["terms"][1],
                xlsx_mime,
            ),
        },
    )
    assert up_resp.status_code == 200, up_resp.text
    up_body = up_resp.json()
    assert up_body["is_demo"] is False
    assert up_body["status"] == "ready"
    assert up_body["ready_skus_count"] == 39
    assert up_body["has_terms_file"] is True
    assert up_body["inventory_confirmed"] is True
    assert up_body["purchase_terms_confirmed"] is True
    assert up_body["branch"] == "Tạp hóa Minh Tâm - Cơ sở chính"

    updated_store = client.get("/api/v1/store", headers=headers).json()
    assert updated_store["is_demo_mode"] is False
    assert updated_store["active_upload_id"] == up_body["id"]
    assert updated_store["pos_source"] == "kiotviet"

    db_upload = db_session.query(DatasetUpload).filter(DatasetUpload.id == up_body["id"]).one()
    snapshot = (
        db_session.query(AnalysisSnapshot)
        .filter(AnalysisSnapshot.store_id == store["id"], AnalysisSnapshot.upload_id == db_upload.id)
        .one()
    )
    assert snapshot.overview_json
    assert len(snapshot.sku_summary_json) == 39
    assert snapshot.forecast_json.get("ml_available") is True
    assert len(snapshot.stock_and_terms_json.get("ready_skus", [])) == 39


def test_reject_legacy_xls_with_friendly_422(client, auth_headers_factory):
    import pytest
    from fastapi import HTTPException
    from api.services.pos_adapters import validate_upload_file

    with pytest.raises(HTTPException) as exc_info:
        validate_upload_file("old_kiotviet.XLS", b"\xd0\xcf\x11\xe0dummy")
    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == EXACT_XLS_ERROR

    headers = auth_headers_factory("0911111111", "Tiệm Test XLS")

    inspect_resp = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "sales", "pos_source": "kiotviet"},
        files={"file": ("bao_cao_cu.xls", b"legacy xls bytes", "application/vnd.ms-excel")},
    )
    assert inspect_resp.status_code == 422
    assert inspect_resp.json()["detail"] == EXACT_XLS_ERROR

    _, stock_file = _valid_standard_files()
    upload_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": ("hoa_don.xls", b"legacy xls", "application/vnd.ms-excel"),
            "stock_file": (
                stock_file[0],
                stock_file[1],
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert upload_resp.status_code == 422
    assert upload_resp.json()["detail"] == EXACT_XLS_ERROR

    # Other unsupported extension also rejected cleanly with 422
    bad_ext_resp = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "sales", "pos_source": "excel"},
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext_resp.status_code == 422


def test_reject_oversized_file_413(client, auth_headers_factory):
    import pytest
    from fastapi import HTTPException
    from api.services.pos_adapters import MAX_UPLOAD_BYTES, validate_upload_file

    # Exactly 20MB passes size guard
    validate_upload_file("ok_limit.csv", b"a" * MAX_UPLOAD_BYTES)

    oversized = b"a" * (MAX_UPLOAD_BYTES + 1)
    with pytest.raises(HTTPException) as exc_info:
        validate_upload_file("too_big.xlsx", oversized)
    assert exc_info.value.status_code == 413

    headers = auth_headers_factory("0912222222", "Tiệm Test 413")
    resp_inspect = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "sales", "pos_source": "kiotviet"},
        files={"file": ("huge.csv", oversized, "text/csv")},
    )
    assert resp_inspect.status_code == 413

    _, stock_file = _valid_standard_files()
    resp_upload = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": ("huge_sales.csv", oversized, "text/csv"),
            "stock_file": (
                stock_file[0],
                stock_file[1],
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert resp_upload.status_code == 413


def test_sapo_aliased_headers_auto_normalize_and_upload_two_files(client, auth_headers_factory, db_session):
    from api.models import AnalysisSnapshot, DatasetUpload
    from api.services.pos_adapters import inspect_file_headers, normalize_pos_file

    sapo_sales_headers = [
        "Ngày tạo đơn",
        "Mã đơn hàng",
        "Mã SKU",
        "Tên sản phẩm",
        "Đơn vị",
        "SL bán",
        "Thành tiền sau CK",
        "Đơn giá vốn",
    ]
    sapo_sales_rows = [
        ["2026-10-02", "SO1001", "SP001", "Nước tương Maggi", "Chai", 10, 350000, 27000],
        ["2026-10-18", "SO1002", "SP001", "Nước tương Maggi", "Chai", 14, 490000, 27000],
        ["2026-10-12", "SO1003", "SP002", "Dầu hào Lee Kum Kee", "Chai", 8, 360000, 35000],
    ]
    sapo_sales_csv = _csv_bytes(sapo_sales_headers, sapo_sales_rows)
    sapo_sales_xlsx = _xlsx_bytes(sapo_sales_headers, sapo_sales_rows)

    sapo_stock_xlsx = _xlsx_bytes(
        ["Mã SKU", "Đơn vị", "Tồn cuối", "Ngày chốt tồn", "Chi nhánh"],
        [
            ["SP001", "Chai", 4, "2026-10-19", "Cửa hàng Sapo Q1"],
            ["SP002", "Chai", 2, "2026-10-19", "Cửa hàng Sapo Q1"],
        ],
    )

    # Direct service inspection + CSV/XLSX normalization parity
    ins_csv = inspect_file_headers("sapo_sales.csv", sapo_sales_csv, "sales", pos_source="sapo")
    ins_xlsx = inspect_file_headers("sapo_sales.xlsx", sapo_sales_xlsx, "sales", pos_source="sapo")
    assert ins_csv.needs_mapping is False
    assert ins_xlsx.needs_mapping is False
    assert ins_csv.missing_fields == []
    assert ins_csv.detected_mapping == ins_xlsx.detected_mapping

    norm_csv_name, norm_csv_bytes = normalize_pos_file("sapo_sales.csv", sapo_sales_csv, "sales", pos_source="sapo")
    norm_xlsx_name, norm_xlsx_bytes = normalize_pos_file("sapo_sales.xlsx", sapo_sales_xlsx, "sales", pos_source="sapo")
    assert norm_csv_name.endswith(".xlsx")
    assert norm_xlsx_name.endswith(".xlsx")
    assert norm_csv_bytes[:2] == b"PK"
    assert norm_xlsx_bytes[:2] == b"PK"

    # Also inspect iPOS aliases cleanly
    ipos_sales = _csv_bytes(
        ["Ngày chứng từ", "Số hóa đơn", "Mã sản phẩm", "Mặt hàng", "Đơn vị tính", "SL", "Tổng tiền"],
        [["2026-10-10", "IP01", "M01", "Trà sữa Oolong", "Ly", 15, 525000]],
    )
    ins_ipos = inspect_file_headers("ipos.csv", ipos_sales, "sales", pos_source="ipos")
    assert ins_ipos.needs_mapping is False

    headers = auth_headers_factory("0913333333", "Tạp hóa Sapo")
    inspect_api = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "sales", "pos_source": "sapo"},
        files={"file": ("sapo_sales.csv", sapo_sales_csv, "text/csv")},
    )
    assert inspect_api.status_code == 200, inspect_api.text
    assert inspect_api.json()["needs_mapping"] is False

    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "Cửa hàng Sapo Q1"},
        files={
            "sales_file": ("sapo_sales.csv", sapo_sales_csv, "text/csv"),
            "stock_file": (
                "sapo_stock.xlsx",
                sapo_stock_xlsx,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert up_resp.status_code == 200, up_resp.text
    up_body = up_resp.json()
    assert up_body["status"] == "ready"
    assert up_body["is_demo"] is False
    assert up_body["has_terms_file"] is False
    assert up_body["purchase_terms_confirmed"] is False
    assert up_body["inventory_confirmed"] is True
    assert up_body["pos_source"] == "sapo"
    assert up_body["filenames_json"]["sales"] == "sapo_sales.csv"
    assert up_body["filenames_json"]["stock"] == "sapo_stock.xlsx"

    store_body = client.get("/api/v1/store", headers=headers).json()
    assert store_body["is_demo_mode"] is False
    assert store_body["active_upload_id"] == up_body["id"]

    db_up = db_session.query(DatasetUpload).filter(DatasetUpload.id == up_body["id"]).one()
    snap = db_session.query(AnalysisSnapshot).filter(AnalysisSnapshot.upload_id == db_up.id).one()
    assert snap.stock_and_terms_json["ready_skus"] == ["SP001", "SP002"] or set(
        snap.stock_and_terms_json["ready_skus"]
    ) == {"SP001", "SP002"}

    # Verify uploaded files were persisted to disk under storage_dir/<store_id>/<upload_id>/
    from pathlib import Path

    up_dir = Path(db_up.storage_dir)
    assert up_dir.is_dir()
    assert (up_dir / "sales_sapo_sales.csv").is_file()
    assert (up_dir / "stock_sapo_stock.xlsx").is_file()

    # Verify leading-zero SKUs in CSV are preserved cleanly without integer coercion
    lz_stock_csv = (
        "Mã hàng;ĐVT;Tồn cuối;Ngày chốt tồn\n"
        "0007;Cái;5;2026-10-19\n"
    ).encode("utf-8-sig")
    _, lz_xlsx = normalize_pos_file("lz_stock.csv", lz_stock_csv, "stock", pos_source="sapo")
    wb_lz = openpyxl.load_workbook(io.BytesIO(lz_xlsx), data_only=True)
    assert wb_lz.active.cell(row=2, column=1).value == "0007"
    wb_lz.close()


def test_unknown_headers_inspect_and_upload_with_custom_column_mapping(client, auth_headers_factory):
    headers = auth_headers_factory("0914444444", "Cửa hàng Cột Lạ")

    unknown_sales = _csv_bytes(
        ["col_ngay", "col_hd", "col_ma", "col_ten", "col_dvt", "col_sl", "col_tien"],
        [
            ["2026-10-04", "B01", "SKU99", "Sữa đặc Ông Thọ", "Lon", 12, 300000],
            ["2026-10-16", "B02", "SKU99", "Sữa đặc Ông Thọ", "Lon", 18, 450000],
        ],
    )
    unknown_stock = _xlsx_bytes(
        ["item_code", "uom_col", "on_hand_col", "snap_dt"],
        [["SKU99", "Lon", 4, "2026-10-17"]],
    )
    aliased_terms = _xlsx_bytes(
        ["Mã SKU", "Đơn vị tính", "Giá nhập", "Quy cách", "MOQ", "Tên NCC", "Thời gian giao (ngày)"],
        [["SKU99", "Lon", 19500, 1, 6, "NPP Trường An", 2]],
    )

    ins_sales = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "sales", "pos_source": "excel"},
        files={"file": ("weird_sales.csv", unknown_sales, "text/csv")},
    )
    assert ins_sales.status_code == 200, ins_sales.text
    ins_body = ins_sales.json()
    assert ins_body["needs_mapping"] is True
    assert set(ins_body["missing_fields"]) == {
        "Ngày bán",
        "Mã hóa đơn",
        "Mã hàng",
        "Tên hàng",
        "ĐVT",
        "Số lượng",
        "Thành tiền",
    }
    assert ins_body["columns"] == ["col_ngay", "col_hd", "col_ma", "col_ten", "col_dvt", "col_sl", "col_tien"]
    assert set(ins_body["required_field_labels"].keys()) == set(ins_body["missing_fields"])

    ins_stock = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "stock", "pos_source": "excel"},
        files={
            "file": (
                "weird_stock.xlsx",
                unknown_stock,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert ins_stock.status_code == 200
    assert ins_stock.json()["needs_mapping"] is True
    assert set(ins_stock.json()["missing_fields"]) == {"Mã hàng", "ĐVT", "Có thể bán"}

    custom_mapping = {
        "sales": {
            "Ngày bán": "col_ngay",
            "Mã hóa đơn": "col_hd",
            "Mã hàng": "col_ma",
            "Tên hàng": "col_ten",
            "ĐVT": "col_dvt",
            "Số lượng": "col_sl",
            "Thành tiền": "col_tien",
        },
        "stock": {
            "Mã hàng": "item_code",
            "ĐVT": "uom_col",
            "Có thể bán": "on_hand_col",
            "Ngày chốt tồn": "snap_dt",
        },
    }

    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={
            "pos_source": "excel",
            "branch": "Kho Trung Tâm",
            "column_mappings_json": json.dumps(custom_mapping, ensure_ascii=False),
        },
        files={
            "sales_file": ("weird_sales.csv", unknown_sales, "text/csv"),
            "stock_file": (
                "weird_stock.xlsx",
                unknown_stock,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
            "terms_file": (
                "terms.xlsx",
                aliased_terms,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert up_resp.status_code == 200, up_resp.text
    up_body = up_resp.json()
    assert up_body["status"] == "ready"
    assert up_body["has_terms_file"] is True
    assert up_body["purchase_terms_confirmed"] is True
    assert up_body["inventory_confirmed"] is True

    # Saved mappings stored on store and automatically pre-filled on subsequent inspect-headers
    store_body = client.get("/api/v1/store", headers=headers).json()
    assert store_body["is_demo_mode"] is False
    assert store_body["column_mappings_json"]["sales"]["Ngày bán"] == "col_ngay"
    assert store_body["column_mappings_json"]["stock"]["Có thể bán"] == "on_hand_col"

    re_inspect = client.post(
        "/api/v1/datasets/inspect-headers",
        headers=headers,
        data={"kind": "sales", "pos_source": "excel"},
        files={"file": ("weird_sales.csv", unknown_sales, "text/csv")},
    )
    assert re_inspect.status_code == 200
    assert re_inspect.json()["needs_mapping"] is False
    assert re_inspect.json()["detected_mapping"]["Ngày bán"] == "col_ngay"


def test_template_downloads_and_no_activate_demo_endpoint(client, auth_headers_factory):
    headers = auth_headers_factory("0915555555", "Tiệm Tải Mẫu")
    initial_store = client.get("/api/v1/store", headers=headers).json()
    assert initial_store["active_upload_id"] is None
    assert initial_store["is_demo_mode"] is False

    # activate-demo endpoint is completely removed in production isolation
    assert client.post("/api/v1/datasets/activate-demo", headers=headers).status_code == 404

    sales_file, stock_file = _valid_standard_files()
    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": (
                sales_file[0],
                sales_file[1],
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
            "stock_file": (
                stock_file[0],
                stock_file[1],
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert up_resp.status_code == 200
    real_upload_id = up_resp.json()["id"]
    after_store = client.get("/api/v1/store", headers=headers).json()
    assert after_store["is_demo_mode"] is False
    assert after_store["active_upload_id"] == real_upload_id

    # Template downloads for sales, stock, terms
    for kind in ("sales", "stock", "terms"):
        tpl_resp = client.get(f"/api/v1/datasets/templates/{kind}", headers=headers)
        assert tpl_resp.status_code == 200, tpl_resp.text
        cd = tpl_resp.headers.get("content-disposition", "")
        assert "attachment" in cd.lower()
        assert ".xlsx" in cd.lower()
        wb = openpyxl.load_workbook(io.BytesIO(tpl_resp.content), data_only=True)
        ws = wb.active
        hdrs = [cell.value for cell in ws[1]]
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        wb.close()
        assert len(rows) >= 1
        if kind == "terms":
            assert hdrs == [
                "Mã hàng",
                "ĐVT",
                "Giá nhập hiện tại",
                "Số ĐVT mỗi kiện",
                "SL đặt tối thiểu",
                "Nhà cung cấp",
                "Thời gian giao (ngày)",
            ]
        elif kind == "sales":
            assert "Ngày giao dịch" in hdrs and "Số lượng" in hdrs
        elif kind == "stock":
            assert "ĐVT" in hdrs and any("Tồn kho" in str(h) or "Có thể bán" in str(h) for h in hdrs)

    assert client.get("/api/v1/datasets/templates/invalid", headers=headers).status_code == 422


def test_expired_store_gets_402_on_upload_and_cross_tenant_datasets_isolated(
    client, db_session, auth_headers_factory
):
    from api.models import Subscription

    h1 = auth_headers_factory("0916666661", "Tiệm A")
    h2 = auth_headers_factory("0916666662", "Tiệm B")
    sales_file, stock_file = _valid_standard_files()

    r1 = client.post(
        "/api/v1/datasets/upload",
        headers=h1,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": (sales_file[0], sales_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "stock_file": (stock_file[0], stock_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert r1.status_code == 200
    r2 = client.post(
        "/api/v1/datasets/upload",
        headers=h2,
        data={"pos_source": "sapo"},
        files={
            "sales_file": (sales_file[0], sales_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "stock_file": (stock_file[0], stock_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert r2.status_code == 200

    s1_id = client.get("/api/v1/store", headers=h1).json()["id"]
    s2_id = client.get("/api/v1/store", headers=h2).json()["id"]

    # Cross-tenant isolation on GET /datasets (newest first, zero pre-seeded demo uploads)
    list1 = client.get("/api/v1/datasets", headers=h1).json()
    list2 = client.get("/api/v1/datasets", headers=h2).json()
    assert len(list1) == 1
    assert len(list2) == 1
    assert all(item["store_id"] == s1_id for item in list1)
    assert all(item["store_id"] == s2_id for item in list2)
    assert list1[0]["id"] == r1.json()["id"]
    assert list1[0]["is_demo"] is False

    # Expire Store 1 -> upload returns 402
    sub = db_session.query(Subscription).filter(Subscription.store_id == s1_id).one()
    sub.trial_ends_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    blocked_resp = client.post(
        "/api/v1/datasets/upload",
        headers=h1,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": (sales_file[0], sales_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "stock_file": (stock_file[0], stock_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert blocked_resp.status_code == 402

    # Unauthenticated calls must return 401 once session cookies are cleared
    client.cookies.clear()
    assert client.get("/api/v1/datasets").status_code == 401

    # A needs_fix upload on active store h2 must NOT replace store.active_upload_id
    before_store2 = client.get("/api/v1/store", headers=h2).json()
    mismatched_stock = _xlsx_bytes(
        ["Mã hàng", "ĐVT", "Có thể bán", "Ngày chốt tồn", "Chi nhánh"],
        [["OTHER_SKU", "Thùng", 5, "2026-10-21", "Chi nhánh Khác"]],
    )
    nf_resp = client.post(
        "/api/v1/datasets/upload",
        headers=h2,
        data={"pos_source": "sapo"},
        files={
            "sales_file": (sales_file[0], sales_file[1], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "stock_file": ("bad_stock.xlsx", mismatched_stock, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert nf_resp.status_code == 200
    assert nf_resp.json()["status"] == "needs_fix"
    after_store2 = client.get("/api/v1/store", headers=h2).json()
    assert after_store2["active_upload_id"] == before_store2["active_upload_id"]
    assert after_store2["is_demo_mode"] is False


def test_mapped_alias_collision_and_semicolon_csv_with_banner(
    client, db_session, auth_headers_factory, monkeypatch
):
    from api.models import AnalysisSnapshot
    from api.services import pos_adapters
    from api.services.pos_adapters import inspect_file_headers, normalize_pos_file

    # 1. Both unmapped alias-colliding columns ("Ngày in", "Mã sản phẩm", "Tồn kho") AND
    # preferred Sapo columns ("Ngày tạo đơn", "Mã SKU", "Có thể bán") appear in sheet order.
    colliding_sales = _xlsx_bytes(
        [
            "Ngày in",
            "Mã sản phẩm",
            "Ngày tạo đơn",
            "Mã đơn hàng",
            "Mã SKU",
            "Tên sản phẩm",
            "Đơn vị",
            "SL bán",
            "Thành tiền sau CK",
            "Ghi chú",
        ],
        [
            ["2099-01-01", "WRONG_PARENT", "2026-10-05", "SO1", "SKU_REAL_01", "Cà phê lon", "Lon", 10, 150000, "ok"],
            ["2099-01-01", "WRONG_PARENT", "2026-10-18", "SO2", "SKU_REAL_01", "Cà phê lon", "Lon", 12, 180000, "ok"],
        ],
    )
    colliding_stock = _xlsx_bytes(
        ["Mã sản phẩm", "Tồn kho", "Mã SKU", "Đơn vị", "Có thể bán", "Ngày chốt tồn", "Chi nhánh"],
        [["WRONG_PARENT", 999, "SKU_REAL_01", "Lon", 4, "2026-10-19", "Kho Q1"]],
    )

    _, norm_sales_bytes = normalize_pos_file("colliding_sales.xlsx", colliding_sales, "sales", pos_source="sapo")
    _, norm_stock_bytes = normalize_pos_file("colliding_stock.xlsx", colliding_stock, "stock", pos_source="sapo")

    wb_sales = openpyxl.load_workbook(io.BytesIO(norm_sales_bytes), data_only=True)
    sales_hdrs = [c.value for c in wb_sales.active[1]]
    wb_sales.close()
    assert sales_hdrs[:7] == ["Ngày bán", "Mã hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền"]
    assert "Ngày in" not in sales_hdrs
    assert "Mã sản phẩm" not in sales_hdrs
    # Milestone 1 strict PII allowlist: unmapped free-text/PII columns (including "Ghi chú") are stripped.
    assert "Ghi chú" not in sales_hdrs

    wb_stock = openpyxl.load_workbook(io.BytesIO(norm_stock_bytes), data_only=True)
    stock_hdrs = [c.value for c in wb_stock.active[1]]
    wb_stock.close()
    assert stock_hdrs[:4] == ["Mã hàng", "ĐVT", "Có thể bán", "Ngày chốt tồn"]
    assert "Mã sản phẩm" not in stock_hdrs
    assert "Tồn kho" not in stock_hdrs

    # 2. Semicolon-delimited CSV starting with a banner row that contains commas
    banner_semicolon_csv = (
        "Báo cáo bán hàng - Chi nhánh: Q1, TP.HCM\n"
        "Ngày xuất: 20/10/2026, 09:30\n"
        "Ngày tạo đơn;Mã đơn hàng;Mã SKU;Tên sản phẩm;Đơn vị;SL bán;Thành tiền sau CK\n"
        "2026-10-05;SO1;SKU_REAL_01;Cà phê lon;Lon;10;150000\n"
        "2026-10-18;SO2;SKU_REAL_01;Cà phê lon;Lon;12;180000\n"
    ).encode("utf-8-sig")

    seen_max_rows: list[int | None] = []
    orig_read_xlsx = pos_adapters._read_xlsx_rows

    def _spy_read_xlsx(safe_name: str, content: bytes, max_rows: int | None = None):
        seen_max_rows.append(max_rows)
        return orig_read_xlsx(safe_name, content, max_rows=max_rows)

    monkeypatch.setattr(pos_adapters, "_read_xlsx_rows", _spy_read_xlsx)
    ins_xlsx = inspect_file_headers("colliding_sales.xlsx", colliding_sales, "sales", pos_source="sapo")
    assert ins_xlsx.needs_mapping is False
    assert seen_max_rows == [15]
    monkeypatch.undo()

    ins_csv = inspect_file_headers("banner_sapo.csv", banner_semicolon_csv, "sales", pos_source="sapo")
    assert ins_csv.needs_mapping is False
    assert ins_csv.columns == [
        "Ngày tạo đơn",
        "Mã đơn hàng",
        "Mã SKU",
        "Tên sản phẩm",
        "Đơn vị",
        "SL bán",
        "Thành tiền sau CK",
    ]

    headers = auth_headers_factory("0917777777", "Tiệm Fix Round 1")
    up_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "Kho Q1"},
        files={
            "sales_file": ("banner_sapo.csv", banner_semicolon_csv, "text/csv"),
            "stock_file": (
                "colliding_stock.xlsx",
                colliding_stock,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert up_resp.status_code == 200, up_resp.text
    up_body = up_resp.json()
    assert up_body["status"] == "ready"

    snap = db_session.query(AnalysisSnapshot).filter(AnalysisSnapshot.upload_id == up_body["id"]).one()
    assert snap.stock_and_terms_json["ready_skus"] == ["SKU_REAL_01"]
    assert snap.stock_and_terms_json["stock_values"] == {"SKU_REAL_01": 4.0}
    assert up_body["inventory_confirmed"] is True

    # 3. Also verify colliding sales xlsx through /upload picks 2026-10-18 and SKU_REAL_01 (not 2099-01-01 / WRONG_PARENT)
    up2 = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "branch": "Kho Q1"},
        files={
            "sales_file": (
                "colliding_sales.xlsx",
                colliding_sales,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
            "stock_file": (
                "colliding_stock.xlsx",
                colliding_stock,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert up2.status_code == 200, up2.text
    assert up2.json()["inventory_confirmed"] is True
    snap2 = db_session.query(AnalysisSnapshot).filter(AnalysisSnapshot.upload_id == up2.json()["id"]).one()
    assert snap2.stock_and_terms_json["ready_skus"] == ["SKU_REAL_01"]
    assert snap2.stock_and_terms_json["stock_values"] == {"SKU_REAL_01": 4.0}

    # 4. Verify reversed supplied mapping cleanly overwrites prior canonical saved mapping without mixed keys
    reversed_override = {"sales": {"Ngày tạo đơn": "Ngày bán"}}
    up3 = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={
            "pos_source": "sapo",
            "branch": "Kho Q1",
            "column_mappings_json": json.dumps(reversed_override, ensure_ascii=False),
        },
        files={
            "sales_file": (
                "colliding_sales.xlsx",
                colliding_sales,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
            "stock_file": (
                "colliding_stock.xlsx",
                colliding_stock,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ),
        },
    )
    assert up3.status_code == 200, up3.text
    saved_sales_map = client.get("/api/v1/store", headers=headers).json()["column_mappings_json"]["sales"]
    assert saved_sales_map == {"Ngày bán": "Ngày tạo đơn"}
