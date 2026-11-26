"""WAL-safe SQLite Online Backup, Integrity Verification, and Atomic Restore CLI for RetailPilot AI.

Uses SQLite's native Online Backup API (`sqlite3.Connection.backup`) so live WAL-mode databases
with active concurrent readers/writers are backed up consistently without copying raw `-wal` files.

Usage:
    python scripts/sqlite_backup_restore.py backup --db retailpilot.db --out-dir storage/backups --keep 14
    python scripts/sqlite_backup_restore.py verify --backup storage/backups/retailpilot_YYYYMMDD_HHMMSS.db
    python scripts/sqlite_backup_restore.py restore --backup storage/backups/...db --db retailpilot.db --yes
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check_integrity(db_path: Path) -> tuple[bool, str, dict[str, int]]:
    """Run PRAGMA integrity_check and capture table row counts."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=15.0)
    try:
        res = conn.execute("PRAGMA integrity_check").fetchone()
        status_str = str(res[0]) if res else "unknown"
        counts: dict[str, int] = {}
        for tbl in ("users", "stores", "subscriptions", "dataset_uploads", "analysis_snapshots", "purchase_orders", "pos_connections"):
            try:
                cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                counts[tbl] = int(cnt)
            except sqlite3.OperationalError:
                pass
        return status_str.lower() == "ok", status_str, counts
    finally:
        conn.close()


def online_backup(db_path: Path, out_dir: Path, *, keep: int = 14) -> dict[str, Any]:
    """Perform an atomic WAL-safe online backup + integrity verification + SHA-256 manifest."""
    if not db_path.exists():
        raise FileNotFoundError(f"Source database not found: {db_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    tmp_dest = out_dir / f".{db_path.stem}_{stamp}.db.tmp"
    final_dest = out_dir / f"{db_path.stem}_{stamp}.db"
    manifest_path = out_dir / f"{db_path.stem}_{stamp}.manifest.json"

    src = sqlite3.connect(str(db_path), timeout=20.0)
    dst = sqlite3.connect(str(tmp_dest))
    try:
        src.backup(dst, pages=200, sleep=0.01)
    finally:
        dst.close()
        src.close()

    ok, integrity_msg, counts = check_integrity(tmp_dest)
    if not ok:
        tmp_dest.unlink(missing_ok=True)
        raise RuntimeError(f"Backup failed PRAGMA integrity_check: {integrity_msg}")

    tmp_dest.replace(final_dest)
    digest = sha256_file(final_dest)
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_db": str(db_path.resolve()),
        "backup_file": str(final_dest.resolve()),
        "size_bytes": final_dest.stat().st_size,
        "sha256": digest,
        "integrity_check": integrity_msg,
        "table_counts": counts,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Prune oldest backups beyond `keep`
    if keep > 0:
        existing = sorted(out_dir.glob(f"{db_path.stem}_*.db"), key=lambda p: p.name, reverse=True)
        for stale in existing[keep:]:
            stale.unlink(missing_ok=True)
            stale_manifest = stale.with_suffix(".manifest.json")
            stale_manifest.unlink(missing_ok=True)

    return manifest


def restore_backup(backup_path: Path, target_db: Path) -> dict[str, Any]:
    """Verify backup integrity, save a pre-restore safety backup if target exists, and restore via online backup API."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")
    ok, integrity_msg, backup_counts = check_integrity(backup_path)
    if not ok:
        raise RuntimeError(f"Refusing restore: backup failed integrity check ({integrity_msg})")

    manifest_path = backup_path.with_suffix(".manifest.json")
    if manifest_path.exists():
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected_sha = str(manifest_data.get("sha256") or "")
        actual_sha = sha256_file(backup_path)
        if expected_sha and actual_sha != expected_sha:
            raise RuntimeError(f"Refusing restore: SHA-256 mismatch (expected {expected_sha}, got {actual_sha})")

    pre_restore_backup: str | None = None
    if target_db.exists():
        safety_dir = target_db.parent / "pre_restore_backups"
        safety_manifest = online_backup(target_db, safety_dir, keep=5)
        pre_restore_backup = safety_manifest["backup_file"]

    target_db.parent.mkdir(parents=True, exist_ok=True)
    # Restore via SQLite backup API into target_db (safely replaces live WAL state cleanly)
    src = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True, timeout=20.0)
    dst = sqlite3.connect(str(target_db), timeout=20.0)
    try:
        src.backup(dst, pages=200, sleep=0.01)
    finally:
        dst.close()
        src.close()

    ok_after, msg_after, counts_after = check_integrity(target_db)
    if not ok_after:
        raise RuntimeError(f"Post-restore integrity check failed: {msg_after}")

    return {
        "restored_to": str(target_db.resolve()),
        "from_backup": str(backup_path.resolve()),
        "pre_restore_safety_backup": pre_restore_backup,
        "integrity_check": msg_after,
        "table_counts": counts_after,
        "matches_backup_counts": counts_after == backup_counts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WAL-safe SQLite online backup & restore for RetailPilot AI.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bk = sub.add_parser("backup", help="Create a verified WAL-safe online backup.")
    p_bk.add_argument("--db", required=True, type=Path, help="Path to SQLite database file.")
    p_bk.add_argument("--out-dir", required=True, type=Path, help="Directory to store backups.")
    p_bk.add_argument("--keep", type=int, default=14, help="Number of recent backups to retain.")

    p_vf = sub.add_parser("verify", help="Run PRAGMA integrity_check and SHA-256 manifest verification.")
    p_vf.add_argument("--backup", required=True, type=Path, help="Path to backup .db file.")

    p_rs = sub.add_parser("restore", help="Restore a verified backup into target SQLite database.")
    p_rs.add_argument("--backup", required=True, type=Path, help="Path to backup .db file.")
    p_rs.add_argument("--db", required=True, type=Path, help="Target SQLite database file.")
    p_rs.add_argument("--yes", action="store_true", help="Confirm destructive overwrite of target DB.")

    args = parser.parse_args(argv)
    if args.cmd == "backup":
        res = online_backup(args.db, args.out_dir, keep=args.keep)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "verify":
        ok, msg, counts = check_integrity(args.backup)
        print(json.dumps({"ok": ok, "integrity_check": msg, "table_counts": counts}, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    if args.cmd == "restore":
        if not args.yes:
            print("ERROR: Pass --yes to confirm restoring into target database.", file=sys.stderr)
            return 2
        res = restore_backup(args.backup, args.db)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
