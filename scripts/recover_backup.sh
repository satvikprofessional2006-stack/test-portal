#!/usr/bin/env bash
# DHRONA — Off-Host Encrypted Backup Recovery Helper
# Downloads `.dump.age` + `.age.sha256` into a restricted temp dir, verifies SHA-256,
# decrypts with an authorised `age` private identity (offline/recovery host ONLY),
# and delegates validation + restoration to scripts/restore_db.sh.
# Always cleans up temporary encrypted and plaintext files on exit.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RESTORE_SCRIPT="${RESTORE_SCRIPT:-${REPO_ROOT}/scripts/restore_db.sh}"

S3_KEY="${1:-}"
S3_BUCKET="${S3_BUCKET:-}"
S3_ENDPOINT_URL="${S3_ENDPOINT_URL:-}"
AWS_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID:-}"
AWS_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY:-}"
AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
AGE_IDENTITY_FILE="${AGE_IDENTITY_FILE:-}"
DB_USER="${DB_USER:-}"
TARGET_DB="${TARGET_DB:-}"
CONFIRM_RESTORE="${CONFIRM_RESTORE:-}"
ALLOW_PRODUCTION_RESTORE="${ALLOW_PRODUCTION_RESTORE:-false}"
PRODUCTION_DB_NAME="${PRODUCTION_DB_NAME:-examportal}"

AWS_BIN="${AWS_BIN:-aws}"
AGE_BIN="${AGE_BIN:-age}"

usage() {
  cat <<'EOF'
Usage: scripts/recover_backup.sh <s3-object-key-ending-in-.dump.age>

Required environment variables:
  S3_BUCKET              Source S3-compatible bucket
  AWS_ACCESS_KEY_ID      Authorised read credential (prefix-scoped)
  AWS_SECRET_ACCESS_KEY  Authorised secret key
  AGE_IDENTITY_FILE      Path to authorised offline `age` private identity file
  DB_USER                Target PostgreSQL user
  TARGET_DB              Explicit destination database name
  CONFIRM_RESTORE        Must be: YES_I_UNDERSTAND_RESTORE
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    echo "ERROR: Neither sha256sum nor shasum is available." >&2
    return 1
  fi
}

if [[ -z "${S3_KEY}" || -z "${S3_BUCKET}" || -z "${AWS_ACCESS_KEY_ID}" || -z "${AWS_SECRET_ACCESS_KEY}" || -z "${AGE_IDENTITY_FILE}" || -z "${DB_USER}" || -z "${TARGET_DB}" ]]; then
  echo "ERROR: Missing required argument or environment variable." >&2
  usage >&2
  exit 2
fi

if [[ "${S3_KEY}" != *.dump.age ]]; then
  echo "ERROR: S3 key must end with .dump.age." >&2
  exit 3
fi

if [[ ! -f "${AGE_IDENTITY_FILE}" || ! -s "${AGE_IDENTITY_FILE}" ]]; then
  echo "ERROR: AGE_IDENTITY_FILE does not exist or is empty." >&2
  exit 3
fi

if [[ "${TARGET_DB}" == "${PRODUCTION_DB_NAME}" && "${ALLOW_PRODUCTION_RESTORE}" != "true" ]]; then
  echo "ERROR: Refusing to recover directly into protected database '${PRODUCTION_DB_NAME}'." >&2
  exit 5
fi

if [[ "${CONFIRM_RESTORE}" != "YES_I_UNDERSTAND_RESTORE" ]]; then
  echo "ERROR: Explicit confirmation required (CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE)." >&2
  exit 6
fi

for tool in "${AWS_BIN}" "${AGE_BIN}"; do
  if ! command -v "${tool}" >/dev/null 2>&1 && [[ ! -x "${tool}" ]]; then
    echo "ERROR: Required tool not found: ${tool}" >&2
    exit 4
  fi
done

TMP_DIR="$(mktemp -d)"
chmod 700 "${TMP_DIR}"
cleanup() {
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT
umask 077

ENC_LOCAL="${TMP_DIR}/$(basename "${S3_KEY}")"
MAN_LOCAL="${ENC_LOCAL}.sha256"
DEC_LOCAL="${ENC_LOCAL%.age}"

AWS_ARGS=(--region "${AWS_DEFAULT_REGION}" --cli-connect-timeout 5 --cli-read-timeout 60)
[[ -n "${S3_ENDPOINT_URL}" ]] && AWS_ARGS+=(--endpoint-url "${S3_ENDPOINT_URL}")

export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION

echo "Downloading encrypted backup and manifest..."
if ! "${AWS_BIN}" s3api get-object "${AWS_ARGS[@]}" --bucket "${S3_BUCKET}" --key "${S3_KEY}" "${ENC_LOCAL}" >/dev/null 2>&1; then
  echo "ERROR: Failed to download encrypted backup from off-host storage." >&2
  exit 7
fi
if ! "${AWS_BIN}" s3api get-object "${AWS_ARGS[@]}" --bucket "${S3_BUCKET}" --key "${S3_KEY}.sha256" "${MAN_LOCAL}" >/dev/null 2>&1; then
  echo "ERROR: Failed to download checksum manifest from off-host storage." >&2
  exit 7
fi
chmod 600 "${ENC_LOCAL}" "${MAN_LOCAL}"

EXPECTED_SHA="$(awk 'NR==1 {print $1}' "${MAN_LOCAL}")"
if ! [[ "${EXPECTED_SHA}" =~ ^[0-9a-f]{64}$ ]]; then
  echo "ERROR: Malformed SHA-256 manifest." >&2
  exit 8
fi
ACTUAL_SHA="$(sha256_file "${ENC_LOCAL}")"
if [[ "${EXPECTED_SHA}" != "${ACTUAL_SHA}" ]]; then
  echo "ERROR: Encrypted backup SHA-256 mismatch before decryption." >&2
  exit 8
fi

echo "Decrypting backup with authorised age identity..."
if ! "${AGE_BIN}" -d -i "${AGE_IDENTITY_FILE}" -o "${DEC_LOCAL}" "${ENC_LOCAL}" >/dev/null 2>&1; then
  echo "ERROR: age decryption failed (wrong key or corrupted ciphertext)." >&2
  exit 9
fi
chmod 600 "${DEC_LOCAL}"

echo "Delegating archive validation and restore to scripts/restore_db.sh..."
DB_USER="${DB_USER}" \
TARGET_DB="${TARGET_DB}" \
CONFIRM_RESTORE="${CONFIRM_RESTORE}" \
ALLOW_PRODUCTION_RESTORE="${ALLOW_PRODUCTION_RESTORE}" \
PRODUCTION_DB_NAME="${PRODUCTION_DB_NAME}" \
  bash "${RESTORE_SCRIPT}" "${DEC_LOCAL}"

echo "SUCCESS: Off-host recovery completed into '${TARGET_DB}' (temporary files will be removed)."
