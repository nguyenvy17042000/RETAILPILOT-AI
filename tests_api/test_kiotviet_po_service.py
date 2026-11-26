"""Standalone unit tests for pure KiotViet Purchase Order Excel/ZIP exporter & Draft PO push service."""
from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from typing import Any

import openpyxl
import pytest


class _FakeHttpResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return False


def _make_http_error(
    url: str,
    code: int,
    *,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> urllib.error.HTTPError:
    raw = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    return urllib.error.HTTPError(
        url=url,
        code=code,
        msg=f"HTTP {code}",
        hdrs=headers or {},  # type: ignore[arg-type]
        fp=io.BytesIO(raw),
    )


def test_constants_and_exception_hierarchy() -> None:
    from api.services.kiotviet_po_service import (
        KIOTVIET_IMPORT_HEADERS,
        KIOTVIET_IMPORT_SHEET_NAME,
        KiotVietPoUpstreamError,
        KiotVietPoValidationError,
    )

    assert KIOTVIET_IMPORT_SHEET_NAME == "MauNhapHang"
    assert KIOTVIET_IMPORT_HEADERS == [
        "Mã hàng",
        "Tên hàng",
        "ĐVT",
        "Số lượng",
        "Đơn giá",
        "Giảm giá",
    ]

    val_err = KiotVietPoValidationError(
        "Thiếu nhà cung cấp",
        available_suppliers=[{"id": 1, "name": "NCC A"}],
        missing_skus=["SP001"],
    )
    assert isinstance(val_err, ValueError)
    assert str(val_err) == "Thiếu nhà cung cấp"
    assert val_err.available_suppliers == [{"id": 1, "name": "NCC A"}]
    assert val_err.missing_skus == ["SP001"]

    default_val_err = KiotVietPoValidationError("Lỗi cơ bản")
    assert default_val_err.available_suppliers is None
    assert default_val_err.missing_skus is None

    up_err = KiotVietPoUpstreamError("Lỗi kết nối KiotViet")
    assert isinstance(up_err, RuntimeError)
    assert str(up_err) == "Lỗi kết nối KiotViet"


def test_slugify_ascii_filename_strips_vietnamese_and_is_http_header_safe() -> None:
    from api.services.kiotviet_po_service import slugify_ascii_filename

    slug = slugify_ascii_filename("Đại lý Hồng Phúc / Q1")
    assert slug == "Dai_ly_Hong_Phuc_Q1"
    assert slug.isascii()
    assert "/" not in slug
    assert " " not in slug
    assert re.fullmatch(r"[A-Za-z0-9_-]+", slug)

    # Lowercase and uppercase đ/Đ
    assert slugify_ascii_filename("Đồ uống đường phèn") == "Do_uong_duong_phen"

    # Unsafe HTTP header characters (quotes, CRLF, backslashes, semicolons)
    unsafe = slugify_ascii_filename('  "NCC" \\;\r\nTên hàng đặc biệt?  ')
    assert unsafe.isascii()
    assert re.fullmatch(r"[A-Za-z0-9_-]+", unsafe)
    assert unsafe == "NCC_Ten_hang_dac_biet"

    # Fallback when nothing usable remains
    assert slugify_ascii_filename("") == "nha_cung_cap"
    assert slugify_ascii_filename("   /// ***   ") == "nha_cung_cap"

    # Enforces max_len and trims trailing underscore
    long_text = "Công ty TNHH Thực Phẩm Và Đồ Uống Hoàng Gia Miền Nam Việt Nam"
    capped = slugify_ascii_filename(long_text, max_len=24)
    assert len(capped) <= 24
    assert not capped.startswith("_")
    assert not capped.endswith("_")
    assert capped.isascii()

    # Full Vietnamese alphabet diacritics folding (lowercase & uppercase)
    vi_all = "ăâđêôơưĂÂĐÊÔƠƯáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ"
    folded_all = slugify_ascii_filename(vi_all, max_len=100)
    assert folded_all.isascii()
    assert re.fullmatch(r"[A-Za-z]+", folded_all)
    assert len(folded_all) == len(vi_all)


def test_build_kiotviet_import_excel_bytes_exact_format_and_skips_zero_qty() -> None:
    from api.services.kiotviet_po_service import (
        KIOTVIET_IMPORT_HEADERS,
        KIOTVIET_IMPORT_SHEET_NAME,
        KiotVietPoValidationError,
        build_kiotviet_import_excel_bytes,
    )

    items = [
        {
            "sku": " KV-MI01 ",
            "product_name": "Mì Hảo Hảo thùng 30 gói",
            "unit": "Thùng",
            "order_qty": 12,
            "purchase_unit_cost": 96000.4,
        },
        {
            "sku": "KV-ZERO",
            "product_name": "Hàng không nhập",
            "unit": "Chai",
            "order_qty": 0,
            "purchase_unit_cost": 45000,
        },
        {
            "sku": "KV-NEG",
            "product_name": "Hàng âm",
            "unit": "Chai",
            "order_qty": -2,
            "purchase_unit_cost": 45000,
        },
        {
            "sku": "KV-SU01",
            "product_name": "",
            "unit": "",
            "order_qty": 5,
            "purchase_unit_cost": 26500.6,
        },
    ]

    xlsx_bytes = build_kiotviet_import_excel_bytes(items)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    try:
        ws = wb.active
        assert ws.title == KIOTVIET_IMPORT_SHEET_NAME
        assert ws.freeze_panes == "A2"

        rows = list(ws.iter_rows(values_only=True))
        assert rows[0] == tuple(KIOTVIET_IMPORT_HEADERS)
        assert len(rows) == 3

        assert rows[1] == ("KV-MI01", "Mì Hảo Hảo thùng 30 gói", "Thùng", 12, 96000, 0)
        assert rows[2] == ("KV-SU01", "KV-SU01", "Cái", 5, 26501, 0)
        # Verify Discount (Giảm giá) is strictly 0 on every exported row
        assert all(r[5] == 0 for r in rows[1:])

        # Header styling: bold white text on #0F766E fill + readable column widths
        for col_idx in range(1, 7):
            cell = ws.cell(row=1, column=col_idx)
            assert cell.font.bold is True
            assert (cell.font.color.rgb or "").upper().endswith("FFFFFF")
            assert cell.fill.fill_type == "solid"
            assert (cell.fill.start_color.rgb or "").upper().endswith("0F766E")
        for col_letter in ("A", "B", "C", "D", "E", "F"):
            assert (ws.column_dimensions[col_letter].width or 0) >= 12
    finally:
        wb.close()

    with pytest.raises(KiotVietPoValidationError):
        build_kiotviet_import_excel_bytes([])

    with pytest.raises(KiotVietPoValidationError):
        build_kiotviet_import_excel_bytes(
            [{"sku": "KV-ZERO", "product_name": "Zero", "unit": "Cái", "order_qty": 0, "purchase_unit_cost": 1000}]
        )


def test_build_kiotviet_import_zip_bytes_multi_supplier_and_duplicate_slugs() -> None:
    from api.services.kiotviet_po_service import (
        KIOTVIET_IMPORT_HEADERS,
        KIOTVIET_IMPORT_SHEET_NAME,
        KiotVietPoValidationError,
        build_kiotviet_import_zip_bytes,
    )

    supplier_groups = [
        {
            "supplier": "Công ty Hoàng Gia",
            "items": [
                {
                    "sku": "KV-SU01",
                    "product_name": "Sữa tươi Vinamilk",
                    "unit": "Lốc",
                    "order_qty": 10,
                    "purchase_unit_cost": 26500,
                }
            ],
        },
        {
            "supplier": "Đại lý Hồng Phúc",
            "items": [
                {
                    "sku": "KV-DA01",
                    "product_name": "Dầu ăn Neptune",
                    "unit": "Chai",
                    "order_qty": 6,
                    "purchase_unit_cost": 48000,
                }
            ],
        },
        {
            # Collides with slug "Dai_ly_Hong_Phuc"
            "supplier": "Đại lý Hồng Phúc /",
            "items": [
                {
                    "sku": "KV-NM01",
                    "product_name": "Nước mắm Nam Ngư",
                    "unit": "Chai",
                    "order_qty": 8,
                    "purchase_unit_cost": 24000,
                }
            ],
        },
        {
            # Third collision -> _3
            "supplier": "Dai ly Hong Phuc",
            "items": [
                {
                    "sku": "KV-OG01",
                    "product_name": "Bột giặt Omo",
                    "unit": "Túi",
                    "order_qty": 4,
                    "purchase_unit_cost": 39000,
                }
            ],
        },
        {
            # Zero positive-qty items -> must be skipped
            "supplier": "NCC Rỗng",
            "items": [
                {
                    "sku": "KV-EMPTY",
                    "product_name": "Không nhập",
                    "unit": "Cái",
                    "order_qty": 0,
                    "purchase_unit_cost": 10000,
                }
            ],
        },
    ]

    zip_bytes = build_kiotviet_import_zip_bytes(order_id=7, supplier_groups=supplier_groups)
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = zf.namelist()
        assert names == [
            "nhap_hang_kiotviet_PO-00007_Cong_ty_Hoang_Gia.xlsx",
            "nhap_hang_kiotviet_PO-00007_Dai_ly_Hong_Phuc.xlsx",
            "nhap_hang_kiotviet_PO-00007_Dai_ly_Hong_Phuc_2.xlsx",
            "nhap_hang_kiotviet_PO-00007_Dai_ly_Hong_Phuc_3.xlsx",
        ]
        for info in zf.infolist():
            assert info.compress_type == zipfile.ZIP_DEFLATED

        wb1 = openpyxl.load_workbook(io.BytesIO(zf.read(names[0])))
        try:
            ws1 = wb1.active
            assert ws1.title == KIOTVIET_IMPORT_SHEET_NAME
            rows1 = list(ws1.iter_rows(values_only=True))
            assert rows1[0] == tuple(KIOTVIET_IMPORT_HEADERS)
            assert rows1[1:] == [("KV-SU01", "Sữa tươi Vinamilk", "Lốc", 10, 26500, 0)]
        finally:
            wb1.close()

        wb3 = openpyxl.load_workbook(io.BytesIO(zf.read(names[2])))
        try:
            rows3 = list(wb3.active.iter_rows(values_only=True))
            assert rows3[1:] == [("KV-NM01", "Nước mắm Nam Ngư", "Chai", 8, 24000, 0)]
        finally:
            wb3.close()

    with pytest.raises(KiotVietPoValidationError):
        build_kiotviet_import_zip_bytes(
            order_id=9,
            supplier_groups=[
                {"supplier": "NCC Trống", "items": [{"sku": "A", "order_qty": 0, "purchase_unit_cost": 1000}]}
            ],
        )


def test_resolve_kiotviet_supplier_matching_explicit_and_default_rejection() -> None:
    from api.services.kiotviet_po_service import (
        KiotVietPoValidationError,
        resolve_kiotviet_supplier,
    )

    available = [
        {"id": 566371, "code": "NCC0002", "name": "Công ty Hoàng Gia"},
        {"id": 566372, "code": "NCC0003", "name": "Đại lý Hồng Phúc"},
        {"id": 999999, "code": "NCC9999", "name": "Nhà cung cấp chung"},
    ]

    # Folded Vietnamese case-insensitive name match (including Đ -> d)
    matched_name = resolve_kiotviet_supplier("  dai ly HONG phuc ", available)
    assert matched_name["id"] == 566372

    matched_accented = resolve_kiotviet_supplier("CÔNG TY HOÀNG GIA", available)
    assert matched_accented["id"] == 566371

    # Supplier code match (case-insensitive)
    matched_code = resolve_kiotviet_supplier("ncc0002", available)
    assert matched_code["id"] == 566371

    # Explicit supplier_id takes precedence even when supplier_name is "Nhà cung cấp chung"
    matched_explicit = resolve_kiotviet_supplier(
        "Nhà cung cấp chung",
        available,
        explicit_supplier_id=566371,
    )
    assert matched_explicit["id"] == 566371

    # Explicit supplier_id not found -> raises with available_suppliers
    with pytest.raises(KiotVietPoValidationError) as exc_bad_id:
        resolve_kiotviet_supplier("Công ty Hoàng Gia", available, explicit_supplier_id=123456)
    assert exc_bad_id.value.available_suppliers == available

    # "Nhà cung cấp chung" MUST NEVER auto-match even if an entry has that name
    with pytest.raises(KiotVietPoValidationError) as exc_default:
        resolve_kiotviet_supplier("Nhà cung cấp chung", available)
    assert (
        str(exc_default.value)
        == "Vui lòng chọn nhà cung cấp KiotViet tương ứng trước khi đẩy phiếu tạm."
    )
    assert exc_default.value.available_suppliers == available

    # Unknown supplier -> raises with available_suppliers
    with pytest.raises(KiotVietPoValidationError) as exc_unknown:
        resolve_kiotviet_supplier("NPP Không Tồn Tại", available)
    assert (
        str(exc_unknown.value)
        == "Vui lòng chọn nhà cung cấp KiotViet tương ứng trước khi đẩy phiếu tạm."
    )
    assert exc_unknown.value.available_suppliers == available


def test_push_supplier_draft_po_happy_path_and_429_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services.kiotviet_po_service import push_supplier_draft_po_to_kiotviet

    calls: list[dict[str, Any]] = []
    sleeps: list[float] = []
    post_attempt = {"count": 0}

    def fake_urlopen(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        url = req.full_url
        method = req.get_method()
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        headers = {k.lower(): v for k, v in req.header_items()}
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        calls.append({"method": method, "path": parsed.path, "query": query, "headers": headers, "body": body})

        if method == "GET" and parsed.path == "/products":
            assert query.get("isActive") == ["true"]
            assert headers.get("authorization") == "Bearer secret-token-123"
            assert headers.get("retailer") == "taphoanguyennguyen"
            return _FakeHttpResponse(
                {
                    "total": 2,
                    "data": [
                        {"id": 1001, "code": "KV-MI01", "name": "Mì Hảo Hảo", "isActive": True},
                        {"id": 1002, "code": "KV-SU01", "name": "Sữa tươi Vinamilk", "isActive": True},
                    ],
                }
            )

        if method == "POST" and parsed.path == "/purchaseorders":
            post_attempt["count"] += 1
            if post_attempt["count"] == 1:
                raise _make_http_error(url, 429, headers={"Retry-After": "0.25"})
            if post_attempt["count"] == 2:
                raise _make_http_error(url, 503)
            return _FakeHttpResponse({"id": 13047099, "code": "PN000051", "status": 1})

        raise AssertionError(f"Unexpected request: {method} {url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    result = push_supplier_draft_po_to_kiotviet(
        token="secret-token-123",
        retailer="taphoanguyennguyen",
        branch_id=181055,
        supplier={"id": 566371, "code": "NCC0002", "name": "Công ty Hoàng Gia"},
        order_id=12,
        horizon_days=7,
        items=[
            {
                "sku": "KV-MI01",
                "product_name": "Mì Hảo Hảo thùng 30 gói",
                "unit": "Thùng",
                "order_qty": 10,
                "purchase_unit_cost": 96000,
            },
            {
                "sku": "KV-SKIP",
                "product_name": "Hàng bỏ qua",
                "unit": "Cái",
                "order_qty": 0,
                "purchase_unit_cost": 10000,
            },
            {
                "sku": "KV-SU01",
                "product_name": "Sữa tươi Vinamilk 180ml",
                "unit": "Lốc",
                "order_qty": 5,
                "purchase_unit_cost": 26500,
            },
        ],
        note="  Giao sáng thứ 2  ",
        sleep_fn=sleeps.append,
    )

    assert post_attempt["count"] == 3
    assert len(sleeps) == 2
    assert sleeps[0] == pytest.approx(0.25)

    post_calls = [c for c in calls if c["method"] == "POST"]
    assert len(post_calls) == 3
    last_post = post_calls[-1]
    assert last_post["headers"]["authorization"] == "Bearer secret-token-123"
    assert last_post["headers"]["retailer"] == "taphoanguyennguyen"
    assert last_post["headers"]["content-type"] == "application/json"
    assert last_post["body"] == {
        "branchId": 181055,
        "supplierId": 566371,
        "isDraft": True,
        "discount": 0,
        "description": "Tạo từ RetailPilot AI (PO-00012 · khung 7 ngày) · Giao sáng thứ 2",
        "purchaseOrderDetails": [
            {
                "productId": 1001,
                "productCode": "KV-MI01",
                "productName": "Mì Hảo Hảo thùng 30 gói",
                "quantity": 10,
                "price": 96000,
                "discount": 0,
            },
            {
                "productId": 1002,
                "productCode": "KV-SU01",
                "productName": "Sữa tươi Vinamilk 180ml",
                "quantity": 5,
                "price": 26500,
                "discount": 0,
            },
        ],
    }

    assert result == {
        "po_id": 13047099,
        "po_code": "PN000051",
        "supplier_id": 566371,
        "supplier_name": "Công ty Hoàng Gia",
        "branch_id": 181055,
        "item_count": 2,
        "total_vnd": 1092500.0,
        "status": "draft",
    }


def test_push_supplier_draft_po_fallback_code_and_no_note(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services.kiotviet_po_service import push_supplier_draft_po_to_kiotviet

    captured_body: dict[str, Any] = {}

    def fake_urlopen(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        if req.get_method() == "GET" and parsed.path == "/products":
            return _FakeHttpResponse(
                {"total": 1, "data": [{"id": 501, "code": "SP01", "name": "Nước suối", "isActive": True}]}
            )
        if req.get_method() == "POST" and parsed.path == "/purchaseorders":
            captured_body.update(json.loads(req.data.decode("utf-8")))
            return _FakeHttpResponse({"id": 777888})
        raise AssertionError(f"Unexpected request: {req.get_method()} {req.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    res = push_supplier_draft_po_to_kiotviet(
        token="tok",
        retailer="shopdemo",
        branch_id=10,
        supplier={"id": 20, "name": "NCC Demo"},
        order_id=3,
        horizon_days=14,
        items=[{"sku": "SP01", "product_name": "Nước suối", "order_qty": 4, "purchase_unit_cost": 5500}],
        note="   ",
        sleep_fn=lambda _s: None,
    )

    assert captured_body["description"] == "Tạo từ RetailPilot AI (PO-00003 · khung 14 ngày)"
    assert res["po_id"] == 777888
    assert res["po_code"] == "PN-777888"
    assert res["total_vnd"] == 22000.0
    assert res["status"] == "draft"


def test_push_supplier_draft_po_rejects_missing_skus_without_posting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.services.kiotviet_po_service import (
        KiotVietPoValidationError,
        push_supplier_draft_po_to_kiotviet,
    )

    post_called = False

    def fake_urlopen(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        nonlocal post_called
        parsed = urllib.parse.urlparse(req.full_url)
        if req.get_method() == "GET" and parsed.path == "/products":
            return _FakeHttpResponse(
                {
                    "total": 2,
                    "data": [
                        {"id": 1001, "code": "KV-MI01", "name": "Mì Hảo Hảo", "isActive": True},
                        {"id": 1003, "code": "KV-INACTIVE", "name": "Hàng ngưng bán", "isActive": False},
                    ],
                }
            )
        if req.get_method() == "POST":
            post_called = True
        raise AssertionError("POST /purchaseorders must never be called when SKUs are missing")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(KiotVietPoValidationError) as exc_info:
        push_supplier_draft_po_to_kiotviet(
            token="tok",
            retailer="taphoa",
            branch_id=181055,
            supplier={"id": 566371, "name": "Công ty Hoàng Gia"},
            order_id=1,
            horizon_days=7,
            items=[
                {"sku": "KV-MI01", "product_name": "Mì", "order_qty": 5, "purchase_unit_cost": 96000},
                {"sku": "KV-MISSING-1", "product_name": "Mới 1", "order_qty": 3, "purchase_unit_cost": 15000},
                {"sku": "KV-INACTIVE", "product_name": "Ngưng bán", "order_qty": 2, "purchase_unit_cost": 12000},
            ],
            sleep_fn=lambda _s: None,
        )

    assert post_called is False
    assert exc_info.value.missing_skus == ["KV-MISSING-1", "KV-INACTIVE"]
    assert str(exc_info.value) == "Các mã hàng chưa tồn tại trên KiotViet: KV-MISSING-1, KV-INACTIVE."


def test_push_supplier_draft_po_rejects_empty_items_without_http_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.services.kiotviet_po_service import (
        KiotVietPoValidationError,
        push_supplier_draft_po_to_kiotviet,
    )

    def fail_if_called(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("HTTP must not be called when there are no positive-qty items")

    monkeypatch.setattr(urllib.request, "urlopen", fail_if_called)

    with pytest.raises(KiotVietPoValidationError):
        push_supplier_draft_po_to_kiotviet(
            token="tok",
            retailer="taphoa",
            branch_id=181055,
            supplier={"id": 566371, "name": "Công ty Hoàng Gia"},
            order_id=1,
            horizon_days=7,
            items=[{"sku": "KV-MI01", "product_name": "Mì", "order_qty": 0, "purchase_unit_cost": 96000}],
            sleep_fn=lambda _s: None,
        )


def test_push_supplier_draft_po_upstream_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services.kiotviet_po_service import (
        KiotVietPoUpstreamError,
        push_supplier_draft_po_to_kiotviet,
    )

    # Case 1: 400 Bad Request -> no retry, raises KiotVietPoUpstreamError without leaking token
    attempts_400 = {"count": 0}

    def fake_urlopen_400(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        if req.get_method() == "GET" and parsed.path == "/products":
            return _FakeHttpResponse({"total": 1, "data": [{"id": 1001, "code": "KV-MI01", "isActive": True}]})
        attempts_400["count"] += 1
        raise _make_http_error(
            req.full_url,
            400,
            body={"responseStatus": {"message": "Chi nhánh không hợp lệ"}},
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_400)

    with pytest.raises(KiotVietPoUpstreamError) as exc_400:
        push_supplier_draft_po_to_kiotviet(
            token="top-secret-bearer-token",
            retailer="taphoa",
            branch_id=999,
            supplier={"id": 566371, "name": "Công ty Hoàng Gia"},
            order_id=1,
            horizon_days=7,
            items=[{"sku": "KV-MI01", "product_name": "Mì", "order_qty": 2, "purchase_unit_cost": 96000}],
            sleep_fn=lambda _s: None,
        )
    assert attempts_400["count"] == 1
    assert "top-secret-bearer-token" not in str(exc_400.value)
    assert "Chi nhánh không hợp lệ" in str(exc_400.value)

    # Case 2: Exhausted 503 retries (3 total attempts) -> raises KiotVietPoUpstreamError
    attempts_503 = {"count": 0}
    sleeps_503: list[float] = []

    def fake_urlopen_503(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        if req.get_method() == "GET" and parsed.path == "/products":
            return _FakeHttpResponse({"total": 1, "data": [{"id": 1001, "code": "KV-MI01", "isActive": True}]})
        attempts_503["count"] += 1
        raise _make_http_error(req.full_url, 503)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_503)

    with pytest.raises(KiotVietPoUpstreamError):
        push_supplier_draft_po_to_kiotviet(
            token="top-secret-bearer-token",
            retailer="taphoa",
            branch_id=181055,
            supplier={"id": 566371, "name": "Công ty Hoàng Gia"},
            order_id=1,
            horizon_days=7,
            items=[{"sku": "KV-MI01", "product_name": "Mì", "order_qty": 2, "purchase_unit_cost": 96000}],
            sleep_fn=sleeps_503.append,
        )
    assert attempts_503["count"] == 3
    assert len(sleeps_503) == 2

    # Case 3: Network failure while fetching /products -> KiotVietPoUpstreamError
    def fake_urlopen_net_err(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_net_err)
    with pytest.raises(KiotVietPoUpstreamError) as exc_net:
        push_supplier_draft_po_to_kiotviet(
            token="top-secret-bearer-token",
            retailer="taphoa",
            branch_id=181055,
            supplier={"id": 566371, "name": "Công ty Hoàng Gia"},
            order_id=1,
            horizon_days=7,
            items=[{"sku": "KV-MI01", "product_name": "Mì", "order_qty": 2, "purchase_unit_cost": 96000}],
            sleep_fn=lambda _s: None,
        )
    assert "top-secret-bearer-token" not in str(exc_net.value)

    # Case 4: Malformed POST /purchaseorders response missing 'id' -> KiotVietPoUpstreamError
    def fake_urlopen_bad_resp(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        if req.get_method() == "GET" and parsed.path == "/products":
            return _FakeHttpResponse({"total": 1, "data": [{"id": 1001, "code": "KV-MI01", "isActive": True}]})
        return _FakeHttpResponse({"status": 1})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_bad_resp)
    with pytest.raises(KiotVietPoUpstreamError):
        push_supplier_draft_po_to_kiotviet(
            token="top-secret-bearer-token",
            retailer="taphoa",
            branch_id=181055,
            supplier={"id": 566371, "name": "Công ty Hoàng Gia"},
            order_id=1,
            horizon_days=7,
            items=[{"sku": "KV-MI01", "product_name": "Mì", "order_qty": 2, "purchase_unit_cost": 96000}],
            sleep_fn=lambda _s: None,
        )
