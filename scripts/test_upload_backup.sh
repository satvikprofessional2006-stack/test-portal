#!/usr/bin/env bash
# Mock-based automated tests for scripts/upload_backup.sh
# Runs strictly in a temporary directory with a fake `aws` binary.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/upload_backup.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

BIN="${TMP_ROOT}/bin"
DATA="${TMP_ROOT}/data"
mkdir -p "${BIN}" "${DATA}"

ENC="${DATA}/dhrona_examportal_20261229T133500Z.dump.age"
printf 'AGE-ENCRYPTED-TEST-PAYLOAD\n' > "${ENC}"
REAL_SHA="$( (sha256sum "${ENC}" 2>/dev/null || shasum -a 256 "${ENC}") | awk '{print $1}' )"
REAL_SIZE="$(wc -c < "${ENC}" | tr -d ' ')"
printf '%s  %s\n' "${REAL_SHA}" "$(basename "${ENC}")" > "${ENC}.sha256"
MAN_SIZE="$(wc -c < "${ENC}.sha256" | tr -d ' ')"

PLAIN="${DATA}/dhrona_examportal_20261229T133500Z.dump"
printf 'PGDMP-PLAINTEXT\n' > "${PLAIN}"

LOG_FILE="${TMP_ROOT}/aws_calls.log"
STATE_DIR="${TMP_ROOT}/remote_state"
mkdir -p "${STATE_DIR}"

cat > "${BIN}/aws" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "${MOCK_LOG}"
cmd="$2"
key=""
prev=""
for arg in "$@"; do
  [[ "${prev}" == "--key" ]] && key="${arg}"
  prev="${arg}"
done
case "${cmd}" in
  head-object)
    case "${MOCK_HEAD:-normal}" in
      absent) exit 254 ;;
      identical)
        if [[ "${key}" == *.sha256 ]]; then
          echo "${MOCK_MAN_SIZE} None"
        else
          echo "${MOCK_REAL_SIZE} ${MOCK_REAL_SHA}"
        fi
        exit 0 ;;
      conflict)
        echo "999 deadbeef"
        exit 0 ;;
      size_mismatch)
        if [[ -f "${MOCK_STATE}/uploaded_${key##*/}" ]]; then
          echo "999 ${MOCK_REAL_SHA}"
          exit 0
        fi
        exit 254 ;;
      sha_mismatch)
        if [[ -f "${MOCK_STATE}/uploaded_${key##*/}" ]]; then
          echo "${MOCK_REAL_SIZE} 0000000000000000000000000000000000000000000000000000000000000000"
          exit 0
        fi
        exit 254 ;;
      normal)
        if [[ -f "${MOCK_STATE}/uploaded_${key##*/}" ]]; then
          if [[ "${key}" == *.sha256 ]]; then
            echo "${MOCK_MAN_SIZE} None"
          else
            echo "${MOCK_REAL_SIZE} ${MOCK_REAL_SHA}"
          fi
          exit 0
        fi
        exit 254 ;;
    esac
    ;;
  put-object)
    if [[ "${MOCK_PUT:-ok}" == "fail_enc" && "${key}" != *.sha256 ]]; then
      exit 1
    fi
    if [[ "${MOCK_PUT:-ok}" == "fail_man" && "${key}" == *.sha256 ]]; then
      exit 1
    fi
    if [[ "${MOCK_PUT:-ok}" == "timeout" ]]; then
      exit 28
    fi
    touch "${MOCK_STATE}/uploaded_${key##*/}"
    exit 0
    ;;
  get-object)
    out="${!#}"
    if [[ "${MOCK_GET:-ok}" == "fail" ]]; then
      exit 1
    fi
    if [[ "${key}" == *.sha256 ]]; then
      cp "${MOCK_MAN_PATH}" "${out}"
    else
      if [[ "${MOCK_GET:-ok}" == "corrupt" ]]; then
        sed 's/A/B/' "${MOCK_ENC_PATH}" > "${out}"
      else
        cp "${MOCK_ENC_PATH}" "${out}"
      fi
    fi
    exit 0
    ;;
esac
exit 1
EOF
chmod +x "${BIN}/aws"

PASS=0
FAIL=0

run_expect() {
  local name="$1" expected="$2"
  shift 2
  rm -rf "${STATE_DIR}"/*
  : > "${LOG_FILE}"
  set +e
  local out
  out="$("$@" 2>&1)"
  local rc=$?
  set -e
  if [[ "${rc}" == "${expected}" ]]; then
    if [[ "${out}" == *"SECRET_KEY_VALUE"* ]]; then
      echo "FAIL: ${name} (credential leaked!)"
      FAIL=$((FAIL + 1))
      return
    fi
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected rc=${expected}, got rc=${rc}) :: ${out}"
    FAIL=$((FAIL + 1))
  fi
}

ENV_BASE=(
  AWS_BIN="${BIN}/aws"
  S3_BUCKET="test-dhrona-backups"
  AWS_ACCESS_KEY_ID="ACCESS_KEY_VALUE"
  AWS_SECRET_ACCESS_KEY="SECRET_KEY_VALUE"
  MOCK_LOG="${LOG_FILE}"
  MOCK_STATE="${STATE_DIR}"
  MOCK_REAL_SHA="${REAL_SHA}"
  MOCK_REAL_SIZE="${REAL_SIZE}"
  MOCK_MAN_SIZE="${MAN_SIZE}"
  MOCK_ENC_PATH="${ENC}"
  MOCK_MAN_PATH="${ENC}.sha256"
)

run_expect "successful upload" 0 env "${ENV_BASE[@]}" bash "${SCRIPT}" "${ENC}"
run_expect "missing input file" 3 env "${ENV_BASE[@]}" bash "${SCRIPT}" "${DATA}/missing.dump.age"
run_expect "plaintext .dump refused" 3 env "${ENV_BASE[@]}" bash "${SCRIPT}" "${PLAIN}"
run_expect "invalid filename rejected" 3 env "${ENV_BASE[@]}" bash "${SCRIPT}" "${DATA}/not_valid.dump.age" 2>/dev/null || true
run_expect "missing AWS CLI" 4 env AWS_BIN=/nonexistent/aws S3_BUCKET=b AWS_ACCESS_KEY_ID=k AWS_SECRET_ACCESS_KEY=s bash "${SCRIPT}" "${ENC}"
run_expect "missing credentials" 2 env AWS_BIN="${BIN}/aws" S3_BUCKET=b bash "${SCRIPT}" "${ENC}"
run_expect "existing identical remote object" 0 env "${ENV_BASE[@]}" MOCK_HEAD=identical bash "${SCRIPT}" "${ENC}"
run_expect "existing conflicting remote object" 6 env "${ENV_BASE[@]}" MOCK_HEAD=conflict bash "${SCRIPT}" "${ENC}"
run_expect "encrypted upload failure" 7 env "${ENV_BASE[@]}" MOCK_PUT=fail_enc bash "${SCRIPT}" "${ENC}"
run_expect "manifest upload failure" 7 env "${ENV_BASE[@]}" MOCK_PUT=fail_man bash "${SCRIPT}" "${ENC}"
run_expect "remote size mismatch" 8 env "${ENV_BASE[@]}" MOCK_HEAD=size_mismatch bash "${SCRIPT}" "${ENC}"
run_expect "remote sha256 mismatch" 8 env "${ENV_BASE[@]}" MOCK_HEAD=sha_mismatch bash "${SCRIPT}" "${ENC}"
run_expect "same-size remote byte corruption detected" 8 env "${ENV_BASE[@]}" MOCK_GET=corrupt bash "${SCRIPT}" "${ENC}"
run_expect "read-back download failure handled safely" 8 env "${ENV_BASE[@]}" MOCK_GET=fail bash "${SCRIPT}" "${ENC}"
run_expect "network timeout" 7 env "${ENV_BASE[@]}" MOCK_PUT=timeout bash "${SCRIPT}" "${ENC}"

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
