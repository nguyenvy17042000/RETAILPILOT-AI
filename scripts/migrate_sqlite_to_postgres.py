"""Safe, dependency-ordered SQLite -> PostgreSQL migration tool for RetailPilot AI."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import BigInteger, Boolean, DateTime, Float, Integer, JSON, Table, inspect, text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import api.models  # noqa: E402, F401
from api.db import Base, TZDateTime, create_engine_and_session, init_db  # noqa: E402


def _coerce_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    raise ValueError(f"Unsupported datetime value from SQLite: {value!r}")


def _coerce_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(int(value))
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in {"1", "true", "t", "yes", "y"}:
            return True
        if norm in {"0", "false", "f", "no", "n"}:
            return False
    raise ValueError(f"Unsupported boolean value from SQLite: {value!r}")


def _coerce_json(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list, bool, int, float)):
        return value
    if isinstance(value, (bytes, bytearray)):
        raw = value.decode("utf-8").strip()
        return json.loads(raw) if raw else None
    if isinstance(value, str):
        raw = value.strip()
        return json.loads(raw) if raw else None
    raise ValueError(f"Unsupported JSON value from SQLite: {value!r}")


def _coerce_cell(col: Any, value: Any) -> Any:
    if value is None:
        return None
    col_type = col.type
    if isinstance(col_type, (TZDateTime, DateTime)):
        return _coerce_datetime(value)
    if isinstance(col_type, Boolean):
        return _coerce_bool(value)
    if isinstance(col_type, JSON):
        return _coerce_json(value)
    if isinstance(col_type, (Integer, BigInteger)):
        return int(value)
    if isinstance(col_type, Float):
        return float(value)
    return str(value)


def _open_sqlite_readonly(sqlite_path: Path) -> sqlite3.Connection:
    resolved = sqlite_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"SQLite file not found: {resolved}")
    uri = f"file:{resolved.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _get_sqlite_tables_and_counts(conn: sqlite3.Connection) -> dict[str, tuple[list[str], int]]:
    cur = conn.cursor()
    table_names = [
        row[0]
        for row in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    result: dict[str, tuple[list[str], int]] = {}
    for table_name in table_names:
        cols = [row[1] for row in cur.execute(f'PRAGMA table_info("{table_name}")').fetchall()]
        cnt = int(cur.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0])
        result[table_name] = (cols, cnt)
    return result


def _redact_pg_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    db_name = parsed.path or ""
    return f"{parsed.scheme}://{host}{port}{db_name}"


def _prepare_row_dict(
    dst_table: Table,
    raw_row: sqlite3.Row,
    common_cols: list[str],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for col_name in common_cols:
        col = dst_table.c[col_name]
        coerced = _coerce_cell(col, raw_row[col_name])
        if coerced is None and not col.nullable and col.default is not None:
            # Omit None so SQLAlchemy applies the destination column's Python default.
            continue
        out[col_name] = coerced
    return out


def migrate(
    *,
    sqlite_path: Path,
    postgres_url: str | None,
    dry_run: bool,
    force_truncate: bool,
    batch_size: int = 500,
) -> int:
    src_conn = _open_sqlite_readonly(sqlite_path)
    try:
        src_info = _get_sqlite_tables_and_counts(src_conn)
        ordered_tables = list(Base.metadata.sorted_tables)
        total_src_rows = sum(cnt for _, cnt in src_info.values())

        print(f"Source SQLite (read-only): {sqlite_path.resolve()}")
        print(f"SQLite tables found: {len(src_info)} | Total rows: {total_src_rows}")
        print(f"Target ORM metadata tables: {len(ordered_tables)}")

        if dry_run:
            print("\n--- DRY RUN SUMMARY (no target writes) ---")
            for tbl in ordered_tables:
                if tbl.name in src_info:
                    cols, cnt = src_info[tbl.name]
                    dst_cols = {c.name for c in tbl.columns}
                    common_n = len(set(cols) & dst_cols)
                    print(
                        f"  [copy] {tbl.name:<28} rows={cnt:<6} cols={common_n}/{len(dst_cols)}"
                    )
                else:
                    print(f"  [new ] {tbl.name:<28} rows=0      (not in SQLite; created on boot)")
            extra_sqlite = sorted(set(src_info.keys()) - {t.name for t in ordered_tables})
            if extra_sqlite:
                print(f"\nNote: Unmapped SQLite tables skipped: {extra_sqlite}")
            print("\nDRY_RUN_OK")
            return 0

        resolved_pg = (postgres_url or os.environ.get("DATABASE_URL") or "").strip()
        if not resolved_pg.lower().startswith(("postgresql", "postgres")):
            raise ValueError(
                "Target PostgreSQL URL is required via --postgres-url or DATABASE_URL "
                "(must start with postgresql:// or postgresql+psycopg://)."
            )

        print(f"Connecting target PostgreSQL: {_redact_pg_url(resolved_pg)}")
        dst_engine, _session_factory = create_engine_and_session(resolved_pg)
        init_db(dst_engine)

        insp = inspect(dst_engine)
        existing_dst_tables = set(insp.get_table_names())
        missing_tables = [t.name for t in ordered_tables if t.name not in existing_dst_tables]
        if missing_tables:
            raise RuntimeError(f"Target schema missing tables after init_db: {missing_tables}")

        non_empty: list[tuple[str, int]] = []
        with dst_engine.connect() as check_conn:
            for tbl in ordered_tables:
                cnt = int(
                    check_conn.execute(text(f'SELECT COUNT(*) FROM "{tbl.name}"')).scalar() or 0
                )
                if cnt > 0:
                    non_empty.append((tbl.name, cnt))

        if non_empty and not force_truncate:
            summary = ", ".join(f"{name}({cnt})" for name, cnt in non_empty[:8])
            raise RuntimeError(
                f"Target PostgreSQL is not empty ({summary}). "
                "Re-run with --force-truncate to replace existing rows cleanly."
            )

        copied_summary: list[tuple[str, int]] = []
        with dst_engine.begin() as dst_conn:
            if non_empty and force_truncate:
                truncate_list = ", ".join(f'"{t.name}"' for t in reversed(ordered_tables))
                dst_conn.execute(text(f"TRUNCATE TABLE {truncate_list} RESTART IDENTITY CASCADE"))
                print("Truncated existing PostgreSQL tables (RESTART IDENTITY CASCADE).")

            src_cur = src_conn.cursor()
            for tbl in ordered_tables:
                if tbl.name not in src_info:
                    copied_summary.append((tbl.name, 0))
                    continue

                src_cols, src_count = src_info[tbl.name]
                if src_count == 0:
                    copied_summary.append((tbl.name, 0))
                    continue

                dst_col_names = [c.name for c in tbl.columns]
                src_col_set = set(src_cols)
                common_cols = [c for c in dst_col_names if c in src_col_set]
                if not common_cols:
                    copied_summary.append((tbl.name, 0))
                    continue

                select_sql = (
                    "SELECT "
                    + ", ".join(f'"{c}"' for c in common_cols)
                    + f' FROM "{tbl.name}"'
                )
                src_cur.execute(select_sql)
                copied_for_tbl = 0
                while True:
                    rows = src_cur.fetchmany(batch_size)
                    if not rows:
                        break
                    payload = [_prepare_row_dict(tbl, r, common_cols) for r in rows]
                    dst_conn.execute(tbl.insert(), payload)
                    copied_for_tbl += len(payload)
                copied_summary.append((tbl.name, copied_for_tbl))

            # Reset PostgreSQL serial sequences after explicit PK inserts
            for tbl in ordered_tables:
                pk_cols = list(tbl.primary_key.columns)
                if len(pk_cols) != 1:
                    continue
                pk_col = pk_cols[0]
                if not isinstance(pk_col.type, (Integer, BigInteger)):
                    continue
                seq_name = dst_conn.execute(
                    text("SELECT pg_get_serial_sequence(:tbl, :col)"),
                    {"tbl": tbl.name, "col": pk_col.name},
                ).scalar()
                if not seq_name:
                    continue
                dst_conn.execute(
                    text(
                        f'SELECT setval(:seq, COALESCE((SELECT MAX("{pk_col.name}") FROM "{tbl.name}"), 1), '
                        f'(SELECT COUNT(*) > 0 FROM "{tbl.name}"))'
                    ),
                    {"seq": seq_name},
                )

        print("\n--- MIGRATION COMPLETE ---")
        total_copied = 0
        for name, cnt in copied_summary:
            if cnt > 0:
                print(f"  {name:<28} copied={cnt}")
            total_copied += cnt
        print(f"TOTAL_COPIED_ROWS={total_copied}")
        return 0
    finally:
        src_conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate RetailPilot AI data from SQLite to PostgreSQL."
    )
    parser.add_argument(
        "--sqlite-path",
        required=True,
        type=Path,
        help="Path to the source SQLite database file (opened read-only).",
    )
    parser.add_argument(
        "--postgres-url",
        default="",
        help="Target PostgreSQL SQLAlchemy URL (defaults to DATABASE_URL env var).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect source SQLite tables and counts without touching PostgreSQL.",
    )
    parser.add_argument(
        "--force-truncate",
        action="store_true",
        help="Truncate existing non-empty PostgreSQL tables before importing.",
    )
    args = parser.parse_args()
    return migrate(
        sqlite_path=args.sqlite_path,
        postgres_url=args.postgres_url or None,
        dry_run=bool(args.dry_run),
        force_truncate=bool(args.force_truncate),
    )


if __name__ == "__main__":
    raise SystemExit(main())
