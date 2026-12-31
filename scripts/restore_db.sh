#!/usr/bin/env bash
# DHRONA — Safe PostgreSQL Restore Script
# Restores a validated custom-format (`-Fc`) archive into an EXPLICIT target database.
# Never automatically targets the live production database and never drops databases implicitly.
set -euo pipefail

COMPOSE_PROJECT="${COMPOSE_PROJECT_NAME:-examportal-staging}"
COMPOSE_FILES="${COMPOSE_FILES:-docker-compose.yml:docker-compose.staging.yml}"
DB_SERVICE="${DB_SERVICE:-db}"
DB_USER="${DB_USER:-}"
TARGET_DB="${TARGET_DB:-}"
BACKUP_FILE="${1:-}"
CONFIRM_RESTORE="${CONFIRM_RESTORE:-}"
ALLOW_PRODUCTION_RESTORE="${ALLOW_PRODUCTION_RESTORE:-false}"
PRODUCTION_DB_NAME="${PRODUCTION_DB_NAME:-examportal}"
DOCKER_BIN="${DOCKER_BIN:-docker}"

usage() {
  cat <<'EOF'
Usage: scripts/restore_db.sh <path-to-backup.dump>

Required environment variables:
  DB_USER          PostgreSQL user
  TARGET_DB        Explicit destination database name (must already exist)
  CONFIRM_RESTORE  Must be set to exactly: YES_I_UNDERSTAND_RESTORE

Optional environment variables:
  COMPOSE_PROJECT_NAME      Default: examportal-staging
  COMPOSE_FILES             Default: docker-compose.yml:docker-compose.staging.yml
  DB_SERVICE                Default: db
  PRODUCTION_DB_NAME        Protected DB name (default: examportal)
  ALLOW_PRODUCTION_RESTORE  Default: false (must be "true" to target PRODUCTION_DB_NAME)
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

if [[ -z "${BACKUP_FILE}" ]]; then
  echo "ERROR: Explicit backup file path is required." >&2
  usage >&2
  exit 2
fi

if [[ ! -f "${BACKUP_FILE}" || ! -s "${BACKUP_FILE}" ]]; then
  echo "ERROR: Backup file does not exist or is empty: ${BACKUP_FILE}" >&2
  exit 3
fi

if [[ -z "${DB_USER}" || -z "${TARGET_DB}" ]]; then
  echo "ERROR: DB_USER and TARGET_DB must be explicitly set." >&2
  exit 4
fi

if [[ "${TARGET_DB}" == "${PRODUCTION_DB_NAME}" && "${ALLOW_PRODUCTION_RESTORE}" != "true" ]]; then
  echo "ERROR: Refusing to restore directly into protected database '${PRODUCTION_DB_NAME}'." >&2
  echo "Restore into a separate database first (e.g. TARGET_DB=examportal_restore_verify)." >&2
  exit 5
fi

if [[ "${CONFIRM_RESTORE}" != "YES_I_UNDERSTAND_RESTORE" ]]; then
  echo "ERROR: Explicit confirmation required. Set CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE." >&2
  exit 6
fi

IFS=':' read -r -a _files <<< "${COMPOSE_FILES}"
COMPOSE_ARGS=(-p "${COMPOSE_PROJECT}")
for f in "${_files[@]}"; do
  COMPOSE_ARGS+=(-f "${f}")
done

# Validate that the file is a readable PostgreSQL custom-format archive
echo "Validating archive format with pg_restore --list..."
if ! "${DOCKER_BIN}" compose "${COMPOSE_ARGS[@]}" exec -T "${DB_SERVICE}" \
  pg_restore --list < "${BACKUP_FILE}" > /dev/null; then
  echo "ERROR: Invalid or corrupted PostgreSQL custom-format archive: ${BACKUP_FILE}" >&2
  exit 7
fi

echo "Restoring '${BACKUP_FILE}' into target database '${TARGET_DB}'..."
if ! "${DOCKER_BIN}" compose "${COMPOSE_ARGS[@]}" exec -T "${DB_SERVICE}" \
  pg_restore -U "${DB_USER}" -d "${TARGET_DB}" --no-owner --no-acl --exit-on-error < "${BACKUP_FILE}"; then
  echo "ERROR: pg_restore failed for target database '${TARGET_DB}'." >&2
  exit 8
fi

echo "SUCCESS: Restore completed into '${TARGET_DB}'."
