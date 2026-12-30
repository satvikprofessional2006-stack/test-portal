#!/usr/bin/env bash
# DHRONA — Lightweight Host-Side Health Monitoring & Alerting Script
# Uses existing Docker healthchecks, HTTP /healthz endpoints, disk usage, and backup freshness.
# Never prints credentials, webhook URLs, or sensitive student data.
set -euo pipefail

PROJECT_PREFIX="${PROJECT_PREFIX:-examportal-staging}"
BACKEND_HEALTH_URL="${BACKEND_HEALTH_URL:-http://127.0.0.1:8000/healthz}"
PROXY_HEALTH_URL="${PROXY_HEALTH_URL:-http://127.0.0.1:3000/healthz}"
FRONTEND_URL="${FRONTEND_URL:-http://127.0.0.1:3000/}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
DISK_WARN_PCT="${DISK_WARN_PCT:-85}"
BACKUP_STALE_HOURS="${BACKUP_STALE_HOURS:-24}"
RESTART_WARN_THRESHOLD="${RESTART_WARN_THRESHOLD:-3}"
S3_BUCKET="${S3_BUCKET:-}"
S3_PREFIX="${S3_PREFIX:-backups/dhrona}"
S3_ENDPOINT_URL="${S3_ENDPOINT_URL:-}"
OFFHOST_STALE_HOURS="${OFFHOST_STALE_HOURS:-24}"
OFFHOST_WARN_HOURS="${OFFHOST_WARN_HOURS:-}"
ALERT_WEBHOOK_URL="${ALERT_WEBHOOK_URL:-}"
ALERT_STATE_FILE="${ALERT_STATE_FILE:-${BACKUP_DIR}/.dhrona_alert_state}"
ALERT_COOLDOWN_SECONDS="${ALERT_COOLDOWN_SECONDS:-1800}"
ALERT_MAX_RETRIES="${ALERT_MAX_RETRIES:-3}"
ALERT_RETRY_BASE_SECONDS="${ALERT_RETRY_BASE_SECONDS:-1}"
DOCKER_BIN="${DOCKER_BIN:-docker}"
CURL_BIN="${CURL_BIN:-curl}"
DF_BIN="${DF_BIN:-df}"
AWS_BIN="${AWS_BIN:-aws}"

CRITICAL=0
HIGH=0
WARNING=0
MESSAGES=()

record() {
  local sev="$1"
  local msg="$2"
  MESSAGES+=("[${sev}] ${msg}")
  case "${sev}" in
    CRITICAL) CRITICAL=$((CRITICAL + 1)) ;;
    HIGH) HIGH=$((HIGH + 1)) ;;
    WARNING) WARNING=$((WARNING + 1)) ;;
  esac
}

check_http() {
  local sev="$1"
  local name="$2"
  local url="$3"
  local code
  code="$("${CURL_BIN}" -s -o /dev/null -w "%{http_code}" --connect-timeout 3 --max-time 5 "${url}" 2>/dev/null || echo "000")"
  if [[ "${code}" != "200" && "${code}" != "301" && "${code}" != "302" ]]; then
    record "${sev}" "${name} HTTP check failed (status=${code})"
  fi
}

check_container() {
  local sev="$1"
  local service="$2"
  local cname="${PROJECT_PREFIX}-${service}-1"
  local info
  if ! info="$("${DOCKER_BIN}" inspect --format '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}|{{.RestartCount}}' "${cname}" 2>/dev/null)"; then
    record "${sev}" "Container ${cname} missing or Docker unavailable"
    return
  fi
  local status health restarts
  IFS='|' read -r status health restarts <<< "${info}"
  if [[ "${status}" != "running" ]]; then
    record "${sev}" "Container ${cname} state=${status}"
  elif [[ "${health}" != "healthy" && "${health}" != "none" ]]; then
    record "${sev}" "Container ${cname} health=${health}"
  fi
  if [[ "${restarts}" =~ ^[0-9]+$ ]] && (( restarts >= RESTART_WARN_THRESHOLD )); then
    record "WARNING" "Container ${cname} restart_count=${restarts} (>=${RESTART_WARN_THRESHOLD})"
  fi
}

# Validate numeric thresholds
for val in "${DISK_WARN_PCT}" "${BACKUP_STALE_HOURS}" "${RESTART_WARN_THRESHOLD}"; do
  if ! [[ "${val}" =~ ^[0-9]+$ ]]; then
    echo "ERROR: Invalid numeric threshold configuration." >&2
    exit 2
  fi
done

# 1. Application HTTP checks
check_http "CRITICAL" "backend" "${BACKEND_HEALTH_URL}"
check_http "CRITICAL" "proxy" "${PROXY_HEALTH_URL}"
check_http "WARNING" "frontend" "${FRONTEND_URL}"

# 2. Infrastructure container checks
if ! command -v "${DOCKER_BIN}" >/dev/null 2>&1 && [[ ! -x "${DOCKER_BIN}" ]]; then
  record "CRITICAL" "Docker binary not available"
else
  check_container "CRITICAL" "db"
  check_container "CRITICAL" "redis"
  check_container "CRITICAL" "backend"
  check_container "CRITICAL" "proxy"
  check_container "HIGH" "worker"
  check_container "HIGH" "beat"
  check_container "WARNING" "frontend"
fi

# 3. Host disk usage check
disk_pct="$("${DF_BIN}" -P . 2>/dev/null | awk 'NR==2 {gsub("%","",$5); print $5}' || echo "")"
if [[ "${disk_pct}" =~ ^[0-9]+$ ]]; then
  if (( disk_pct >= DISK_WARN_PCT )); then
    record "HIGH" "Disk usage ${disk_pct}% (>=${DISK_WARN_PCT}%)"
  fi
else
  record "WARNING" "Unable to read host disk usage"
fi

# 4. Backup freshness check (local)
if [[ ! -d "${BACKUP_DIR}" ]]; then
  record "HIGH" "Backup directory missing: ${BACKUP_DIR}"
else
  latest_dump="$(find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'dhrona_*.dump' -print 2>/dev/null | sort | tail -n 1 || true)"
  if [[ -z "${latest_dump}" ]]; then
    record "HIGH" "No backup archive found in ${BACKUP_DIR}"
  else
    now_epoch="$(date +%s)"
    if mtime="$(stat -c %Y "${latest_dump}" 2>/dev/null)"; then
      :
    else
      mtime="$(stat -f %m "${latest_dump}" 2>/dev/null || echo 0)"
    fi
    age_hours=$(( (now_epoch - mtime) / 3600 ))
    if (( age_hours >= BACKUP_STALE_HOURS )); then
      record "HIGH" "Latest backup is stale (${age_hours}h >= ${BACKUP_STALE_HOURS}h)"
    fi
  fi
fi

# 5. Optional off-host encrypted backup monitoring (when S3_BUCKET is set)
if [[ -z "${S3_BUCKET}" ]]; then
  echo "INFO: Off-host backup monitoring not configured (S3_BUCKET unset)."
elif ! [[ "${OFFHOST_STALE_HOURS}" =~ ^[0-9]+$ ]]; then
  echo "ERROR: Invalid OFFHOST_STALE_HOURS value." >&2
  exit 2
elif [[ -n "${OFFHOST_WARN_HOURS}" ]] && ! [[ "${OFFHOST_WARN_HOURS}" =~ ^[0-9]+$ ]]; then
  echo "ERROR: Invalid OFFHOST_WARN_HOURS value." >&2
  exit 2
elif [[ -z "${AWS_ACCESS_KEY_ID:-}" || -z "${AWS_SECRET_ACCESS_KEY:-}" ]]; then
  record "HIGH" "Off-host backup monitoring configured but AWS credentials missing"
elif ! command -v "${AWS_BIN}" >/dev/null 2>&1 && [[ ! -x "${AWS_BIN}" ]]; then
  record "HIGH" "Off-host backup monitoring requires AWS CLI (${AWS_BIN} not found)"
else
  CLEAN_PREFIX="${S3_PREFIX#/}"
  CLEAN_PREFIX="${CLEAN_PREFIX%/}"
  AWS_ARGS=(--region "${AWS_DEFAULT_REGION:-us-east-1}" --cli-connect-timeout 5 --cli-read-timeout 15)
  [[ -n "${S3_ENDPOINT_URL}" ]] && AWS_ARGS+=(--endpoint-url "${S3_ENDPOINT_URL}")
  if ! REMOTE_KEYS="$("${AWS_BIN}" s3api list-objects-v2 "${AWS_ARGS[@]}" --bucket "${S3_BUCKET}" --prefix "${CLEAN_PREFIX}/" --query 'Contents[].Key' --output text 2>/dev/null)"; then
    record "HIGH" "Off-host storage unavailable or timed out"
  else
    LATEST_AGE_KEY="$(tr '\t' '\n' <<< "${REMOTE_KEYS}" | grep -E 'dhrona_.*_[0-9]{8}T[0-9]{6}Z\.dump\.age$' | sort | tail -n 1 || true)"
    if [[ -z "${LATEST_AGE_KEY}" ]]; then
      record "HIGH" "No verified off-host encrypted backup found"
    else
      # Retrieve and validate paired .sha256 manifest in a restricted temp directory
      TMP_OH_DIR="$(mktemp -d)"
      chmod 700 "${TMP_OH_DIR}"
      MAN_TMP="${TMP_OH_DIR}/manifest.sha256"
      if ! "${AWS_BIN}" s3api get-object "${AWS_ARGS[@]}" --bucket "${S3_BUCKET}" --key "${LATEST_AGE_KEY}.sha256" "${MAN_TMP}" >/dev/null 2>&1; then
        record "HIGH" "Latest off-host backup missing or unreadable .sha256 manifest"
      else
        chmod 600 "${MAN_TMP}"
        MAN_HASH="$(awk 'NR==1 {print $1}' "${MAN_TMP}")"
        if ! [[ "${MAN_HASH}" =~ ^[0-9a-f]{64}$ ]]; then
          record "HIGH" "Latest off-host backup has malformed .sha256 manifest"
        else
          echo "INFO: Off-host manifest format valid (upload-time verified pair present; live remote byte-level verification requires a scheduled recovery drill)."
        fi
      fi
      rm -rf "${TMP_OH_DIR}"
      # Parse UTC timestamp YYYYMMDDTHHMMSSZ from filename
      TS="$(grep -oE '[0-9]{8}T[0-9]{6}Z' <<< "${LATEST_AGE_KEY}" | tail -n 1 || true)"
      if [[ -z "${TS}" ]]; then
        record "HIGH" "Unable to parse timestamp from off-host backup key"
      else
        if remote_epoch="$(date -u -d "${TS:0:4}-${TS:4:2}-${TS:6:2} ${TS:9:2}:${TS:11:2}:${TS:13:2}" +%s 2>/dev/null)"; then
          :
        else
          remote_epoch="$(date -u -j -f "%Y%m%dT%H%M%SZ" "${TS}" +%s 2>/dev/null || echo 0)"
        fi
        now_epoch="$(date -u +%s)"
        offhost_age_hours=$(( (now_epoch - remote_epoch) / 3600 ))
        if (( remote_epoch == 0 || offhost_age_hours >= OFFHOST_STALE_HOURS )); then
          record "HIGH" "Latest off-host backup is stale (${offhost_age_hours}h >= ${OFFHOST_STALE_HOURS}h)"
        elif [[ -n "${OFFHOST_WARN_HOURS}" ]] && (( offhost_age_hours >= OFFHOST_WARN_HOURS )); then
          record "WARNING" "Latest off-host backup approaching staleness (${offhost_age_hours}h >= ${OFFHOST_WARN_HOURS}h)"
        fi
      fi
    fi
  fi
fi

# Helper: send webhook JSON payload with bounded retry & exponential backoff (never logs URL)
send_webhook() {
  local payload_text="$1"
  if [[ -z "${ALERT_WEBHOOK_URL}" ]]; then
    return 0
  fi
  if [[ "${ALERT_WEBHOOK_URL}" != https://* ]]; then
    echo "ERROR: ALERT_WEBHOOK_URL must use https://." >&2
    return 1
  fi
  local attempt=1
  local max_attempts=$(( ALERT_MAX_RETRIES + 1 ))
  local delay="${ALERT_RETRY_BASE_SECONDS}"
  while (( attempt <= max_attempts )); do
    local code
    code="$("${CURL_BIN}" -sS -o /dev/null -w "%{http_code}" --connect-timeout 3 --max-time 8 \
      -X POST -H "Content-Type: application/json" \
      -d "{\"text\":\"${payload_text}\"}" \
      "${ALERT_WEBHOOK_URL}" 2>/dev/null || echo "000")"
    if [[ "${code}" =~ ^2[0-9][0-9]$ ]]; then
      return 0
    fi
    # Do not retry permanent 4xx client errors
    if [[ "${code}" =~ ^4[0-9][0-9]$ ]]; then
      echo "ERROR: Alert webhook rejected with HTTP ${code} (not retrying)." >&2
      return 1
    fi
    if (( attempt < max_attempts )); then
      sleep "${delay}"
      delay=$(( delay * 2 ))
    fi
    attempt=$(( attempt + 1 ))
  done
  echo "ERROR: Alert webhook delivery failed after ${max_attempts} attempt(s)." >&2
  return 1
}

compute_fingerprint() {
  local sorted
  sorted="$(printf '%s\n' "${MESSAGES[@]}" | sort)"
  if command -v sha256sum >/dev/null 2>&1; then
    printf '%s' "${sorted}" | sha256sum | awk '{print $1}'
  else
    printf '%s' "${sorted}" | shasum -a 256 | awk '{print $1}'
  fi
}

NOW_EPOCH="$(date -u +%s)"
WEBHOOK_FAILED=0

# Output summary & handle recovery notification
if (( CRITICAL == 0 && HIGH == 0 && WARNING == 0 )); then
  if [[ -f "${ALERT_STATE_FILE}" ]]; then
    if [[ -n "${ALERT_WEBHOOK_URL}" ]]; then
      if send_webhook "DHRONA health RECOVERED: all checks passing."; then
        rm -f "${ALERT_STATE_FILE}"
        echo "INFO: Recovery notification sent and alert state cleared."
      else
        WEBHOOK_FAILED=1
      fi
    else
      rm -f "${ALERT_STATE_FILE}"
    fi
  fi
  echo "OK: All DHRONA health checks passed (CRITICAL=0 HIGH=0 WARNING=0)."
  (( WEBHOOK_FAILED > 0 )) && exit 1
  exit 0
fi

SUMMARY="DHRONA health alert: CRITICAL=${CRITICAL} HIGH=${HIGH} WARNING=${WARNING}"
echo "${SUMMARY}"
for m in "${MESSAGES[@]}"; do
  echo "  ${m}"
done

# Optional HTTPS webhook alert delivery with deduplication & cooldown
if [[ -n "${ALERT_WEBHOOK_URL}" ]]; then
  FP="$(compute_fingerprint)"
  PREV_FP=""
  PREV_TS=0
  if [[ -f "${ALERT_STATE_FILE}" ]]; then
    PREV_FP="$(awk -F'|' 'NR==1 {print $1}' "${ALERT_STATE_FILE}" 2>/dev/null || true)"
    PREV_TS="$(awk -F'|' 'NR==1 {print $2}' "${ALERT_STATE_FILE}" 2>/dev/null || echo 0)"
    [[ "${PREV_TS}" =~ ^[0-9]+$ ]] || PREV_TS=0
  fi

  SHOULD_SEND=1
  if [[ "${FP}" == "${PREV_FP}" ]] && (( NOW_EPOCH - PREV_TS < ALERT_COOLDOWN_SECONDS )); then
    echo "INFO: Alert suppressed by deduplication cooldown (${ALERT_COOLDOWN_SECONDS}s)."
    SHOULD_SEND=0
  fi

  if (( SHOULD_SEND == 1 )); then
    if send_webhook "${SUMMARY}"; then
      mkdir -p "$(dirname "${ALERT_STATE_FILE}")"
      umask 077
      printf '%s|%s\n' "${FP}" "${NOW_EPOCH}" > "${ALERT_STATE_FILE}"
      chmod 600 "${ALERT_STATE_FILE}"
    else
      WEBHOOK_FAILED=1
    fi
  fi
fi

if (( CRITICAL > 0 || HIGH > 0 || WEBHOOK_FAILED > 0 )); then
  exit 1
fi
exit 0
