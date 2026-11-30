"""Milestone 2 API tests: Import Preview, Atomic Commit guards, Partial Updates, Rollback & Pruning."""
from __future__ import annotations

from datetime import timedelta
import io
from pathlib import Path

import openpyxl
import pytest

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx_bytes(headers: list[str], rows: list[list], sheet_name: str = "Sheet1") -> bytes:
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


def _sapo_sales_xlsx(rows: list[list]) -> bytes:
    return _xlsx_bytes(
        ["Ngày tạo đơn", "Mã đơn hàng", "Mã SKU", "Tên sản phẩm", "Đơn vị", "SL bán", "Đơn giá", "Thành tiền sau CK", "Đơn giá vốn"],
        rows,
        sheet_name="Lich_su_ban_hang",
    )


def _sapo_stock_xlsx(rows: list[list], include_date_col: bool = True) -> bytes:
    headers = ["Mã SKU", "Đơn vị", "Tồn cuối"] + (["Ngày chốt tồn"] if include_date_col else [])
    return _xlsx_bytes(headers, rows, sheet_name="Ton_kho")


def _terms_xlsx(rows: list[list]) -> bytes:
    return _xlsx_bytes(
        ["Mã hàng", "ĐVT", "Giá nhập hiện tại", "Số ĐVT mỗi kiện", "SL đặt tối thiểu", "Nhà cung cấp"],
        rows,
        sheet_name="Dieu_kien_nhap",
    )


def _make_month_sales(sku: str = "COCA", start_day: int = 1, end_day: int = 20, month: str = "2026-10") -> list[list]:
    return [
        [f"{month}-{d:02d}", f"HD_{month}_{d:02d}", sku, f"SP {sku}", "Lon", 4, 10000, 40000, 7500]
        for d in range(start_day, end_day + 1)
    ]


def test_preview_does_not_mutate_active_state_and_commit_is_wysiwyg(
    client, db_session, auth_headers_factory
) -> None:
    from api.models import DatasetPreviewSession, DatasetUpload, Store

    headers = auth_headers_factory("0982000001", "Preview Shop")
    sales = _sapo_sales_xlsx(_make_month_sales("COCA", 1, 20, "2026-10"))
    stock = _sapo_stock_xlsx([["COCA", "Lon", 15, "2026-10-20"]])

    prev_resp = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={
            "sales_file": ("sales.xlsx", sales, _XLSX_MIME),
            "stock_file": ("stock.xlsx", stock, _XLSX_MIME),
        },
    )
    assert prev_resp.status_code == 200, prev_resp.text
    preview = prev_resp.json()
    assert preview["status"] == "pending"
    assert preview["can_commit"] is True
    assert preview["base_dataset_version"] == 1
    assert preview["ready_skus_count"] == 1
    assert preview["observed_sales_days"] == 20
    assert preview["readiness_status"] == "short_history"

    # Active store must still be completely untouched before commit
    store = db_session.query(Store).filter(Store.name == "Preview Shop").one()
    assert store.active_upload_id is None
    assert store.dataset_version == 1
    assert db_session.query(DatasetUpload).filter(DatasetUpload.store_id == store.id).count() == 0

    prev_row = db_session.query(DatasetPreviewSession).filter(DatasetPreviewSession.id == preview["preview_id"]).one()
    staged_file = Path(prev_row.storage_dir) / "sales_sales.xlsx"
    assert staged_file.is_file()

    # Commit preview
    commit_resp = client.post(
        f"/api/v1/datasets/preview/{preview['preview_id']}/commit",
        headers=headers,
        json={"expected_dataset_version": preview["base_dataset_version"], "expected_bundle_sha256": preview["bundle_sha256"]},
    )
    assert commit_resp.status_code == 200, commit_resp.text
    committed = commit_resp.json()
    assert committed["status"] == "ready"
    assert committed["active_upload_id"] == committed["id"]
    assert committed["dataset_version"] == 2
    assert committed["readiness_status"] == preview["readiness_status"]
    assert committed["coverage_status"] == preview["coverage_status"]

    # Staged directory must be cleaned up after commit
    assert not staged_file.exists()

    # Dashboard forecast reliability exposes additive readiness & coverage fields
    fc_resp = client.get("/api/v1/forecast", headers=headers)
    assert fc_resp.status_code == 200, fc_resp.text
    rel = fc_resp.json()["reliability"]
    assert rel["readiness_status"] == "short_history"
    assert rel["coverage_status"] == "partial"
    assert rel["observed_sales_days"] == 20

    # Auth /me and /store expose dataset_version & active_dataset_summary, and onboarding recognizes Excel/Sapo data
    me_resp = client.get("/api/v1/auth/me", headers=headers)
    assert me_resp.status_code == 200, me_resp.text
    me_store = me_resp.json()["store"]
    assert me_store["dataset_version"] >= 2
    assert me_store["active_dataset_summary"]["upload_id"] == committed["id"]
    assert me_store["active_dataset_summary"]["pos_source"] == "sapo"
    assert me_store["active_dataset_summary"]["stock_date"] == "2026-10-20"
    assert me_store["active_dataset_summary"]["readiness_status"] == "short_history"

    onb_resp = client.get("/api/v1/store/onboarding", headers=headers)
    assert onb_resp.status_code == 200, onb_resp.text
    connect_step = next(s for s in onb_resp.json()["steps"] if s["key"] == "connect_kiotviet")
    assert connect_step["completed"] is True


def test_preview_commit_guards_two_tab_race_expiry_tamper_and_idempotency(
    client, db_session, auth_headers_factory
) -> None:
    from api.models import DatasetPreviewSession, DatasetUpload, Store, utcnow

    headers = auth_headers_factory("0982000002", "Race Guards Shop")
    sales_1 = _sapo_sales_xlsx(_make_month_sales("COCA", 1, 15, "2026-10"))
    stock_1 = _sapo_stock_xlsx([["COCA", "Lon", 12, "2026-10-15"]])

    # Seed V1 via preview + commit
    p1 = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={"sales_file": ("s1.xlsx", sales_1, _XLSX_MIME), "stock_file": ("st1.xlsx", stock_1, _XLSX_MIME)},
    ).json()
    c1 = client.post(f"/api/v1/datasets/preview/{p1['preview_id']}/commit", headers=headers)
    assert c1.status_code == 200

    # Two-tab race: Tab A & Tab B both preview at version=2
    sales_a = _sapo_sales_xlsx(_make_month_sales("COCA", 16, 18, "2026-10"))
    sales_b = _sapo_sales_xlsx(_make_month_sales("COCA", 16, 20, "2026-10"))
    stock_2 = _sapo_stock_xlsx([["COCA", "Lon", 20, "2026-10-20"]])

    pa = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={"sales_file": ("sa.xlsx", sales_a, _XLSX_MIME), "stock_file": ("st2.xlsx", stock_2, _XLSX_MIME)},
    ).json()
    pb = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={"sales_file": ("sb.xlsx", sales_b, _XLSX_MIME), "stock_file": ("st2.xlsx", stock_2, _XLSX_MIME)},
    ).json()
    assert pa["base_dataset_version"] == pb["base_dataset_version"] == 2

    # Tab B commits with Idempotency-Key
    cb = client.post(
        f"/api/v1/datasets/preview/{pb['preview_id']}/commit",
        headers={**headers, "Idempotency-Key": "tab-b-key-1"},
        json={"expected_dataset_version": 2},
    )
    assert cb.status_code == 200, cb.text
    b_upload_id = cb.json()["id"]

    # Idempotent replay returns same upload_id cleanly without creating another upload
    cb_replay = client.post(
        f"/api/v1/datasets/preview/{pb['preview_id']}/commit",
        headers={**headers, "Idempotency-Key": "tab-b-key-1"},
    )
    assert cb_replay.status_code == 200
    assert cb_replay.json()["id"] == b_upload_id

    # Double commit WITHOUT matching Idempotency-Key returns 409 Conflict
    cb_dup = client.post(f"/api/v1/datasets/preview/{pb['preview_id']}/commit", headers=headers)
    assert cb_dup.status_code == 409

    # Tab A tries to commit stale Preview A -> 409 Conflict
    ca = client.post(f"/api/v1/datasets/preview/{pa['preview_id']}/commit", headers=headers)
    assert ca.status_code == 409

    # Wrong expected_dataset_version guard -> 409 Conflict
    pc = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={"sales_file": ("sc.xlsx", sales_b, _XLSX_MIME), "stock_file": ("st3.xlsx", stock_2, _XLSX_MIME)},
    ).json()
    wrong_ver = client.post(
        f"/api/v1/datasets/preview/{pc['preview_id']}/commit",
        headers=headers,
        json={"expected_dataset_version": 999},
    )
    assert wrong_ver.status_code == 409

    # Tampered staged preview file -> 409 Conflict
    pc_row = db_session.query(DatasetPreviewSession).filter(DatasetPreviewSession.id == pc["preview_id"]).one()
    staged_stock = Path(pc_row.storage_dir) / "stock_st3.xlsx"
    assert staged_stock.is_file()
    staged_stock.write_bytes(staged_stock.read_bytes() + b"\x00tamper")
    tamper_resp = client.post(f"/api/v1/datasets/preview/{pc['preview_id']}/commit", headers=headers)
    assert tamper_resp.status_code == 409

    # Expired preview (>30m) -> 410 Gone and removes staged files
    p_exp = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={"sales_file": ("sd.xlsx", sales_b, _XLSX_MIME), "stock_file": ("st4.xlsx", stock_2, _XLSX_MIME)},
    ).json()
    exp_row = db_session.query(DatasetPreviewSession).filter(DatasetPreviewSession.id == p_exp["preview_id"]).one()
    exp_staged = Path(exp_row.storage_dir) / "sales_sd.xlsx"
    assert exp_staged.is_file()
    exp_row.expires_at = utcnow() - timedelta(minutes=5)
    db_session.commit()

    exp_resp = client.post(f"/api/v1/datasets/preview/{p_exp['preview_id']}/commit", headers=headers)
    assert exp_resp.status_code == 410
    assert not exp_staged.exists()

    store = db_session.query(Store).filter(Store.name == "Race Guards Shop").one()
    assert store.active_upload_id == b_upload_id
    assert db_session.query(DatasetUpload).filter(DatasetUpload.store_id == store.id).count() == 2


def test_partial_updates_stock_sales_terms_preserve_stock_date_and_handle_transitions(
    client, db_session, auth_headers_factory
) -> None:
    from api.models import PosConnection, PurchaseOrder, Store, StoreSkuOverride

    headers = auth_headers_factory("0982000003", "Partial Shop")
    store = db_session.query(Store).filter(Store.name == "Partial Shop").one()

    # Start in demo mode + create demo PO & POS-* override + enabled KiotViet auto-sync
    demo_resp = client.post("/api/v1/datasets/demo", headers=headers)
    assert demo_resp.status_code == 200
    db_session.refresh(store)
    demo_up_id = store.active_upload_id
    demo_ver = store.dataset_version
    assert store.is_demo_mode is True

    db_session.add(
        PurchaseOrder(
            store_id=store.id,
            upload_id=demo_up_id,
            status="confirmed",
            horizon_days=7,
            budget_vnd=500000,
            total_cost_vnd=300000,
            item_count=1,
            approval_stamp="DEMO",
        )
    )
    db_session.add(
        StoreSkuOverride(store_id=store.id, sku="POS-DEMO1", supplier_name="Demo NCC")
    )
    conn = PosConnection(
        store_id=store.id,
        provider="kiotviet",
        retailer_name="demo",
        encrypted_credentials="enc",
        auto_sync_enabled=True,
    )
    db_session.add(conn)
    db_session.commit()

    # Demo -> Real Sapo preview shows cleanup & auto-sync pause warnings
    sales_1 = _sapo_sales_xlsx(_make_month_sales("COCA", 1, 20, "2026-10"))
    stock_1 = _sapo_stock_xlsx([["COCA", "Lon", 10, "2026-10-20"]])
    terms_1 = _terms_xlsx([["COCA", "Lon", 7500, 24, 5, "NCC A"]])

    p_real = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={
            "sales_file": ("s1.xlsx", sales_1, _XLSX_MIME),
            "stock_file": ("st1.xlsx", stock_1, _XLSX_MIME),
            "terms_file": ("t1.xlsx", terms_1, _XLSX_MIME),
        },
    )
    assert p_real.status_code == 200, p_real.text
    pj = p_real.json()
    assert pj["will_cleanup_demo_data"] is True
    assert pj["will_pause_kiotviet_auto_sync"] is True
    assert pj["base_dataset_version"] == demo_ver

    c_real = client.post(f"/api/v1/datasets/preview/{pj['preview_id']}/commit", headers=headers)
    assert c_real.status_code == 200, c_real.text
    assert c_real.json()["pos_auto_sync_paused"] is True

    db_session.expire_all()
    db_session.refresh(conn)
    assert conn.auto_sync_enabled is False
    assert db_session.query(StoreSkuOverride).filter(StoreSkuOverride.store_id == store.id).count() == 0
    assert db_session.query(PurchaseOrder).filter(PurchaseOrder.upload_id == demo_up_id).count() == 0

    # Partial update 1: stock_only WITHOUT stock_date in file or form -> NEVER inferred from sales_through!
    stock_nodate = _sapo_stock_xlsx([["COCA", "Lon", 42]], include_date_col=False)
    p_st = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo", "update_scope": "stock_only"},
        files={"stock_file": ("st_only.xlsx", stock_nodate, _XLSX_MIME)},
    )
    assert p_st.status_code == 200, p_st.text
    assert p_st.json()["update_scope"] == "stock_only"
    assert p_st.json()["stock_date"] is None  # Critical rule: NOT "2026-10-20"
    assert p_st.json()["has_terms_file"] is True  # Carried forward from V1
    c_st = client.post(f"/api/v1/datasets/preview/{p_st.json()['preview_id']}/commit", headers=headers)
    assert c_st.status_code == 200
    assert c_st.json()["stock_date"] is None

    inv_resp = client.get("/api/v1/inventory", headers=headers)
    assert inv_resp.status_code == 200, inv_resp.text
    inv = inv_resp.json()
    coca_item = next(it for it in inv["items"] if it["sku"] == "COCA")
    assert coca_item["opening_stock"] == 42

    # Partial update 2: stock_only WITH explicit stock_date="2026-10-25", then sales_only -> keeps "2026-10-25"
    p_st2 = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo", "update_scope": "stock_only", "stock_date": "2026-10-25"},
        files={"stock_file": ("st_only2.xlsx", stock_nodate, _XLSX_MIME)},
    )
    assert p_st2.status_code == 200
    client.post(f"/api/v1/datasets/preview/{p_st2.json()['preview_id']}/commit", headers=headers)

    sales_delta = _sapo_sales_xlsx(_make_month_sales("COCA", 21, 28, "2026-10"))
    p_sa = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo", "update_scope": "sales_only"},
        files={"sales_file": ("s_delta.xlsx", sales_delta, _XLSX_MIME)},
    )
    assert p_sa.status_code == 200, p_sa.text
    assert p_sa.json()["stock_date"] == "2026-10-25"  # Carried forward cleanly, NOT overwritten by 2026-10-28
    assert p_sa.json()["observed_sales_days"] == 28
    c_sa = client.post(f"/api/v1/datasets/preview/{p_sa.json()['preview_id']}/commit", headers=headers)
    assert c_sa.status_code == 200

    # Partial update 3: terms_only -> preserves sales, stock (42), and stock_date ("2026-10-25")
    terms_2 = _terms_xlsx([["COCA", "Lon", 7600, 12, 12, "NCC B"]])
    p_tr = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo", "update_scope": "terms_only"},
        files={"terms_file": ("t2.xlsx", terms_2, _XLSX_MIME)},
    )
    assert p_tr.status_code == 200, p_tr.text
    assert p_tr.json()["stock_date"] == "2026-10-25"
    c_tr = client.post(f"/api/v1/datasets/preview/{p_tr.json()['preview_id']}/commit", headers=headers)
    assert c_tr.status_code == 200
    assert c_tr.json()["update_scope"] == "terms_only"


def test_history_rollback_flags_open_pos_and_cross_tenant_isolation(
    client, db_session, auth_headers_factory
) -> None:
    from api.models import PosConnection, PurchaseOrder, Store

    headers_a = auth_headers_factory("0982000004", "Tenant A")
    headers_b = auth_headers_factory("0982000005", "Tenant B")
    store_a = db_session.query(Store).filter(Store.name == "Tenant A").one()

    # Upload V1 (sapo)
    s1 = _sapo_sales_xlsx(_make_month_sales("COCA", 1, 20, "2026-10"))
    st1 = _sapo_stock_xlsx([["COCA", "Lon", 10, "2026-10-20"]])
    r1 = client.post(
        "/api/v1/datasets/upload",
        headers=headers_a,
        data={"pos_source": "sapo"},
        files={"sales_file": ("v1.xlsx", s1, _XLSX_MIME), "stock_file": ("st1.xlsx", st1, _XLSX_MIME)},
    )
    assert r1.status_code == 200
    v1_id = r1.json()["id"]

    # Create open PO + KiotViet auto-sync enabled, then upload V2 (kiotviet, confirm_source_switch)
    open_po = PurchaseOrder(
        store_id=store_a.id,
        upload_id=v1_id,
        status="confirmed",
        horizon_days=7,
        budget_vnd=500000,
        total_cost_vnd=200000,
        item_count=1,
        approval_stamp="PO-OPEN",
    )
    db_session.add(open_po)
    conn = PosConnection(
        store_id=store_a.id,
        provider="kiotviet",
        retailer_name="ta",
        encrypted_credentials="enc",
        auto_sync_enabled=True,
    )
    db_session.add(conn)
    db_session.commit()
    open_po_id = open_po.id

    r2 = client.post(
        "/api/v1/datasets/upload",
        headers=headers_a,
        data={"pos_source": "kiotviet", "confirm_source_switch": "true", "import_mode": "replace_all"},
        files={
            "sales_file": ("v2.xlsx", _sapo_sales_xlsx(_make_month_sales("PEPSI", 1, 20, "2026-10")), _XLSX_MIME),
            "stock_file": ("st2.xlsx", _sapo_stock_xlsx([["PEPSI", "Lon", 25, "2026-10-20"]]), _XLSX_MIME),
        },
    )
    assert r2.status_code == 200
    v2_id = r2.json()["id"]

    # Tenant B cannot preview-report, commit, rollback, or error-report Tenant A's records
    pa = client.post(
        "/api/v1/datasets/preview",
        headers=headers_a,
        data={"pos_source": "sapo", "update_scope": "stock_only"},
        files={"stock_file": ("st_p.xlsx", st1, _XLSX_MIME)},
    ).json()
    assert client.get(f"/api/v1/datasets/preview/{pa['preview_id']}/report", headers=headers_b).status_code == 404
    assert client.post(f"/api/v1/datasets/preview/{pa['preview_id']}/commit", headers=headers_b).status_code == 404
    assert client.post(f"/api/v1/datasets/{v1_id}/activate", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/datasets/{v1_id}/error-report", headers=headers_b).status_code == 404

    # History lists both V2 (active) and V1 (eligible)
    hist_resp = client.get("/api/v1/datasets/history", headers=headers_a)
    assert hist_resp.status_code == 200
    hist = {item["id"]: item for item in hist_resp.json()}
    assert hist[v2_id]["is_active"] is True
    assert hist[v1_id]["is_active"] is False
    assert hist[v1_id]["can_activate"] is True

    # Rollback to V1 (sapo) -> pauses KiotViet auto_sync & flags open PO without deleting it
    rb = client.post(f"/api/v1/datasets/{v1_id}/activate", headers=headers_a)
    assert rb.status_code == 200, rb.text
    rb_data = rb.json()
    assert rb_data["active_upload_id"] == v1_id
    assert rb_data["previous_upload_id"] == v2_id
    assert rb_data["pos_auto_sync_paused"] is True
    assert rb_data["open_po_review_count"] == 1
    assert rb_data["open_po_ids"] == [open_po_id]

    db_session.expire_all()
    db_session.refresh(open_po)
    db_session.refresh(conn)
    assert conn.auto_sync_enabled is False
    assert open_po.audit_payload_json.get("needs_review_after_rollback") is True
    assert open_po.audit_payload_json.get("rollback_target_upload_id") == v1_id


def test_error_report_sanitized_zero_pii_and_pruning_protects_open_po_versions(
    client, db_session, auth_headers_factory, test_settings
) -> None:
    from api.models import DatasetUpload, PurchaseOrder, Store
    from api.services.dataset_import_service import prune_old_dataset_versions

    headers = auth_headers_factory("0982000006", "Report Prune Shop")
    store = db_session.query(Store).filter(Store.name == "Report Prune Shop").one()

    # Upload with PII column & formula injection payload in reconciliation product/SKU
    sales_xlsx = _xlsx_bytes(
        [
            "Ngày tạo đơn", "Mã đơn hàng", "Mã SKU", "Tên sản phẩm", "Đơn vị",
            "SL bán", "Đơn giá", "Thành tiền sau CK", "Đơn giá vốn", "Số điện thoại", "Tên khách hàng",
        ],
        [
            ["2026-10-01", "HD1", "COCA", "Coca", "Lon", 5, 10000, 50000, 7500, "0988777666", "Cô Lan Bí Mật"],
            ["2026-10-02", "HD2", "=CMD|' /C calc'!A0", "Bad Formula", "Lon", 2, 10000, 20000, 7500, "0988777666", "Cô Lan Bí Mật"],
        ],
    )
    stock_xlsx = _sapo_stock_xlsx([["COCA", "Lon", 10, "2026-10-02"]])

    prev_resp = client.post(
        "/api/v1/datasets/preview",
        headers=headers,
        data={"pos_source": "sapo"},
        files={"sales_file": ("formula_pii.xlsx", sales_xlsx, _XLSX_MIME), "stock_file": ("st.xlsx", stock_xlsx, _XLSX_MIME)},
    )
    assert prev_resp.status_code == 200, prev_resp.text
    preview_id = prev_resp.json()["preview_id"]

    # Preview report must be valid sanitized .xlsx without PII or active =CMD formulas
    rep_resp = client.get(f"/api/v1/datasets/preview/{preview_id}/report", headers=headers)
    assert rep_resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(rep_resp.content), data_only=False)
    try:
        all_cells = [
            str(cell or "")
            for sname in wb.sheetnames
            for row in wb[sname].iter_rows(values_only=True)
            for cell in row
        ]
    finally:
        wb.close()
    joined = "\n".join(all_cells)
    assert "0988777666" not in joined
    assert "Cô Lan Bí Mật" not in joined
    assert not any(c.startswith("=") for c in all_cells)

    # Commit V1 and verify upload error-report endpoint too
    c1 = client.post(f"/api/v1/datasets/preview/{preview_id}/commit", headers=headers)
    assert c1.status_code == 200
    u1_id = c1.json()["id"]
    up_rep = client.get(f"/api/v1/datasets/{u1_id}/error-report", headers=headers)
    assert up_rep.status_code == 200
    assert len(up_rep.content) > 100

    # Create 3 more uploads (V2 unreferenced, V3 recent, V4 active); attach open PO to V1
    db_session.add(
        PurchaseOrder(
            store_id=store.id,
            upload_id=u1_id,
            status="confirmed",
            horizon_days=7,
            budget_vnd=100000,
            total_cost_vnd=50000,
            item_count=1,
            approval_stamp="KEEP-U1",
        )
    )
    db_session.commit()

    clean_sales = _sapo_sales_xlsx(_make_month_sales("COCA", 1, 10, "2026-10"))
    u2_id = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "import_mode": "replace_all"},
        files={"sales_file": ("u2.xlsx", clean_sales, _XLSX_MIME), "stock_file": ("st2.xlsx", stock_xlsx, _XLSX_MIME)},
    ).json()["id"]
    u3_id = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "import_mode": "replace_all"},
        files={"sales_file": ("u3.xlsx", clean_sales, _XLSX_MIME), "stock_file": ("st3.xlsx", stock_xlsx, _XLSX_MIME)},
    ).json()["id"]
    u4_id = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "sapo", "import_mode": "replace_all"},
        files={"sales_file": ("u4.xlsx", clean_sales, _XLSX_MIME), "stock_file": ("st4.xlsx", stock_xlsx, _XLSX_MIME)},
    ).json()["id"]

    u2_dir = Path(db_session.query(DatasetUpload).filter(DatasetUpload.id == u2_id).one().storage_dir)
    assert u2_dir.is_dir()

    pruned_count = prune_old_dataset_versions(
        db=db_session,
        settings=test_settings,
        store_id=store.id,
        keep_count=2,
    )
    assert pruned_count == 1
    remaining_ids = {
        r.id for r in db_session.query(DatasetUpload).filter(DatasetUpload.store_id == store.id).all()
    }
    assert remaining_ids == {u1_id, u3_id, u4_id}
    assert not u2_dir.exists()
