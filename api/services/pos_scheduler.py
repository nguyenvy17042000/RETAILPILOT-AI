"""Shared POS sync executor and automated nightly scheduler (UTC+7 Vietnam time)."""
from __future__ import annotations

import copy
from datetime import date, datetime, timedelta, timezone
import logging
import math
from pathlib import Path
import signal
import sys
import threading
import time
from typing import Any, Callable
import urllib.error

from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from api.auth import as_utc, effective_subscription_status
from api.config import Settings
from api.models import (
    AnalysisSnapshot,
    DatasetUpload,
    PosConnection,
    PurchaseOrder,
    Store,
    StoreSkuOverride,
    Subscription,
    SystemHeartbeat,
    User,
    utcnow,
)
from api.schemas import PosSyncRunResponse, SyncDiagnosticsOut
from api.services.dataset_import_service import build_snapshot_from_dict, purge_expired_previews
from api.services.engine_adapter import run_upload_analysis
from api.services.pos_adapters import normalize_pos_file
from api.services.pos_sync_progress import (
    PosSyncAlreadyRunningError,
    advance_sync_stage,
    begin_sync_progress,
    fail_sync_progress,
    finish_sync_progress,
)
from api.services.pos_sync_service import (
    KIOTVIET_API_BASE,
    KIOTVIET_INITIAL_BACKFILL_DAYS,
    _generate_local_test_pos_bundle,
    _kiotviet_get_json,
    _kiotviet_get_token,
    decrypt_credentials,
    fetch_pos_bundle,
)
from api.services.storage_service import persist_upload_bundle, read_persisted_upload_file
from api.services.trial_service import activate_trial_if_pending

logger = logging.getLogger("retailpilot.pos_scheduler")

VN_TZ = timezone(timedelta(hours=7))
SCHEDULER_HEARTBEAT_SERVICE_NAME = "pos_scheduler"


class PosSyncExecutionError(RuntimeError):
    """Raised when fetching data from the upstream POS provider fails."""


def _resolve_conn_branch_name(conn: PosConnection) -> str:
    """Resolve target branch display name from conn.branch_name or cached branch list."""
    direct = str(conn.branch_name or "").strip()
    if direct:
        return direct
    if conn.branch_id is not None and isinstance(conn.branches_cache_json, list):
        for entry in conn.branches_cache_json:
            if not isinstance(entry, dict):
                continue
            try:
                if int(entry.get("id")) == int(conn.branch_id):
                    name = str(entry.get("name") or "").strip()
                    if name:
                        return name
            except (TypeError, ValueError):
                continue
    return ""


def _load_previous_pos_sales_bytes(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    conn: PosConnection,
) -> bytes | None:
    """Load the store's latest ready POS sales file bytes so repeat syncs run fast 14-day incremental merge."""
    if conn.use_test_mode or conn.last_sync_status != "ready" or store.active_upload_id is None:
        return None
    prev_upload = db.scalar(
        select(DatasetUpload).where(
            DatasetUpload.id == store.active_upload_id,
            DatasetUpload.store_id == store.id,
            DatasetUpload.status == "ready",
            DatasetUpload.pos_source == conn.provider,
            DatasetUpload.is_demo.is_(False),
        )
    )
    if prev_upload is None:
        return None

    # Force a fresh 12-month backfill whenever the selected branch differs from the previous upload's branch
    target_branch_name = _resolve_conn_branch_name(conn)
    prev_branch = str(prev_upload.branch or "").strip()
    if target_branch_name and prev_branch and target_branch_name.lower() != prev_branch.lower():
        return None
    prev_diag = conn.last_sync_diagnostics_json if isinstance(conn.last_sync_diagnostics_json, dict) else {}
    prev_diag_branch = str(prev_diag.get("branch_name") or "").strip()
    if target_branch_name and prev_diag_branch and target_branch_name.lower() != prev_diag_branch.lower():
        return None

    filenames = prev_upload.filenames_json if isinstance(prev_upload.filenames_json, dict) else {}
    sales_name = str(filenames.get("sales") or "").strip()
    if not sales_name:
        return None
    return read_persisted_upload_file(
        settings=settings,
        storage_dir=prev_upload.storage_dir,
        orig_name=sales_name,
        kind="sales",
    )


def _find_ready_demo_template(db: Session) -> tuple[DatasetUpload, AnalysisSnapshot] | None:
    """Return an existing ready 7.5-month demo upload & snapshot to clone in O(1) without recomputing ML."""
    rows = db.execute(
        select(DatasetUpload, AnalysisSnapshot)
        .join(AnalysisSnapshot, AnalysisSnapshot.upload_id == DatasetUpload.id)
        .where(
            DatasetUpload.is_demo.is_(True),
            DatasetUpload.status == "ready",
        )
        .order_by(DatasetUpload.id.desc())
        .limit(1)
    ).first()
    if rows is None:
        return None
    return rows[0], rows[1]


def activate_store_demo_dataset(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    now_utc: datetime | None = None,
) -> PosSyncRunResponse:
    """Activate built-in 7.5-month grocery demo dataset before live KiotViet connection."""
    now = as_utc(now_utc) or utcnow()

    # Fast path: clone an existing ready demo DatasetUpload & AnalysisSnapshot so onboarding never blocks ~25s on ML.
    template = _find_ready_demo_template(db)
    if template is not None:
        tpl_upload, tpl_snap = template
        upload = DatasetUpload(
            store_id=store.id,
            pos_source="kiotviet",
            is_demo=True,
            status="ready",
            data_sha256=tpl_upload.data_sha256,
            filenames_json=copy.deepcopy(tpl_upload.filenames_json or {}),
            storage_dir="",  # Never share disk/R2 storage_dir across cloned demo stores
            has_terms_file=bool(tpl_upload.has_terms_file),
            inventory_confirmed=bool(tpl_upload.inventory_confirmed),
            purchase_terms_confirmed=bool(tpl_upload.purchase_terms_confirmed),
            reconciliation_issues_json=copy.deepcopy(tpl_upload.reconciliation_issues_json or []),
            warnings_json=copy.deepcopy(tpl_upload.warnings_json or []),
            import_mode="replace_all",
            import_summary_json=copy.deepcopy(tpl_upload.import_summary_json or {}),
            branch=tpl_upload.branch,
            stock_date=tpl_upload.stock_date,
            update_scope="all",
            sales_coverage_start=tpl_upload.sales_coverage_start,
            sales_coverage_end=tpl_upload.sales_coverage_end,
            coverage_status=tpl_upload.coverage_status,
            readiness_status=tpl_upload.readiness_status,
            created_at=now,
        )
        db.add(upload)
        db.flush()

        db.add(
            AnalysisSnapshot(
                store_id=store.id,
                upload_id=upload.id,
                overview_json=copy.deepcopy(tpl_snap.overview_json or {}),
                sku_summary_json=copy.deepcopy(tpl_snap.sku_summary_json or []),
                forecast_json=copy.deepcopy(tpl_snap.forecast_json or {}),
                stock_and_terms_json=copy.deepcopy(tpl_snap.stock_and_terms_json or {}),
                short_history_fallback=bool(tpl_snap.short_history_fallback),
                created_at=now,
            )
        )

        store.active_upload_id = upload.id
        store.dataset_version = int(store.dataset_version or 1) + 1
        store.pos_source = "kiotviet"
        store.is_demo_mode = True
        db.add(store)
        db.commit()
        db.refresh(upload)

        return PosSyncRunResponse(
            ok=True,
            provider="kiotviet",
            mode="test",
            upload_id=upload.id,
            ready_skus_count=len(tpl_snap.sku_summary_json or []),
            synced_at=now,
            message="Đã bật dữ liệu tạp hóa mẫu (7,5 tháng) để bạn dùng thử trước khi kết nối KiotViet.",
        )

    # Cold-DB fallback: generate sample Excel bundle and run analysis once.
    sales_tuple, stock_tuple, terms_tuple = _generate_local_test_pos_bundle("kiotviet", store.name)

    norm_sales = normalize_pos_file(sales_tuple[0], sales_tuple[1], "sales", pos_source="kiotviet")
    norm_stock = normalize_pos_file(stock_tuple[0], stock_tuple[1], "stock", pos_source="kiotviet")
    norm_terms = normalize_pos_file(terms_tuple[0], terms_tuple[1], "terms", pos_source="kiotviet")

    bundle = run_upload_analysis(norm_sales, norm_stock, terms_file=norm_terms)

    filenames = {"sales": sales_tuple[0], "stock": stock_tuple[0], "terms": terms_tuple[0]}
    disk_files = {"sales": sales_tuple, "stock": stock_tuple, "terms": terms_tuple}

    upload = DatasetUpload(
        store_id=store.id,
        pos_source="kiotviet",
        is_demo=True,
        status=bundle.status,
        data_sha256=bundle.data_sha256,
        filenames_json=filenames,
        storage_dir="",
        has_terms_file=bundle.has_terms_file,
        inventory_confirmed=bundle.inventory_confirmed,
        purchase_terms_confirmed=bundle.purchase_terms_confirmed,
        reconciliation_issues_json=bundle.reconciliation_issues,
        warnings_json=bundle.warnings,
        branch=bundle.branch,
        stock_date=bundle.stock_date,
        update_scope="all",
        sales_coverage_start=bundle.sales_coverage_start,
        sales_coverage_end=bundle.sales_coverage_end,
        coverage_status=bundle.coverage_status,
        readiness_status=bundle.readiness_status,
        created_at=now,
    )
    db.add(upload)
    db.flush()

    try:
        upload.storage_dir = persist_upload_bundle(
            settings=settings,
            store_id=store.id,
            upload_id=upload.id,
            files=disk_files,
        )
    except Exception as exc:
        logger.warning("Demo bundle storage persist skipped for store %s: %s", store.id, exc)
        upload.storage_dir = ""

    db.add(
        build_snapshot_from_dict(
            store.id,
            upload.id,
            bundle.snapshot_dict,
            short_history_fallback=bundle.short_history_fallback,
        )
    )

    store.active_upload_id = upload.id
    store.dataset_version = int(store.dataset_version or 1) + 1
    store.pos_source = "kiotviet"
    store.is_demo_mode = True
    db.add(store)
    db.commit()
    db.refresh(upload)

    return PosSyncRunResponse(
        ok=bundle.status == "ready",
        provider="kiotviet",
        mode="test",
        upload_id=upload.id,
        ready_skus_count=len(bundle.ready_skus),
        synced_at=now,
        message="Đã bật dữ liệu tạp hóa mẫu (7,5 tháng) để bạn dùng thử trước khi kết nối KiotViet.",
    )


def reconcile_pushed_kiotviet_pos(
    *,
    db: Session,
    store_id: int,
    token: str,
    retailer: str,
    fetched_po_rows: list[dict[str, Any]],
    now_utc: datetime,
) -> int:
    """Reconcile tracked KiotViet draft POs against fetched /purchaseorders and fallback detail GET."""
    orders = db.scalars(
        select(PurchaseOrder).where(PurchaseOrder.store_id == store_id)
    ).all()

    candidate_orders = [
        order
        for order in orders
        if isinstance(order.kiotviet_po_sync_json, dict)
        and any(
            isinstance(entry, dict) and entry.get("status") == "draft"
            for entry in order.kiotviet_po_sync_json.values()
        )
    ]
    if not candidate_orders:
        return 0

    po_by_id: dict[int, dict[str, Any]] = {}
    for row in fetched_po_rows or []:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        try:
            po_by_id[int(row["id"])] = row
        except (TypeError, ValueError):
            continue

    now = as_utc(now_utc) or utcnow()
    updated_count = 0

    for order in candidate_orders:
        sync_map = dict(order.kiotviet_po_sync_json or {})
        order_changed = False

        for sup_key, raw_entry in list(sync_map.items()):
            if not isinstance(raw_entry, dict) or raw_entry.get("status") != "draft":
                continue
            try:
                po_id = int(raw_entry.get("po_id"))
            except (TypeError, ValueError):
                continue

            po_data = po_by_id.get(po_id)
            if po_data is None:
                if not token:
                    continue
                try:
                    po_data = _kiotviet_get_json(
                        f"{KIOTVIET_API_BASE}/purchaseorders/{po_id}",
                        token,
                        retailer,
                        max_retries=1,
                    )
                except urllib.error.HTTPError as exc:
                    if exc.code == 404:
                        po_data = {"id": po_id, "status": 4}
                    else:
                        logger.info(
                            "KiotViet PO %s reconciliation skipped (HTTP %s)", po_id, exc.code
                        )
                        continue
                except Exception as exc:
                    logger.info("KiotViet PO %s reconciliation skipped: %s", po_id, exc)
                    continue

            raw_status = po_data.get("status")
            try:
                st_int = int(raw_status) if raw_status is not None else -1
            except (TypeError, ValueError):
                st_int = -1
            status_text = str(po_data.get("statusValue") or "").strip().lower()

            if st_int == 3 or "đã nhập hàng" in status_text:
                entry = dict(raw_entry)
                entry["status"] = "completed"
                entry["completed_at"] = entry.get("completed_at") or now.isoformat()
                sync_map[sup_key] = entry
                order_changed = True
            elif st_int == 4 or any(tok in status_text for tok in ("hủy", "huy", "cancel")):
                entry = dict(raw_entry)
                entry["status"] = "cancelled"
                sync_map[sup_key] = entry
                order_changed = True

        supplier_names = [
            str(g.get("supplier") or "").strip()
            for g in (order.supplier_groups_json or [])
            if isinstance(g, dict) and str(g.get("supplier") or "").strip()
        ]
        all_completed = bool(supplier_names) and all(
            isinstance(sync_map.get(sup), dict) and sync_map[sup].get("status") == "completed"
            for sup in supplier_names
        )
        if all_completed and order.status != "received":
            order.status = "received"
            order.received_at = order.received_at or now
            order_changed = True

        if order_changed:
            order.kiotviet_po_sync_json = sync_map
            flag_modified(order, "kiotviet_po_sync_json")
            db.add(order)
            updated_count += 1

    if updated_count > 0:
        db.commit()
    return updated_count


_MAX_SYNC_HISTORY_ENTRIES = 20


def _extract_sync_history(conn: PosConnection) -> list[dict[str, Any]]:
    raw_diag = conn.last_sync_diagnostics_json
    if not isinstance(raw_diag, dict):
        return []
    raw_hist = raw_diag.get("_sync_history")
    if not isinstance(raw_hist, list):
        return []
    return [dict(item) for item in raw_hist if isinstance(item, dict)]


def _append_sync_history_entry(
    base_diag: dict[str, Any] | None,
    prior_history: list[dict[str, Any]],
    entry: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(base_diag) if isinstance(base_diag, dict) else {}
    merged["_sync_history"] = [entry, *prior_history][:_MAX_SYNC_HISTORY_ENTRIES]
    return merged


def _extract_item_demand(meta_entry: dict[str, Any], item_obj: Any = None) -> float | None:
    """Extract numeric demand from horizon metadata or optimizer item object."""
    for key in (
        "forecast_demand",
        "demand",
        "avg_daily_demand",
        "daily_demand",
        "forecast_daily",
        "predicted_demand",
        "expected_demand",
        "horizon_demand",
        "forecast_qty",
        "demand_7d",
        "demand_horizon",
        "avg_daily_sales",
        "daily_sales",
    ):
        raw_val = meta_entry.get(key)
        if raw_val is not None:
            try:
                val = float(raw_val)
                if not math.isnan(val) and not math.isinf(val):
                    return val
            except (TypeError, ValueError):
                continue
    if item_obj is not None:
        for attr in (
            "demand",
            "expected_demand",
            "forecast_demand",
            "daily_demand",
            "avg_daily_demand",
            "mean_demand",
        ):
            raw_attr = getattr(item_obj, attr, None)
            if raw_attr is not None:
                try:
                    val = float(raw_attr)
                    if not math.isnan(val) and not math.isinf(val):
                        return val
                except (TypeError, ValueError):
                    continue
    return None


def _collect_urgent_low_stock_items(
    *,
    db: Session,
    store: Store,
    bundle: Any,
) -> list[tuple[float, float, str]]:
    """Return sorted urgent low-stock items: (days_of_cover, demand, display_name)."""
    urgent: list[tuple[float, float, str]] = []
    horizon_days = store.default_horizon_days if store.default_horizon_days in {7, 14, 30} else 7

    ctx_meta: dict[str, Any] = {}
    item_by_sku: dict[str, Any] = {}
    classify_fn: Callable[[dict[str, Any]], str] | None = None
    try:
        from api.routers.dashboard import _classify_inventory_status, _prepare_horizon_context

        classify_fn = _classify_inventory_status
        ctx = _prepare_horizon_context(db, store, horizon_days)
        if isinstance(getattr(ctx, "meta", None), dict):
            ctx_meta = ctx.meta
        for it in getattr(ctx, "items", None) or []:
            it_sku = None
            for attr in ("sku", "code", "id", "item_id"):
                val = getattr(it, attr, None)
                if val:
                    it_sku = str(val).strip()
                    break
            if not it_sku and isinstance(it, dict):
                it_sku = str(it.get("sku") or "").strip()
            if it_sku:
                item_by_sku[it_sku] = it
    except Exception as exc:
        logger.debug("Falling back to bundle metadata for low-stock check (store_id=%s): %s", store.id, exc)

    entries: list[tuple[str, dict[str, Any], Any]] = []
    if ctx_meta:
        entries = [
            (str(sku_key), raw_entry, item_by_sku.get(str(sku_key)))
            for sku_key, raw_entry in ctx_meta.items()
            if isinstance(raw_entry, dict)
        ]
    else:
        raw_meta = getattr(bundle, "meta", None)
        if isinstance(raw_meta, dict):
            entries = [
                (str(k), v, None) for k, v in raw_meta.items() if isinstance(v, dict)
            ]
        elif isinstance(raw_meta, list):
            entries = [
                (str(v.get("sku") or ""), v, None)
                for v in raw_meta
                if isinstance(v, dict)
            ]
        else:
            snap_dict = getattr(bundle, "snapshot_dict", None)
            if isinstance(snap_dict, dict) and isinstance(snap_dict.get("sku_summary"), list):
                entries = [
                    (str(v.get("sku") or ""), v, None)
                    for v in snap_dict["sku_summary"]
                    if isinstance(v, dict)
                ]

    for sku_key, raw_entry, item_obj in entries:
        raw_doc = raw_entry.get("days_of_cover")
        if raw_doc is None:
            continue
        try:
            doc = float(raw_doc)
        except (TypeError, ValueError):
            continue
        if math.isnan(doc) or math.isinf(doc) or doc < 0.0 or doc >= 2.0:
            continue

        demand = _extract_item_demand(raw_entry, item_obj)
        if demand is not None:
            if demand <= 0.0:
                continue
        elif ctx_meta and classify_fn is not None:
            if classify_fn(raw_entry) != "low":
                continue
        else:
            continue

        item_name = str(
            raw_entry.get("name")
            or raw_entry.get("product_name")
            or raw_entry.get("sku_name")
            or (getattr(item_obj, "name", None) if item_obj is not None else None)
            or sku_key
        ).strip()
        if item_name:
            urgent.append((doc, demand or 0.0, item_name))

    urgent.sort(key=lambda row: (row[0], -row[1], row[2].lower()))
    return urgent


def _friendly_pos_sync_failure_reason(
    exc: Exception,
    *,
    settings: Settings | None = None,
) -> str:
    """Convert raw POS sync exceptions into clear, non-technical Vietnamese for shop owners."""
    cleaned = (_sanitize_scheduler_error(str(exc), settings=settings) or "").strip()
    lowered = cleaned.lower()
    if any(tok in lowered for tok in ("401", "403", "xác thực", "unauthorized", "invalid_client", "invalid client")):
        return (
            "Thông tin kết nối KiotViet (Tên gian hàng, Client ID hoặc Mã bảo mật) "
            "chưa khớp hoặc đã thay đổi trên KiotViet."
        )
    if any(tok in lowered for tok in ("429", "giới hạn", "rate limit", "too many")):
        return "KiotViet đang tạm giới hạn số lần truy cập. Bạn có thể bấm đồng bộ lại sau ít phút."
    if any(tok in lowered for tok in ("timeout", "timed out", "thời gian", "502", "503", "504", "urlopen", "connection")):
        return "Kết nối tới KiotViet tạm thời bị gián đoạn hoặc phản hồi chậm vào ban đêm."
    if not cleaned or any(tok in lowered for tok in ("http ", "traceback", "sql", "exception", "error")):
        return "Không thể kết nối tới gian hàng KiotViet trong phiên đồng bộ tự động ban đêm."
    return cleaned[:240]


def execute_store_pos_sync(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    conn: PosConnection,
    now_utc: datetime | None = None,
    force_full_backfill: bool = False,
    trigger_source: str = "manual",
) -> PosSyncRunResponse:
    """Pull POS data for one store, run analytics, persist bundle/snapshot, and update PosConnection."""
    begin_sync_progress(store.id)
    now = as_utc(now_utc) or utcnow()
    was_demo_mode = bool(store.is_demo_mode)
    prior_sync_history = _extract_sync_history(conn)
    creds = decrypt_credentials(conn.encrypted_credentials, settings)
    previous_sales_bytes = (
        None
        if force_full_backfill
        else _load_previous_pos_sales_bytes(
            db=db,
            settings=settings,
            store=store,
            conn=conn,
        )
    )
    used_incremental = previous_sales_bytes is not None
    resolved_sync_type = (
        "auto"
        if trigger_source == "auto"
        else ("full_backfill" if (force_full_backfill or not used_incremental) else "manual")
    )

    diagnostics_out: dict[str, Any] = {}
    po_rows_out: list[dict[str, Any]] = []
    branches_out: list[dict[str, Any]] = []
    suppliers_out: list[dict[str, Any]] = []

    try:
        try:
            mode, sales_tuple, stock_tuple, terms_tuple = fetch_pos_bundle(
                provider=conn.provider,
                retailer_name=conn.retailer_name or store.name,
                creds=creds,
                use_test_mode=bool(conn.use_test_mode),
                previous_sales_bytes=previous_sales_bytes,
                branch_id=conn.branch_id,
                diagnostics_out=diagnostics_out,
                po_rows_out=po_rows_out,
                branches_out=branches_out,
                suppliers_out=suppliers_out,
                progress_cb=lambda stage: advance_sync_stage(store.id, stage),
            )
        except Exception as exc:
            err_text = str(exc).strip()[:240]
            # Preserve store.active_upload_id and prior diagnostics; only record failed run in history.
            conn.last_synced_at = now
            conn.last_sync_status = "failed"
            conn.last_sync_message = f"Đồng bộ thất bại: {err_text}"
            conn.last_sync_diagnostics_json = _append_sync_history_entry(
                conn.last_sync_diagnostics_json,
                prior_sync_history,
                {
                    "synced_at": now.isoformat(),
                    "sync_type": resolved_sync_type,
                    "status": "failed",
                    "branch_name": _resolve_conn_branch_name(conn),
                    "synced_skus": 0,
                    "message": err_text or "Không kết nối được KiotViet.",
                },
            )
            flag_modified(conn, "last_sync_diagnostics_json")
            conn.updated_at = now
            db.add(conn)
            db.commit()
            raise PosSyncExecutionError(
                f"Không kéo được dữ liệu từ {conn.provider.upper()}: {exc}"
            ) from exc

        advance_sync_stage(store.id, "quality")
        norm_sales = normalize_pos_file(sales_tuple[0], sales_tuple[1], "sales", pos_source=conn.provider)
        norm_stock = normalize_pos_file(stock_tuple[0], stock_tuple[1], "stock", pos_source=conn.provider)
        norm_terms = (
            normalize_pos_file(terms_tuple[0], terms_tuple[1], "terms", pos_source=conn.provider)
            if terms_tuple is not None
            else None
        )

        advance_sync_stage(store.id, "forecast")
        pos_cov_start: str | None = None
        pos_cov_end: str | None = None
        if not conn.use_test_mode and mode != "test" and not diagnostics_out.get("data_truncated"):
            try:
                from src.cleaner import ingest_files as _ingest_for_dates

                quick_ds = _ingest_for_dates(norm_sales, keep_suspected_duplicates=True)
                if not quick_ds.clean_df.empty:
                    earliest_s = str(quick_ds.clean_df["date"].min())
                    latest_s = str(quick_ds.clean_df["date"].max())
                    today_iso = date.today().isoformat()
                    pos_cov_end = today_iso if today_iso >= latest_s else latest_s
                    if used_incremental:
                        prior_up = (
                            db.scalar(select(DatasetUpload).where(DatasetUpload.id == store.active_upload_id))
                            if store.active_upload_id is not None
                            else None
                        )
                        if (
                            prior_up is not None
                            and not prior_up.is_demo
                            and prior_up.sales_coverage_start
                            and prior_up.sales_coverage_start <= earliest_s
                        ):
                            pos_cov_start = prior_up.sales_coverage_start
                    else:
                        backfill_start = (date.today() - timedelta(days=KIOTVIET_INITIAL_BACKFILL_DAYS)).isoformat()
                        pos_cov_start = backfill_start if backfill_start <= earliest_s else earliest_s
            except Exception as cov_exc:
                logger.debug("Skipping verified POS coverage derivation for store_id=%s: %s", store.id, cov_exc)

        bundle = run_upload_analysis(
            norm_sales,
            norm_stock,
            terms_file=norm_terms,
            sales_coverage_start=pos_cov_start,
            sales_coverage_end=pos_cov_end,
        )

        forecast_payload = bundle.snapshot_dict.get("forecast") or {}
        if diagnostics_out:
            diagnostics_out["complete_months_count"] = len(forecast_payload.get("complete_months") or [])
            diagnostics_out["ml_available"] = bool(forecast_payload.get("ml_available", False))
            if not diagnostics_out.get("branch_name"):
                diagnostics_out["branch_name"] = _resolve_conn_branch_name(conn) or (bundle.branch or "")

        filenames = {"sales": sales_tuple[0], "stock": stock_tuple[0]}
        disk_files = {"sales": sales_tuple, "stock": stock_tuple}
        if terms_tuple is not None:
            filenames["terms"] = terms_tuple[0]
            disk_files["terms"] = terms_tuple

        upload = DatasetUpload(
            store_id=store.id,
            pos_source=conn.provider,
            is_demo=False,
            status=bundle.status,
            data_sha256=bundle.data_sha256,
            filenames_json=filenames,
            storage_dir="",
            has_terms_file=bundle.has_terms_file,
            inventory_confirmed=bundle.inventory_confirmed,
            purchase_terms_confirmed=bundle.purchase_terms_confirmed,
            reconciliation_issues_json=bundle.reconciliation_issues,
            warnings_json=bundle.warnings,
            import_mode="pos_sync",
            branch=bundle.branch,
            stock_date=bundle.stock_date,
            update_scope="all",
            sales_coverage_start=bundle.sales_coverage_start,
            sales_coverage_end=bundle.sales_coverage_end,
            coverage_status=bundle.coverage_status,
            readiness_status=bundle.readiness_status,
            created_at=now,
        )
        db.add(upload)
        db.flush()

        upload.storage_dir = persist_upload_bundle(
            settings=settings,
            store_id=store.id,
            upload_id=upload.id,
            files=disk_files,
        )
        db.add(
            build_snapshot_from_dict(
                store.id,
                upload.id,
                bundle.snapshot_dict,
                short_history_fallback=bundle.short_history_fallback,
            )
        )

        if bundle.status == "ready":
            store.active_upload_id = upload.id
            store.dataset_version = int(store.dataset_version or 1) + 1
            store.pos_source = conn.provider
            store.is_demo_mode = False
            db.add(store)

            # Demo-to-Live automatic cleanup: remove demo-only orders and POS-* overrides
            if not conn.use_test_mode and was_demo_mode:
                demo_upload_ids = list(
                    db.scalars(
                        select(DatasetUpload.id).where(
                            DatasetUpload.store_id == store.id,
                            DatasetUpload.is_demo.is_(True),
                        )
                    ).all()
                )
                if demo_upload_ids:
                    db.execute(
                        delete(PurchaseOrder).where(
                            PurchaseOrder.store_id == store.id,
                            PurchaseOrder.upload_id.in_(demo_upload_ids),
                        )
                    )
                existing_overrides = db.scalars(
                    select(StoreSkuOverride).where(StoreSkuOverride.store_id == store.id)
                ).all()
                for ov in existing_overrides:
                    if ov.sku.startswith("POS-"):
                        db.delete(ov)

        if branches_out:
            conn.branches_cache_json = branches_out
            flag_modified(conn, "branches_cache_json")
        if suppliers_out:
            conn.suppliers_cache_json = suppliers_out
            flag_modified(conn, "suppliers_cache_json")

        if not str(conn.branch_name or "").strip():
            resolved_bname = _resolve_conn_branch_name(conn)
            if not resolved_bname and bundle.branch:
                resolved_bname = str(bundle.branch).strip()
            if resolved_bname:
                conn.branch_name = resolved_bname

        if mode == "test":
            mode_label = "dữ liệu mẫu"
        elif used_incremental:
            mode_label = "cập nhật nhanh 14 ngày gần nhất"
        else:
            mode_label = "đồng bộ lịch sử 12 tháng"
        provider_display = "KiotViet" if conn.provider.lower() == "kiotviet" else conn.provider.upper()
        msg = f"Đã đồng bộ {len(bundle.ready_skus)} mặt hàng từ {provider_display} ({mode_label})."
        trial_abuse_blocked = False
        if bundle.status == "ready" and not conn.use_test_mode:
            trial_outcome = activate_trial_if_pending(
                db,
                settings,
                store,
                retailer_name=conn.retailer_name,
                client_id=creds.get("client_id"),
                now_utc=now,
            )
            trial_abuse_blocked = (
                trial_outcome == "abuse_blocked"
                or (isinstance(trial_outcome, dict) and bool(trial_outcome.get("abuse_blocked")))
                or bool(getattr(trial_outcome, "abuse_blocked", False))
            )
            if trial_abuse_blocked:
                msg = (
                    f"{msg} Lưu ý: Gian hàng KiotViet này đã sử dụng gói dùng thử miễn phí trước đây — "
                    "vui lòng chọn gói trả phí để tiếp tục đầy đủ tính năng."
                )

        base_diag = diagnostics_out if diagnostics_out else conn.last_sync_diagnostics_json
        conn.last_sync_diagnostics_json = _append_sync_history_entry(
            base_diag,
            prior_sync_history,
            {
                "synced_at": now.isoformat(),
                "sync_type": resolved_sync_type,
                "status": "success" if bundle.status == "ready" else "failed",
                "branch_name": _resolve_conn_branch_name(conn) or str(bundle.branch or ""),
                "synced_skus": len(bundle.ready_skus),
                "message": msg,
            },
        )
        flag_modified(conn, "last_sync_diagnostics_json")
        conn.last_synced_at = now
        conn.last_sync_status = "ready" if bundle.status == "ready" else bundle.status
        conn.last_sync_message = msg
        conn.updated_at = now
        db.add(conn)
        db.commit()
        db.refresh(upload)

        if trial_abuse_blocked:
            try:
                from api.services.in_app_notifications import create_store_owner_notification

                create_store_owner_notification(
                    db,
                    store,
                    category="billing",
                    severity="warning",
                    title="Gian hàng đã từng dùng thử miễn phí",
                    body=(
                        f"Gian hàng KiotViet của {store.name} đã sử dụng quyền lợi dùng thử trước đó. "
                        "Dữ liệu đã được đồng bộ, vui lòng chọn gói trả phí để tiếp tục sử dụng đầy đủ tính năng."
                    ),
                    action_url="/app/settings?section=billing",
                    dedupe_key=f"trial_abuse_blocked:{store.id}",
                    commit=True,
                    now_utc=now,
                )
            except Exception as notif_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning(
                    "Failed to create trial-abuse notification for store %s: %s",
                    store.id,
                    notif_exc,
                )

        if bundle.status == "ready":
            try:
                urgent_items = _collect_urgent_low_stock_items(db=db, store=store, bundle=bundle)
                if urgent_items:
                    from api.services.in_app_notifications import create_store_owner_notification

                    today_vn = now.astimezone(VN_TZ).date()
                    urgent_count = len(urgent_items)
                    top_names = [name for _, _, name in urgent_items[:3]]
                    names_text = ", ".join(top_names)
                    if urgent_count > len(top_names):
                        low_stock_body = (
                            f"{store.name} có {urgent_count} mặt hàng sắp hết trong chưa tới 2 ngày "
                            f"(như {names_text}...). Hãy kiểm tra và lên đơn nhập kịp thời."
                        )
                    else:
                        low_stock_body = (
                            f"{store.name} có {urgent_count} mặt hàng sắp hết trong chưa tới 2 ngày: "
                            f"{names_text}. Hãy kiểm tra và lên đơn nhập kịp thời."
                        )
                    create_store_owner_notification(
                        db,
                        store,
                        category="low_stock",
                        severity="warning",
                        title=f"{urgent_count} mặt hàng sắp hết hàng",
                        body=low_stock_body,
                        action_url="/app/orders",
                        dedupe_key=f"low_stock:{store.id}:{today_vn.isoformat()}",
                        commit=True,
                        now_utc=now,
                    )
            except Exception as low_stock_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning(
                    "Failed to create low-stock notification for store %s: %s",
                    store.id,
                    low_stock_exc,
                )

        # Best-effort reconciliation of tracked KiotViet draft POs on live KiotViet syncs
        if mode == "live" and conn.provider == "kiotviet" and not conn.use_test_mode:
            try:
                draft_po_ids: set[int] = set()
                for order in db.scalars(
                    select(PurchaseOrder).where(PurchaseOrder.store_id == store.id)
                ).all():
                    if not isinstance(order.kiotviet_po_sync_json, dict):
                        continue
                    for entry in order.kiotviet_po_sync_json.values():
                        if isinstance(entry, dict) and entry.get("status") == "draft":
                            try:
                                draft_po_ids.add(int(entry.get("po_id")))
                            except (TypeError, ValueError):
                                continue
                if draft_po_ids:
                    fetched_ids: set[int] = set()
                    for row in po_rows_out:
                        if isinstance(row, dict) and row.get("id") is not None:
                            try:
                                fetched_ids.add(int(row["id"]))
                            except (TypeError, ValueError):
                                continue
                    reconcile_token = ""
                    if not draft_po_ids.issubset(fetched_ids):
                        cid = (creds.get("client_id") or "").strip()
                        csec = (creds.get("client_secret") or "").strip()
                        if cid and csec:
                            try:
                                reconcile_token = _kiotviet_get_token(cid, csec)
                            except Exception as exc:
                                logger.info("Skipping KiotViet token refresh for PO reconciliation: %s", exc)
                    reconcile_pushed_kiotviet_pos(
                        db=db,
                        store_id=store.id,
                        token=reconcile_token,
                        retailer=(conn.retailer_name or store.name).strip(),
                        fetched_po_rows=po_rows_out,
                        now_utc=now,
                    )
            except Exception as exc:
                logger.warning("Best-effort KiotViet PO reconciliation failed for store %s: %s", store.id, exc)

        finish_sync_progress(store.id)
        return PosSyncRunResponse(
            ok=bundle.status == "ready",
            provider=conn.provider,
            mode="live" if mode == "live" else "test",
            upload_id=upload.id,
            ready_skus_count=len(bundle.ready_skus),
            synced_at=now,
            message=msg,
            diagnostics=SyncDiagnosticsOut.model_validate(diagnostics_out) if diagnostics_out else None,
        )
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        fail_sync_progress(store.id, "Đồng bộ dữ liệu KiotViet chưa hoàn tất. Vui lòng thử lại.")
        raise


def run_due_scheduled_pos_syncs(
    *,
    db: Session,
    settings: Settings,
    now_utc: datetime | None = None,
    force_all_enabled: bool = False,
) -> dict[str, Any]:
    """Run nightly POS sync for all auto_sync_enabled stores due at the current Vietnam hour (once/day)."""
    now = as_utc(now_utc) or utcnow()
    now_vn = now.astimezone(VN_TZ)
    current_hour_vn = now_vn.hour
    today_vn = now_vn.date()

    connections = db.scalars(
        select(PosConnection)
        .where(PosConnection.auto_sync_enabled.is_(True))
        .order_by(PosConnection.store_id.asc())
    ).all()

    synced = 0
    skipped = 0
    failed = 0
    results: list[dict[str, Any]] = []

    for conn in connections:
        store = db.scalar(select(Store).where(Store.id == conn.store_id))
        if store is None:
            skipped += 1
            continue
        store_id = store.id
        store_name = store.name
        owner_id = store.owner_id

        sub = db.scalar(select(Subscription).where(Subscription.store_id == store_id))
        if sub is None or effective_subscription_status(sub) not in {"trialing", "active"}:
            skipped += 1
            results.append(
                {
                    "store_id": store.id,
                    "store_name": store.name,
                    "status": "skipped_expired",
                    "message": "Bỏ qua vì gói dịch vụ đã hết hạn.",
                }
            )
            continue

        if not force_all_enabled:
            if int(conn.sync_hour_vn) != current_hour_vn:
                skipped += 1
                continue
            last_synced = as_utc(conn.last_synced_at)
            if (
                last_synced is not None
                and last_synced.astimezone(VN_TZ).date() == today_vn
                and conn.last_sync_status == "ready"
            ):
                skipped += 1
                results.append(
                    {
                        "store_id": store.id,
                        "store_name": store.name,
                        "status": "skipped_already_synced_today",
                        "message": "Đã đồng bộ thành công trong ngày hôm nay.",
                    }
                )
                continue

        try:
            res = execute_store_pos_sync(
                db=db,
                settings=settings,
                store=store,
                conn=conn,
                now_utc=now,
                trigger_source="auto",
            )
            synced += 1
            results.append(
                {
                    "store_id": store.id,
                    "store_name": store.name,
                    "status": "synced",
                    "upload_id": res.upload_id,
                    "ready_skus_count": res.ready_skus_count,
                    "message": res.message,
                }
            )
        except Exception as exc:
            failed += 1
            logger.warning("Scheduled POS sync failed for store %s: %s", store_id, exc)
            try:
                db.rollback()
            except Exception:
                pass
            try:
                from api.services.in_app_notifications import create_store_owner_notification

                create_store_owner_notification(
                    db,
                    store,
                    category="pos_sync",
                    severity="error",
                    title="Đồng bộ KiotViet tự động chưa thành công",
                    body=f"Hệ thống chưa thể kéo dữ liệu đêm nay cho {store_name}. Dữ liệu phân tích cũ vẫn được giữ nguyên — bạn có thể kiểm tra kết nối và đồng bộ lại.",
                    action_url="/app/settings?section=kiotviet",
                    dedupe_key=f"pos_sync_fail:{store_id}:{today_vn.isoformat()}",
                    commit=True,
                )
            except Exception as notif_exc:
                logger.warning(
                    "Failed to create POS sync failure notification for store %s: %s",
                    store_id,
                    notif_exc,
                )
            try:
                from api.services.email_service import queue_or_send_email
                from api.services.email_templates import render_pos_sync_failed_email

                owner = db.scalar(select(User).where(User.id == owner_id))
                recipient = (owner.identifier or "").strip() if owner is not None else ""
                if (
                    owner is not None
                    and getattr(owner, "deleted_at", None) is None
                    and bool(getattr(owner, "is_active", True))
                    and "@" in recipient
                    and not recipient.lower().endswith("@deleted.local")
                ):
                    base_url = (settings.app_public_url or "http://127.0.0.1:8000").strip().rstrip("/")
                    settings_url = f"{base_url}/app/settings?section=kiotviet"
                    reason_text = _friendly_pos_sync_failure_reason(exc, settings=settings)
                    subject, body_text, body_html = render_pos_sync_failed_email(
                        store_name,
                        reason_text,
                        settings_url,
                    )
                    queue_or_send_email(
                        db,
                        settings,
                        email_type="pos_sync_failed",
                        recipient=recipient,
                        subject=subject,
                        body_text=body_text,
                        body_html=body_html,
                        user_id=owner.id,
                        store_id=store_id,
                        dedupe_key=f"pos_sync_fail_email:{store_id}:{today_vn.isoformat()}",
                        contains_secret=False,
                    )
            except Exception as email_exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                logger.warning(
                    "Failed to send POS sync failure email for store %s: %s",
                    store_id,
                    email_exc,
                )
            results.append(
                {
                    "store_id": store_id,
                    "store_name": store_name,
                    "status": "failed",
                    "message": str(exc),
                }
            )

    return {
        "checked": len(connections),
        "synced": synced,
        "skipped": skipped,
        "failed": failed,
        "run_at_vn": now_vn.isoformat(),
        "results": results,
    }


def _sanitize_scheduler_error(
    raw_error: str | None,
    *,
    settings: Settings | None = None,
) -> str | None:
    """Scrub secrets and newlines from scheduler error messages and cap at 500 characters."""
    if raw_error is None:
        return None
    text_val = str(raw_error).strip()
    if not text_val:
        return None
    try:
        from api.services.copilot_security import redact_output_secrets

        cleaned = redact_output_secrets(text_val, settings=settings)
    except Exception:
        cleaned = text_val
    cleaned = " ".join(cleaned.replace("\r", " ").replace("\n", " ").split())
    return (cleaned or "Scheduler tick error.")[:500]


def _persist_scheduler_heartbeat(
    db: Session,
    *,
    status_value: str,
    poll_interval_seconds: int,
    duration_ms: int,
    summary: dict[str, Any],
    error_message: str | None = None,
    settings: Settings | None = None,
    now_utc: datetime | None = None,
) -> None:
    """Upsert SystemHeartbeat('pos_scheduler') after a scheduler tick."""
    now = as_utc(now_utc) or utcnow()
    sanitized_error = _sanitize_scheduler_error(error_message, settings=settings)
    clean_interval = max(1, int(poll_interval_seconds))
    clean_duration = max(0, int(duration_ms))
    clean_summary = dict(summary)

    row = db.scalar(
        select(SystemHeartbeat).where(
            SystemHeartbeat.service_name == SCHEDULER_HEARTBEAT_SERVICE_NAME
        )
    )
    if row is None:
        try:
            with db.begin_nested():
                row = SystemHeartbeat(
                    service_name=SCHEDULER_HEARTBEAT_SERVICE_NAME,
                    status=status_value,
                    poll_interval_seconds=clean_interval,
                    last_tick_at=now,
                    last_tick_duration_ms=clean_duration,
                    last_tick_summary_json=clean_summary,
                    last_tick_error=sanitized_error,
                    updated_at=now,
                )
                db.add(row)
                db.flush()
            db.commit()
            return
        except IntegrityError:
            row = db.scalar(
                select(SystemHeartbeat).where(
                    SystemHeartbeat.service_name == SCHEDULER_HEARTBEAT_SERVICE_NAME
                )
            )

    if row is not None:
        row.status = status_value
        row.poll_interval_seconds = clean_interval
        row.last_tick_at = now
        row.last_tick_duration_ms = clean_duration
        row.last_tick_summary_json = clean_summary
        flag_modified(row, "last_tick_summary_json")
        row.last_tick_error = sanitized_error
        row.updated_at = now
        db.add(row)
        db.commit()


def read_scheduler_heartbeat(
    db: Session,
    settings: Settings,
    inline_scheduler: "PosSyncScheduler | None" = None,
) -> dict[str, Any]:
    """Read SystemHeartbeat('pos_scheduler') from DB merged with inline scheduler and Settings state."""
    now = utcnow()
    hb = db.scalar(
        select(SystemHeartbeat).where(
            SystemHeartbeat.service_name == SCHEDULER_HEARTBEAT_SERVICE_NAME
        )
    )
    inline_running = bool(inline_scheduler.is_running) if inline_scheduler is not None else False
    poll_interval = (
        int(inline_scheduler._poll_interval)
        if inline_scheduler is not None
        else (int(hb.poll_interval_seconds) if hb is not None and hb.poll_interval_seconds else 900)
    )
    last_tick_at = as_utc(hb.last_tick_at) if hb is not None else None
    last_tick_duration_ms = int(hb.last_tick_duration_ms or 0) if hb is not None else 0
    last_tick_summary = (
        dict(hb.last_tick_summary_json)
        if hb is not None and isinstance(hb.last_tick_summary_json, dict)
        else {}
    )
    last_tick_error = hb.last_tick_error if hb is not None else None
    updated_at = as_utc(hb.updated_at) if hb is not None else None

    fresh_window_seconds = max(poll_interval * 2 + 120, 300)
    has_recent_heartbeat = (
        last_tick_at is not None and (now - last_tick_at).total_seconds() <= fresh_window_seconds
    )
    is_running = inline_running or has_recent_heartbeat
    heartbeat_stale = bool(last_tick_at is not None and not is_running)

    if last_tick_error or (hb is not None and hb.status == "error"):
        status_label = "error"
    elif is_running:
        status_label = "running"
    else:
        status_label = "idle"

    if inline_running:
        mode = "inline"
    elif has_recent_heartbeat:
        mode = "standalone"
    elif bool(settings.pos_sync_scheduler_enabled):
        mode = "enabled_waiting"
    else:
        mode = "disabled"

    return {
        "service_name": SCHEDULER_HEARTBEAT_SERVICE_NAME,
        "enabled": bool(settings.pos_sync_scheduler_enabled),
        "running": is_running,
        "is_running": is_running,
        "inline_running": inline_running,
        "status": status_label,
        "mode": mode,
        "poll_interval_seconds": poll_interval,
        "last_tick_at": last_tick_at,
        "last_tick_duration_ms": last_tick_duration_ms,
        "last_tick_summary": last_tick_summary,
        "last_tick_error": last_tick_error,
        "heartbeat_stale": heartbeat_stale,
        "updated_at": updated_at,
    }


class PosSyncScheduler:
    """Lightweight background polling thread that triggers nightly POS syncs per store's VN hour."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        settings: Settings,
        poll_interval_seconds: int = 900,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._poll_interval = max(60, int(poll_interval_seconds))
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        """Return True when the background scheduler thread is currently alive."""
        return self._thread is not None and self._thread.is_alive()

    def status_snapshot(self, db: Session | None = None) -> dict[str, Any]:
        """Return current scheduler state merged with persisted DB heartbeat when a session is supplied."""
        if db is not None:
            return read_scheduler_heartbeat(db, self._settings, inline_scheduler=self)
        return {
            "service_name": SCHEDULER_HEARTBEAT_SERVICE_NAME,
            "enabled": bool(self._settings.pos_sync_scheduler_enabled),
            "running": self.is_running,
            "is_running": self.is_running,
            "inline_running": self.is_running,
            "status": "running" if self.is_running else "idle",
            "mode": "inline" if self.is_running else "disabled",
            "poll_interval_seconds": self._poll_interval,
            "last_tick_at": None,
            "last_tick_duration_ms": 0,
            "last_tick_summary": {},
            "last_tick_error": None,
            "heartbeat_stale": False,
            "updated_at": None,
        }

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="retailpilot-pos-sync-scheduler",
            daemon=True,
        )
        self._thread.start()
        logger.info("Nightly POS sync scheduler started (poll interval=%ss).", self._poll_interval)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        # Run an initial check shortly after startup (15s grace) so restarts never miss a scheduled hour.
        initial_wait = min(15.0, float(self._poll_interval))
        if self._stop_event.wait(timeout=initial_wait):
            return
        while True:
            db = self._session_factory()
            acquired_pg_lock = False
            sqlite_lock_fd = None
            ran_tick = False
            tick_started = time.perf_counter()
            tick_summary: dict[str, Any] = {
                "synced": 0,
                "failed": 0,
                "digest_sent": 0,
                "email_sent": 0,
                "orders_expired": 0,
                "subs_expired": 0,
            }
            tick_errors: list[str] = []
            try:
                bind = db.get_bind()
                if bind is not None and bind.dialect.name.startswith("postgres"):
                    acquired_pg_lock = bool(
                        db.execute(text("SELECT pg_try_advisory_lock(7842101)")).scalar()
                    )
                    if not acquired_pg_lock:
                        logger.debug("Skipping scheduled POS sync tick: another worker holds lock.")
                        if self._stop_event.wait(timeout=self._poll_interval):
                            break
                        continue
                else:
                    # Cross-process non-blocking file lock for SQLite deployments
                    lock_dir = Path(self._settings.storage_dir)
                    lock_dir.mkdir(parents=True, exist_ok=True)
                    lock_file = lock_dir / ".scheduler.lock"
                    try:
                        sqlite_lock_fd = open(lock_file, "a+")
                        if sys.platform == "win32":
                            import msvcrt

                            msvcrt.locking(sqlite_lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(sqlite_lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except OSError:
                        if sqlite_lock_fd is not None:
                            sqlite_lock_fd.close()
                            sqlite_lock_fd = None
                        logger.debug("Skipping scheduled tick: another SQLite worker holds file lock.")
                        if self._stop_event.wait(timeout=self._poll_interval):
                            break
                        continue
                ran_tick = True
                summary = run_due_scheduled_pos_syncs(db=db, settings=self._settings)
                tick_summary["synced"] = int(summary.get("synced") or 0)
                tick_summary["failed"] = int(summary.get("failed") or 0)
                if summary["synced"] or summary["failed"]:
                    logger.info(
                        "Scheduled POS sync tick: synced=%d failed=%d skipped=%d",
                        summary["synced"],
                        summary["failed"],
                        summary["skipped"],
                    )
                try:
                    from api.services.morning_digest_service import run_due_morning_digests

                    digest_summary = run_due_morning_digests(db=db, settings=self._settings)
                    tick_summary["digest_sent"] = int(digest_summary.get("sent") or 0)
                    if digest_summary["sent"] or digest_summary["failed"]:
                        logger.info(
                            "Morning digest tick: sent=%d failed=%d skipped=%d",
                            digest_summary["sent"],
                            digest_summary["failed"],
                            digest_summary["skipped"],
                        )
                except Exception as digest_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    tick_errors.append(f"morning_digest: {digest_exc}")
                    logger.warning("Morning digest scheduler tick error: %s", digest_exc)
                try:
                    from api.services.email_service import process_pending_email_retries

                    retry_summary = process_pending_email_retries(db=db, settings=self._settings)
                    tick_summary["email_sent"] = int(retry_summary.get("sent") or 0)
                    if retry_summary["sent"] or retry_summary["failed"]:
                        logger.info(
                            "Email retry tick: checked=%d sent=%d retrying=%d failed=%d",
                            retry_summary["checked"],
                            retry_summary["sent"],
                            retry_summary["retrying"],
                            retry_summary["failed"],
                        )
                except Exception as retry_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    tick_errors.append(f"email_retry: {retry_exc}")
                    logger.warning("Email retry scheduler tick error: %s", retry_exc)
                try:
                    from api.services.billing_service import run_subscription_lifecycle_checks

                    lifecycle_summary = run_subscription_lifecycle_checks(
                        db=db,
                        settings=self._settings,
                    )
                    tick_summary["orders_expired"] = int(
                        lifecycle_summary.get("orders_expired") or 0
                    )
                    tick_summary["subs_expired"] = int(
                        lifecycle_summary.get("subscriptions_expired") or 0
                    )
                    if (
                        lifecycle_summary["orders_expired"]
                        or lifecycle_summary["subscriptions_expired"]
                        or lifecycle_summary["reminders_queued"]
                    ):
                        logger.info(
                            "Subscription lifecycle tick: orders_expired=%d subscriptions_expired=%d reminders_queued=%d",
                            lifecycle_summary["orders_expired"],
                            lifecycle_summary["subscriptions_expired"],
                            lifecycle_summary["reminders_queued"],
                        )
                except Exception as lifecycle_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    tick_errors.append(f"lifecycle: {lifecycle_exc}")
                    logger.warning("Subscription lifecycle scheduler tick error: %s", lifecycle_exc)
                try:
                    from api.services.rate_limit import purge_expired_rate_limit_buckets

                    purged_buckets = purge_expired_rate_limit_buckets(db)
                    tick_summary["rate_limit_buckets_purged"] = int(purged_buckets)
                    if purged_buckets:
                        logger.info(
                            "Rate limit cleanup tick: purged=%d expired buckets",
                            purged_buckets,
                        )
                except Exception as rl_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    tick_errors.append(f"rate_limit_cleanup: {rl_exc}")
                    logger.warning("Rate limit cleanup scheduler tick error: %s", rl_exc)
                try:
                    from api.services.in_app_notifications import purge_old_notifications

                    purged_notifs = purge_old_notifications(db)
                    tick_summary["notifications_purged"] = int(purged_notifs)
                    if purged_notifs:
                        logger.info(
                            "Notification cleanup tick: purged=%d old notifications",
                            purged_notifs,
                        )
                except Exception as notif_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    tick_errors.append(f"notification_cleanup: {notif_exc}")
                    logger.warning("Notification cleanup scheduler tick error: %s", notif_exc)
                try:
                    purged_previews = purge_expired_previews(db=db, settings=self._settings)
                    tick_summary["previews_purged"] = int(purged_previews)
                    if purged_previews:
                        logger.info(
                            "Preview cleanup tick: purged=%d expired preview sessions",
                            purged_previews,
                        )
                except Exception as prev_exc:
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    tick_errors.append(f"preview_cleanup: {prev_exc}")
                    logger.warning("Preview cleanup scheduler tick error: %s", prev_exc)
            except Exception as exc:
                try:
                    db.rollback()
                except Exception:
                    pass
                tick_errors.append(f"pos_sync: {exc}")
                logger.warning("POS sync scheduler tick error: %s", exc)
            finally:
                if ran_tick:
                    duration_ms = max(0, int((time.perf_counter() - tick_started) * 1000))
                    error_text = " | ".join(tick_errors) if tick_errors else None
                    try:
                        _persist_scheduler_heartbeat(
                            db,
                            status_value="error" if error_text else "idle",
                            poll_interval_seconds=self._poll_interval,
                            duration_ms=duration_ms,
                            summary=tick_summary,
                            error_message=error_text,
                            settings=self._settings,
                        )
                    except Exception as hb_exc:
                        try:
                            db.rollback()
                        except Exception:
                            pass
                        logger.warning("Scheduler heartbeat persist failed: %s", hb_exc)
                if acquired_pg_lock:
                    try:
                        db.execute(text("SELECT pg_advisory_unlock(7842101)"))
                    except Exception:
                        pass
                if sqlite_lock_fd is not None:
                    try:
                        if sys.platform == "win32":
                            import msvcrt

                            sqlite_lock_fd.seek(0)
                            msvcrt.locking(sqlite_lock_fd.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl

                            fcntl.flock(sqlite_lock_fd.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
                    try:
                        sqlite_lock_fd.close()
                    except OSError:
                        pass
                db.close()
            if self._stop_event.wait(timeout=self._poll_interval):
                break


def _run_standalone_scheduler() -> int:
    """Dedicated single-process entrypoint for Docker Compose production scheduler service."""
    from api.config import get_settings
    from api.db import create_engine_and_session, init_db

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = get_settings()
    if cfg.is_production:
        errors = cfg.production_security_errors()
        if errors:
            raise RuntimeError("Cấu hình production chưa đạt chuẩn bảo mật: " + " | ".join(errors))

    engine, session_factory = create_engine_and_session(cfg.database_url)
    init_db(engine)
    scheduler = PosSyncScheduler(session_factory=session_factory, settings=cfg)
    stop_flag = threading.Event()

    def _handle_stop(_signum: int, _frame: object) -> None:
        stop_flag.set()

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    scheduler.start()
    try:
        while not stop_flag.wait(timeout=5.0):
            pass
    finally:
        scheduler.stop()
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_standalone_scheduler())
