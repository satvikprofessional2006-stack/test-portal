#!/usr/bin/env bash
# DHRONA — Secure Provider-Neutral S3-Compatible Off-Host Backup Uploader
# Uploads ONLY client-side encrypted `.dump.age` backups and paired `.age.sha256` manifests.
# Never uploads plaintext `.dump` files, never deletes remote objects, and never logs credentials.
set -euo pipefail

ENCRYPTED_FILE="${1:-}"
S3_BUCKET="${S3_BUCKET:-}"
S3_PREFIX="${S3_PREFIX:-backups/dhrona}"
S3_ENDPOINT_URL="${S3_ENDPOINT_URL:-}"
AWS_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID:-}"
AWS_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY:-}"
AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
AWS_BIN="${AWS_BIN:-aws}"

usage() {
  cat <<'EOF'
Usage: scripts/upload_backup.sh <path/to/dhrona_<db>_<YYYYMMDDTHHMMSSZ>.dump.age>

Required environment variables:
  S3_BUCKET              Target S3-compatible bucket name
  AWS_ACCESS_KEY_ID      Least-privilege uploader access key (write + prefix read)
  AWS_SECRET_ACCESS_KEY  Least-privilege uploader secret key

Optional environment variables:
  S3_PREFIX              Key prefix inside bucket (default: backups/dhrona)
  S3_ENDPOINT_URL        Custom endpoint for R2 / MinIO / institutional S3
  AWS_DEFAULT_REGION     Region (default: us-east-1)

IAM note:
  AWS S3 HeadObject requires `s3:GetObject` (not `s3:HeadObject`).
  Scope `s3:PutObject` and `s3:GetObject` strictly to the backup prefix.
  Never grant `s3:DeleteObject` or retention/policy modification permissions.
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

# 1. Argument & filename validation
if [[ -z "${ENCRYPTED_FILE}" ]]; then
  echo "ERROR: Explicit encrypted backup file path is required." >&2
  usage >&2
  exit 2
fi
if [[ ! -f "${ENCRYPTED_FILE}" || ! -s "${ENCRYPTED_FILE}" ]]; then
  echo "ERROR: Encrypted backup file does not exist or is empty." >&2
  exit 3
fi

BASENAME="$(basename "${ENCRYPTED_FILE}")"
if [[ "${BASENAME}" == *.dump ]]; then
  echo "ERROR: Refusing to upload plaintext .dump file. Encrypt with protect_backup.sh first." >&2
  exit 3
fi
if ! [[ "${BASENAME}" =~ ^dhrona_[A-Za-z0-9_.-]+_[0-9]{8}T[0-9]{6}Z\.dump\.age$ ]]; then
  echo "ERROR: Invalid encrypted backup filename: ${BASENAME}" >&2
  exit 3
fi

MANIFEST_FILE="${ENCRYPTED_FILE}.sha256"
if [[ ! -f "${MANIFEST_FILE}" || ! -s "${MANIFEST_FILE}" ]]; then
  echo "ERROR: Missing or empty paired checksum manifest: ${MANIFEST_FILE}" >&2
  exit 3
fi

# 2. Required environment & CLI checks
if [[ -z "${S3_BUCKET}" || -z "${AWS_ACCESS_KEY_ID}" || -z "${AWS_SECRET_ACCESS_KEY}" ]]; then
  echo "ERROR: S3_BUCKET, AWS_ACCESS_KEY_ID, and AWS_SECRET_ACCESS_KEY must be set." >&2
  exit 2
fi
if ! command -v "${AWS_BIN}" >/dev/null 2>&1 && [[ ! -x "${AWS_BIN}" ]]; then
  echo "ERROR: Required AWS CLI binary not found: ${AWS_BIN}" >&2
  exit 4
fi

# 3. Validate manifest format and local SHA-256
EXPECTED_SHA="$(awk 'NR==1 {print $1}' "${MANIFEST_FILE}")"
if ! [[ "${EXPECTED_SHA}" =~ ^[0-9a-f]{64}$ ]]; then
  echo "ERROR: Malformed SHA-256 checksum manifest." >&2
  exit 3
fi
ACTUAL_SHA="$(sha256_file "${ENCRYPTED_FILE}")"
if [[ "${EXPECTED_SHA}" != "${ACTUAL_SHA}" ]]; then
  echo "ERROR: Local encrypted backup SHA-256 does not match manifest." >&2
  exit 5
fi

LOCAL_SIZE="$(wc -c < "${ENCRYPTED_FILE}" | tr -d ' ')"
MANIFEST_SIZE="$(wc -c < "${MANIFEST_FILE}" | tr -d ' ')"

# Normalize prefix (strip leading/trailing slashes)
CLEAN_PREFIX="${S3_PREFIX#/}"
CLEAN_PREFIX="${CLEAN_PREFIX%/}"
ENC_KEY="${CLEAN_PREFIX}/${BASENAME}"
MAN_KEY="${ENC_KEY}.sha256"

# Build common AWS CLI args with bounded timeouts
AWS_COMMON=(
  --region "${AWS_DEFAULT_REGION}"
  --cli-connect-timeout 5
  --cli-read-timeout 30
)
if [[ -n "${S3_ENDPOINT_URL}" ]]; then
  AWS_COMMON+=(--endpoint-url "${S3_ENDPOINT_URL}")
fi

# Helper: query remote object metadata ("size|sha256") or return non-zero if absent
head_object_info() {
  local key="$1"
  "${AWS_BIN}" s3api head-object \
    "${AWS_COMMON[@]}" \
    --bucket "${S3_BUCKET}" \
    --key "${key}" \
    --query '[ContentLength, Metadata.sha256]' \
    --output text 2>/dev/null
}

# Helper: download remote object to secure temp file and verify local SHA-256
TMP_VERIFY_DIR="$(mktemp -d)"
chmod 700 "${TMP_VERIFY_DIR}"
cleanup_verify() {
  rm -rf "${TMP_VERIFY_DIR}"
}
trap cleanup_verify EXIT

verify_remote_bytes() {
  local key="$1"
  local expected_sha="$2"
  local tmp_file="${TMP_VERIFY_DIR}/verify.bin"
  rm -f "${tmp_file}"
  if ! "${AWS_BIN}" s3api get-object \
    "${AWS_COMMON[@]}" \
    --bucket "${S3_BUCKET}" \
    --key "${key}" \
    "${tmp_file}" >/dev/null 2>&1; then
    echo "ERROR: Remote byte-level verification download failed for key: ${key}" >&2
    return 1
  fi
  chmod 600 "${tmp_file}"
  local actual_sha
  actual_sha="$(sha256_file "${tmp_file}")"
  rm -f "${tmp_file}"
  if [[ "${actual_sha}" != "${expected_sha}" ]]; then
    echo "ERROR: Remote byte-level SHA-256 mismatch for key: ${key}" >&2
    return 1
  fi
  return 0
}

export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION

# 4. Check remote collision for encrypted backup (byte-verify before accepting as identical)
UPLOAD_ENC=1
if REMOTE_INFO="$(head_object_info "${ENC_KEY}")"; then
  REMOTE_SIZE="$(awk '{print $1}' <<< "${REMOTE_INFO}")"
  REMOTE_SHA="$(awk '{print $2}' <<< "${REMOTE_INFO}")"
  if [[ "${REMOTE_SIZE}" == "${LOCAL_SIZE}" && "${REMOTE_SHA}" == "${EXPECTED_SHA}" ]]; then
    if verify_remote_bytes "${ENC_KEY}" "${EXPECTED_SHA}"; then
      echo "INFO: Identical encrypted backup already exists remotely (byte-verified); skipping backup re-upload."
      UPLOAD_ENC=0
    else
      echo "ERROR: Remote backup matches metadata but failed byte-level verification: ${ENC_KEY}" >&2
      exit 8
    fi
  else
    echo "ERROR: Remote object collision with mismatched size or SHA-256 for key: ${ENC_KEY}" >&2
    exit 6
  fi
fi

# 5. Upload encrypted backup (if not already present identically)
if (( UPLOAD_ENC == 1 )); then
  echo "Uploading encrypted backup to s3://${S3_BUCKET}/${ENC_KEY}..."
  if ! "${AWS_BIN}" s3api put-object \
    "${AWS_COMMON[@]}" \
    --bucket "${S3_BUCKET}" \
    --key "${ENC_KEY}" \
    --body "${ENCRYPTED_FILE}" \
    --metadata "sha256=${EXPECTED_SHA}" >/dev/null 2>&1; then
    echo "ERROR: Failed to upload encrypted backup." >&2
    exit 7
  fi
fi

# 6. Verify remote encrypted backup (metadata + byte-level SHA-256)
if ! VERIFY_INFO="$(head_object_info "${ENC_KEY}")"; then
  echo "ERROR: Remote verification failed (unable to head uploaded backup)." >&2
  exit 8
fi
V_SIZE="$(awk '{print $1}' <<< "${VERIFY_INFO}")"
V_SHA="$(awk '{print $2}' <<< "${VERIFY_INFO}")"
if [[ "${V_SIZE}" != "${LOCAL_SIZE}" ]]; then
  echo "ERROR: Remote size mismatch (expected=${LOCAL_SIZE} actual=${V_SIZE})." >&2
  exit 8
fi
if [[ "${V_SHA}" != "${EXPECTED_SHA}" ]]; then
  echo "ERROR: Remote SHA-256 metadata mismatch." >&2
  exit 8
fi
if (( UPLOAD_ENC == 1 )); then
  if ! verify_remote_bytes "${ENC_KEY}" "${EXPECTED_SHA}"; then
    exit 8
  fi
fi

# 7. Upload manifest if missing (or reconcile incomplete pair) and byte-verify it
MANIFEST_SHA="$(sha256_file "${MANIFEST_FILE}")"
UPLOAD_MAN=1
if MAN_INFO="$(head_object_info "${MAN_KEY}")"; then
  MAN_REMOTE_SIZE="$(awk '{print $1}' <<< "${MAN_INFO}")"
  if [[ "${MAN_REMOTE_SIZE}" == "${MANIFEST_SIZE}" ]]; then
    if verify_remote_bytes "${MAN_KEY}" "${MANIFEST_SHA}"; then
      UPLOAD_MAN=0
    else
      echo "ERROR: Remote manifest matches size but failed byte-level verification: ${MAN_KEY}" >&2
      exit 8
    fi
  else
    echo "ERROR: Remote manifest collision with mismatched size for key: ${MAN_KEY}" >&2
    exit 6
  fi
fi

if (( UPLOAD_MAN == 1 )); then
  echo "Uploading checksum manifest to s3://${S3_BUCKET}/${MAN_KEY}..."
  if ! "${AWS_BIN}" s3api put-object \
    "${AWS_COMMON[@]}" \
    --bucket "${S3_BUCKET}" \
    --key "${MAN_KEY}" \
    --body "${MANIFEST_FILE}" >/dev/null 2>&1; then
    echo "ERROR: Failed to upload checksum manifest." >&2
    exit 7
  fi
  if ! verify_remote_bytes "${MAN_KEY}" "${MANIFEST_SHA}"; then
    exit 8
  fi
fi

echo "SUCCESS: Byte-verified off-host encrypted backup pair at s3://${S3_BUCKET}/${ENC_KEY}"
