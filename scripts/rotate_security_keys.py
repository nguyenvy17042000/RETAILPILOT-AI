"""Safely harden .env security settings and re-encrypt stored POS credentials without data loss."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from api.config import DEFAULT_JWT_SECRET, Settings
from api.services.pos_sync_service import decrypt_credentials, encrypt_credentials


def _upsert_env_lines(env_path: Path, updates: dict[str, str]) -> None:
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in line:
            key = line.split("=", 1)[0].strip()
            if key in updates:
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)

    missing = [k for k in updates if k not in seen]
    if missing:
        if out and out[-1].strip():
            out.append("")
        out.append("# --- Production Security Hardening ---")
        for key in missing:
            out.append(f"{key}={updates[key]}")

    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    env_path = PROJECT_ROOT / ".env"
    db_path = PROJECT_ROOT / "retailpilot.db"

    old_settings = Settings.from_env(env_path)

    # 1. Backup SQLite DB before any credential re-encryption
    backup_path: Path | None = None
    if db_path.is_file():
        backup_dir = PROJECT_ROOT / "storage" / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = backup_dir / f"retailpilot_pre_hardening_{ts}.db"
        shutil.copy2(db_path, backup_path)

    # 2. Generate strong secrets only when missing/default/weak
    jwt_secret = old_settings.jwt_secret
    if not jwt_secret or jwt_secret == DEFAULT_JWT_SECRET or len(jwt_secret) < 32:
        jwt_secret = secrets.token_hex(32)

    cred_key = old_settings.credential_encryption_key
    if not cred_key or len(cred_key) < 32:
        cred_key = secrets.token_hex(32)

    updates = {
        "APP_ENV": "production",
        "JWT_SECRET": jwt_secret,
        "CREDENTIAL_ENCRYPTION_KEY": cred_key,
        "COOKIE_SECURE": "true",
        "EXPOSE_DEV_RESET_CODE": "false",
        "AUTH_RATE_LIMIT_ENABLED": "true",
        "PAYMENT_WEBHOOK_SECRET": old_settings.payment_webhook_secret or "",
        "POS_SYNC_SCHEDULER_ENABLED": "true",
    }
    _upsert_env_lines(env_path, updates)

    # 3. Verify updated Settings pass production security checks
    new_settings = Settings.from_env(env_path)
    sec_errors = new_settings.production_security_errors()
    if sec_errors:
        print("ERROR: production_security_errors:", sec_errors)
        return 1

    # 4. Atomically re-encrypt all stored PosConnection credentials
    reencrypted = 0
    already_new = 0
    if db_path.is_file():
        conn = sqlite3.connect(str(db_path))
        try:
            cur = conn.cursor()
            rows = cur.execute(
                "SELECT id, encrypted_credentials FROM pos_connections "
                "WHERE encrypted_credentials IS NOT NULL AND trim(encrypted_credentials) != ''"
            ).fetchall()

            pending_updates: list[tuple[str, int]] = []
            for row_id, cipher in rows:
                already_plain = decrypt_credentials(cipher, new_settings)
                if already_plain:
                    already_new += 1
                    continue
                old_plain = decrypt_credentials(cipher, old_settings)
                if not old_plain:
                    raise RuntimeError(
                        f"Could not decrypt pos_connections.id={row_id} with old or new key."
                    )
                new_cipher = encrypt_credentials(old_plain, new_settings)
                verify_plain = decrypt_credentials(new_cipher, new_settings)
                if verify_plain != old_plain:
                    raise RuntimeError(
                        f"Round-trip verification failed for pos_connections.id={row_id}."
                    )
                pending_updates.append((new_cipher, int(row_id)))

            for new_cipher, row_id in pending_updates:
                cur.execute(
                    "UPDATE pos_connections SET encrypted_credentials = ? WHERE id = ?",
                    (new_cipher, row_id),
                )
            conn.commit()
            reencrypted = len(pending_updates)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    print("backup_created:", str(backup_path) if backup_path else "none")
    print("reencrypted_pos_connections:", reencrypted)
    print("already_encrypted_with_new_key:", already_new)
    print("app_env:", new_settings.app_env)
    print("cookie_secure:", new_settings.cookie_secure)
    print("expose_dev_reset_code:", new_settings.expose_dev_reset_code)
    print("pos_sync_scheduler_enabled:", new_settings.pos_sync_scheduler_enabled)
    print("production_security_errors:", sec_errors)
    print("production_security_warnings:", new_settings.production_security_warnings())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
