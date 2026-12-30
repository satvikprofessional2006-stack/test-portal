#!/usr/bin/env bash
# Mock-based automated tests for scripts/run_backup_pipeline.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/run_backup_pipeline.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

BIN="${TMP_ROOT}/bin"
BACKUPS="${TMP_ROOT}/backups"
mkdir -p "${BIN}" "${BACKUPS}"

# Pre-existing older dump (must never be selected)
touch "${BACKUPS}/dhrona_old_20200101T000000Z.dump"

cat > "${BIN}/backup_mock.sh" <<'EOF'
#!/usr/bin/env bash
[[ "${MOCK_BACKUP:-ok}" == "fail" ]] && exit 4
if [[ "${MOCK_BACKUP:-ok}" == "no_path" ]]; then
  echo "SUCCESS: done"
  exit 0
fi
f="${BACKUP_DIR}/dhrona_testdb_20261229T140000Z.dump"
printf 'PGDMP-NEW\n' > "${f}"
echo "SUCCESS: Backup written to ${f} (10 bytes)."
EOF

cat > "${BIN}/protect_mock.sh" <<'EOF'
#!/usr/bin/env bash
[[ "${MOCK_PROTECT:-ok}" == "fail" ]] && exit 10
dump="$1"
[[ "${dump}" == *"20200101"* ]] && { echo "ERROR: PICKED_OLD_DUMP" >&2; exit 99; }
[[ "${MOCK_PROTECT:-ok}" == "no_enc" ]] && exit 0
printf 'AGE-MOCK\n' > "${dump}.age"
[[ "${MOCK_PROTECT:-ok}" == "no_man" ]] && exit 0
printf '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef  %s.age\n' "$(basename "${dump}")" > "${dump}.age.sha256"
EOF

cat > "${BIN}/upload_mock.sh" <<'EOF'
#!/usr/bin/env bash
[[ "$1" != *.dump.age ]] && { echo "ERROR: UPLOADED_PLAINTEXT" >&2; exit 99; }
[[ "${MOCK_UPLOAD:-ok}" == "fail" ]] && exit 7
exit 0
EOF

chmod +x "${BIN}/backup_mock.sh" "${BIN}/protect_mock.sh" "${BIN}/upload_mock.sh"

PASS=0
FAIL=0

run_expect() {
  local name="$1" expected="$2"
  shift 2
  rm -f "${BACKUPS}"/dhrona_testdb_*
  set +e
  local out
  out="$("$@" 2>&1)"
  local rc=$?
  set -e
  if [[ "${rc}" == "${expected}" && "${out}" != *"PICKED_OLD_DUMP"* && "${out}" != *"UPLOADED_PLAINTEXT"* && "${out}" != *"SECRET_VAL"* ]]; then
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected rc=${expected}, got rc=${rc}) :: ${out}"
    FAIL=$((FAIL + 1))
  fi
}

LOCK_PATH="${TMP_ROOT}/pipeline.lock"
ENV_BASE=(
  BACKUP_SCRIPT="${BIN}/backup_mock.sh"
  PROTECT_SCRIPT="${BIN}/protect_mock.sh"
  UPLOAD_SCRIPT="${BIN}/upload_mock.sh"
  BACKUP_DIR="${BACKUPS}"
  LOCK_FILE="${LOCK_PATH}"
  AWS_SECRET_ACCESS_KEY="SECRET_VAL"
)

run_expect "local pipeline success (upload disabled)" 0 env "${ENV_BASE[@]}" bash "${SCRIPT}"
run_expect "full pipeline with upload success" 0 env "${ENV_BASE[@]}" S3_BUCKET="test-bkt" bash "${SCRIPT}"
run_expect "backup failure stops pipeline" 3 env "${ENV_BASE[@]}" MOCK_BACKUP=fail bash "${SCRIPT}"
run_expect "missing generated dump path fails" 3 env "${ENV_BASE[@]}" MOCK_BACKUP=no_path bash "${SCRIPT}"
run_expect "encryption failure stops pipeline" 4 env "${ENV_BASE[@]}" MOCK_PROTECT=fail bash "${SCRIPT}"
run_expect "missing encrypted artifact fails" 4 env "${ENV_BASE[@]}" MOCK_PROTECT=no_enc bash "${SCRIPT}"
run_expect "missing checksum manifest fails" 4 env "${ENV_BASE[@]}" MOCK_PROTECT=no_man bash "${SCRIPT}"
run_expect "upload failure returns 5" 5 env "${ENV_BASE[@]}" S3_BUCKET="test-bkt" MOCK_UPLOAD=fail bash "${SCRIPT}"

# Lock contention test
mkdir -p "${LOCK_PATH}.d"
run_expect "lock contention returns 1" 1 env "${ENV_BASE[@]}" bash "${SCRIPT}"
rmdir "${LOCK_PATH}.d"

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
