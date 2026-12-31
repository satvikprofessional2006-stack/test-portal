#!/usr/bin/env bash
# Mock-based unit tests for scripts/check_health.sh
# Runs strictly in a temporary directory with fake docker/curl/df binaries.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/check_health.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

BIN="${TMP_ROOT}/bin"
BACKUPS="${TMP_ROOT}/backups"
mkdir -p "${BIN}" "${BACKUPS}"
touch "${BACKUPS}/dhrona_examportal_20261229T000000Z.dump"

cat > "${BIN}/docker" <<'EOF'
#!/usr/bin/env bash
case "${MOCK_DOCKER:-ok}" in
  missing_db)
    [[ "$*" == *"db-1"* ]] && exit 1
    echo "running|healthy|0" ;;
  unhealthy_beat)
    [[ "$*" == *"beat-1"* ]] && { echo "running|unhealthy|0"; exit 0; }
    echo "running|healthy|0" ;;
  restarts)
    [[ "$*" == *"worker-1"* ]] && { echo "running|healthy|5"; exit 0; }
    echo "running|healthy|0" ;;
  unhealthy_worker)
    [[ "$*" == *"worker-1"* ]] && { echo "running|unhealthy|0"; exit 0; }
    echo "running|healthy|0" ;;
  missing_redis)
    [[ "$*" == *"redis-1"* ]] && exit 1
    echo "running|healthy|0" ;;
  missing_proxy)
    [[ "$*" == *"proxy-1"* ]] && exit 1
    echo "running|healthy|0" ;;
  *)
    echo "running|healthy|0" ;;
esac
EOF

cat > "${BIN}/curl" <<'EOF'
#!/usr/bin/env bash
if [[ "$*" == *"POST"* ]]; then
  [[ "${MOCK_WEBHOOK:-ok}" == "fail" ]] && exit 22
  exit 0
fi
if [[ "${MOCK_HTTP:-ok}" == "down" ]]; then
  printf '503'
else
  printf '200'
fi
EOF

cat > "${BIN}/df" <<'EOF'
#!/usr/bin/env bash
echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
echo "/dev/disk1 1000 500 500 ${MOCK_DISK:-40%} /"
EOF

chmod +x "${BIN}/docker" "${BIN}/curl" "${BIN}/df"

PASS=0
FAIL=0

run_expect() {
  local name="$1" expected="$2"
  shift 2
  set +e
  "$@" >/dev/null 2>&1
  local rc=$?
  set -e
  if [[ "${rc}" == "${expected}" ]]; then
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected rc=${expected}, got rc=${rc})"
    FAIL=$((FAIL + 1))
  fi
}

BASE_ENV=(DOCKER_BIN="${BIN}/docker" CURL_BIN="${BIN}/curl" DF_BIN="${BIN}/df" BACKUP_DIR="${BACKUPS}")

run_expect "healthy environment returns 0" 0 env "${BASE_ENV[@]}" bash "${SCRIPT}"
run_expect "critical db missing returns 1" 1 env "${BASE_ENV[@]}" MOCK_DOCKER=missing_db bash "${SCRIPT}"
run_expect "critical http down returns 1" 1 env "${BASE_ENV[@]}" MOCK_HTTP=down bash "${SCRIPT}"
run_expect "high unhealthy beat returns 1" 1 env "${BASE_ENV[@]}" MOCK_DOCKER=unhealthy_beat bash "${SCRIPT}"
run_expect "high disk >= 85% returns 1" 1 env "${BASE_ENV[@]}" MOCK_DISK=92% bash "${SCRIPT}"
run_expect "high missing backup dir returns 1" 1 env "${BASE_ENV[@]}" BACKUP_DIR="${TMP_ROOT}/no_dir" bash "${SCRIPT}"
run_expect "warning restarts only returns 0" 0 env "${BASE_ENV[@]}" MOCK_DOCKER=restarts bash "${SCRIPT}"
run_expect "webhook failure returns 1" 1 env "${BASE_ENV[@]}" MOCK_HTTP=down MOCK_WEBHOOK=fail ALERT_WEBHOOK_URL=https://example.invalid/hook bash "${SCRIPT}"
run_expect "invalid threshold returns 2" 2 env "${BASE_ENV[@]}" DISK_WARN_PCT=abc bash "${SCRIPT}"

# Additional targeted E3.5.3 verification tests
STALE_DIR="${TMP_ROOT}/stale_backups"
mkdir -p "${STALE_DIR}"
touch -t 202001010000 "${STALE_DIR}/dhrona_examportal_20200101T000000Z.dump"
run_expect "stale backup triggers HIGH and returns 1" 1 env "${BASE_ENV[@]}" BACKUP_DIR="${STALE_DIR}" bash "${SCRIPT}"
run_expect "unhealthy worker triggers HIGH and returns 1" 1 env "${BASE_ENV[@]}" MOCK_DOCKER=unhealthy_worker bash "${SCRIPT}"
run_expect "docker unavailable returns 1 safely" 1 env "${BASE_ENV[@]}" DOCKER_BIN=/nonexistent/docker bash "${SCRIPT}"
run_expect "redis failure triggers CRITICAL and returns 1" 1 env "${BASE_ENV[@]}" MOCK_DOCKER=missing_redis bash "${SCRIPT}"
run_expect "proxy failure triggers CRITICAL and returns 1" 1 env "${BASE_ENV[@]}" MOCK_DOCKER=missing_proxy bash "${SCRIPT}"

# Verify latest backup selection using backup_db.sh naming convention
MULTI_DIR="${TMP_ROOT}/multi_backups"
mkdir -p "${MULTI_DIR}"
touch -t 202001010000 "${MULTI_DIR}/dhrona_examportal_20200101T000000Z.dump"
touch "${MULTI_DIR}/dhrona_examportal_20261229T120000Z.dump"
run_expect "latest backup selected by naming convention" 0 env "${BASE_ENV[@]}" BACKUP_DIR="${MULTI_DIR}" bash "${SCRIPT}"

# Off-host backup monitoring mock tests
NOW_TS="$(date -u +%Y%m%dT%H%M%SZ)"
cat > "${BIN}/aws" <<EOF
#!/usr/bin/env bash
if [[ "\$*" == *"list-objects-v2"* ]]; then
  case "\${MOCK_S3:-recent}" in
    recent) echo "backups/dhrona/dhrona_examportal_${NOW_TS}.dump.age" ;;
    multi) echo -e "backups/dhrona/dhrona_examportal_20200101T000000Z.dump.age\tbackups/dhrona/dhrona_examportal_${NOW_TS}.dump.age" ;;
    stale) echo "backups/dhrona/dhrona_examportal_20200101T000000Z.dump.age" ;;
    empty) echo "" ;;
    fail) exit 28 ;;
  esac
  exit 0
fi
if [[ "\$*" == *"get-object"* ]]; then
  out="\${!#}"
  case "\${MOCK_S3_MAN:-ok}" in
    missing|fail) exit 254 ;;
    empty) : > "\${out}"; exit 0 ;;
    malformed) echo "NOT_A_VALID_SHA256" > "\${out}"; exit 0 ;;
    *) echo "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef  dhrona_examportal_${NOW_TS}.dump.age" > "\${out}"; exit 0 ;;
  esac
fi
if [[ "\$*" == *"head-object"* ]]; then
  [[ "\${MOCK_S3_MAN:-ok}" == "missing" ]] && exit 254
  exit 0
fi
exit 1
EOF
chmod +x "${BIN}/aws"

S3_ENV=("${BASE_ENV[@]}" AWS_BIN="${BIN}/aws" S3_BUCKET="test-bucket" AWS_ACCESS_KEY_ID="k" AWS_SECRET_ACCESS_KEY="s")
run_expect "off-host recent verified backup returns 0" 0 env "${S3_ENV[@]}" MOCK_S3=recent bash "${SCRIPT}"
run_expect "off-host multi selects latest backup returns 0" 0 env "${S3_ENV[@]}" MOCK_S3=multi bash "${SCRIPT}"
run_expect "off-host stale backup returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=stale bash "${SCRIPT}"
run_expect "off-host missing backup returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=empty bash "${SCRIPT}"
run_expect "off-host missing manifest returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=recent MOCK_S3_MAN=missing bash "${SCRIPT}"
run_expect "off-host empty manifest returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=recent MOCK_S3_MAN=empty bash "${SCRIPT}"
run_expect "off-host malformed manifest returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=recent MOCK_S3_MAN=malformed bash "${SCRIPT}"
run_expect "off-host manifest download failure returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=recent MOCK_S3_MAN=fail bash "${SCRIPT}"
run_expect "off-host local backup without remote upload returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=empty bash "${SCRIPT}"
run_expect "off-host storage unavailable returns 1" 1 env "${S3_ENV[@]}" MOCK_S3=fail bash "${SCRIPT}"
run_expect "off-host missing credentials returns 1" 1 env "${BASE_ENV[@]}" AWS_BIN="${BIN}/aws" S3_BUCKET="test-bucket" bash "${SCRIPT}"

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
