#!/usr/bin/env bash
# DHRONA — Backup Checksum & Client-Side Encryption Utility (`age`)
# Generates SHA-256 checksums for plaintext and encrypted outputs and encrypts
# PostgreSQL custom-format dumps using an `age` PUBLIC key only.
# Never modifies/deletes the source dump and never accepts private keys.
set -euo pipefail

BACKUP_FILE="${1:-}"
AGE_RECIPIENT="${AGE_RECIPIENT:-}"
AGE_RECIPIENT_FILE="${AGE_RECIPIENT_FILE:-}"
AGE_BIN="${AGE_BIN:-age}"
PG_RESTORE_BIN="${PG_RESTORE_BIN:-pg_restore}"

usage() {
  cat <<'EOF'
Usage: scripts/protect_backup.sh <path/to/dhrona_<db>_<UTC>.dump>

One of the following PUBLIC-key sources is required (private keys are rejected):
  AGE_RECIPIENT       An `age1...` public recipient key string
  AGE_RECIPIENT_FILE  Path to a file containing an `age1...` public recipient key

Outputs (never overwritten, mode 0600):
  <backup>.sha256      SHA-256 checksum of original plaintext dump
  <backup>.age         Client-side `age`-encrypted archive
  <backup>.age.sha256  SHA-256 checksum of encrypted archive
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

# Helper: portable SHA-256 computation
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

# 1. Input validation
if [[ -z "${BACKUP_FILE}" ]]; then
  echo "ERROR: Explicit backup file path is required." >&2
  usage >&2
  exit 2
fi
if [[ -d "${BACKUP_FILE}" ]]; then
  echo "ERROR: Input path is a directory, not a file: ${BACKUP_FILE}" >&2
  exit 2
fi
if [[ ! -f "${BACKUP_FILE}" || ! -s "${BACKUP_FILE}" ]]; then
  echo "ERROR: Backup file does not exist or is empty: ${BACKUP_FILE}" >&2
  exit 3
fi

BASENAME="$(basename "${BACKUP_FILE}")"
if ! [[ "${BASENAME}" =~ ^dhrona_.+\.dump$ ]]; then
  echo "ERROR: Unsupported backup filename (expected dhrona_*.dump): ${BASENAME}" >&2
  exit 3
fi

# 2. Check required tools
if ! command -v "${AGE_BIN}" >/dev/null 2>&1 && [[ ! -x "${AGE_BIN}" ]]; then
  echo "ERROR: Required encryption tool not found: ${AGE_BIN}" >&2
  exit 4
fi
if ! command -v "${PG_RESTORE_BIN}" >/dev/null 2>&1 && [[ ! -x "${PG_RESTORE_BIN}" ]]; then
  echo "ERROR: Required archive validator not found: ${PG_RESTORE_BIN}" >&2
  exit 4
fi

# 3. Validate public key (strictly forbid private keys)
if [[ -n "${AGE_RECIPIENT_FILE}" ]]; then
  if [[ ! -f "${AGE_RECIPIENT_FILE}" || ! -s "${AGE_RECIPIENT_FILE}" ]]; then
    echo "ERROR: AGE_RECIPIENT_FILE does not exist or is empty." >&2
    exit 5
  fi
  RECIPIENT_VALUE="$(tr -d '[:space:]' < "${AGE_RECIPIENT_FILE}")"
elif [[ -n "${AGE_RECIPIENT}" ]]; then
  RECIPIENT_VALUE="$(printf '%s' "${AGE_RECIPIENT}" | tr -d '[:space:]')"
else
  echo "ERROR: AGE_RECIPIENT or AGE_RECIPIENT_FILE must be set." >&2
  exit 5
fi

if [[ "${RECIPIENT_VALUE}" == *"AGE-SECRET-KEY"* ]]; then
  echo "ERROR: Private key detected. Refusing to accept a secret key on this host." >&2
  exit 6
fi
if ! [[ "${RECIPIENT_VALUE}" =~ ^age1[0-9a-z]{20,}$ ]]; then
  echo "ERROR: Invalid age public recipient key format (expected age1...)." >&2
  exit 6
fi

# 4. Define outputs and prevent overwriting
SRC_SHA="${BACKUP_FILE}.sha256"
ENC_FILE="${BACKUP_FILE}.age"
ENC_SHA="${ENC_FILE}.sha256"
for out in "${SRC_SHA}" "${ENC_FILE}" "${ENC_SHA}"; do
  if [[ -e "${out}" ]]; then
    echo "ERROR: Output file already exists (refusing to overwrite): ${out}" >&2
    exit 7
  fi
done

# 5. Validate PostgreSQL custom-format archive
if ! "${PG_RESTORE_BIN}" --list "${BACKUP_FILE}" >/dev/null 2>&1; then
  echo "ERROR: Invalid PostgreSQL custom-format archive: ${BACKUP_FILE}" >&2
  exit 8
fi

# Cleanup partial files on failure
TMP_SRC_SHA="${SRC_SHA}.partial"
TMP_ENC="${ENC_FILE}.partial"
TMP_ENC_SHA="${ENC_SHA}.partial"
cleanup() {
  rm -f "${TMP_SRC_SHA}" "${TMP_ENC}" "${TMP_ENC_SHA}"
}
trap cleanup EXIT

umask 077

# 6. Generate and verify plaintext SHA-256
PLAIN_HASH="$(sha256_file "${BACKUP_FILE}")"
printf '%s  %s\n' "${PLAIN_HASH}" "${BASENAME}" > "${TMP_SRC_SHA}"
VERIFY_PLAIN="$(sha256_file "${BACKUP_FILE}")"
if [[ "${PLAIN_HASH}" != "${VERIFY_PLAIN}" ]]; then
  echo "ERROR: Plaintext checksum mismatch before encryption." >&2
  exit 9
fi

# 7. Encrypt with age public key
if ! "${AGE_BIN}" -r "${RECIPIENT_VALUE}" -o "${TMP_ENC}" "${BACKUP_FILE}"; then
  echo "ERROR: age encryption failed." >&2
  exit 10
fi
if [[ ! -s "${TMP_ENC}" ]]; then
  echo "ERROR: Encrypted output is empty." >&2
  exit 10
fi

# 8. Generate and verify encrypted SHA-256
ENC_HASH="$(sha256_file "${TMP_ENC}")"
printf '%s  %s.age\n' "${ENC_HASH}" "${BASENAME}" > "${TMP_ENC_SHA}"
VERIFY_ENC="$(sha256_file "${TMP_ENC}")"
if [[ "${ENC_HASH}" != "${VERIFY_ENC}" ]]; then
  echo "ERROR: Encrypted checksum verification failed." >&2
  exit 11
fi

# 9. Commit outputs atomically with 0600 permissions
mv "${TMP_SRC_SHA}" "${SRC_SHA}"
mv "${TMP_ENC}" "${ENC_FILE}"
mv "${TMP_ENC_SHA}" "${ENC_SHA}"
chmod 600 "${SRC_SHA}" "${ENC_FILE}" "${ENC_SHA}"
trap - EXIT

echo "SUCCESS: Protected backup created (source left untouched)."
echo "  plaintext_sha256=${SRC_SHA}"
echo "  encrypted_file=${ENC_FILE}"
echo "  encrypted_sha256=${ENC_SHA}"
