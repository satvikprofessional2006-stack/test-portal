#!/usr/bin/env bash
# Focused mock tests for E3.9 alert deduplication, cooldown, retry/backoff & recovery
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/check_health.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

BIN="${TMP_ROOT}/bin"
BACKUPS="${TMP_ROOT}/backups"
STATE="${TMP_ROOT}/alert_state"
POST_LOG="${TMP_ROOT}/posts.log"
mkdir -p "${BIN}" "${BACKUPS}"
touch "${BACKUPS}/dhrona_examportal_20261229T000000Z.dump"

cat > "${BIN}/docker" <<'EOF'
#!/usr/bin/env bash
if [[ "${MOCK_DOCKER:-ok}" == "db_down" && "$*" == *"db-1"* ]]; then
  echo "exited|unhealthy|0"; exit 0
fi
if [[ "${MOCK_DOCKER:-ok}" == "restarts" && "$*" == *"worker-1"* ]]; then
  echo "running|healthy|5"; exit 0
fi
echo "running|healthy|0"
EOF

cat > "${BIN}/curl" <<'EOF'
#!/usr/bin/env bash
if [[ "$*" == *"POST"* ]]; then
  echo "POST" >> "${MOCK_POST_LOG}"
  case "${MOCK_WH:-200}" in
    200) printf '200'; exit 0 ;;
    400) printf '400'; exit 0 ;;
    500) printf '500'; exit 0 ;;
    timeout) exit 28 ;;
  esac
fi
printf '200'
EOF

cat > "${BIN}/df" <<'EOF'
#!/usr/bin/env bash
echo "Filesystem 1024-blocks Used Available Capacity Mounted on"
echo "/dev/disk1 1000 500 500 40% /"
EOF
chmod +x "${BIN}/docker" "${BIN}/curl" "${BIN}/df"

PASS=0
FAIL=0
BASE=(
  DOCKER_BIN="${BIN}/docker"
  CURL_BIN="${BIN}/curl"
  DF_BIN="${BIN}/df"
  BACKUP_DIR="${BACKUPS}"
  ALERT_STATE_FILE="${STATE}"
  ALERT_WEBHOOK_URL="https://example.invalid/hook"
  ALERT_COOLDOWN_SECONDS=1800
  ALERT_MAX_RETRIES=2
  ALERT_RETRY_BASE_SECONDS=0
  MOCK_POST_LOG="${POST_LOG}"
)

assert_eq() {
  local name="$1" exp="$2" got="$3"
  if [[ "${exp}" == "${got}" ]]; then
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected=${exp}, got=${got})"
    FAIL=$((FAIL + 1))
  fi
}

# 1. First alert delivered + state file 0600
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_DOCKER=restarts bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "first warning alert returns 0" 0 "${rc}"
assert_eq "first alert sent 1 POST" 1 "$(wc -l < "${POST_LOG}" | tr -d ' ')"
assert_eq "state file mode 600" 600 "$(stat -f '%Lp' "${STATE}" 2>/dev/null || stat -c '%a' "${STATE}")"

# 2. Duplicate alert suppressed within cooldown
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_DOCKER=restarts bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "duplicate suppressed (0 POSTs)" 0 "$(wc -l < "${POST_LOG}" | tr -d ' ')"

# 3. Escalation (WARNING -> CRITICAL) bypasses cooldown
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_DOCKER=db_down bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "escalation returns 1" 1 "${rc}"
assert_eq "escalation sent 1 POST" 1 "$(wc -l < "${POST_LOG}" | tr -d ' ')"

# 4. Cooldown expiry re-sends alert
: > "${POST_LOG}"
set +e; env "${BASE[@]}" ALERT_COOLDOWN_SECONDS=0 MOCK_DOCKER=db_down bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "cooldown expiry re-sends 1 POST" 1 "$(wc -l < "${POST_LOG}" | tr -d ' ')"

# 5. Recovery notification sent once & state cleared
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_DOCKER=ok bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "recovery returns 0" 0 "${rc}"
assert_eq "recovery sent 1 POST" 1 "$(wc -l < "${POST_LOG}" | tr -d ' ')"
[[ ! -f "${STATE}" ]] && { echo "PASS: state cleared after recovery"; PASS=$((PASS + 1)); } || { echo "FAIL: state not cleared"; FAIL=$((FAIL + 1)); }

# 6. Repeated healthy check sends 0 POSTs
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_DOCKER=ok bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "repeated healthy sends 0 POSTs" 0 "$(wc -l < "${POST_LOG}" | tr -d ' ')"

# 7. HTTP 4xx does NOT retry (1 attempt only)
: > "${POST_LOG}"
rm -f "${STATE}"
set +e; env "${BASE[@]}" MOCK_WH=400 MOCK_DOCKER=db_down bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "HTTP 4xx returns 1" 1 "${rc}"
assert_eq "HTTP 4xx not retried (1 POST)" 1 "$(wc -l < "${POST_LOG}" | tr -d ' ')"

# 8. HTTP 5xx retries (1 + ALERT_MAX_RETRIES=2 = 3 attempts)
: > "${POST_LOG}"
rm -f "${STATE}"
set +e; env "${BASE[@]}" MOCK_WH=500 MOCK_DOCKER=db_down bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "HTTP 5xx returns 1" 1 "${rc}"
assert_eq "HTTP 5xx retried 3 total POSTs" 3 "$(wc -l < "${POST_LOG}" | tr -d ' ')"

# 9. Webhook timeout retries & never leaks webhook URL
: > "${POST_LOG}"
rm -f "${STATE}"
set +e; out="$(env "${BASE[@]}" MOCK_WH=timeout MOCK_DOCKER=db_down bash "${SCRIPT}" 2>&1)"; rc=$?; set -e
assert_eq "webhook timeout returns 1" 1 "${rc}"
assert_eq "webhook timeout retried 3 total POSTs" 3 "$(wc -l < "${POST_LOG}" | tr -d ' ')"
[[ "${out}" != *"example.invalid"* ]] && { echo "PASS: webhook URL not leaked"; PASS=$((PASS + 1)); } || { echo "FAIL: webhook URL leaked"; FAIL=$((FAIL + 1)); }

# 10. Recovery notification failure retains state & retries on next healthy run
printf 'deadbeef|1000\n' > "${STATE}"
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_WH=500 MOCK_DOCKER=ok bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "recovery webhook failure returns 1" 1 "${rc}"
[[ -f "${STATE}" ]] && { echo "PASS: state retained after recovery failure"; PASS=$((PASS + 1)); } || { echo "FAIL: state cleared on recovery failure"; FAIL=$((FAIL + 1)); }
: > "${POST_LOG}"
set +e; env "${BASE[@]}" MOCK_WH=200 MOCK_DOCKER=ok bash "${SCRIPT}" >/dev/null 2>&1; rc=$?; set -e
assert_eq "recovery retried on next healthy run (returns 0)" 0 "${rc}"
assert_eq "recovery retry sent 1 POST" 1 "$(wc -l < "${POST_LOG}" | tr -d ' ')"
[[ ! -f "${STATE}" ]] && { echo "PASS: state cleared after recovery retry"; PASS=$((PASS + 1)); } || { echo "FAIL: state not cleared after retry"; FAIL=$((FAIL + 1)); }

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
