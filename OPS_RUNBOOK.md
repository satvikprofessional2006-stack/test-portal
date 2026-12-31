# DHRONA — Operations Runbook (PostgreSQL Backup & Restore)

> **Scope:** Local host-side backup and restore using `scripts/backup_db.sh` and `scripts/restore_db.sh` against the existing Docker Compose `db` service (`postgres:16-alpine`).
> **Important:** Off-host backup replication is **NOT yet configured** in this repository. Local backups protect against logical mistakes only — not host/disk failure.

---

## 1. Prerequisites & Configuration

- Docker and Docker Compose running with the target stack (`examportal-staging` or production).
- Environment variables supplied via shell or secret manager (never commit credentials):
  - `DB_NAME`: database name (e.g. `examportal`)
  - `DB_USER`: database role with dump/restore privileges
  - `BACKUP_DIR`: host-side directory outside containers (default: `./backups`; permissions set to `0700` automatically)
  - `COMPOSE_PROJECT_NAME`: default `examportal-staging`
  - `COMPOSE_FILES`: colon-separated list (default: `docker-compose.yml:docker-compose.staging.yml`)

## 2. Manual Backup Procedure

```bash
DB_NAME=examportal DB_USER=examportal BACKUP_DIR=/path/to/backups \
  bash scripts/backup_db.sh
```

- Uses `pg_dump -Fc --no-owner --no-acl` to produce a timestamped archive (`dhrona_<db>_<UTC>.dump`) with `0600` permissions.
- Fails safely and removes any `.partial` file if `pg_dump` fails or produces empty output.
- Never prints credentials or overwrites existing archives.

## 3. Backup Verification

Verify archive readability without restoring:

```bash
docker compose -p examportal-staging -f docker-compose.yml -f docker-compose.staging.yml \
  exec -T db pg_restore --list < /path/to/backups/dhrona_examportal_YYYYMMDDTHHMMSSZ.dump | head
```

## 4. Safe Restore (Into a Separate Database)

Never restore directly over a live production database. Create a separate verification database first, then run:

```bash
DB_USER=examportal \
TARGET_DB=examportal_restore_verify \
CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE \
  bash scripts/restore_db.sh /path/to/backups/dhrona_examportal_YYYYMMDDTHHMMSSZ.dump
```

- Refuses to run if `TARGET_DB` matches `PRODUCTION_DB_NAME` (default: `examportal`) unless `ALLOW_PRODUCTION_RESTORE=true` is explicitly set by an operator during an approved incident recovery.
- Validates the archive with `pg_restore --list` before writing.
- Uses `--no-owner --no-acl --exit-on-error` so ownership differences do not break cross-environment restores.
- Does **not** drop databases or tables implicitly.

## 5. Retention Policy

- **Disabled by default** (`RETENTION_ENABLED=false`).
- When explicitly enabled by an operator:
  ```bash
  RETENTION_ENABLED=true RETENTION_KEEP_COUNT=14 \
  DB_NAME=examportal DB_USER=examportal BACKUP_DIR=/path/to/backups \
    bash scripts/backup_db.sh
  ```
- Only regular `dhrona_*.dump` files directly inside the resolved `BACKUP_DIR` are eligible for pruning.

## 6. Database Migration & Deployment Considerations

- Always take a verified backup **before** running `python manage.py migrate` on staging or production.
- If a migration fails, verify database state before retrying; restore into a separate database first when inspecting damage.

## 7. Failure Response (If a Backup Fails)

1. Confirm the `db` container is healthy (`docker ps`).
2. Confirm disk space on the host filesystem hosting `BACKUP_DIR`.
3. Confirm `DB_NAME` and `DB_USER` are set and match the running PostgreSQL container.
4. Re-run `scripts/backup_db.sh` and confirm a non-empty `.dump` file is created and passes `pg_restore --list`.

## 8. Off-Host Backup Recommendations (Pending Institutional Setup)

Local backups do not protect against host loss or ransomware. For university production:
- Replicate encrypted backups off-host (e.g., S3-compatible object storage, institutional NAS, or encrypted rsync target) with immutable/object-lock retention where supported.
- Test a full restore into an isolated database on a regular schedule (at minimum before each exam cycle).

## 9. Security & Access Control

- Keep `BACKUP_DIR` restricted to `0700` and dump files to `0600`.
- Do not store `.dump` files inside the Git repository or container images.
- Restrict access to backup credentials and off-host storage keys to authorized infrastructure operators.

## 10. Host-Side Health Monitoring & Alerting

Run manually:

```bash
BACKUP_DIR=/path/to/backups bash scripts/check_health.sh
```

- **Exit codes:** `0` = healthy (or warnings only), `1` = `CRITICAL` or `HIGH` condition (or webhook delivery failure), `2` = invalid threshold configuration.
- **Severities:**
  - `CRITICAL`: backend, proxy, `db`, or `redis` unavailable.
  - `HIGH`: `worker`/`beat` unhealthy, disk usage ≥ `DISK_WARN_PCT` (default `85%`), or backup missing/stale ≥ `BACKUP_STALE_HOURS` (default `24h`).
  - `WARNING`: frontend HTTP error or container restart count ≥ `RESTART_WARN_THRESHOLD` (default `3`).
- **Optional HTTPS webhook:** Set `ALERT_WEBHOOK_URL=https://...` in the environment (never hardcoded or printed). Non-HTTPS URLs are rejected.
  - **Deduplication & cooldown:** Uses a SHA-256 fingerprint of active alerts stored in `ALERT_STATE_FILE` (default `<BACKUP_DIR>/.dhrona_alert_state`, mode `0600`). Identical alerts are suppressed for `ALERT_COOLDOWN_SECONDS` (default `1800`s / 30 min); escalations or new incidents notify immediately.
  - **Recovery notifications:** When an active incident clears, one recovery message is sent and the state file is removed.
  - **Retry & backoff:** Retries transient/5xx webhook errors up to `ALERT_MAX_RETRIES` (default `3`) with exponential backoff starting at `ALERT_RETRY_BASE_SECONDS` (default `1`s). Permanent 4xx errors are not retried.
- **Example cron (every 5 minutes):**
  ```cron
  */5 * * * * BACKUP_DIR=/var/backups/dhrona /path/to/repo/scripts/check_health.sh >> /var/log/dhrona-health.log 2>&1
  ```
- **Optional off-host backup monitoring:** Set `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (and optional `S3_PREFIX`, `S3_ENDPOINT_URL`, `OFFHOST_STALE_HOURS=24`, `OFFHOST_WARN_HOURS`). When unset, `check_health.sh` logs `INFO: Off-host backup monitoring not configured` and continues all other checks normally. When enabled, it selects the latest `dhrona_*_<UTC>.dump.age` under `S3_PREFIX`, downloads its paired `.sha256` manifest into a `0700` temp directory, validates the SHA-256 format, and raises `HIGH` if missing, unreadable, malformed, or stale. **Note:** this confirms upload-time verified pairing and manifest validity — periodic full remote byte-level decryption/restore verification is performed via scheduled recovery drills.

## 11. Off-Host Disaster Recovery Procedure

Use `scripts/recover_backup.sh` on an authorised recovery host with the **offline** `age` private identity (never store private keys on the primary production server):

```bash
S3_BUCKET=<bucket> \
AWS_ACCESS_KEY_ID=<read-key> \
AWS_SECRET_ACCESS_KEY=<read-secret> \
AGE_IDENTITY_FILE=/secure/offline/age-identity.txt \
DB_USER=<pg-user> \
TARGET_DB=examportal_restore_verify \
CONFIRM_RESTORE=YES_I_UNDERSTAND_RESTORE \
  bash scripts/recover_backup.sh backups/dhrona/dhrona_examportal_YYYYMMDDTHHMMSSZ.dump.age
```

- Downloads `.age` and `.age.sha256` into a `0700` temp directory.
- Verifies SHA-256 **before** decrypting with `age -d`.
- Delegates `pg_restore --list` validation and restoration to `scripts/restore_db.sh` (refuses `examportal` unless `ALLOW_PRODUCTION_RESTORE=true`).
- Removes all temporary encrypted and plaintext files automatically on exit.
- **Proposed targets (pending university approval):** RPO 24h (1h during exam weeks), RTO 2–4h.

## 12. End-to-End Backup Pipeline Orchestration

Use `scripts/run_backup_pipeline.sh` to execute the full backup chain safely under an exclusive lock:

```bash
DB_NAME=examportal \
DB_USER=examportal \
BACKUP_DIR=/var/backups/dhrona \
AGE_RECIPIENT="age1<public-recipient-key>" \
S3_BUCKET=<optional-bucket> \
  bash scripts/run_backup_pipeline.sh
```

- **Stages:** exclusive lock (`flock`, with atomic `mkdir` fallback on macOS) → `backup_db.sh` → `protect_backup.sh` (on the exact newly created dump only) → optional `upload_backup.sh` (when `S3_BUCKET` is set).
- **Exit codes:** `0` success, `1` lock contention, `2` missing stage script, `3` backup failure, `4` encryption/manifest failure, `5` upload failure (local encrypted backup remains intact).
- **Recommended cron (daily at 02:00 UTC; hourly during active exam windows):**
  ```cron
  0 2 * * * /path/to/repo/scripts/run_backup_pipeline.sh >> /var/log/dhrona-backup.log 2>&1
  ```

## 13. Institutional Escalation Matrix

*Role-based placeholders — replace with approved university contacts before production cutover.*

| Severity | Example Conditions | Primary Role | Escalation Path | Handoff / Notes |
|---|---|---|---|---|
| **Critical** | Backend, proxy, PostgreSQL, or Redis unavailable during exam window | `<On-Call Infrastructure Engineer>` | `<IT Infrastructure Lead>` → `<Exam Controller>` | Freeze changes; prioritize service restoration and active session integrity. |
| **High** | Worker/Beat unhealthy, disk ≥ `DISK_WARN_PCT`, backup missing/stale, off-host upload failure | `<Platform Operations Owner>` | `<IT Infrastructure Lead>` | Investigate within shift; verify latest valid backup before making changes. |
| **Medium** | Repeated container restarts, frontend warnings, webhook retry exhaustion | `<Platform Operations Owner>` | `<DevOps Engineer>` | Review logs and schedule remediation outside active exams. |
| **Low** | Single non-blocking warning, documentation updates, routine capacity review | `<Platform Operations Owner>` | Routine triage queue | Track in next operations review. |

## 14. Disk-Full Triage & Recovery

1. **Inspect usage (read-only):**
   - Host filesystem: `df -h`
   - Docker disk usage: `docker system df`
   - Backup directory: `du -sh /path/to/backups`
2. **Safe recovery priorities:**
   - Remove confirmed stale `.partial` temporary files outside active jobs.
   - Verify whether container log rotation (`json-file`, `10m` × `5`) is active on all services.
   - Archive verified backups off-host before pruning any local dumps.
3. **Prohibitions:**
   - **Never** run indiscriminate `docker system prune -a --volumes`.
   - **Never** delete database volumes (`postgres_data`), active exam data, or unverified backup archives.

## 15. Webhook Delivery Failure Triage

- **HTTP 4xx (no retry):** Indicates a permanent client/configuration issue (invalid URL, auth header, or payload schema mismatch). Verify `ALERT_WEBHOOK_URL` securely without printing it in logs.
- **HTTP 5xx / timeout (retried with exponential backoff):** Indicates transient receiver or network failure. Confirm outbound HTTPS connectivity and receiver status; retry exhaustion exits `1` without hiding the underlying health condition.
- **Recovery notification failure:** `scripts/check_health.sh` intentionally retains `ALERT_STATE_FILE` so the next healthy run retries the recovery notification automatically.
- **Security:** Never log or paste webhook URLs, tokens, or request headers into tickets or reports.

## 16. Operational Handoff & Post-Incident Template

### Ownership Roles
- **Backup monitoring & scheduling:** `<Platform Operations Owner>`
- **Restore authorization (including any `examportal` recovery):** `<IT Infrastructure Lead>` + `<Exam Controller>`
- **Offline `age` private-key custody:** `<Authorised Security / University Key Custodian(s)>`
- **Incident response coordinator:** `<On-Call Infrastructure Engineer>`

### Post-Incident Report Template
```text
Incident ID / Date (UTC):
Severity: Critical | High | Medium | Low
Summary:
Detection Source (health check / alert / user report):
Impact (services, exam window, data affected):
Root Cause:
Actions Taken (timeline UTC):
Verification Performed (health checks / restore test / logs):
Follow-Up Actions & Owner:
```
