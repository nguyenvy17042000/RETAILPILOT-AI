#!/bin/sh
# Automated daily PostgreSQL backup with fail-fast dump verification and retention pruning
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/retailpilot_${TIMESTAMP}.sql.gz"
TMP_SQL="${BACKUP_DIR}/.retailpilot_${TIMESTAMP}.sql.tmp"
TMP_GZ="${BACKUP_DIR}/.retailpilot_${TIMESTAMP}.sql.gz.tmp"

cleanup() {
  rm -f "${TMP_SQL}" "${TMP_GZ}"
}
trap cleanup EXIT INT TERM

mkdir -p "${BACKUP_DIR}"
echo "[backup] Dumping PostgreSQL database '${PGDATABASE:-retailpilot}' -> ${OUT_FILE}"

# Dump directly to a temp file first so any pg_dump failure aborts immediately (never masked by gzip pipe).
pg_dump --no-owner --no-acl -f "${TMP_SQL}"

if [ ! -s "${TMP_SQL}" ]; then
  echo "[backup] ERROR: pg_dump produced an empty file." >&2
  exit 1
fi

gzip -9 -c "${TMP_SQL}" > "${TMP_GZ}"
gzip -t "${TMP_GZ}"
mv "${TMP_GZ}" "${OUT_FILE}"
rm -f "${TMP_SQL}"

echo "[backup] Completed & verified ($(wc -c < "${OUT_FILE}") bytes)"

# Prune backups older than retention window only after a verified backup succeeds
find "${BACKUP_DIR}" -type f -name "retailpilot_*.sql.gz" -mtime +"${RETENTION_DAYS}" -delete
echo "[backup] Pruned backups older than ${RETENTION_DAYS} days"
