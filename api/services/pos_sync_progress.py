"""In-memory per-store sync progress tracker and duplicate-sync guard."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

SYNC_STAGE_DEFS: tuple[tuple[str, str], ...] = (
    ("catalog", "Tải danh sách hàng hóa và nhà cung cấp"),
    ("inventory", "Đồng bộ tồn kho và hàng đang về"),
    ("invoices", "Đồng bộ lịch sử hóa đơn"),
    ("quality", "Kiểm tra chất lượng dữ liệu"),
    ("forecast", "Phân tích và dự báo nhu cầu"),
)

_STAGE_INDEX: dict[str, int] = {key: idx for idx, (key, _) in enumerate(SYNC_STAGE_DEFS)}


class PosSyncAlreadyRunningError(RuntimeError):
    """Raised when a store attempts to start a second concurrent POS sync."""


_LOCK = threading.Lock()
_PROGRESS_BY_STORE: dict[int, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_stages(active_stage: str | None, terminal: str | None = None) -> list[dict[str, str]]:
    active_idx = _STAGE_INDEX.get(active_stage or "", -1)
    stages: list[dict[str, str]] = []
    for idx, (key, label) in enumerate(SYNC_STAGE_DEFS):
        if terminal == "done":
            st = "done"
        elif terminal == "error":
            if idx < active_idx:
                st = "done"
            elif idx == active_idx:
                st = "error"
            else:
                st = "pending"
        else:
            if idx < active_idx:
                st = "done"
            elif idx == active_idx:
                st = "running"
            else:
                st = "pending"
        stages.append({"key": key, "label": label, "status": st})
    return stages


def begin_sync_progress(store_id: int) -> None:
    """Acquire the per-store sync slot and initialize stage 1 ('catalog')."""
    with _LOCK:
        existing = _PROGRESS_BY_STORE.get(store_id)
        if existing is not None and existing.get("active"):
            raise PosSyncAlreadyRunningError(
                "Quá trình đồng bộ dữ liệu KiotViet đang chạy cho cửa hàng này. Vui lòng đợi hoàn tất."
            )
        _PROGRESS_BY_STORE[store_id] = {
            "active": True,
            "status": "running",
            "current_stage": "catalog",
            "stages": _build_stages("catalog"),
            "error": None,
            "updated_at": _now_iso(),
        }


def advance_sync_stage(store_id: int, stage_key: str) -> None:
    """Advance the active real stage for an in-flight store sync."""
    if stage_key not in _STAGE_INDEX:
        return
    with _LOCK:
        entry = _PROGRESS_BY_STORE.get(store_id)
        if entry is None or not entry.get("active"):
            return
        entry["current_stage"] = stage_key
        entry["stages"] = _build_stages(stage_key)
        entry["updated_at"] = _now_iso()


def finish_sync_progress(store_id: int) -> None:
    """Mark all stages completed and release the per-store sync slot."""
    with _LOCK:
        _PROGRESS_BY_STORE[store_id] = {
            "active": False,
            "status": "done",
            "current_stage": "forecast",
            "stages": _build_stages("forecast", terminal="done"),
            "error": None,
            "updated_at": _now_iso(),
        }


def fail_sync_progress(store_id: int, error_message: str) -> None:
    """Mark the current stage failed and release the per-store sync slot."""
    with _LOCK:
        entry = _PROGRESS_BY_STORE.get(store_id)
        failed_stage = (entry or {}).get("current_stage") or "catalog"
        _PROGRESS_BY_STORE[store_id] = {
            "active": False,
            "status": "error",
            "current_stage": failed_stage,
            "stages": _build_stages(failed_stage, terminal="error"),
            "error": error_message,
            "updated_at": _now_iso(),
        }


def get_sync_progress(store_id: int) -> dict[str, Any]:
    """Return the latest real sync progress snapshot for a store."""
    with _LOCK:
        entry = _PROGRESS_BY_STORE.get(store_id)
        if entry is None:
            return {
                "active": False,
                "status": "idle",
                "current_stage": None,
                "stages": [
                    {"key": key, "label": label, "status": "pending"}
                    for key, label in SYNC_STAGE_DEFS
                ],
                "error": None,
                "updated_at": None,
            }
        return {
            "active": bool(entry["active"]),
            "status": str(entry["status"]),
            "current_stage": entry["current_stage"],
            "stages": [dict(s) for s in entry["stages"]],
            "error": entry["error"],
            "updated_at": entry["updated_at"],
        }
