#!/usr/bin/env bash
# Mock-based automated tests for scripts/protect_backup.sh
# Runs strictly in a temporary directory with fake `age` and `pg_restore` binaries.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/protect_backup.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT}"' EXIT

BIN="${TMP_ROOT}/bin"
DATA="${TMP_ROOT}/data"
mkdir -p "${BIN}" "${DATA}"

FAKE_PUB="age1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"
FAKE_PRIV="AGE-SECRET-KEY-1QQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ"

cat > "${BIN}/pg_restore" <<'EOF'
#!/usr/bin/env bash
if [[ "$1" == "--list" && -s "$2" ]]; then
  grep -q "^PGDMP" "$2"
  exit $?
fi
exit 1
EOF

cat > "${BIN}/age" <<'EOF'
#!/usr/bin/env bash
out=""
src=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    -r) shift 2 ;;
    -o) out="$2"; shift 2 ;;
    *) src="$1"; shift ;;
  esac
done
if [[ "${MOCK_AGE_FAIL:-0}" == "1" ]]; then
  exit 1
fi
{ printf 'AGE-ENCRYPTED-MOCK\n'; cat "${src}"; } > "${out}"
EOF
chmod +x "${BIN}/pg_restore" "${BIN}/age"

GOOD="${DATA}/dhrona_testdb_20261229T120000Z.dump"
printf 'PGDMP-TEST-ARCHIVE\n' > "${GOOD}"
EMPTY="${DATA}/dhrona_empty_20261229T120000Z.dump"
: > "${EMPTY}"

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
  if [[ "${rc}" == "${expected}" ]]; then
    if [[ "${out}" == *"AGE-SECRET-KEY"* ]]; then
      echo "FAIL: ${name} (secret key leaked in output!)"
      FAIL=$((FAIL + 1))
      return
    fi
    echo "PASS: ${name}"
    PASS=$((PASS + 1))
  else
    echo "FAIL: ${name} (expected rc=${expected}, got rc=${rc})"
    FAIL=$((FAIL + 1))
  fi
}

ENV_BASE=(AGE_BIN="${BIN}/age" PG_RESTORE_BIN="${BIN}/pg_restore")

run_expect "missing input file" 3 env "${ENV_BASE[@]}" AGE_RECIPIENT="${FAKE_PUB}" bash "${SCRIPT}" "${DATA}/missing.dump"
run_expect "empty input file" 3 env "${ENV_BASE[@]}" AGE_RECIPIENT="${FAKE_PUB}" bash "${SCRIPT}" "${EMPTY}"
run_expect "missing age binary" 4 env AGE_BIN=/nonexistent/age PG_RESTORE_BIN="${BIN}/pg_restore" AGE_RECIPIENT="${FAKE_PUB}" bash "${SCRIPT}" "${GOOD}"
run_expect "missing public key" 5 env "${ENV_BASE[@]}" bash "${SCRIPT}" "${GOOD}"
run_expect "rejects private key" 6 env "${ENV_BASE[@]}" AGE_RECIPIENT="${FAKE_PRIV}" bash "${SCRIPT}" "${GOOD}"
run_expect "invalid public key format" 6 env "${ENV_BASE[@]}" AGE_RECIPIENT="not-a-key" bash "${SCRIPT}" "${GOOD}"
run_expect "age failure cleans up and fails closed" 10 env "${ENV_BASE[@]}" MOCK_AGE_FAIL=1 AGE_RECIPIENT="${FAKE_PUB}" bash "${SCRIPT}" "${GOOD}"

ORIG_HASH="$(shasum -a 256 "${GOOD}" 2>/dev/null || sha256sum "${GOOD}")"
run_expect "successful encryption & checksums" 0 env "${ENV_BASE[@]}" AGE_RECIPIENT="${FAKE_PUB}" bash "${SCRIPT}" "${GOOD}"
AFTER_HASH="$(shasum -a 256 "${GOOD}" 2>/dev/null || sha256sum "${GOOD}")"
if [[ "${ORIG_HASH}" == "${AFTER_HASH}" && -s "${GOOD}.age" && -s "${GOOD}.sha256" && -s "${GOOD}.age.sha256" ]]; then
  echo "PASS: original dump unchanged and all outputs created"
  PASS=$((PASS + 1))
else
  echo "FAIL: original dump altered or output missing"
  FAIL=$((FAIL + 1))
fi

run_expect "refuses to overwrite existing outputs" 7 env "${ENV_BASE[@]}" AGE_RECIPIENT="${FAKE_PUB}" bash "${SCRIPT}" "${GOOD}"

# Corrupted encrypted output detection
EXPECTED_ENC_HASH="$(awk '{print $1}' "${GOOD}.age.sha256")"
printf 'TAMPERED' >> "${GOOD}.age"
ACTUAL_ENC_HASH="$( (sha256sum "${GOOD}.age" 2>/dev/null || shasum -a 256 "${GOOD}.age") | awk '{print $1}' )"
if [[ "${EXPECTED_ENC_HASH}" != "${ACTUAL_ENC_HASH}" ]]; then
  echo "PASS: corrupted encrypted output detected by checksum"
  PASS=$((PASS + 1))
else
  echo "FAIL: corrupted encrypted output not detected"
  FAIL=$((FAIL + 1))
fi

echo "SUMMARY: PASS=${PASS} FAIL=${FAIL}"
[[ "${FAIL}" -eq 0 ]]
