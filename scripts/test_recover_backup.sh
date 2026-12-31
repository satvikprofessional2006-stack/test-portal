#!/usr/bin/env bash
# Mock-based automated tests for scripts/recover_backup.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/recover_backup.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

BIN="${TMP_ROOT}/bin"
STORE="${TMP_ROOT}/store"
mkdir -p "${BIN}" "${STORE}"

FAKE_ID="${TMP_ROOT}/id.txt"
echo "AGE-SECRET-KEY-MOCK-DO-NOT-PRINT" > "${FAKE_ID}"
chmod 600 "${FAKE_ID}"

ENC_NAME="dhrona_examportal_20261229T133500Z.dump.age"
printf 'MOCK-AGE-CIPHERTEXT\n' > "${STORE}/${ENC_NAME}"
SHA="$( (sha256sum "${STORE}/${ENC_NAME}" 2>/dev/null || shasum -a 256 "${STORE}/${ENC_NAME}") | awk '{print $1}' )"
printf '%s  %s\n' "${SHA}" "${ENC_NAME}" > "${STORE}/${ENC_NAME}.sha256"

cat > "${BIN}/aws" <<EOF
#!/usr/bin/env bash
out="\${!#}"
key=""
prev=""
for a in "\$@"; do
  [[ "\${prev}" == "--key" ]] && key="\${a}"
  prev="\${a}"
done
if [[ "\${MOCK_DL:-ok}" == "missing_enc" && "\${key}" != *.sha256 ]]; then exit 254; fi
if [[ "\${MOCK_DL:-ok}" == "missing_man" && "\${key}" == *.sha256 ]]; then exit 254; fi
if [[ "\${MOCK_DL:-ok}" == "corrupt_enc" && "\${key}" != *.sha256 ]]; then echo "CORRUPT" > "\${out}"; exit 0; fi
if [[ "\${MOCK_DL:-ok}" == "bad_man" && "\${key}" == *.sha256 ]]; then echo "BAD" > "\${out}"; exit 0; fi
cp "${STORE}/\$(basename "\${key}")" "\${out}"
EOF

cat > "${BIN}/age" <<'EOF'
#!/usr/bin/env bash
[[ "${MOCK_AGE:-ok}" == "wrong_key" ]] && exit 1
out=""
while [[ $# -gt 0 ]]; do
  [[ "$1" == "-o" ]] && { out="$2"; shift 2; } || shift
done
printf 'PGDMP-DECRYPTED-MOCK\n' > "${out}"
EOF

cat > "${BIN}/restore_mock.sh" <<'EOF'
#!/usr/bin/env bash
[[ "${MOCK_RESTORE:-ok}" == "fail" ]] && exit 8
[[ -s "$1" ]] && exit 0
exit 1
EOF
chmod +x "${BIN}/aws" "${BIN}/age" "${BIN}/restore_mock.sh"

PASS=0
FAIL=0

run_expect() {
  local name="$1" expected="$2"
  shift 2
  set +e
  local out
  out="$("$@" 2>&1)"
  local rc=$?
  set -e
  if [[ "${rc}" == "${expected}" && "${out}" != *"AGE-SECRET-KEY"* && "${out}" != *"SECRET_VAL"* ]]; then
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected rc=${expected}, got rc=${rc}) :: ${out}"
    FAIL=$((FAIL + 1))
  fi
}

ENV_BASE=(
  AWS_BIN="${BIN}/aws"
  AGE_BIN="${BIN}/age"
  RESTORE_SCRIPT="${BIN}/restore_mock.sh"
  S3_BUCKET="test-bucket"
  AWS_ACCESS_KEY_ID="ACCESS_VAL"
  AWS_SECRET_ACCESS_KEY="SECRET_VAL"
  AGE_IDENTITY_FILE="${FAKE_ID}"
  DB_USER="drill_user"
  TARGET_DB="drill_restore"
  CONFIRM_RESTORE="YES_I_UNDERSTAND_RESTORE"
)

KEY="backups/dhrona/${ENC_NAME}"
run_expect "valid off-host recovery" 0 env "${ENV_BASE[@]}" bash "${SCRIPT}" "${KEY}"
run_expect "missing encrypted backup" 7 env "${ENV_BASE[@]}" MOCK_DL=missing_enc bash "${SCRIPT}" "${KEY}"
run_expect "missing checksum manifest" 7 env "${ENV_BASE[@]}" MOCK_DL=missing_man bash "${SCRIPT}" "${KEY}"
run_expect "corrupted encrypted backup rejected" 8 env "${ENV_BASE[@]}" MOCK_DL=corrupt_enc bash "${SCRIPT}" "${KEY}"
run_expect "malformed manifest rejected" 8 env "${ENV_BASE[@]}" MOCK_DL=bad_man bash "${SCRIPT}" "${KEY}"
run_expect "wrong age decryption key rejected" 9 env "${ENV_BASE[@]}" MOCK_AGE=wrong_key bash "${SCRIPT}" "${KEY}"
run_expect "restore failure propagated" 8 env "${ENV_BASE[@]}" MOCK_RESTORE=fail bash "${SCRIPT}" "${KEY}"
run_expect "refuses protected production DB" 5 env "${ENV_BASE[@]}" TARGET_DB=examportal bash "${SCRIPT}" "${KEY}"
run_expect "requires explicit confirmation" 6 env "${ENV_BASE[@]}" CONFIRM_RESTORE=NO bash "${SCRIPT}" "${KEY}"

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
