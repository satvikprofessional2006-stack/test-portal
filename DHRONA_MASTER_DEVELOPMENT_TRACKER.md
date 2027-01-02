# DHRONA — Master Development Tracker

> **Single authoritative, continuously maintained development tracker** for the DHRONA University Online Coding & Multi-Format Examination Platform (`satvikprofessional2006-stack/test-portal`).
>
> **Last Updated:** 2027-01-02  
> **Active Local Branch / `HEAD`:** `development/post-merge-feature-integration` (`288d929`)  
> **Local `main` Ref:** `3f9d814907f3bf47429a1b56b78a0c7b5064a0bb` *(behind remote)*  
> **Local `origin/main` Ref (fetched):** `3fd47ae1fab0caac0efcfbaa0a91acde59b271fc` *(matches PR #7 merge commit)*  
> **Local Working Tree:** `M frontend/app/admin/layout.tsx`, `M frontend/app/admin/papers/page.tsx`

---

## 1. Project Overview

### Purpose & Core Functionality
DHRONA is an online university examination platform supporting secure coding and multi-question-type assessments, automated evaluation inside isolated Docker sandboxes, proctoring/security event tracking, faculty authoring/review, and student results & submission history.

### Architecture & Technology Stack
- **Backend:** Django + Django REST Framework (Python 3.13), PostgreSQL 16, Redis 7, Celery (worker + beat), Gunicorn
- **Frontend:** Next.js 16.3.6 (App Router, Turbopack), React 19, TypeScript 5, Tailwind CSS 4, Monaco Editor, Zustand
- **Execution Sandbox:** Docker-based isolated runtime containers (Python 3, C, C++17, Java 17, JavaScript, Go, Rust, C#, Kotlin, TypeScript, R, PHP, SQL/MySQL, Django)
- **Desktop Exam Client:** `exam-client/` (macOS lockdown & verification tooling)
- **Reverse Proxy:** Nginx (`nginx/`), Docker Compose segmentation (`edge_net`, `data_net`)
- **CI/CD:** GitHub Actions (`DHRONA CI`: backend checks/migrations/unit tests, Docker sandbox integration tests, frontend typecheck & production build)

### Role & Access-Control Architecture
- **Student:** Enrolled exam listing, exam client download, cockpit/attempt execution, submission history, published results, profile
- **Faculty:** Question paper authoring, section-scoped submission review and grading
- **Proctor:** Security event monitoring and session supervision
- **Admin:** Global user/academic management, exam orchestration, paper review/approval, session termination, results publication

---

## 2. Historical Development Phases

> [!NOTE]
> The *"DHRONA Exam Portal — Master Technical Audit & Project Status Report"* dated **25 December 2026** was **not found** inside this repository workspace. Only details directly verifiable from repository files and Git history are recorded below. No missing phase details have been invented.

- **M1–M2:** Repository contains test files `backend/tests/test_m1_models.py` and `backend/tests/test_m2_api.py`. Phase completion scope is **not independently confirmed** without the December 25, 2026 audit report.
- **P3–P6:** Repository contains `test_p3_security_and_throttling.py`, `test_p6_stage6_e2e_verification.py`, `docker-compose.yml`, `docker-compose.staging.yml`, `OPS_RUNBOOK.md`, and `exam-client/`. Phase completion scope is **not independently confirmed** without the December 25, 2026 audit report.
- **Release v1.0.0 Staging Verified (`1f3e223`, PR #1):** Compose network segmentation (`edge_net`/`data_net`), backup/age encryption/S3 uploader/runbook (`b9e59bf`), exam-client notarization/verification tooling (`234dfe9`), GitHub Actions CI & isolated Docker sandbox tests (`c9c5d33`–`1f3e223`).

---

## 3. GitHub PR & Merge History (PRs #1–#6)

| PR | Title | Merged At (UTC) | Merge Commit SHA | State | Key Scope / Evidence |
|---|---|---|---|---|---|
| [#1](https://github.com/satvikprofessional2006-stack/test-portal/pull/1) | Release/v1.0.0 staging verified | `2026-12-31T12:10:43Z` | `4c2073cceb81a462a1b7cdcc13381683141614bd` | `MERGED` | Baseline release, Docker Compose segmentation, ops runbook, GitHub Actions CI, sandbox isolation fixes (incl. C# NuGet migrations) |
| [#2](https://github.com/satvikprofessional2006-stack/test-portal/pull/2) | feat: configurable no-strike exam mode | `2026-12-31T13:12:11Z` | `8e6b3c5b843897895d82469bd2ffb724f92094ce` | `MERGED` | Configurable no-strike exam mode (`5abd243`, `backend/tests/test_no_strike_mode.py`) |
| [#3](https://github.com/satvikprofessional2006-stack/test-portal/pull/3) | test: expose Go sandbox compilation diagnostics | `2026-12-31T13:43:44Z` | `092da7cd778632e35a9f563a7946f14f4dd69b9e` | `MERGED` | Exposes Go sandbox compilation diagnostics in tests (`b020601`) |
| [#4](https://github.com/satvikprofessional2006-stack/test-portal/pull/4) | feat: improve admin navigation and session search | `2026-12-31T14:06:50Z` | `52255eda029ce0bce3198a88d8a5958293ba00b2` | `MERGED` | Admin navigation and session search improvements (`27455e2`) |
| [#5](https://github.com/satvikprofessional2006-stack/test-portal/pull/5) | feat: integrate student cockpit and VS Code authoring | `2027-01-01T18:19:43Z` | `c2ab16248ee087558d46ef1f4520babcc8393c15` | `MERGED` | Student cockpit and VS Code authoring integration (`63b0b17`) |
| [#6](https://github.com/satvikprofessional2006-stack/test-portal/pull/6) | fix: correct auto-submit lifecycle and student history display | `2027-01-01T20:15:08Z` | `6184791a890d96e0bad367a34984218d23759b05` | `MERGED` | Filtered `auto_submit()` & `flag_and_submit()` to coding/SQL/Django; added `ExecutionJob` tracking & `mark_failed()`; fixed `true_false`/`mcq_multi`/`fill_blank` labels & coding-only language badges (`240e651`). Post-merge CI: **3/3 SUCCESS** (Run [`53193545065`](https://github.com/satvikprofessional2006-stack/test-portal/actions/runs/53193545065)) |
| [#7](https://github.com/satvikprofessional2006-stack/test-portal/pull/7) | docs: add DHRONA master development tracker | `2027-01-02T13:50:41Z` | `3fd47ae1fab0caac0efcfbaa0a91acde59b271fc` | `MERGED` | Added `DHRONA_MASTER_DEVELOPMENT_TRACKER.md` (`288d929`). Post-merge CI: **3/3 SUCCESS** (Run [`53306338512`](https://github.com/satvikprofessional2006-stack/test-portal/actions/runs/53306338512): Backend checks `165083334465`, Docker sandbox `165083334540`, Frontend build `165083334138`) |

---

## 4. Current Implementation Status

| Area | Status | Evidence / Notes |
|---|---|---|
| Student Exam Listing (`/student/exams`) | **Integration verified** | Verified via Chrome DevTools MCP (`GET /api/v1/exams/my/` → `200 OK`, exams #19 & #27 rendered cleanly) |
| Student Results (`/student/results`) | **Partially verified** | Empty state verified (`GET /api/v1/grading/student/results/` → `200`, `{"success":true,"data":[]}`); populated state not yet browser-verified because `result_published: false` on #19 & #27 |
| Student Submission History (`/student/history`) | **Integration verified** | Post-fix live browser verification passed on rebuilt container `c5d7b690ddc8` (`38/38` HTTP `200`, correct labels, coding-only language badges) |
| Auto-Submit & Flag-and-Submit Lifecycle | **CI verified** | Fixed in PR #6 (`240e651` / `6184791`), 22/22 `test_phase_a_remediation` passed, 63/63 targeted passed, CI 3/3 `SUCCESS` |
| Code Execution & Docker Sandbox | **CI verified** | Pre-merge PR #6 Run `53192543533` & post-merge `main` Run `53193545065` passed (`Backend (Docker sandbox integration tests)` `SUCCESS`) |
| Faculty Authoring | **Implemented** | Not yet full-workflow integration verified |
| Admin Workflows | **Implemented** | Ongoing local uncommitted edits exist in `frontend/app/admin/layout.tsx` and `frontend/app/admin/papers/page.tsx` (excluded from PR #6); not yet full-workflow integration verified |
| VS Code Authoring & Django Live Preview | **CI verified** | Integrated in PR #5 (`c2ab162`); preview API tests pass in backend unit suite |
| macOS Lockdown Client (`exam-client/`) | **Partially verified** | Tooling present (`234dfe9`); OS-level lockdown completion & verification remains on the roadmap |

---

## 5. Testing & Verification Matrix

| Category | Latest Verified Result | Notes |
|---|---|---|
| **Targeted Backend Regression** | **63/63 PASS** (`33.172s`) | `test_phase_a_remediation`, `test_concurrency_invariants`, `test_m2_api` in isolated Docker test DB |
| **`test_phase_a_remediation` (with 5 new tests)** | **22/22 PASS** (`16.709s`) | Includes dispatch failure & whitespace-only draft coverage; Celery mocked |
| **Full Backend Unit/API Suite (local isolated container)** | **PARTIAL / FAILED LOCALLY** — 1,117 PASS / 49 FAIL / 5 ERROR / 3 SKIP (`588.669s`) | Docker-socket-dependent sandbox tests could not run successfully in that local environment (`docker.sock` excluded); GitHub Actions Docker sandbox CI passed 102/102 |
| **Docker Sandbox Integration Tests (GitHub Actions CI)** | **PASS** (`6m13s`) | Post-merge Run `53193545065`, Job `164724201224` |
| **Frontend Typecheck (`npx tsc --noEmit`)** | **PASS** | 0 errors locally and in CI |
| **Frontend Production Build** | **PASS** (`1m10s` CI / `31.6s` Docker) | Passed in Docker build (`c5d7b690ddc8`) and CI Job `164724201455` |
| **Browser Inspection (Chrome DevTools MCP)** | **PASS** | `/student/results`, `/student/exams`, `/student/history` inspected read-only |
| **Full End-to-End Workflow (Faculty → Student → Publish → Results)** | **Pending** | Needs dedicated test run with published results |
| **GitHub Actions CI (`main` @ `6184791`)** | **3/3 SUCCESS** | Run [`53193545065`](https://github.com/satvikprofessional2006-stack/test-portal/actions/runs/53193545065) |

---

## 6. Known Issues & Technical Risks

- **Historical unexecuted submissions (`Sub#213`–`#220`, Exam #27):** Created by the pre-fix `auto_submit()` path on `2026-12-31 12:34:00 UTC` (7 non-coding with `language='python3'`, 1 coding with `language='python'`, all `verdict='pending'`, `status='evaluated'`, `jobs=[]`). Intentionally left untouched; audit/cleanup is a separate decision.
- **Populated `/student/results` UI not yet browser-verified:** Both assigned exams for the local test student have `result_published: false`.
- **Unresolved bug — History aggregate score denominator:** `ExamGroup` header sums `max_score` across all attempt rows rather than deduplicating per `question_id` (e.g., `70.0/224.0`, `0.0/960.0`).
- **Stray debug console logs:** `[log] 1` (×2) and `[log] cssjs` observed on student portal pages (non-blocking).
- **Duplicate wording in Exam #27 title:** `"DSA Mid-Term Examination 15F9F6 Examination"` (seed data).
- **Unrelated local working-tree modifications:** `frontend/app/admin/layout.tsx` and `frontend/app/admin/papers/page.tsx` remain modified locally outside PR #6.
- **GitHub Actions deprecation notice:** Actions using Node.js 20 emit non-blocking warnings about runner deprecation.

---

## 7. Future Roadmap

- [ ] Browser E2E automation covering core student, faculty, and admin flows
- [ ] Full faculty-to-student examination workflow verification (authoring → approval → exam → grading → publish → student results UI)
- [ ] macOS OS-level lockdown completion and verification (`exam-client/`)
- [ ] Production database and hosted infrastructure provisioning
- [ ] Hosted staging and production deployment (with TLS, secrets management, backups, alerting)
- [ ] Verify and complete multi-question-type support across all types:
  - Coding, SQL/MySQL, Django
  - MCQ (Single), Multiple Select (`mcq_multi`), True / False, Fill in the Blanks, Short Answer, Long Answer, Numerical
- [ ] Student history aggregate score deduplication per question
- [ ] Audit/cleanup policy for historical pre-fix `auto_submit()` pending rows (`Sub#213`–`#220`)

---

## 8. Project Deployment Status

> [!IMPORTANT]
> **Not yet deployed to hosted staging or production.**
> The running `examportal-staging-*` Docker Compose stack is a **local development/rehearsal environment** on `localhost`, not a hosted staging deployment.

---

## 9. Tracker Maintenance Rules

1. **Evidence required before marking complete:** Record the PR link, commit/merge SHA, CI run ID, and exact test counts. Never invent completion statuses.
2. **Use explicit status labels:** `Implemented`, `Locally tested`, `CI verified`, `Integration verified`, `Partially verified`, or `Pending`.
3. **Preserve history:** Append new PRs and completed milestones chronologically; do not delete or overwrite historical entries.
4. **Separate local vs hosted environments:** Always distinguish local Docker Compose verification from hosted staging/production deployments.
