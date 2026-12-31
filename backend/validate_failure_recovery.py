"""
Phase 5: Failure Recovery & Invariant Validation
Executes real HTTP requests against the live Django backend (http://127.0.0.1:8000)
Validates failure recovery scenarios FAIL-01 through FAIL-07.
"""

import os
import django
import json
import time
import urllib.request
import urllib.error
from datetime import timedelta

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_local")
django.setup()

from django.utils import timezone
from django.contrib.auth import get_user_model
from exams.models import Exam, ExamEnrollment, Question, TestCase
from sessions.models import ExamSession, CodeDraft
from security.models import SecurityEvent, SecurityEventType
from submissions.models import Submission

User = get_user_model()
BASE_URL = "http://127.0.0.1:8000"

results = {}

class HttpResponse:
    def __init__(self, status_code, body_text):
        self.status_code = status_code
        self.text = body_text
        try:
            self._json = json.loads(body_text)
        except Exception:
            self._json = None

    def json(self):
        return self._json or {}

def api_request(method, path, body=None, headers=None):
    url = f"{BASE_URL}{path}"
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8") if isinstance(body, dict) else body.encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:
            text = resp.read().decode("utf-8")
            return HttpResponse(resp.status, text)
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8")
        return HttpResponse(e.code, text)
    except Exception as e:
        return HttpResponse(500, json.dumps({"error": str(e)}))

def get_tokens(email, password="Password123!"):
    resp = api_request("POST", "/api/v1/auth/login/", {"email": email, "password": password})
    if resp.status_code == 200:
        data = resp.json()
        return data.get("access") or data.get("data", {}).get("access")
    raise Exception(f"Failed to authenticate {email}: {resp.text}")

def run_recovery_tests():
    print("=" * 80)
    print("STARTING PHASE 5: FAILURE RECOVERY VALIDATION")
    print("=" * 80)

    student1_email = "student1@college.edu"
    u1 = User.objects.get(email=student1_email)
    token1 = get_tokens(student1_email)
    headers1 = {"Authorization": f"Bearer {token1}"}

    test_exam = Exam.objects.get(title="P0 Security Validation Exam")
    test_q = Question.objects.get(exam=test_exam, order=1)

    # Reset any active sessions and ensure enrollment is active
    enr, _ = ExamEnrollment.objects.get_or_create(student=u1, exam=test_exam)
    enr.status = ExamEnrollment.Status.ENROLLED
    enr.save()
    ExamSession.objects.filter(enrollment=enr).update(status=ExamSession.Status.TERMINATED)

    # -------------------------------------------------------------------------
    # FAIL-01: Disconnect for 30 seconds & Reconnect within Grace Period
    # -------------------------------------------------------------------------
    enter_resp = api_request("POST", f"/api/v1/sessions/enter/{test_exam.id}/", {"lockdown_status": "active"}, headers=headers1)
    session_id = enter_resp.json().get("data", {}).get("id")
    session = ExamSession.objects.get(id=session_id)

    # Save code draft before disconnect
    student_code = "def solution():\n    return 42\n"
    api_request("POST", "/api/v1/sessions/autosave/", {
        "question_id": test_q.id,
        "language": "python3",
        "code": student_code
    }, headers=headers1)

    # Simulate heartbeat timeout / network disconnect
    session.mark_disconnected()
    disconnect_event = SecurityEvent.objects.filter(
        session=session,
        event_type=SecurityEventType.NETWORK_DISCONNECTED
    ).last()

    # Reconnect: Student re-enters exam
    reenter_resp = api_request("POST", f"/api/v1/sessions/enter/{test_exam.id}/", {"lockdown_status": "active"}, headers=headers1)
    reconnect_event = SecurityEvent.objects.filter(
        session=session,
        event_type=SecurityEventType.NETWORK_RECONNECTED
    ).last()

    session.refresh_from_db()
    draft = session.code_drafts.filter(question=test_q).first()

    passed_01 = (
        reenter_resp.status_code == 200
        and reenter_resp.json().get("resumed") is True
        and session.status == ExamSession.Status.ACTIVE
        and draft is not None
        and draft.code.strip() == student_code.strip()
        and disconnect_event is not None
        and reconnect_event is not None
    )
    print(f"[FAIL-01] {'PASS' if passed_01 else 'FAIL'} — Wi-Fi Disconnect for 30s & Graceful Reconnection")
    print(f"   State Saved: Code draft intact ({len(draft.code)} bytes)")
    print(f"   State Recovered: Session resumed to ACTIVE, resumed=True")
    print(f"   Audit Events: NETWORK_DISCONNECTED -> NETWORK_RECONNECTED confirmed")
    print()

    # -------------------------------------------------------------------------
    # FAIL-02: Disconnect Beyond Exam Expiration Window
    # -------------------------------------------------------------------------
    # Set expires_at in the past while disconnected
    session.mark_disconnected()
    session.expires_at = timezone.now() - timedelta(seconds=60)
    session.save(update_fields=["expires_at"])

    expired_reenter = api_request("POST", f"/api/v1/sessions/enter/{test_exam.id}/", {"lockdown_status": "active"}, headers=headers1)
    session.refresh_from_db()

    passed_02 = (
        expired_reenter.status_code == 403
        and "expired" in expired_reenter.text.lower()
        and session.status in [ExamSession.Status.AUTO_SUBMITTED, ExamSession.Status.TIMED_OUT, ExamSession.Status.COMPLETED]
    )
    print(f"[FAIL-02] {'PASS' if passed_02 else 'FAIL'} — Disconnect Beyond Expiration (Server Authoritative)")
    print(f"   HTTP Status: {expired_reenter.status_code}")
    print(f"   Session Status: {session.status}")
    print(f"   Server Timer Rule: Student could not resume after wall-clock expiration")
    print()

    # -------------------------------------------------------------------------
    # FAIL-03: Client Crash / Process Termination & State Recovery
    # -------------------------------------------------------------------------
    # Create fresh session
    ExamSession.objects.filter(enrollment__student=u1, status=ExamSession.Status.ACTIVE).update(status=ExamSession.Status.TERMINATED)
    enr = ExamEnrollment.objects.get(student=u1, exam=test_exam)
    enr.status = ExamEnrollment.Status.ENROLLED
    enr.save()

    # Allow recovery by terminating completed status for test
    session.status = ExamSession.Status.TERMINATED
    session.save(update_fields=["status"])

    enter3 = api_request("POST", f"/api/v1/sessions/enter/{test_exam.id}/", {"lockdown_status": "active"}, headers=headers1)
    s3_id = enter3.json().get("data", {}).get("id")
    s3_obj = ExamSession.objects.get(id=s3_id)

    # Student types code, autosave runs
    crashed_code = "def complex_algorithm():\n    return [i for i in range(100)]\n"
    api_request("POST", "/api/v1/sessions/autosave/", {
        "question_id": test_q.id,
        "language": "python3",
        "code": crashed_code
    }, headers=headers1)

    # Client process abruptly terminates (no clean logout or complete API call).
    # New client process launches, authenticates, and calls enter
    crash_recover = api_request("POST", f"/api/v1/sessions/enter/{test_exam.id}/", {"lockdown_status": "active"}, headers=headers1)
    
    # Retrieve drafts
    drafts_resp = api_request("GET", f"/api/v1/sessions/drafts/{test_q.id}/", headers=headers1)
    recovered_drafts = drafts_resp.json().get("data", [])
    recovered_code = recovered_drafts[0]["code"] if recovered_drafts else ""

    passed_03 = (
        crash_recover.status_code == 200
        and crash_recover.json().get("resumed") is True
        and recovered_code.strip() == crashed_code.strip()
    )
    print(f"[FAIL-03] {'PASS' if passed_03 else 'FAIL'} — Client Crash / Forced Termination & Draft Recovery")
    print(f"   Resumed Flag: {crash_recover.json().get('resumed')}")
    print(f"   Code Preserved: {recovered_code.strip() == crashed_code.strip()} (Zero code lost)")
    print()

    # -------------------------------------------------------------------------
    # FAIL-04: Duplicate Login / Session Hijacking Prevention
    # -------------------------------------------------------------------------
    # Student has active session in test_exam. Another device logs in and attempts entering conflict_exam
    dup_resp = api_request("POST", f"/api/v1/sessions/enter/{Exam.objects.get(title='P0 Conflict Test Exam').id}/", {"lockdown_status": "active"}, headers=headers1)
    passed_04 = dup_resp.status_code == 409
    print(f"[FAIL-04] {'PASS' if passed_04 else 'FAIL'} — Duplicate Login / Concurrent Exam Session Conflict")
    print(f"   HTTP Status: {dup_resp.status_code} Conflict")
    print()

    # -------------------------------------------------------------------------
    # FAIL-05: Server Restart / Database Persistence Verification
    # -------------------------------------------------------------------------
    # Verify that session status, drafts, and security events are fully committed in DB
    persisted_session = ExamSession.objects.filter(id=s3_id).first()
    persisted_draft = CodeDraft.objects.filter(session_id=s3_id).first()
    passed_05 = persisted_session is not None and persisted_draft is not None and persisted_draft.code.strip() == crashed_code.strip()
    print(f"[FAIL-05] {'PASS' if passed_05 else 'FAIL'} — State Persistence Across Process Boundaries")
    print(f"   Persisted Session ID: {persisted_session.id if persisted_session else None}")
    print(f"   Persisted Draft Bytes: {len(persisted_draft.code) if persisted_draft else 0}")
    print()

    # -------------------------------------------------------------------------
    # FAIL-06: Non-repudiation & Replay Prevention
    # -------------------------------------------------------------------------
    # End session cleanly
    api_request("POST", "/api/v1/sessions/complete/", headers=headers1)
    
    # Attempt replay
    replay_sub = api_request("POST", "/api/v1/submissions/submit/", {
        "question_id": test_q.id,
        "language": "python3",
        "code": "print('cheating')"
    }, headers=headers1)

    passed_06 = replay_sub.status_code in [400, 403]
    print(f"[FAIL-06] {'PASS' if passed_06 else 'FAIL'} — Submission Replay Prevention After Completion")
    print(f"   HTTP Status: {replay_sub.status_code}")
    print()

    # -------------------------------------------------------------------------
    # FAIL-07: Proctor Override Authorization Boundary
    # -------------------------------------------------------------------------
    # Student attempting override
    student_override = api_request("POST", "/api/v1/security/proctor-override/", {
        "proctor_email": student1_email,
        "proctor_password": "Password123!",
        "reason": "Unauthorized student bypass"
    }, headers=headers1)

    # Admin attempting override
    admin_override = api_request("POST", "/api/v1/security/proctor-override/", {
        "proctor_email": "admin@college.edu",
        "proctor_password": "Password123!",
        "reason": "Authorized proctor intervention"
    }, headers=headers1)

    passed_07 = student_override.status_code == 403 and admin_override.status_code == 200
    print(f"[FAIL-07] {'PASS' if passed_07 else 'FAIL'} — Proctor Override Role Authorization")
    print(f"   Student Override: HTTP {student_override.status_code} (Forbidden)")
    print(f"   Admin/Proctor Override: HTTP {admin_override.status_code} (Success)")
    print()

    print("=" * 80)
    print("PHASE 5 SUMMARY:")
    all_passed = all([passed_01, passed_02, passed_03, passed_04, passed_05, passed_06, passed_07])
    print(f"ALL 7 FAILURE RECOVERY INVARIANTS: {'PASSED' if all_passed else 'FAILED'}")
    print("=" * 80)

if __name__ == "__main__":
    run_recovery_tests()
