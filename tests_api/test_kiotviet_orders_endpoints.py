"""Tests for KiotViet Excel/ZIP export and 1-click Draft PO push endpoints on /api/v1/orders."""
from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any

import openpyxl
import pytest
from sqlalchemy.orm.attributes import flag_modified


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
) -> urllib.error.HTTPError:
    raw = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
    return urllib.error.HTTPError(
        url=url,
        code=code,
        msg=f"HTTP {code}",
        hdrs={},  # type: ignore[arg-type]
        fp=io.BytesIO(raw),
    )


def _create_staff_headers(app: Any, db_session: Any, store_id: int, identifier: str) -> dict[str, str]:
    from api.auth import create_access_token, hash_password
    from api.models import User, utcnow

    staff_user = User(
        identifier=identifier,
        password_hash=hash_password("StaffPass123!"),
        full_name="Nhân viên Kho",
        role="staff",
        store_id=store_id,
        is_active=True,
        created_at=utcnow(),
    )
    db_session.add(staff_user)
    db_session.commit()
    db_session.refresh(staff_user)
    token = create_access_token(
        staff_user.id,
        settings=app.state.settings,
        store_id=store_id,
    )
    return {"Authorization": f"Bearer {token}"}


def _attach_live_kiotviet_connection(
    app: Any,
    db_session: Any,
    store_id: int,
    *,
    use_test_mode: bool = False,
    branch_id: int | None = 181055,
    branch_name: str = "Chi nhánh trung tâm",
    suppliers_cache: list[dict[str, Any]] | None = None,
    branches_cache: list[dict[str, Any]] | None = None,
    client_id: str = "kv-client-id-live",
    client_secret: str = "kv-super-secret-xyz",
    retailer_name: str = "taphoanguyennguyen",
) -> Any:
    from api.models import PosConnection, utcnow
    from api.services.pos_sync_service import encrypt_credentials

    conn = db_session.query(PosConnection).filter(PosConnection.store_id == store_id).one_or_none()
    enc = encrypt_credentials(
        {"client_id": client_id, "client_secret": client_secret},
        app.state.settings,
    )
    if conn is None:
        conn = PosConnection(
            store_id=store_id,
            provider="kiotviet",
            retailer_name=retailer_name,
            encrypted_credentials=enc,
            use_test_mode=use_test_mode,
            auto_sync_enabled=True,
            sync_hour_vn=22,
            branch_id=branch_id,
            branch_name=branch_name,
            branches_cache_json=list(branches_cache or []),
            suppliers_cache_json=list(suppliers_cache or []),
            updated_at=utcnow(),
        )
        db_session.add(conn)
    else:
        conn.provider = "kiotviet"
        conn.retailer_name = retailer_name
        conn.encrypted_credentials = enc
        conn.use_test_mode = use_test_mode
        conn.branch_id = branch_id
        conn.branch_name = branch_name
        conn.branches_cache_json = list(branches_cache or [])
        conn.suppliers_cache_json = list(suppliers_cache or [])
        conn.updated_at = utcnow()
        flag_modified(conn, "branches_cache_json")
        flag_modified(conn, "suppliers_cache_json")
        db_session.add(conn)
    db_session.commit()
    db_session.refresh(conn)
    return conn


def test_kiotviet_excel_single_supplier_and_multi_supplier_zip_export_and_staff_access(
    app, client, db_session, uploaded_store_headers_factory
) -> None:
    from api.models import PurchaseOrder

    owner_headers = uploaded_store_headers_factory("kv_export_owner@example.com", "Tiệm Xuất KiotViet")
    other_headers = uploaded_store_headers_factory("kv_export_other@example.com", "Tiệm Khác")
    store_id = client.get("/api/v1/store", headers=owner_headers).json()["id"]
    staff_headers = _create_staff_headers(app, db_session, store_id, "kv_export_staff@example.com")

    # Confirm a 2-supplier order including Vietnamese diacritics and slash in supplier name
    create_resp = client.post(
        "/api/v1/orders",
        headers=owner_headers,
        json={
            "horizon_days": 7,
            "preset_mode": "balanced",
            "include_skus": ["TH-MI01", "TH-SU01"],
            "supplier_overrides": {
                "TH-MI01": "Đại lý Hồng Phúc / Q1",
                "TH-SU01": "Công ty Hoàng Gia",
            },
            "manual_overrides": {"TH-MI01": 10, "TH-SU01": 12},
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    order = create_resp.json()
    order_id = order["id"]
    assert order["kiotviet_po_sync"] == {}
    assert len(order["supplier_groups"]) == 2

    # List & get also serialize kiotviet_po_sync
    assert client.get(f"/api/v1/orders/{order_id}", headers=owner_headers).json()["kiotviet_po_sync"] == {}
    assert client.get("/api/v1/orders", headers=owner_headers).json()[0]["kiotviet_po_sync"] == {}

    # 1. Single-supplier .xlsx download by STAFF with Vietnamese/slash supplier name
    single_resp = client.get(
        f"/api/v1/orders/{order_id}/export/kiotviet-excel",
        params={"supplier": "Đại lý Hồng Phúc / Q1"},
        headers=staff_headers,
    )
    assert single_resp.status_code == 200, single_resp.text
    assert (
        single_resp.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    cd = single_resp.headers["content-disposition"]
    assert cd.isascii()
    match = re.search(r'filename="([^"]+)"', cd)
    assert match is not None, cd
    filename = match.group(1)
    assert filename == f"nhap_hang_kiotviet_PO-{order_id:05d}_Dai_ly_Hong_Phuc_Q1.xlsx"
    assert "/" not in filename

    wb = openpyxl.load_workbook(io.BytesIO(single_resp.content))
    try:
        assert wb.active.title == "MauNhapHang"
        rows = list(wb.active.iter_rows(values_only=True))
        assert rows[0] == ("Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Giảm giá")
        assert len(rows) == 2
        assert rows[1][0] == "TH-MI01"
        assert rows[1][3] == 10
        assert all(r[5] == 0 for r in rows[1:])
    finally:
        wb.close()

    # Case-insensitive fallback match on supplier query param
    ci_resp = client.get(
        f"/api/v1/orders/{order_id}/export/kiotviet-excel",
        params={"supplier": "đại lý hồng phúc / q1"},
        headers=staff_headers,
    )
    assert ci_resp.status_code == 200, ci_resp.text

    # Unknown supplier -> 404
    missing_sup_resp = client.get(
        f"/api/v1/orders/{order_id}/export/kiotviet-excel",
        params={"supplier": "NCC Không Tồn Tại"},
        headers=staff_headers,
    )
    assert missing_sup_resp.status_code == 404
    assert "Không tìm thấy nhóm nhà cung cấp" in missing_sup_resp.json()["detail"]

    # 2. Multi-supplier unfiltered export by STAFF -> .zip with 2 .xlsx files
    zip_resp = client.get(
        f"/api/v1/orders/{order_id}/export/kiotviet-excel",
        headers=staff_headers,
    )
    assert zip_resp.status_code == 200, zip_resp.text
    assert zip_resp.headers["content-type"] == "application/zip"
    zip_cd = zip_resp.headers["content-disposition"]
    assert zip_cd.isascii()
    assert f'filename="nhap_hang_kiotviet_PO-{order_id:05d}_theo_NCC.zip"' in zip_cd

    with zipfile.ZipFile(io.BytesIO(zip_resp.content), "r") as zf:
        names = zf.namelist()
        assert len(names) == 2
        assert all(n.endswith(".xlsx") and n.isascii() for n in names)
        skus_per_file: list[list[str]] = []
        for entry_name in names:
            entry_wb = openpyxl.load_workbook(io.BytesIO(zf.read(entry_name)))
            try:
                ws = entry_wb.active
                assert ws.title == "MauNhapHang"
                entry_rows = list(ws.iter_rows(values_only=True))
                assert entry_rows[0] == ("Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Giảm giá")
                assert len(entry_rows) == 2
                assert all(r[5] == 0 for r in entry_rows[1:])
                skus_per_file.append([str(r[0]) for r in entry_rows[1:]])
            finally:
                entry_wb.close()
        assert sorted(skus_per_file) == [["TH-MI01"], ["TH-SU01"]]

    # 3. Single-supplier order unfiltered export -> returns single .xlsx (NOT .zip)
    one_sup_resp = client.post(
        "/api/v1/orders",
        headers=owner_headers,
        json={
            "horizon_days": 7,
            "preset_mode": "balanced",
            "include_skus": ["TH-MI01"],
            "supplier_overrides": {"TH-MI01": "Công ty Hoàng Gia"},
            "manual_overrides": {"TH-MI01": 5},
        },
    )
    assert one_sup_resp.status_code == 201, one_sup_resp.text
    one_sup_id = one_sup_resp.json()["id"]
    unfiltered_single = client.get(
        f"/api/v1/orders/{one_sup_id}/export/kiotviet-excel",
        headers=staff_headers,
    )
    assert unfiltered_single.status_code == 200, unfiltered_single.text
    assert (
        unfiltered_single.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert (
        f'filename="nhap_hang_kiotviet_PO-{one_sup_id:05d}_Cong_ty_Hoang_Gia.xlsx"'
        in unfiltered_single.headers["content-disposition"]
    )

    # 4. Empty supplier groups -> 422
    one_sup_row = db_session.query(PurchaseOrder).filter(PurchaseOrder.id == one_sup_id).one()
    one_sup_row.supplier_groups_json = []
    flag_modified(one_sup_row, "supplier_groups_json")
    db_session.commit()
    empty_resp = client.get(
        f"/api/v1/orders/{one_sup_id}/export/kiotviet-excel",
        headers=owner_headers,
    )
    assert empty_resp.status_code == 422

    # 5. Cross-tenant isolation -> 404
    assert (
        client.get(
            f"/api/v1/orders/{order_id}/export/kiotviet-excel",
            headers=other_headers,
        ).status_code
        == 404
    )

    # 6. Legacy /export/excel endpoint remains untouched
    legacy_resp = client.get(f"/api/v1/orders/{order_id}/export/excel", headers=owner_headers)
    assert legacy_resp.status_code == 200, legacy_resp.text
    legacy_wb = openpyxl.load_workbook(io.BytesIO(legacy_resp.content))
    try:
        assert "Tong_hop_don_nhap" in legacy_wb.sheetnames
        assert "Chi_tiet_SKU" in legacy_wb.sheetnames
    finally:
        legacy_wb.close()


def test_push_kiotviet_draft_po_happy_path_idempotency_unmatched_supplier_and_repush_after_cancel(
    app, client, db_session, uploaded_store_headers_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.models import PosConnection, PurchaseOrder, Store, Subscription

    owner_headers = uploaded_store_headers_factory("kv_push_owner@example.com", "Tiệm Đẩy KiotViet")
    other_headers = uploaded_store_headers_factory("kv_push_other@example.com", "Tiệm Khác 2")
    store_id = client.get("/api/v1/store", headers=owner_headers).json()["id"]
    staff_headers = _create_staff_headers(app, db_session, store_id, "kv_push_staff@example.com")

    create_resp = client.post(
        "/api/v1/orders",
        headers=owner_headers,
        json={
            "horizon_days": 7,
            "preset_mode": "balanced",
            "include_skus": ["TH-MI01", "TH-SU01"],
            "supplier_overrides": {
                "TH-MI01": "Công ty Hoàng Gia",
                "TH-SU01": "Nhà cung cấp chung",
            },
            "manual_overrides": {"TH-MI01": 8, "TH-SU01": 6},
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    order_id = create_resp.json()["id"]

    # 1. Guard: No PosConnection -> 400
    no_conn = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert no_conn.status_code == 400
    assert "chưa kết nối" in no_conn.json()["detail"].lower()

    # 2. Guard: Test-mode PosConnection -> 400
    _attach_live_kiotviet_connection(app, db_session, store_id, use_test_mode=True)
    test_mode_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert test_mode_resp.status_code == 400

    # 3. Guard: Demo store even with live PosConnection -> 400
    _attach_live_kiotviet_connection(
        app,
        db_session,
        store_id,
        use_test_mode=False,
        branch_id=181055,
        branch_name="Chi nhánh trung tâm",
        suppliers_cache=[],  # leave empty initially so /suppliers fetch & caching is exercised
    )
    store_row = db_session.query(Store).filter(Store.id == store_id).one()
    store_row.is_demo_mode = True
    db_session.commit()
    demo_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert demo_resp.status_code == 400
    store_row.is_demo_mode = False
    db_session.commit()

    # 4. RBAC: Staff user -> 403
    staff_push = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=staff_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert staff_push.status_code == 403

    # 5. Cross-tenant -> 404
    _attach_live_kiotviet_connection(
        app,
        db_session,
        client.get("/api/v1/store", headers=other_headers).json()["id"],
        use_test_mode=False,
    )
    assert (
        client.post(
            f"/api/v1/orders/{order_id}/push-kiotviet",
            headers=other_headers,
            json={"supplier": "Công ty Hoàng Gia"},
        ).status_code
        == 404
    )

    # 6. Unknown supplier group -> 404 (no external HTTP calls)
    assert (
        client.post(
            f"/api/v1/orders/{order_id}/push-kiotviet",
            headers=owner_headers,
            json={"supplier": "NCC Không Tồn Tại"},
        ).status_code
        == 404
    )

    # Set up mocked KiotViet HTTP layer
    kv_calls: list[dict[str, Any]] = []
    po_responses = [
        {"id": 77001, "code": "PN000051", "status": 1},
        {"id": 77002, "code": "PN000052", "status": 1},
        {"id": 77005, "code": "PN000055", "status": 1},
    ]
    po_call_idx = {"i": 0}
    kv_suppliers = [
        {"id": 566371, "code": "NCC0002", "name": "Công ty Hoàng Gia"},
        {"id": 566372, "code": "NCC0003", "name": "Đại lý Hồng Phúc"},
    ]

    def fake_urlopen(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        method = req.get_method()
        body = None
        if req.data:
            raw_text = req.data.decode("utf-8")
            try:
                body = json.loads(raw_text)
            except Exception:
                body = raw_text
        kv_calls.append({"method": method, "path": parsed.path, "body": body})

        if parsed.path == "/connect/token":
            return _FakeHttpResponse({"access_token": "kv-live-token-abc"})
        if method == "GET" and parsed.path == "/suppliers":
            return _FakeHttpResponse({"total": len(kv_suppliers), "data": kv_suppliers})
        if method == "GET" and parsed.path == "/products":
            return _FakeHttpResponse(
                {
                    "total": 2,
                    "data": [
                        {"id": 1001, "code": "TH-MI01", "name": "Mì Hảo Hảo", "isActive": True},
                        {"id": 1002, "code": "TH-SU01", "name": "Sữa tươi Vinamilk", "isActive": True},
                    ],
                }
            )
        if method == "GET" and parsed.path == "/purchaseorders":
            return _FakeHttpResponse({"total": 0, "data": []})
        if method == "POST" and parsed.path == "/purchaseorders":
            idx = po_call_idx["i"]
            po_call_idx["i"] += 1
            return _FakeHttpResponse(po_responses[idx])
        raise AssertionError(f"Unexpected KiotViet request: {method} {req.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    # 7. Unmatched supplier ("Nhà cung cấp chung") without explicit kiotviet_supplier_id -> 422 + available_suppliers
    unmatched_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Nhà cung cấp chung"},
    )
    assert unmatched_resp.status_code == 422, unmatched_resp.text
    unmatched_body = unmatched_resp.json()
    assert isinstance(unmatched_body["detail"], str) and unmatched_body["detail"]
    assert unmatched_body["available_suppliers"] == kv_suppliers
    assert po_call_idx["i"] == 0

    # Verify /suppliers cache was persisted onto PosConnection
    db_session.expire_all()
    conn_after_fetch = db_session.query(PosConnection).filter(PosConnection.store_id == store_id).one()
    assert conn_after_fetch.suppliers_cache_json == kv_suppliers

    # Check incoming_stock before push
    inv_before = {
        row["sku"]: int(row["incoming_stock"])
        for row in client.get("/api/v1/inventory?horizon_days=7", headers=owner_headers).json()["items"]
    }
    mi_inc_before = inv_before["TH-MI01"]

    # 8. Happy Path: Push "Công ty Hoàng Gia" with trigger_sync_after=True
    push_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={
            "supplier": "Công ty Hoàng Gia",
            "note": "Giao sáng thứ 2",
            "trigger_sync_after": True,
        },
    )
    assert push_resp.status_code == 200, push_resp.text
    push_body = push_resp.json()
    assert push_body["ok"] is True
    assert push_body["synced_incoming"] is True
    assert "PN000051" in push_body["message"]
    assert "Công ty Hoàng Gia" in push_body["message"]

    pushed = push_body["pushed"]
    assert pushed["po_id"] == 77001
    assert pushed["po_code"] == "PN000051"
    assert pushed["supplier_id"] == 566371
    assert pushed["supplier_name"] == "Công ty Hoàng Gia"
    assert pushed["branch_id"] == 181055
    assert pushed["branch_name"] == "Chi nhánh trung tâm"
    assert pushed["item_count"] == 1
    assert pushed["status"] == "draft"
    assert pushed["pushed_at"] is not None
    assert pushed["completed_at"] is None
    assert pushed["previous_po_codes"] == []

    # Verify exact KiotViet Draft PO body sent upstream
    post_calls = [c for c in kv_calls if c["method"] == "POST" and c["path"] == "/purchaseorders"]
    assert len(post_calls) == 1
    sent_body = post_calls[0]["body"]
    assert sent_body["isDraft"] is True
    assert sent_body["branchId"] == 181055
    assert sent_body["supplierId"] == 566371
    assert sent_body["discount"] == 0
    assert "Giao sáng thứ 2" in sent_body["description"]
    assert len(sent_body["purchaseOrderDetails"]) == 1
    assert sent_body["purchaseOrderDetails"][0]["productId"] == 1001
    assert sent_body["purchaseOrderDetails"][0]["productCode"] == "TH-MI01"
    assert sent_body["purchaseOrderDetails"][0]["quantity"] == 8
    assert sent_body["purchaseOrderDetails"][0]["discount"] == 0

    # Verify order serialization on response, GET /orders/{id}, and GET /orders
    assert push_body["order"]["kiotviet_po_sync"]["Công ty Hoàng Gia"]["po_code"] == "PN000051"
    fetched_order = client.get(f"/api/v1/orders/{order_id}", headers=owner_headers).json()
    assert fetched_order["kiotviet_po_sync"]["Công ty Hoàng Gia"]["po_code"] == "PN000051"
    listed_orders = client.get("/api/v1/orders", headers=owner_headers).json()
    assert listed_orders[0]["kiotviet_po_sync"]["Công ty Hoàng Gia"]["po_code"] == "PN000051"

    # Verify /api/v1/inventory immediately reflects Đang về: +8 for TH-MI01
    inv_after = {
        row["sku"]: int(row["incoming_stock"])
        for row in client.get("/api/v1/inventory?horizon_days=7", headers=owner_headers).json()["items"]
    }
    assert inv_after["TH-MI01"] == mi_inc_before + 8

    # 9. Explicit kiotviet_supplier_id resolves "Nhà cung cấp chung" cleanly
    push_explicit = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={
            "supplier": "Nhà cung cấp chung",
            "kiotviet_supplier_id": 566372,
            "trigger_sync_after": False,
        },
    )
    assert push_explicit.status_code == 200, push_explicit.text
    exp_body = push_explicit.json()
    assert exp_body["pushed"]["po_code"] == "PN000052"
    assert exp_body["pushed"]["supplier_id"] == 566372
    assert exp_body["pushed"]["supplier_name"] == "Đại lý Hồng Phúc"
    assert exp_body["synced_incoming"] is False
    assert set(exp_body["order"]["kiotviet_po_sync"].keys()) == {
        "Công ty Hoàng Gia",
        "Nhà cung cấp chung",
    }

    # 10. Idempotency Guard: Re-pushing active "draft" -> 409 Conflict (no extra POST)
    dup_draft = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert dup_draft.status_code == 409
    assert "PN000051" in dup_draft.json()["detail"]
    assert po_call_idx["i"] == 2

    # Idempotency Guard: "completed" status -> 409 Conflict
    db_session.expire_all()
    order_row = db_session.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).one()
    sync_map = dict(order_row.kiotviet_po_sync_json)
    sync_map["Công ty Hoàng Gia"] = {**sync_map["Công ty Hoàng Gia"], "status": "completed"}
    order_row.kiotviet_po_sync_json = sync_map
    flag_modified(order_row, "kiotviet_po_sync_json")
    db_session.commit()

    dup_completed = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert dup_completed.status_code == 409
    assert po_call_idx["i"] == 2

    # 11. Re-push after cancel: marks "cancelled" -> allows new push & preserves previous_po_codes
    sync_map["Công ty Hoàng Gia"] = {**sync_map["Công ty Hoàng Gia"], "status": "cancelled"}
    order_row.kiotviet_po_sync_json = sync_map
    flag_modified(order_row, "kiotviet_po_sync_json")
    db_session.commit()

    repush_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia", "trigger_sync_after": False},
    )
    assert repush_resp.status_code == 200, repush_resp.text
    repush_body = repush_resp.json()
    assert repush_body["pushed"]["po_code"] == "PN000055"
    assert repush_body["pushed"]["po_id"] == 77005
    assert repush_body["pushed"]["status"] == "draft"
    assert repush_body["pushed"]["previous_po_codes"] == ["PN000051"]
    assert repush_body["order"]["kiotviet_po_sync"]["Công ty Hoàng Gia"]["previous_po_codes"] == [
        "PN000051"
    ]

    # 12. Expired subscription -> 402
    sub = db_session.query(Subscription).filter(Subscription.store_id == store_id).one()
    sub.trial_ends_at = datetime.now(timezone.utc) - timedelta(days=2)
    db_session.commit()
    expired_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert expired_resp.status_code == 402


def test_push_kiotviet_rejects_missing_sku_cleanly(
    app, client, db_session, uploaded_store_headers_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.models import PurchaseOrder

    owner_headers = uploaded_store_headers_factory("kv_missing_sku@example.com", "Tiệm Thiếu SKU")
    store_id = client.get("/api/v1/store", headers=owner_headers).json()["id"]

    create_resp = client.post(
        "/api/v1/orders",
        headers=owner_headers,
        json={
            "horizon_days": 7,
            "preset_mode": "balanced",
            "include_skus": ["TH-MI01"],
            "supplier_overrides": {"TH-MI01": "Công ty Hoàng Gia"},
            "manual_overrides": {"TH-MI01": 6},
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    order_id = create_resp.json()["id"]

    # Inject a SKU "MISSING-99" not present in KiotViet catalog into the order's supplier group
    order_row = db_session.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).one()
    groups = [dict(g) for g in order_row.supplier_groups_json]
    items = list(groups[0]["items"])
    items.append(
        {
            **items[0],
            "sku": "MISSING-99",
            "product_name": "Mặt hàng chưa có trên KiotViet",
            "order_qty": 4,
            "purchase_unit_cost": 15000.0,
            "subtotal_vnd": 60000.0,
        }
    )
    groups[0]["items"] = items
    groups[0]["item_count"] = len(items)
    order_row.supplier_groups_json = groups
    flag_modified(order_row, "supplier_groups_json")
    db_session.commit()

    # Connect live KiotViet with branch_id=None so /branches fallback resolution is also verified
    _attach_live_kiotviet_connection(
        app,
        db_session,
        store_id,
        use_test_mode=False,
        branch_id=None,
        branch_name="",
        suppliers_cache=[{"id": 566371, "code": "NCC0002", "name": "Công ty Hoàng Gia"}],
        client_secret="top-secret-do-not-leak",
    )

    post_called = {"count": 0}

    def fake_urlopen_missing_sku(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        method = req.get_method()
        if parsed.path == "/connect/token":
            return _FakeHttpResponse({"access_token": "tok-do-not-leak"})
        if method == "GET" and parsed.path == "/branches":
            return _FakeHttpResponse(
                {
                    "total": 2,
                    "data": [
                        {"id": 181050, "branchName": "Chi nhánh ngừng hoạt động", "isActive": False},
                        {"id": 181055, "branchName": "Chi nhánh trung tâm", "isActive": True},
                    ],
                }
            )
        if method == "GET" and parsed.path == "/products":
            return _FakeHttpResponse(
                {
                    "total": 1,
                    "data": [{"id": 1001, "code": "TH-MI01", "name": "Mì Hảo Hảo", "isActive": True}],
                }
            )
        if method == "GET" and parsed.path == "/purchaseorders":
            return _FakeHttpResponse({"total": 0, "data": []})
        if method == "POST" and parsed.path == "/purchaseorders":
            post_called["count"] += 1
            return _FakeHttpResponse({"id": 99999, "code": "PN999999", "status": 1})
        raise AssertionError(f"Unexpected request: {method} {req.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_missing_sku)

    resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert "MISSING-99" in body["detail"]
    assert body["missing_skus"] == ["MISSING-99"]
    assert post_called["count"] == 0

    # Also verify upstream KiotViet error returns 502 without leaking secret or token
    def fake_urlopen_upstream_fail(req: urllib.request.Request, timeout: float = 20.0) -> _FakeHttpResponse:
        parsed = urllib.parse.urlparse(req.full_url)
        if parsed.path == "/connect/token":
            return _FakeHttpResponse({"access_token": "tok-do-not-leak"})
        if parsed.path == "/branches":
            return _FakeHttpResponse(
                {"total": 1, "data": [{"id": 181055, "branchName": "Chi nhánh trung tâm", "isActive": True}]}
            )
        if parsed.path == "/products":
            return _FakeHttpResponse(
                {
                    "total": 2,
                    "data": [
                        {"id": 1001, "code": "TH-MI01", "isActive": True},
                        {"id": 1002, "code": "MISSING-99", "isActive": True},
                    ],
                }
            )
        if req.get_method() == "GET" and parsed.path == "/purchaseorders":
            return _FakeHttpResponse({"total": 0, "data": []})
        raise _make_http_error(
            req.full_url,
            400,
            body={"responseStatus": {"message": "Chi nhánh không hợp lệ"}},
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen_upstream_fail)
    err_resp = client.post(
        f"/api/v1/orders/{order_id}/push-kiotviet",
        headers=owner_headers,
        json={"supplier": "Công ty Hoàng Gia"},
    )
    assert err_resp.status_code == 502, err_resp.text
    err_text = err_resp.text
    assert "top-secret-do-not-leak" not in err_text
    assert "tok-do-not-leak" not in err_text
    assert "Chi nhánh không hợp lệ" in err_resp.json()["detail"]


def test_delete_unpushed_order_guards_pushed_received_staff_and_cross_tenant(
    app, client, db_session, auth_headers_factory
):
    from api.models import PurchaseOrder, utcnow

    owner_headers = auth_headers_factory("del_owner@example.com", store_name="Tiệm Xóa Đơn")
    other_headers = auth_headers_factory("del_other@example.com", store_name="Tiệm Khác")
    store_id = client.get("/api/v1/store", headers=owner_headers).json()["id"]
    staff_headers = _create_staff_headers(app, db_session, store_id, "del_staff@example.com")

    def _make_po(*, status: str = "confirmed", sync: dict[str, Any] | None = None) -> PurchaseOrder:
        po = PurchaseOrder(
            store_id=store_id,
            upload_id=None,
            status=status,
            horizon_days=7,
            budget_vnd=5_000_000,
            total_cost_vnd=3_480_000,
            item_count=2,
            approval_stamp="Đã xác nhận",
            supplier_groups_json=[{"supplier": "Công ty Hoàng Gia", "item_count": 2, "total_units": 10, "total_vnd": 3_480_000, "items": []}],
            items_json=[],
            audit_payload_json={},
            kiotviet_po_sync_json=sync or {},
            created_at=utcnow(),
        )
        db_session.add(po)
        db_session.commit()
        db_session.refresh(po)
        return po

    # 1. Unpushed confirmed order -> Owner can delete cleanly; Staff 403; Other store 404
    po_unpushed = _make_po()
    assert client.delete(f"/api/v1/orders/{po_unpushed.id}", headers=staff_headers).status_code == 403
    assert client.delete(f"/api/v1/orders/{po_unpushed.id}", headers=other_headers).status_code == 404

    del_ok = client.delete(f"/api/v1/orders/{po_unpushed.id}", headers=owner_headers)
    assert del_ok.status_code == 200, del_ok.text
    assert del_ok.json()["ok"] is True
    assert del_ok.json()["deleted_id"] == po_unpushed.id
    assert client.get(f"/api/v1/orders/{po_unpushed.id}", headers=owner_headers).status_code == 404

    # 2. Order with active KiotViet draft PO -> 409 Conflict
    po_pushed = _make_po(
        sync={
            "Công ty Hoàng Gia": {
                "po_id": 88001,
                "po_code": "PN000088",
                "supplier_id": 566371,
                "supplier_name": "Công ty Hoàng Gia",
                "branch_id": 181055,
                "branch_name": "Chi nhánh trung tâm",
                "item_count": 2,
                "total_vnd": 3_480_000,
                "status": "draft",
                "pushed_at": utcnow().isoformat(),
            }
        }
    )
    del_pushed = client.delete(f"/api/v1/orders/{po_pushed.id}", headers=owner_headers)
    assert del_pushed.status_code == 409
    assert "kiotviet" in del_pushed.json()["detail"].lower()

    # 3. Received order -> 409 Conflict
    po_received = _make_po(status="received")
    del_rec = client.delete(f"/api/v1/orders/{po_received.id}", headers=owner_headers)
    assert del_rec.status_code == 409
    assert "nhận hàng" in del_rec.json()["detail"].lower()

