#!/usr/bin/env bash
# Mock-based unit tests for scripts/backup_db.sh and scripts/restore_db.sh
# Runs strictly in a temporary directory with a fake `docker` binary.
# Never touches real Docker, databases, or existing backup directories.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_SCRIPT="${REPO_ROOT}/scripts/backup_db.sh"
RESTORE_SCRIPT="${REPO_ROOT}/scripts/restore_db.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

FAKE_BIN="${TMP_ROOT}/bin"
BACKUP_DIR="${TMP_ROOT}/backups"
mkdir -p "${FAKE_BIN}" "${BACKUP_DIR}"

# Create fake docker executable controlled by FAKE_MODE env var
cat > "${FAKE_BIN}/docker" <<'EOF'
#!/usr/bin/env bash
mode="${FAKE_MODE:-ok}"
if [[ "$*" == *"pg_dump"* ]]; then
  if [[ "${mode}" == "dump_fail" ]]; then
    printf 'PARTIAL'
    exit 1
  fi
  printf 'PGDMP-MOCK-ARCHIVE-CONTENT\n'
  exit 0
fi
if [[ "$*" == *"pg_restore --list"* ]]; then
  data="$(cat)"
  if [[ "${data}" == PGDMP* ]]; then
    echo "; Archive created"
    exit 0
  fi
  echo "pg_restore: error: input file does not appear to be a valid archive" >&2
  exit 1
fi
if [[ "$*" == *"pg_restore"* ]]; then
  cat > /dev/null
  exit 0
fi
exit 0
EOF
chmod +x "${FAKE_BIN}/docker"

PASS=0
FAIL=0

assert_fail() {
  local name="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "FAIL: ${name} (expected non-zero exit)"
    FAIL=$((FAIL + 1))
  else
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  fi
}

assert_pass() {
  local name="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected zero exit)"
    FAIL=$((FAIL + 1))
  fi
}

# 1. Missing config fails safely
assert_fail "backup fails without DB_NAME/DB_USER" \
  env DOCKER_BIN="${FAKE_BIN}/docker" BACKUP_DIR="${BACKUP_DIR}" bash "${BACKUP_SCRIPT}"

# 2. Failed backup removes partial output
assert_fail "backup fails on pg_dump error" \
  env DOCKER_BIN="${FAKE_BIN}/docker" FAKE_MODE=dump_fail DB_NAME=testdb DB_USER=testuser BACKUP_DIR="${BACKUP_DIR}" bash "${BACKUP_SCRIPT}"
PARTIAL_COUNT="$(find "${BACKUP_DIR}" -name '*.partial' | wc -l | tr -d ' ')"
if [[ "${PARTIAL_COUNT}" == "0" ]]; then
  echo "PASS: partial backup removed on failure"
  PASS=$((PASS + 1))
else
  echo "FAIL: partial backup left behind (${PARTIAL_COUNT})"
  FAIL=$((FAIL + 1))
fi

# 3. Successful backup produces non-empty archive with retention disabled by default
assert_pass "backup succeeds with valid config" \
  env DOCKER_BIN="${FAKE_BIN}/docker" DB_NAME=testdb DB_USER=testuser BACKUP_DIR="${BACKUP_DIR}" bash "${BACKUP_SCRIPT}"
GOOD_DUMP="$(find "${BACKUP_DIR}" -name 'dhrona_testdb_*.dump' | head -n 1)"
if [[ -n "${GOOD_DUMP}" && -s "${GOOD_DUMP}" ]]; then
  echo "PASS: backup archive created"
  PASS=$((PASS + 1))
else
  echo "FAIL: backup archive missing or empty"
  FAIL=$((FAIL + 1))
fi

# 4. Invalid backup file rejected by restore
BAD_DUMP="${TMP_ROOT}/bad.dump"
echo "NOT_A_PG_ARCHIVE" > "${BAD_DUMP}"
assert_fail "restore rejects invalid archive" \
  env DOCKER_BIN="${FAKE_BIN}/docker" DB_USER=testuser TARGET_DB=verify_db CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE bash "${RESTORE_SCRIPT}" "${BAD_DUMP}"

# 5. Restore requires explicit confirmation
assert_fail "restore requires CONFIRM_RESTORE" \
  env DOCKER_BIN="${FAKE_BIN}/docker" DB_USER=testuser TARGET_DB=verify_db bash "${RESTORE_SCRIPT}" "${GOOD_DUMP}"

# 6. Restore refuses protected production database by default
assert_fail "restore refuses production DB by default" \
  env DOCKER_BIN="${FAKE_BIN}/docker" DB_USER=testuser TARGET_DB=examportal CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE bash "${RESTORE_SCRIPT}" "${GOOD_DUMP}"

# 7. Restore succeeds into explicit separate target DB with confirmation
assert_pass "restore succeeds into separate verify DB" \
  env DOCKER_BIN="${FAKE_BIN}/docker" DB_USER=testuser TARGET_DB=verify_db CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE bash "${RESTORE_SCRIPT}" "${GOOD_DUMP}"

# 8. Retention disabled by default (create older fake dump and confirm kept)
sleep 1
OUTSIDE_FILE="${TMP_ROOT}/dhrona_outside_20200101T000000Z.dump"
touch "${OUTSIDE_FILE}"
touch "${BACKUP_DIR}/dhrona_testdb_20200101T000000Z.dump"
touch "${BACKUP_DIR}/dhrona_testdb_20200102T000000Z.dump"
assert_pass "backup keeps old files when retention disabled" \
  env DOCKER_BIN="${FAKE_BIN}/docker" DB_NAME=testdb DB_USER=testuser BACKUP_DIR="${BACKUP_DIR}" bash "${BACKUP_SCRIPT}"
if [[ -f "${BACKUP_DIR}/dhrona_testdb_20200101T000000Z.dump" && -f "${OUTSIDE_FILE}" ]]; then
  echo "PASS: retention disabled by default & outside file untouched"
  PASS=$((PASS + 1))
else
  echo "FAIL: retention unexpectedly deleted files"
  FAIL=$((FAIL + 1))
fi

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
