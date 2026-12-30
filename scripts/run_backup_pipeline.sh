#!/usr/bin/env bash
# DHRONA — End-to-End PostgreSQL Backup Pipeline Orchestrator
# Chains: lock → backup_db.sh → protect_backup.sh → optional upload_backup.sh
# Reuses existing scripts without duplicating their logic.
# Never uploads unencrypted dumps and never processes an older backup.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_SCRIPT="${BACKUP_SCRIPT:-${REPO_ROOT}/scripts/backup_db.sh}"
PROTECT_SCRIPT="${PROTECT_SCRIPT:-${REPO_ROOT}/scripts/protect_backup.sh}"
UPLOAD_SCRIPT="${UPLOAD_SCRIPT:-${REPO_ROOT}/scripts/upload_backup.sh}"

BACKUP_DIR="${BACKUP_DIR:-./backups}"
LOCK_FILE="${LOCK_FILE:-${BACKUP_DIR}/.dhrona_backup_pipeline.lock}"
S3_BUCKET="${S3_BUCKET:-}"

usage() {
  cat <<'EOF'
Usage: scripts/run_backup_pipeline.sh

Required environment variables (passed through to child scripts):
  DB_NAME, DB_USER                         For scripts/backup_db.sh
  AGE_RECIPIENT or AGE_RECIPIENT_FILE      For scripts/protect_backup.sh

Optional environment variables:
  BACKUP_DIR   Host backup directory (default: ./backups)
  LOCK_FILE    Lock path (default: <BACKUP_DIR>/.dhrona_backup_pipeline.lock)
  S3_BUCKET    If set, runs scripts/upload_backup.sh (requires AWS_ACCESS_KEY_ID/SECRET)

Exit codes:
  0  Pipeline succeeded (local backup+encrypt, plus off-host upload if configured)
  1  Lock contention (another pipeline execution is already running)
  2  Missing/invalid stage script
  3  Backup stage failed or generated dump path could not be determined
  4  Encryption/checksum stage failed or expected artifacts missing
  5  Off-host upload stage failed (local encrypted backup remains intact)
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

for s in "${BACKUP_SCRIPT}" "${PROTECT_SCRIPT}"; do
  if [[ ! -f "${s}" ]]; then
    echo "ERROR: Required pipeline script not found: ${s}" >&2
    exit 2
  fi
done
if [[ -n "${S3_BUCKET}" && ! -f "${UPLOAD_SCRIPT}" ]]; then
  echo "ERROR: Upload configured (S3_BUCKET set) but script not found: ${UPLOAD_SCRIPT}" >&2
  exit 2
fi

mkdir -p "$(dirname "${LOCK_FILE}")"

# Acquire exclusive non-blocking lock (flock if available, atomic mkdir fallback for macOS)
LOCK_DIR="${LOCK_FILE}.d"
cleanup_lock() {
  if [[ -n "${USING_MKDIR_LOCK:-}" ]]; then
    rmdir "${LOCK_DIR}" 2>/dev/null || true
  fi
}
if command -v flock >/dev/null 2>&1; then
  exec 9>"${LOCK_FILE}"
  if ! flock -n 9; then
    echo "ERROR: Another backup pipeline execution holds lock: ${LOCK_FILE}" >&2
    exit 1
  fi
else
  if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
    echo "ERROR: Another backup pipeline execution holds lock: ${LOCK_DIR}" >&2
    exit 1
  fi
  USING_MKDIR_LOCK=1
  trap cleanup_lock EXIT
fi

# Stage 1: PostgreSQL backup
echo "[1/3] Running backup_db.sh..."
if ! BACKUP_OUT="$(BACKUP_DIR="${BACKUP_DIR}" bash "${BACKUP_SCRIPT}" 2>&1)"; then
  echo "${BACKUP_OUT}" >&2
  echo "ERROR: Backup stage failed." >&2
  exit 3
fi
echo "${BACKUP_OUT}"

# Extract exact newly generated dump path from backup_db.sh output (never glob/pick older dumps)
DUMP_PATH="$(printf '%s\n' "${BACKUP_OUT}" | sed -n 's/^SUCCESS: Backup written to \(.*\) ([0-9]* bytes)\.$/\1/p' | tail -n 1)"
if [[ -z "${DUMP_PATH}" || ! -f "${DUMP_PATH}" || ! -s "${DUMP_PATH}" ]]; then
  echo "ERROR: Could not determine newly generated dump file from backup_db.sh output." >&2
  exit 3
fi

# Stage 2: Checksum & age client-side encryption
echo "[2/3] Running protect_backup.sh on ${DUMP_PATH}..."
if ! bash "${PROTECT_SCRIPT}" "${DUMP_PATH}"; then
  echo "ERROR: Encryption/checksum stage failed." >&2
  exit 4
fi

ENC_PATH="${DUMP_PATH}.age"
MAN_PATH="${ENC_PATH}.sha256"
if [[ ! -f "${ENC_PATH}" || ! -s "${ENC_PATH}" || ! -f "${MAN_PATH}" || ! -s "${MAN_PATH}" ]]; then
  echo "ERROR: Expected encrypted backup or checksum manifest missing after protect_backup.sh." >&2
  exit 4
fi

# Stage 3: Optional off-host upload (only encrypted .age + manifest)
if [[ -z "${S3_BUCKET}" ]]; then
  echo "[3/3] Off-host upload skipped (S3_BUCKET not set)."
  echo "SUCCESS: Local encrypted backup pipeline completed (off-host upload: DISABLED)."
  echo "  plaintext_dump=${DUMP_PATH}"
  echo "  encrypted_file=${ENC_PATH}"
  echo "  encrypted_sha256=${MAN_PATH}"
  exit 0
fi

echo "[3/3] Running upload_backup.sh..."
if ! bash "${UPLOAD_SCRIPT}" "${ENC_PATH}"; then
  echo "ERROR: Off-host upload failed (local encrypted backup remains intact at ${ENC_PATH})." >&2
  exit 5
fi

echo "SUCCESS: Full backup pipeline completed (local backup + encrypted off-host upload: VERIFIED)."
echo "  plaintext_dump=${DUMP_PATH}"
echo "  encrypted_file=${ENC_PATH}"
echo "  encrypted_sha256=${MAN_PATH}"
