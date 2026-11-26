"""Tests for KiotViet-First Upgrade: additive migrations, DTO contracts, and auth sync summary."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import inspect, text


def test_additive_migrations_and_auth_me_pos_sync_summary(tmp_path: Path) -> None:
    """Verify additive SQLite migrations for pos_connections/purchase_orders and StoreOut.pos_sync_summary."""
    from api.config import Settings
    from api.db import create_engine_and_session, init_db
    from api.main import create_app
    from api.models import PosConnection, utcnow

    # 1. Build a legacy SQLite DB missing the 6 new KiotViet-First columns
    legacy_db_path = tmp_path / "legacy_retailpilot.db"
    engine, _ = create_engine_and_session(f"sqlite:///{legacy_db_path.as_posix()}")
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE stores (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_id INTEGER NOT NULL,
                        name VARCHAR(255) NOT NULL
                    )
                    """
                )
            )
            conn.execute(
                text("INSERT INTO stores (id, owner_id, name) VALUES (1, 1, 'Tạp hóa Cũ')")
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE pos_connections (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        store_id INTEGER NOT NULL UNIQUE,
                        provider VARCHAR(32) NOT NULL DEFAULT 'kiotviet',
                        retailer_name VARCHAR(255) NOT NULL DEFAULT '',
                        encrypted_credentials TEXT NOT NULL DEFAULT '',
                        use_test_mode BOOLEAN NOT NULL DEFAULT 1,
                        auto_sync_enabled BOOLEAN NOT NULL DEFAULT 0,
                        sync_hour_vn INTEGER NOT NULL DEFAULT 22,
                        last_synced_at DATETIME,
                        last_sync_status VARCHAR(32),
                        last_sync_message TEXT,
                        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO pos_connections (store_id, provider, retailer_name)
                    VALUES (1, 'kiotviet', 'taphoacu')
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE purchase_orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        store_id INTEGER NOT NULL,
                        upload_id INTEGER,
                        status VARCHAR(32) NOT NULL DEFAULT 'confirmed',
                        horizon_days INTEGER NOT NULL DEFAULT 7,
                        budget_vnd BIGINT NOT NULL DEFAULT 0,
                        total_cost_vnd BIGINT NOT NULL DEFAULT 0,
                        item_count INTEGER NOT NULL DEFAULT 0,
                        approval_stamp VARCHAR(255) NOT NULL DEFAULT '',
                        supplier_groups_json JSON NOT NULL DEFAULT '[]',
                        items_json JSON NOT NULL DEFAULT '[]',
                        audit_payload_json JSON NOT NULL DEFAULT '{}',
                        received_at DATETIME,
                        received_items_json JSON NOT NULL DEFAULT '[]',
                        receipt_note TEXT,
                        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    INSERT INTO purchase_orders (store_id, status, horizon_days)
                    VALUES (1, 'confirmed', 7)
                    """
                )
            )

        # Apply additive migrations (and run twice to verify idempotency)
        init_db(engine)
        init_db(engine)

        pos_cols = {c["name"] for c in inspect(engine).get_columns("pos_connections")}
        for expected_col in (
            "branch_id",
            "branch_name",
            "branches_cache_json",
            "suppliers_cache_json",
            "last_sync_diagnostics_json",
        ):
            assert expected_col in pos_cols, f"Missing migrated column pos_connections.{expected_col}"

        po_cols = {c["name"] for c in inspect(engine).get_columns("purchase_orders")}
        assert "kiotviet_po_sync_json" in po_cols, "Missing migrated column purchase_orders.kiotviet_po_sync_json"

        # Existing legacy rows should receive safe defaults
        with engine.connect() as conn:
            pos_row = conn.execute(
                text(
                    "SELECT branch_id, branch_name, branches_cache_json, suppliers_cache_json, last_sync_diagnostics_json "
                    "FROM pos_connections WHERE store_id = 1"
                )
            ).one()
            assert pos_row[0] is None
            assert pos_row[1] == ""
            assert pos_row[2] == "[]"
            assert pos_row[3] == "[]"
            assert pos_row[4] == "{}"

            po_row = conn.execute(
                text("SELECT kiotviet_po_sync_json FROM purchase_orders WHERE store_id = 1")
            ).one()
            assert po_row[0] == "{}"
    finally:
        engine.dispose()

    # 2. Boot app on fresh DB, register owner, check /register, /me, /login pos_sync_summary
    app_db_path = tmp_path / "app_retailpilot.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        database_url=f"sqlite:///{app_db_path.as_posix()}",
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        admin_api_key="test-admin-secret-key",
        storage_dir=storage_dir,
    )
    app = create_app(settings)
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "identifier": "kiotviet_owner@example.com",
                    "password": "Password123!",
                    "full_name": "Anh Nguyên",
                    "store_name": "Tạp hóa Nguyên Nguyên",
                },
            )
            assert reg.status_code == 201, reg.text
            reg_body = reg.json()
            expected_disconnected = {
                "connected": False,
                "retailer_name": "",
                "branch_name": "",
                "last_synced_at": None,
                "last_sync_status": None,
            }
            assert reg_body["store"]["active_upload_id"] is None
            assert reg_body["store"]["is_demo_mode"] is False
            assert reg_body["store"]["pos_sync_summary"] == expected_disconnected

            headers = {"Authorization": f"Bearer {reg_body['access_token']}"}
            me_resp = client.get("/api/v1/auth/me", headers=headers)
            assert me_resp.status_code == 200, me_resp.text
            assert me_resp.json()["store"]["pos_sync_summary"] == expected_disconnected

            login_resp = client.post(
                "/api/v1/auth/login",
                json={
                    "identifier": "kiotviet_owner@example.com",
                    "password": "Password123!",
                },
            )
            assert login_resp.status_code == 200, login_resp.text
            assert login_resp.json()["store"]["pos_sync_summary"] == expected_disconnected

            # Attach a live KiotViet PosConnection and verify connected summary on /me and /login
            store_id = reg_body["store"]["id"]
            synced_ts = datetime(2026, 11, 24, 2, 42, 0, tzinfo=timezone.utc)
            db = app.state.session_factory()
            try:
                conn_row = PosConnection(
                    store_id=store_id,
                    provider="kiotviet",
                    retailer_name="taphoanguyennguyen",
                    encrypted_credentials="enc_dummy_token_payload",
                    use_test_mode=False,
                    auto_sync_enabled=True,
                    sync_hour_vn=22,
                    branch_id=181055,
                    branch_name="Chi nhánh trung tâm",
                    branches_cache_json=[{"id": 181055, "name": "Chi nhánh trung tâm", "is_active": True}],
                    suppliers_cache_json=[{"id": 566371, "code": "NCC0002", "name": "Công ty Hoàng Gia"}],
                    last_sync_diagnostics_json={"sync_mode": "full_12m", "synced_skus": 18},
                    last_synced_at=synced_ts,
                    last_sync_status="ok",
                    updated_at=utcnow(),
                )
                db.add(conn_row)
                db.commit()
            finally:
                db.close()

            me_live = client.get("/api/v1/auth/me", headers=headers)
            assert me_live.status_code == 200, me_live.text
            summary = me_live.json()["store"]["pos_sync_summary"]
            assert summary["connected"] is True
            assert summary["retailer_name"] == "taphoanguyennguyen"
            assert summary["branch_name"] == "Chi nhánh trung tâm"
            assert summary["last_sync_status"] == "ok"
            assert datetime.fromisoformat(summary["last_synced_at"]) == synced_ts

            login_live = client.post(
                "/api/v1/auth/login",
                json={
                    "identifier": "kiotviet_owner@example.com",
                    "password": "Password123!",
                },
            )
            assert login_live.status_code == 200
            assert login_live.json()["store"]["pos_sync_summary"]["connected"] is True
            assert login_live.json()["store"]["pos_sync_summary"]["branch_name"] == "Chi nhánh trung tâm"

            # Switching PosConnection back to test mode must report connected=False
            db = app.state.session_factory()
            try:
                conn_row = db.query(PosConnection).filter(PosConnection.store_id == store_id).one()
                conn_row.use_test_mode = True
                db.commit()
            finally:
                db.close()

            me_test_mode = client.get("/api/v1/auth/me", headers=headers)
            assert me_test_mode.status_code == 200
            assert me_test_mode.json()["store"]["pos_sync_summary"]["connected"] is False
    finally:
        app.state.engine.dispose()


def test_kiotviet_first_pydantic_dto_contracts() -> None:
    """Verify exact Pydantic DTO names, defaults, and validation constraints for Task 1."""
    from api.schemas import (
        KiotVietBranchOut,
        KiotVietPoSyncEntryOut,
        KiotVietSupplierOut,
        OrderPushKiotVietRequest,
        OrderPushKiotVietResponse,
        PosSyncConfigOut,
        PosSyncConfigUpdateRequest,
        PosSyncDiscoverRequest,
        PosSyncDiscoverResponse,
        PosSyncRunResponse,
        PosSyncSummaryOut,
        PurchaseOrderOut,
        StoreOut,
        SyncDiagnosticSkuOut,
        SyncDiagnosticsOut,
    )

    now = datetime(2026, 11, 24, 3, 15, 0, tzinfo=timezone.utc)

    summary = PosSyncSummaryOut()
    assert summary.model_dump() == {
        "connected": False,
        "retailer_name": "",
        "branch_name": "",
        "last_synced_at": None,
        "last_sync_status": None,
    }

    branch = KiotVietBranchOut(id=181055, name="Chi nhánh trung tâm")
    assert branch.is_active is True

    supplier = KiotVietSupplierOut(id=566371, name="Công ty Hoàng Gia")
    assert supplier.code == ""

    diag_sku = SyncDiagnosticSkuOut(
        sku="SP0001", product_name="Bánh quy ABC", reason="Thiếu giá vốn trên KiotViet"
    )
    diag = SyncDiagnosticsOut(skipped_missing_cost_skus=[diag_sku])
    assert diag.sync_mode == "full_12m"
    assert diag.branch_name == ""
    assert diag.total_catalog_skus == 0
    assert diag.synced_skus == 0
    assert diag.skipped_missing_cost_count == 0
    assert diag.skipped_unsold_count == 0
    assert diag.skipped_incomplete_invoice_lines == 0
    assert diag.cancelled_invoices_excluded == 0
    assert diag.complete_months_count == 0
    assert diag.ml_available is False
    assert len(diag.skipped_missing_cost_skus) == 1
    assert diag.skipped_unsold_skus == []

    discover_req = PosSyncDiscoverRequest(retailer_name="taphoanguyennguyen")
    assert discover_req.client_id is None
    assert discover_req.client_secret is None
    with pytest.raises(ValidationError):
        PosSyncDiscoverRequest(retailer_name="   ")

    discover_resp = PosSyncDiscoverResponse(
        ok=True,
        retailer_name="taphoanguyennguyen",
        branches=[branch],
        suppliers=[supplier],
        default_branch_id=181055,
        message="Đã kết nối KiotViet.",
    )
    assert discover_resp.product_count == 0
    assert discover_resp.default_branch_id == 181055

    entry = KiotVietPoSyncEntryOut(
        po_id=13047099,
        po_code="PN000051",
        supplier_id=566371,
        supplier_name="Công ty Hoàng Gia",
    )
    assert entry.status == "draft"
    assert entry.branch_id is None
    assert entry.branch_name == ""
    assert entry.item_count == 0
    assert entry.total_vnd == 0
    assert entry.pushed_at is None
    assert entry.completed_at is None
    assert entry.previous_po_codes == []
    with pytest.raises(ValidationError):
        KiotVietPoSyncEntryOut(
            po_id=1,
            po_code="PN1",
            supplier_id=1,
            supplier_name="X",
            status="invalid_status",  # type: ignore[arg-type]
        )

    push_req = OrderPushKiotVietRequest(supplier="Công ty Hoàng Gia")
    assert push_req.kiotviet_supplier_id is None
    assert push_req.branch_id is None
    assert push_req.note is None
    assert push_req.trigger_sync_after is True
    with pytest.raises(ValidationError):
        OrderPushKiotVietRequest(supplier="Công ty Hoàng Gia", kiotviet_supplier_id=0)
    with pytest.raises(ValidationError):
        OrderPushKiotVietRequest(supplier="Công ty Hoàng Gia", branch_id=0)

    po_out = PurchaseOrderOut(
        id=1,
        store_id=1,
        upload_id=None,
        status="confirmed",
        horizon_days=7,
        budget_vnd=6_000_000,
        total_cost_vnd=4_850_000,
        item_count=3,
        approval_stamp="ABC",
        supplier_groups=[],
        items=[],
        created_at=now,
    )
    assert po_out.kiotviet_po_sync == {}

    push_resp = OrderPushKiotVietResponse(
        order=po_out,
        pushed=entry,
        message="Đã tạo phiếu nhập tạm PN000051.",
    )
    assert push_resp.ok is True
    assert push_resp.synced_incoming is False

    # Backwards-compatible extensions on existing DTOs
    cfg = PosSyncConfigOut()
    assert cfg.branch_id is None
    assert cfg.branch_name == ""
    assert cfg.branches == []
    assert cfg.suppliers == []
    assert cfg.last_sync_diagnostics is None

    cfg_upd = PosSyncConfigUpdateRequest(branch_id=181055, branch_name="Chi nhánh trung tâm")
    assert cfg_upd.branch_id == 181055
    assert cfg_upd.branch_name == "Chi nhánh trung tâm"
    with pytest.raises(ValidationError):
        PosSyncConfigUpdateRequest(branch_id=0)

    run_resp = PosSyncRunResponse(
        ok=True,
        provider="kiotviet",
        mode="live",
        upload_id=1,
        ready_skus_count=18,
        synced_at=now,
        message="Đồng bộ thành công.",
    )
    assert run_resp.diagnostics is None

    store_out = StoreOut(
        id=1,
        owner_id=1,
        name="Tạp hóa A",
        business_type="grocery",
        pos_source="kiotviet",
        default_budget_vnd=6_000_000,
        default_horizon_days=7,
        column_mappings_json={},
        ai_cloud_enabled=False,
        ai_mask_cost=True,
        active_upload_id=None,
        is_demo_mode=False,
        created_at=now,
    )
    assert store_out.pos_sync_summary is None


# ---------------------------------------------------------------------------
# Task 2: KiotViet Discover, Single-Branch Filtering, Diagnostics, Demo Mode,
# Demo-to-Live Cleanup & PO Status Reconciliation
# ---------------------------------------------------------------------------


def _make_test_app_client(tmp_path: Path, db_name: str = "kv_task2.db"):
    from api.config import Settings
    from api.main import create_app

    storage_dir = tmp_path / f"storage_{db_name}"
    storage_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / db_name).as_posix()}",
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        admin_api_key="test-admin-secret-key",
        storage_dir=storage_dir,
        pos_sync_scheduler_enabled=False,
    )
    app = create_app(settings)
    return app, settings


def _register_store_owner(
    client: TestClient,
    identifier: str = "kv_t2_owner@example.com",
    store_name: str = "Tạp hóa KiotViet",
) -> tuple[dict[str, str], dict]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": identifier,
            "password": "Password123!",
            "full_name": "Chủ tiệm KiotViet",
            "store_name": store_name,
            "business_type": "grocery",
            "pos_source": "kiotviet",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


class _MockJsonResponse:
    def __init__(self, payload: dict) -> None:
        import json

        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "_MockJsonResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_kiotviet_discover_and_strict_branch_filtering_and_branch_switch_backfill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify /discover, strict single-branch stock/invoice/PO isolation, diagnostics, and auto backfill on branch switch."""
    from datetime import date, timedelta
    import urllib.error
    import urllib.parse

    from api.services import pos_sync_service

    today = date.today()
    branches = [
        {"id": 181057, "branchName": "Chi nhánh Ngưng HĐ", "isActive": False},
        {"id": 181055, "branchName": "Chi nhánh A", "isActive": True},
        {"id": 181056, "branchName": "Chi nhánh B", "isActive": True},
    ]
    suppliers = [
        {"id": 566371, "code": "NCC0001", "name": "Công ty Hoàng Gia"},
        {"id": 566372, "code": "NCC0002", "name": "Đại lý Hồng Phúc"},
        {"id": 566373, "code": "NCC0003", "name": ""},  # empty name skipped
    ]
    products = [
        {
            "id": 101,
            "code": "KV-SPLIT",
            "name": "Mì Hảo Hảo thùng 30 gói",
            "unit": "Thùng",
            "isActive": True,
            "inventories": [
                {"branchId": 181055, "branchName": "Chi nhánh A", "onHand": 0, "reserved": 0, "cost": 96000, "onOrder": 0},
                {"branchId": 181056, "branchName": "Chi nhánh B", "onHand": 500, "reserved": 0, "cost": 96000, "onOrder": 10},
            ],
        },
        {
            "id": 102,
            "code": "KV-BRANCHB-ONLY-INV",
            "name": "Nước ngọt Coca lốc 6",
            "unit": "Lốc",
            "isActive": True,
            "purchasePrice": 46000,
            "inventories": [
                # No inventory entry at all for Branch A (181055) -> MUST NOT bleed 300 from Branch B
                {"branchId": 181056, "branchName": "Chi nhánh B", "onHand": 300, "reserved": 0, "cost": 46000, "onOrder": 5},
            ],
        },
        {
            "id": 103,
            "code": "KV-NOCOST",
            "name": "Bánh quy thiếu giá vốn",
            "unit": "Hộp",
            "isActive": True,
            "inventories": [
                {"branchId": 181055, "branchName": "Chi nhánh A", "onHand": 10, "reserved": 0, "cost": 0, "onOrder": 0},
                {"branchId": 181056, "branchName": "Chi nhánh B", "onHand": 10, "reserved": 0, "cost": 0, "onOrder": 0},
            ],
        },
        {
            "id": 104,
            "code": "KV-UNSOLD",
            "name": "Nước suối chưa bán",
            "unit": "Thùng",
            "isActive": True,
            "inventories": [
                {"branchId": 181055, "branchName": "Chi nhánh A", "onHand": 15, "reserved": 0, "cost": 55000, "onOrder": 0},
                {"branchId": 181056, "branchName": "Chi nhánh B", "onHand": 20, "reserved": 0, "cost": 55000, "onOrder": 0},
            ],
        },
    ]

    # Invoices spanning several months for both Branch A and Branch B + 1 cancelled invoice in Branch A
    all_invoices = [
        {
            "id": 1,
            "code": "HD-A-1",
            "branchId": 181055,
            "status": 1,
            "statusValue": "Hoàn thành",
            "purchaseDate": (today - timedelta(days=45)).isoformat() + "T09:00:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-SPLIT", "quantity": 6, "price": 118000, "subTotal": 708000},
                {"productId": 102, "productCode": "KV-BRANCHB-ONLY-INV", "quantity": 4, "price": 56000, "subTotal": 224000},
            ],
        },
        {
            "id": 2,
            "code": "HD-A-2",
            "branchId": 181055,
            "status": 1,
            "statusValue": "Hoàn thành",
            "purchaseDate": (today - timedelta(days=5)).isoformat() + "T10:00:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-SPLIT", "quantity": 8, "price": 118000, "subTotal": 944000},
                {"productId": 102, "productCode": "KV-BRANCHB-ONLY-INV", "quantity": 5, "price": 56000, "subTotal": 280000},
            ],
        },
        {
            "id": 3,
            "code": "HD-A-CANCEL",
            "branchId": 181055,
            "status": 2,
            "statusValue": "Đã hủy",
            "purchaseDate": (today - timedelta(days=3)).isoformat() + "T11:00:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-SPLIT", "quantity": 99, "price": 118000, "subTotal": 11682000},
            ],
        },
        {
            "id": 4,
            "code": "HD-B-1",
            "branchId": 181056,
            "status": 1,
            "statusValue": "Hoàn thành",
            "purchaseDate": (today - timedelta(days=40)).isoformat() + "T09:00:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-SPLIT", "quantity": 20, "price": 118000, "subTotal": 2360000},
                {"productId": 102, "productCode": "KV-BRANCHB-ONLY-INV", "quantity": 10, "price": 56000, "subTotal": 560000},
            ],
        },
        {
            "id": 5,
            "code": "HD-B-2",
            "branchId": 181056,
            "status": 1,
            "statusValue": "Hoàn thành",
            "purchaseDate": (today - timedelta(days=2)).isoformat() + "T15:00:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-SPLIT", "quantity": 15, "price": 118000, "subTotal": 1770000},
                {"productId": 102, "productCode": "KV-BRANCHB-ONLY-INV", "quantity": 8, "price": 56000, "subTotal": 448000},
            ],
        },
    ]

    all_pos = [
        {
            "id": 7001,
            "branchId": 181056,  # Branch B open PO -> must NOT leak incoming stock into Branch A
            "status": 1,
            "supplierName": "Đại lý Hồng Phúc",
            "purchaseDate": (today - timedelta(days=1)).isoformat() + "T08:00:00",
            "purchaseOrderDetails": [{"productCode": "KV-SPLIT", "quantity": 40}],
        },
        {
            "id": 7002,
            "branchId": 181055,  # Branch A completed PO -> supplies supplier name, incoming=0
            "status": 3,
            "supplierName": "Công ty Hoàng Gia",
            "purchaseDate": (today - timedelta(days=2)).isoformat() + "T08:00:00",
            "purchaseOrderDetails": [{"productCode": "KV-SPLIT", "quantity": 12}],
        },
    ]

    invoice_queries: list[dict] = []

    def _fake_urlopen(req, timeout: float = 0):
        url = req.full_url
        if url == pos_sync_service.KIOTVIET_TOKEN_URL:
            body_text = (req.data or b"").decode("utf-8")
            if "bad_secret" in body_text:
                raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
            return _MockJsonResponse({"access_token": "kv-token-task2"})

        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        cur = int(qs.get("currentItem", ["0"])[0])
        psize = int(qs.get("pageSize", ["100"])[0])

        if parsed.path == "/branches":
            return _MockJsonResponse({"total": len(branches), "pageSize": psize, "data": branches[cur : cur + psize]})
        if parsed.path == "/suppliers":
            return _MockJsonResponse({"total": len(suppliers), "pageSize": psize, "data": suppliers[cur : cur + psize]})
        if parsed.path == "/products":
            return _MockJsonResponse({"total": len(products), "pageSize": psize, "data": products[cur : cur + psize]})
        if parsed.path == "/purchaseorders":
            return _MockJsonResponse({"total": len(all_pos), "pageSize": psize, "data": all_pos[cur : cur + psize]})
        if parsed.path == "/invoices":
            w_start = qs["fromPurchaseDate"][0]
            w_end = qs["toPurchaseDate"][0]
            branch_param = qs.get("branchIds", [None])[0]
            invoice_queries.append({"from": w_start, "to": w_end, "branchIds": branch_param})
            # Intentionally return ALL invoices in window (even other branch) to verify post-filter too!
            batch = [
                inv for inv in all_invoices if w_start <= str(inv["purchaseDate"])[:10] <= w_end
            ]
            return _MockJsonResponse({"total": len(batch), "pageSize": psize, "data": batch[cur : cur + psize]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("api.services.pos_sync_service.urllib.request.urlopen", _fake_urlopen)

    app, _settings = _make_test_app_client(tmp_path, "kv_branch_test.db")
    try:
        with TestClient(app) as client:
            headers, _ = _register_store_owner(client, identifier="branch_owner@example.com")

            # 1. Auth failure on /discover returns clean Vietnamese error without leaking secret
            bad_disc = client.post(
                "/api/v1/pos-sync/discover",
                headers=headers,
                json={"retailer_name": "taphoamulti", "client_id": "cid", "client_secret": "bad_secret"},
            )
            assert bad_disc.status_code in {400, 502}
            assert "bad_secret" not in bad_disc.text

            # 2. Valid /discover returns active branches first, suppliers, product_count, default_branch_id
            disc = client.post(
                "/api/v1/pos-sync/discover",
                headers=headers,
                json={"retailer_name": "taphoamulti", "client_id": "cid_ok", "client_secret": "csec_ok"},
            )
            assert disc.status_code == 200, disc.text
            disc_data = disc.json()
            assert disc_data["ok"] is True
            assert disc_data["retailer_name"] == "taphoamulti"
            assert disc_data["product_count"] == 4
            assert disc_data["default_branch_id"] == 181055
            assert [b["id"] for b in disc_data["branches"][:2]] == [181055, 181056]
            assert len(disc_data["suppliers"]) == 2
            assert disc_data["suppliers"][0]["name"] == "Công ty Hoàng Gia"

            # 3. Save config selecting Branch A (181055)
            save_a = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "taphoamulti",
                    "client_id": "cid_ok",
                    "client_secret": "csec_ok",
                    "use_test_mode": False,
                    "auto_sync_enabled": True,
                    "sync_hour_vn": 22,
                    "branch_id": 181055,
                    "branch_name": "Chi nhánh A",
                },
            )
            assert save_a.status_code == 200, save_a.text
            assert save_a.json()["branch_id"] == 181055
            assert save_a.json()["branch_name"] == "Chi nhánh A"

            # Also verify /discover can reuse stored encrypted credentials when omitted
            disc_saved = client.post(
                "/api/v1/pos-sync/discover",
                headers=headers,
                json={"retailer_name": "taphoamulti"},
            )
            assert disc_saved.status_code == 200, disc_saved.text
            assert disc_saved.json()["default_branch_id"] == 181055

            # 4. Run sync for Branch A -> strict branch stock/invoice/PO isolation + diagnostics
            invoice_queries.clear()
            run_a = client.post("/api/v1/pos-sync/run", headers=headers)
            assert run_a.status_code == 200, run_a.text
            run_a_data = run_a.json()
            assert run_a_data["ok"] is True
            assert run_a_data["mode"] == "live"
            assert len(invoice_queries) >= 12
            assert all(q["branchIds"] == "181055" for q in invoice_queries)

            diag_a = run_a_data["diagnostics"]
            assert diag_a is not None
            assert diag_a["sync_mode"] == "full_12m"
            assert diag_a["branch_name"] == "Chi nhánh A"
            assert diag_a["total_catalog_skus"] == 4
            assert diag_a["synced_skus"] == 2
            assert diag_a["skipped_missing_cost_count"] == 1
            assert diag_a["skipped_unsold_count"] == 1
            assert diag_a["cancelled_invoices_excluded"] == 1
            assert len(diag_a["skipped_missing_cost_skus"]) == 1
            assert diag_a["skipped_missing_cost_skus"][0]["sku"] == "KV-NOCOST"
            assert len(diag_a["skipped_unsold_skus"]) == 1
            assert diag_a["skipped_unsold_skus"][0]["sku"] == "KV-UNSOLD"

            # Verify stock for KV-SPLIT is 0 (NOT 500 from Branch B) and KV-BRANCHB-ONLY-INV is 0 (NOT 300)
            inv_a = client.get("/api/v1/inventory?horizon_days=7", headers=headers)
            assert inv_a.status_code == 200, inv_a.text
            inv_a_by_sku = {it["sku"]: it for it in inv_a.json()["items"]}
            assert inv_a_by_sku["KV-SPLIT"]["opening_stock"] == 0.0
            assert inv_a_by_sku["KV-SPLIT"]["incoming_stock"] == 0  # Branch B open PO (40) NOT leaked
            assert inv_a_by_sku["KV-SPLIT"]["supplier"] == "Công ty Hoàng Gia"
            assert inv_a_by_sku["KV-BRANCHB-ONLY-INV"]["opening_stock"] == 0.0
            assert inv_a_by_sku["KV-BRANCHB-ONLY-INV"]["incoming_stock"] == 0

            # Verify GET /pos-sync/config returns cached branches, suppliers, and last_sync_diagnostics
            cfg_a = client.get("/api/v1/pos-sync/config", headers=headers)
            assert cfg_a.status_code == 200, cfg_a.text
            cfg_a_data = cfg_a.json()
            assert cfg_a_data["branch_id"] == 181055
            assert cfg_a_data["branch_name"] == "Chi nhánh A"
            assert len(cfg_a_data["branches"]) == 3
            assert len(cfg_a_data["suppliers"]) == 2
            assert cfg_a_data["last_sync_diagnostics"]["skipped_missing_cost_count"] == 1
            assert cfg_a_data["last_sync_diagnostics"]["cancelled_invoices_excluded"] == 1

            # 5. Switch branch to Branch B (181056) and run sync WITHOUT full_backfill=true -> auto 12m backfill!
            save_b = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "taphoamulti",
                    "use_test_mode": False,
                    "auto_sync_enabled": True,
                    "sync_hour_vn": 22,
                    "branch_id": 181056,
                    "branch_name": "Chi nhánh B",
                },
            )
            assert save_b.status_code == 200, save_b.text
            assert save_b.json()["branch_id"] == 181056

            invoice_queries.clear()
            run_b = client.post("/api/v1/pos-sync/run", headers=headers)
            assert run_b.status_code == 200, run_b.text
            run_b_data = run_b.json()
            assert run_b_data["ok"] is True
            assert len(invoice_queries) >= 12  # Full 12m backfill triggered automatically!
            assert all(q["branchIds"] == "181056" for q in invoice_queries)
            assert run_b_data["diagnostics"]["sync_mode"] == "full_12m"
            assert run_b_data["diagnostics"]["branch_name"] == "Chi nhánh B"

            inv_b = client.get("/api/v1/inventory?horizon_days=7", headers=headers)
            assert inv_b.status_code == 200, inv_b.text
            inv_b_by_sku = {it["sku"]: it for it in inv_b.json()["items"]}
            assert inv_b_by_sku["KV-SPLIT"]["opening_stock"] == 500.0
            assert inv_b_by_sku["KV-BRANCHB-ONLY-INV"]["opening_stock"] == 300.0
            assert inv_b_by_sku["KV-SPLIT"]["supplier"] == "Đại lý Hồng Phúc"
    finally:
        app.state.engine.dispose()


def test_demo_endpoint_activation_and_demo_to_live_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify POST /pos-sync/demo activation, legacy /datasets/activate-demo 404, and demo-to-live cleanup."""
    from datetime import date, timedelta
    import urllib.parse

    from api.models import DatasetUpload, StoreSkuOverride
    from api.services import pos_sync_service

    today = date.today()
    live_products = [
        {
            "id": 201,
            "code": "KV-LIVE01",
            "name": "Gạo ST25 túi 5kg",
            "unit": "Túi",
            "isActive": True,
            "inventories": [{"branchId": 181055, "branchName": "Chi nhánh trung tâm", "onHand": 12, "reserved": 0, "cost": 145000, "onOrder": 0}],
        }
    ]
    live_invoices = [
        {
            "id": 11,
            "code": "HD-LIVE-1",
            "branchId": 181055,
            "status": 1,
            "purchaseDate": (today - timedelta(days=10)).isoformat() + "T09:00:00",
            "invoiceDetails": [
                {"productId": 201, "productCode": "KV-LIVE01", "quantity": 6, "price": 175000, "subTotal": 1050000},
            ],
        },
        {
            "id": 12,
            "code": "HD-LIVE-2",
            "branchId": 181055,
            "status": 1,
            "purchaseDate": (today - timedelta(days=2)).isoformat() + "T10:00:00",
            "invoiceDetails": [
                {"productId": 201, "productCode": "KV-LIVE01", "quantity": 8, "price": 175000, "subTotal": 1400000},
            ],
        },
    ]

    def _fake_urlopen(req, timeout: float = 0):
        url = req.full_url
        if url == pos_sync_service.KIOTVIET_TOKEN_URL:
            return _MockJsonResponse({"access_token": "kv-demo-cleanup-token"})
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        cur = int(qs.get("currentItem", ["0"])[0])
        psize = int(qs.get("pageSize", ["100"])[0])
        if parsed.path == "/branches":
            return _MockJsonResponse({"total": 1, "pageSize": psize, "data": [{"id": 181055, "branchName": "Chi nhánh trung tâm", "isActive": True}]})
        if parsed.path == "/suppliers":
            return _MockJsonResponse({"total": 0, "pageSize": psize, "data": []})
        if parsed.path == "/products":
            return _MockJsonResponse({"total": len(live_products), "pageSize": psize, "data": live_products[cur : cur + psize]})
        if parsed.path == "/purchaseorders":
            return _MockJsonResponse({"total": 0, "pageSize": psize, "data": []})
        if parsed.path == "/invoices":
            w_start = qs["fromPurchaseDate"][0]
            w_end = qs["toPurchaseDate"][0]
            batch = [inv for inv in live_invoices if w_start <= str(inv["purchaseDate"])[:10] <= w_end]
            return _MockJsonResponse({"total": len(batch), "pageSize": psize, "data": batch[cur : cur + psize]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("api.services.pos_sync_service.urllib.request.urlopen", _fake_urlopen)

    app, _settings = _make_test_app_client(tmp_path, "kv_demo_cleanup.db")
    try:
        with TestClient(app) as client:
            headers, reg = _register_store_owner(client, identifier="demo_owner@example.com")
            store_id = reg["store"]["id"]

            # Both legacy /datasets/activate-demo and removed /pos-sync/demo MUST return 404
            assert client.post("/api/v1/datasets/activate-demo", headers=headers).status_code == 404
            assert client.post("/api/v1/pos-sync/demo", headers=headers).status_code == 404

            # Simulate a legacy store that was previously in demo mode via internal helper
            # so we still verify automatic demo-to-live cleanup when connecting live KiotViet.
            from api.models import Store
            from api.services.pos_scheduler import activate_store_demo_dataset

            db = app.state.session_factory()
            try:
                store_obj = db.query(Store).filter(Store.id == store_id).one()
                demo_res = activate_store_demo_dataset(db=db, settings=_settings, store=store_obj)
                demo_body = demo_res.model_dump()
                demo_upload = db.query(DatasetUpload).filter(DatasetUpload.id == demo_body["upload_id"]).one()
                assert demo_upload.is_demo is True
            finally:
                db.close()

            store_after_demo = client.get("/api/v1/store", headers=headers).json()
            assert store_after_demo["is_demo_mode"] is True
            assert store_after_demo["active_upload_id"] == demo_body["upload_id"]

            # Confirm a demo PurchaseOrder and create POS-MI01 + non-POS overrides
            po_resp = client.post(
                "/api/v1/orders",
                headers=headers,
                json={"horizon_days": 7, "preset_mode": "balanced"},
            )
            assert po_resp.status_code == 201, po_resp.text
            assert len(client.get("/api/v1/orders", headers=headers).json()) == 1

            ov_resp = client.patch(
                "/api/v1/store/sku-overrides",
                headers=headers,
                json={
                    "overrides": [
                        {"sku": "POS-MI01", "supplier_name": "NPP Demo"},
                        {"sku": "KV-LIVE01", "supplier_name": "NPP Thật"},
                    ]
                },
            )
            assert ov_resp.status_code == 200, ov_resp.text

            # Connect live KiotViet and run real sync -> transitions from demo to live & cleans up demo artifacts
            cfg_resp = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "taphoalive",
                    "client_id": "cid_live",
                    "client_secret": "csec_live",
                    "use_test_mode": False,
                    "branch_id": 181055,
                    "branch_name": "Chi nhánh trung tâm",
                },
            )
            assert cfg_resp.status_code == 200, cfg_resp.text

            live_sync = client.post("/api/v1/pos-sync/run", headers=headers)
            assert live_sync.status_code == 200, live_sync.text
            assert live_sync.json()["ok"] is True
            assert live_sync.json()["mode"] == "live"

            store_live = client.get("/api/v1/store", headers=headers).json()
            assert store_live["is_demo_mode"] is False

            # Demo PurchaseOrder MUST be deleted cleanly
            assert client.get("/api/v1/orders", headers=headers).json() == []

            # POS-* override MUST be removed while real SKU override KV-LIVE01 stays intact
            db = app.state.session_factory()
            try:
                remaining_skus = {
                    ov.sku
                    for ov in db.query(StoreSkuOverride).filter(StoreSkuOverride.store_id == store_id).all()
                }
                assert "POS-MI01" not in remaining_skus
                assert "KV-LIVE01" in remaining_skus
            finally:
                db.close()
    finally:
        app.state.engine.dispose()


def test_sync_reconciles_tracked_kiotviet_po_completed_and_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify live KiotViet sync reconciles tracked draft POs to completed/cancelled and marks order received."""
    from datetime import date, timedelta
    import urllib.error
    import urllib.parse

    from sqlalchemy.orm.attributes import flag_modified

    from api.models import PurchaseOrder
    from api.services import pos_sync_service

    today = date.today()
    products = [
        {
            "id": 301,
            "code": "KV-REC01",
            "name": "Dầu ăn Neptune 1L",
            "unit": "Chai",
            "isActive": True,
            "inventories": [{"branchId": 181055, "branchName": "Chi nhánh A", "onHand": 6, "reserved": 0, "cost": 48000, "onOrder": 0}],
        }
    ]
    invoices = [
        {
            "id": 21,
            "code": "HD-REC-1",
            "branchId": 181055,
            "status": 1,
            "purchaseDate": (today - timedelta(days=5)).isoformat() + "T09:00:00",
            "invoiceDetails": [
                {"productId": 301, "productCode": "KV-REC01", "quantity": 4, "price": 59000, "subTotal": 236000},
            ],
        }
    ]

    po_state: dict[str, list[dict]] = {
        "rows": [
            {"id": 9001, "code": "PN000001", "branchId": 181055, "status": 3, "statusValue": "Đã nhập hàng", "supplierName": "SupA", "purchaseOrderDetails": []},
            {"id": 9002, "code": "PN000002", "branchId": 181055, "status": 4, "statusValue": "Đã hủy", "supplierName": "SupB", "purchaseOrderDetails": []},
        ],
        "by_id": {},
    }

    def _fake_urlopen(req, timeout: float = 0):
        url = req.full_url
        if url == pos_sync_service.KIOTVIET_TOKEN_URL:
            return _MockJsonResponse({"access_token": "kv-reconcile-token"})
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        cur = int(qs.get("currentItem", ["0"])[0])
        psize = int(qs.get("pageSize", ["100"])[0])
        if parsed.path == "/branches":
            return _MockJsonResponse({"total": 1, "pageSize": psize, "data": [{"id": 181055, "branchName": "Chi nhánh A", "isActive": True}]})
        if parsed.path == "/suppliers":
            return _MockJsonResponse({"total": 0, "pageSize": psize, "data": []})
        if parsed.path == "/products":
            return _MockJsonResponse({"total": len(products), "pageSize": psize, "data": products[cur : cur + psize]})
        if parsed.path == "/purchaseorders":
            rows = po_state["rows"]
            return _MockJsonResponse({"total": len(rows), "pageSize": psize, "data": rows[cur : cur + psize]})
        if parsed.path.startswith("/purchaseorders/"):
            po_id = int(parsed.path.rsplit("/", 1)[-1])
            if po_id in po_state["by_id"]:
                return _MockJsonResponse(po_state["by_id"][po_id])
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if parsed.path == "/invoices":
            w_start = qs["fromPurchaseDate"][0]
            w_end = qs["toPurchaseDate"][0]
            batch = [inv for inv in invoices if w_start <= str(inv["purchaseDate"])[:10] <= w_end]
            return _MockJsonResponse({"total": len(batch), "pageSize": psize, "data": batch[cur : cur + psize]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("api.services.pos_sync_service.urllib.request.urlopen", _fake_urlopen)

    app, _settings = _make_test_app_client(tmp_path, "kv_reconcile.db")
    try:
        with TestClient(app) as client:
            headers, reg = _register_store_owner(client, identifier="reconcile_owner@example.com")
            store_id = reg["store"]["id"]

            assert (
                client.put(
                    "/api/v1/pos-sync/config",
                    headers=headers,
                    json={
                        "provider": "kiotviet",
                        "retailer_name": "taphoarec",
                        "client_id": "cid_rec",
                        "client_secret": "csec_rec",
                        "use_test_mode": False,
                        "branch_id": 181055,
                        "branch_name": "Chi nhánh A",
                    },
                ).status_code
                == 200
            )

            # Seed a PurchaseOrder with 2 supplier groups (SupA, SupB) both tracked as "draft",
            # plus a 2nd order with a tracked PO (9004) absent from list that 404s on fallback GET
            db = app.state.session_factory()
            try:
                order = PurchaseOrder(
                    store_id=store_id,
                    status="confirmed",
                    horizon_days=7,
                    budget_vnd=5_000_000,
                    total_cost_vnd=2_000_000,
                    item_count=2,
                    approval_stamp="REC-001",
                    supplier_groups_json=[
                        {"supplier": "SupA", "item_count": 1, "total_units": 5, "total_vnd": 1_000_000, "items": [], "zalo_text": ""},
                        {"supplier": "SupB", "item_count": 1, "total_units": 5, "total_vnd": 1_000_000, "items": [], "zalo_text": ""},
                    ],
                    items_json=[],
                    kiotviet_po_sync_json={
                        "SupA": {
                            "po_id": 9001,
                            "po_code": "PN000001",
                            "supplier_id": 10,
                            "supplier_name": "SupA",
                            "status": "draft",
                            "pushed_at": "2026-11-24T01:00:00+00:00",
                            "completed_at": None,
                            "previous_po_codes": [],
                        },
                        "SupB": {
                            "po_id": 9002,
                            "po_code": "PN000002",
                            "supplier_id": 11,
                            "supplier_name": "SupB",
                            "status": "draft",
                            "pushed_at": "2026-11-24T01:05:00+00:00",
                            "completed_at": None,
                            "previous_po_codes": [],
                        },
                    },
                )
                order_404 = PurchaseOrder(
                    store_id=store_id,
                    status="confirmed",
                    horizon_days=7,
                    budget_vnd=1_000_000,
                    total_cost_vnd=500_000,
                    item_count=1,
                    approval_stamp="REC-404",
                    supplier_groups_json=[
                        {"supplier": "SupDeleted", "item_count": 1, "total_units": 2, "total_vnd": 500_000, "items": [], "zalo_text": ""},
                    ],
                    items_json=[],
                    kiotviet_po_sync_json={
                        "SupDeleted": {
                            "po_id": 9004,
                            "po_code": "PN000004",
                            "supplier_id": 12,
                            "supplier_name": "SupDeleted",
                            "status": "draft",
                            "pushed_at": "2026-11-24T01:10:00+00:00",
                            "completed_at": None,
                            "previous_po_codes": [],
                        },
                    },
                )
                db.add_all([order, order_404])
                db.commit()
                order_id = order.id
                order_404_id = order_404.id
            finally:
                db.close()

            # Sync #1: 9001 -> completed, 9002 -> cancelled, 9004 (404 fallback) -> cancelled; order stays "confirmed"
            sync1 = client.post("/api/v1/pos-sync/run", headers=headers)
            assert sync1.status_code == 200, sync1.text

            db = app.state.session_factory()
            try:
                o1 = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).one()
                assert o1.kiotviet_po_sync_json["SupA"]["status"] == "completed"
                assert o1.kiotviet_po_sync_json["SupA"]["completed_at"] is not None
                assert o1.kiotviet_po_sync_json["SupB"]["status"] == "cancelled"
                assert o1.status == "confirmed"
                assert o1.received_at is None

                o404 = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_404_id).one()
                assert o404.kiotviet_po_sync_json["SupDeleted"]["status"] == "cancelled"

                # Simulate SupB re-pushed as po_id=9003 (draft)
                sync_map = dict(o1.kiotviet_po_sync_json)
                sync_map["SupB"] = {
                    "po_id": 9003,
                    "po_code": "PN000003",
                    "supplier_id": 11,
                    "supplier_name": "SupB",
                    "status": "draft",
                    "pushed_at": "2026-11-24T02:00:00+00:00",
                    "completed_at": None,
                    "previous_po_codes": ["PN000002"],
                }
                o1.kiotviet_po_sync_json = sync_map
                flag_modified(o1, "kiotviet_po_sync_json")
                db.commit()
            finally:
                db.close()

            # Sync #2: 9003 returns status=3 -> all suppliers completed -> order transitions to "received"!
            po_state["rows"] = [
                {"id": 9003, "code": "PN000003", "branchId": 181055, "status": 3, "statusValue": "Đã nhập hàng", "supplierName": "SupB", "purchaseOrderDetails": []},
            ]
            sync2 = client.post("/api/v1/pos-sync/run", headers=headers)
            assert sync2.status_code == 200, sync2.text

            db = app.state.session_factory()
            try:
                o2 = db.query(PurchaseOrder).filter(PurchaseOrder.id == order_id).one()
                assert o2.kiotviet_po_sync_json["SupB"]["status"] == "completed"
                assert o2.kiotviet_po_sync_json["SupB"]["completed_at"] is not None
                assert o2.status == "received"
                assert o2.received_at is not None
            finally:
                db.close()
    finally:
        app.state.engine.dispose()


def test_staff_forbidden_on_discover_demo_and_config_update(tmp_path: Path) -> None:
    """Verify staff users get 403 on KiotViet discover, demo activation, and config update endpoints."""
    from api.auth import hash_password
    from api.models import User

    app, _settings = _make_test_app_client(tmp_path, "kv_rbac.db")
    try:
        with TestClient(app) as client:
            _owner_headers, reg = _register_store_owner(client, identifier="rbac_owner@example.com")
            store_id = reg["store"]["id"]

            # Create a staff user linked to the same store
            db = app.state.session_factory()
            try:
                staff_user = User(
                    identifier="rbac_staff@example.com",
                    password_hash=hash_password("StaffPass123!"),
                    full_name="Nhân viên Kho",
                    role="staff",
                    store_id=store_id,
                    is_active=True,
                )
                db.add(staff_user)
                db.commit()
            finally:
                db.close()

            login_resp = client.post(
                "/api/v1/auth/login",
                json={"identifier": "rbac_staff@example.com", "password": "StaffPass123!"},
            )
            assert login_resp.status_code == 200, login_resp.text
            staff_headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

            # Staff can read /auth/me (including pos_sync_summary)
            me_resp = client.get("/api/v1/auth/me", headers=staff_headers)
            assert me_resp.status_code == 200, me_resp.text
            assert "pos_sync_summary" in me_resp.json()["store"]

            # Removed /pos-sync/demo returns 404; staff MUST be forbidden (403) on discover and config
            assert (
                client.post(
                    "/api/v1/pos-sync/discover",
                    headers=staff_headers,
                    json={"retailer_name": "taphoa", "client_id": "cid", "client_secret": "csec"},
                ).status_code
                == 403
            )
            assert client.post("/api/v1/pos-sync/demo", headers=staff_headers).status_code == 404
            assert (
                client.put(
                    "/api/v1/pos-sync/config",
                    headers=staff_headers,
                    json={"provider": "kiotviet", "retailer_name": "taphoa", "branch_id": 181055},
                ).status_code
                == 403
            )
            assert client.get("/api/v1/pos-sync/config", headers=staff_headers).status_code == 403
    finally:
        app.state.engine.dispose()


def test_pos_sync_config_promotes_default_store_name_without_overwriting_custom(tmp_path):
    app, _settings = _make_test_app_client(tmp_path, "kv_promote_store_name.db")
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "identifier": "promote_owner@example.com",
                    "password": "Password123!",
                    "full_name": "Chị Lan",
                    "pos_source": "kiotviet",
                },
            )
            assert reg.status_code == 201, reg.text
            assert reg.json()["store"]["name"] == "Cửa hàng của bạn"
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            # Saving test-mode config is rejected (400) and MUST NOT overwrite the default store name
            test_mode_resp = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "testshop",
                    "use_test_mode": True,
                },
            )
            assert test_mode_resp.status_code == 400, test_mode_resp.text
            assert client.get("/api/v1/auth/me", headers=headers).json()["store"]["name"] == "Cửa hàng của bạn"

            # Saving a live KiotViet connection promotes default Store.name -> retailer_name
            live_resp = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "taphoacolan",
                    "client_id": "cid-live",
                    "client_secret": "csec-live",
                    "use_test_mode": False,
                },
            )
            assert live_resp.status_code == 200, live_resp.text
            assert client.get("/api/v1/auth/me", headers=headers).json()["store"]["name"] == "taphoacolan"

            # Once owner sets a custom Vietnamese store name, later POS config saves MUST preserve it
            patch_resp = client.patch(
                "/api/v1/store",
                headers=headers,
                json={"name": "Tạp hóa Cô Lan"},
            )
            assert patch_resp.status_code == 200, patch_resp.text

            update_resp = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "taphoacolan2",
                    "use_test_mode": False,
                },
            )
            assert update_resp.status_code == 200, update_resp.text
            assert client.get("/api/v1/auth/me", headers=headers).json()["store"]["name"] == "Tạp hóa Cô Lan"
    finally:
        app.state.engine.dispose()
