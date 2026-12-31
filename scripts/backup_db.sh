#!/usr/bin/env bash
# DHRONA — Safe PostgreSQL Custom-Format Backup Script
# Uses `pg_dump -Fc` against the existing Docker Compose `db` service.
# Never hardcodes or prints credentials. Removes partial files on failure.
set -euo pipefail

COMPOSE_PROJECT="${COMPOSE_PROJECT_NAME:-examportal-staging}"
COMPOSE_FILES="${COMPOSE_FILES:-docker-compose.yml:docker-compose.staging.yml}"
DB_SERVICE="${DB_SERVICE:-db}"
DB_NAME="${DB_NAME:-}"
DB_USER="${DB_USER:-}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_ENABLED="${RETENTION_ENABLED:-false}"
RETENTION_KEEP_COUNT="${RETENTION_KEEP_COUNT:-14}"
DOCKER_BIN="${DOCKER_BIN:-docker}"

usage() {
  cat <<'EOF'
Usage: scripts/backup_db.sh [options]

Environment variables (no credentials are hardcoded):
  DB_NAME               Database name (required unless DB_NAME_DEFAULT=true)
  DB_USER               Database user (required)
  COMPOSE_PROJECT_NAME  Compose project name (default: examportal-staging)
  COMPOSE_FILES         Colon-separated compose files (default: docker-compose.yml:docker-compose.staging.yml)
  DB_SERVICE            PostgreSQL service name (default: db)
  BACKUP_DIR            Host-side directory for backups (default: ./backups)
  RETENTION_ENABLED     Set to "true" to prune old backups (default: false)
  RETENTION_KEEP_COUNT  Number of most recent backups to keep (default: 14)
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

# Validate required configuration
if [[ -z "${DB_NAME}" || -z "${DB_USER}" ]]; then
  echo "ERROR: DB_NAME and DB_USER must be set in the environment." >&2
  exit 2
fi

if [[ -z "${BACKUP_DIR}" ]]; then
  echo "ERROR: BACKUP_DIR must not be empty." >&2
  exit 2
fi

# Build compose file flags
IFS=':' read -r -a _files <<< "${COMPOSE_FILES}"
COMPOSE_ARGS=(-p "${COMPOSE_PROJECT}")
for f in "${_files[@]}"; do
  COMPOSE_ARGS+=(-f "${f}")
done

# Prepare host backup directory with restrictive permissions
mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"
RESOLVED_BACKUP_DIR="$(cd "${BACKUP_DIR}" && pwd)"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${RESOLVED_BACKUP_DIR}/dhrona_${DB_NAME}_${TIMESTAMP}.dump"
TMP_FILE="${OUT_FILE}.partial"

if [[ -e "${OUT_FILE}" ]]; then
  echo "ERROR: Backup file already exists: ${OUT_FILE}" >&2
  exit 3
fi

cleanup_partial() {
  if [[ -f "${TMP_FILE}" ]]; then
    rm -f "${TMP_FILE}"
  fi
}
trap cleanup_partial EXIT

echo "Starting PostgreSQL backup for service '${DB_SERVICE}' (db='${DB_NAME}')..."
umask 077
if ! "${DOCKER_BIN}" compose "${COMPOSE_ARGS[@]}" exec -T "${DB_SERVICE}" \
  pg_dump -U "${DB_USER}" -d "${DB_NAME}" -Fc --no-owner --no-acl > "${TMP_FILE}"; then
  echo "ERROR: pg_dump failed. Partial file removed." >&2
  exit 4
fi

if [[ ! -s "${TMP_FILE}" ]]; then
  echo "ERROR: Backup output is empty. Partial file removed." >&2
  exit 5
fi

mv "${TMP_FILE}" "${OUT_FILE}"
chmod 600 "${OUT_FILE}"
trap - EXIT

BYTES="$(wc -c < "${OUT_FILE}" | tr -d ' ')"
echo "SUCCESS: Backup written to ${OUT_FILE} (${BYTES} bytes)."

# Optional retention pruning (disabled by default)
if [[ "${RETENTION_ENABLED}" == "true" ]]; then
  if ! [[ "${RETENTION_KEEP_COUNT}" =~ ^[0-9]+$ ]] || [[ "${RETENTION_KEEP_COUNT}" -lt 1 ]]; then
    echo "ERROR: RETENTION_KEEP_COUNT must be a positive integer." >&2
    exit 6
  fi

  echo "Retention enabled: keeping ${RETENTION_KEEP_COUNT} most recent *.dump files in ${RESOLVED_BACKUP_DIR}."
  # Collect only regular files directly inside RESOLVED_BACKUP_DIR
  mapfile -t BACKUPS < <(find "${RESOLVED_BACKUP_DIR}" -maxdepth 1 -type f -name 'dhrona_*.dump' | sort -r)
  if (( ${#BACKUPS[@]} > RETENTION_KEEP_COUNT )); then
    for old_file in "${BACKUPS[@]:RETENTION_KEEP_COUNT}"; do
      # Safety guard: ensure target strictly resides inside RESOLVED_BACKUP_DIR
      case "${old_file}" in
        "${RESOLVED_BACKUP_DIR}"/*)
          rm -f "${old_file}"
          echo "PRUNED: ${old_file}"
          ;;
        *)
          echo "ERROR: Refusing to delete path outside backup directory: ${old_file}" >&2
          exit 7
          ;;
      esac
    done
  else
    echo "Retention: nothing to prune (${#BACKUPS[@]} file(s) present)."
  fi
fi
