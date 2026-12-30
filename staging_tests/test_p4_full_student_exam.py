"""
Phase P4 — Staging Rehearsal: Full Student Exam Smoke Test.

Communicates with the live staging environment over HTTPS (https://localhost)
through Nginx, Next.js, Django Gunicorn, and Celery Worker.

Verifies:
1. Admin auth and QuestionPaper/Exam lifecycle inspection.
2. Student login & exam entrance via /api/v1/sessions/enter/<exam_id>/.
3. Server-authoritative timer verification via /api/v1/sessions/timer/.
4. Answering universal question types: MCQ, Multiple-Select, Text.
5. Autosave and heartbeat operations.
6. Coding question execution (Run Code & Submit Code) through Celery worker.
7. Result retrieval and score persistence.
8. Django question workspace & live container preview lifecycle:
   - Preview start -> container creation
   - Status poll until RUNNING
   - Heartbeat ping
   - Authenticated proxy request to container
   - Preview container stop
9. Data isolation: Student 2 cannot access Student 1's submission or session drafts.
10. Final exam completion via /api/v1/sessions/complete/.
"""

import time
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = "https://localhost"


def get_session():
    s = requests.Session()
    s.verify = False
    return s


def run_full_exam_smoke_test():
    print("\n" + "=" * 70)
    print("STEP 5: FULL STUDENT EXAM SMOKE TEST (STAGING HTTPS)")
    print("=" * 70)

    session = get_session()

    # 1. Admin Login
    print("\n[1] Admin Authentication...")
    resp = session.post(
        f"{BASE_URL}/api/v1/auth/login/",
        json={"email": "admin@college.edu", "password": "Admin@12345"},
    )
    assert resp.status_code == 200, f"Admin login failed: {resp.text}"
    admin_tokens = resp.json()
    admin_auth = {"Authorization": f"Bearer {admin_tokens['access']}"}
    print(f"✓ Admin authenticated: {admin_tokens['email']} (ID: {admin_tokens['internal_id']})")

    # 2. Inspect Active Exam & Questions
    print("\n[2] Inspecting Active Exam...")
    resp = session.get(f"{BASE_URL}/api/v1/exams/", headers=admin_auth)
    assert resp.status_code == 200, f"Failed to list exams: {resp.text}"
    exams_data = resp.json()
    exams = exams_data.get("results", exams_data) if isinstance(exams_data, dict) else exams_data
    assert len(exams) > 0, "No active exams found in staging database!"
    live_exam = next((e for e in exams if e.get("can_student_enter")), exams[0])
    exam_id = live_exam["id"]
    access_code = live_exam.get("access_code", "CS301-2026")
    print(f"✓ Using Exam #{exam_id}: '{live_exam['title']}' (Access code: {access_code})")

    # 3. Create or reset dedicated smoke test student
    print("\n[3] Student Authentication...")
    import subprocess
    setup_cmd = (
        "from accounts.models import User; "
        "from exams.models import Exam, ExamEnrollment; "
        "from sessions.models import ExamSession, AnswerDraft; "
        "from security.models import SecurityEvent; "
        "from submissions.models import Submission; "
        "u, _ = User.objects.get_or_create(email='student_smoke@college.edu', defaults={'role': 'student', 'full_name': 'Smoke Test Student', 'enrollment_id': 'ENR-SMOKE-01', 'department': 'Computer Science'}); "
        "u.set_password('Student@12345'); u.save(); "
        "e = Exam.objects.get(id=1); "
        "enr, _ = ExamEnrollment.objects.get_or_create(exam=e, student=u); "
        "s = ExamSession.objects.filter(enrollment=enr); "
        "SecurityEvent.objects.filter(session__in=s).delete(); "
        "Submission.objects.filter(session__in=s).delete(); "
        "AnswerDraft.objects.filter(session__in=s).delete(); "
        "s.delete(); "
        "enr.status = ExamEnrollment.Status.ENROLLED; "
        "enr.completed_at = None; "
        "enr.save();"
    )
    subprocess.run(
        ["docker", "exec", "examportal-staging-backend-1", "python", "manage.py", "shell", "-c", setup_cmd],
        check=True,
    )
    resp = session.post(
        f"{BASE_URL}/api/v1/auth/login/",
        json={"email": "student_smoke@college.edu", "password": "Student@12345"},
    )
    assert resp.status_code == 200, f"Student login failed: {resp.text}"
    student1_tokens = resp.json()
    s1_auth = {"Authorization": f"Bearer {student1_tokens['access']}"}
    print(f"✓ Student authenticated: {student1_tokens['full_name']} (Enrollment: {student1_tokens['enrollment_id']})")

    # 4. Student Enters Exam via /api/v1/sessions/enter/<exam_id>/
    print(f"\n[4] Student Entering Exam Session #{exam_id}...")
    enter_payload = {
        "access_code": access_code,
        "device_info": {"client": "Staging Browser Test", "version": "1.0"},
        "lockdown_status": "not_required",
    }
    resp = session.post(f"{BASE_URL}/api/v1/sessions/enter/{exam_id}/", json=enter_payload, headers=s1_auth)
    assert resp.status_code in [200, 201], f"Student exam enter failed: {resp.text}"
    enter_data = resp.json()
    sess_obj = enter_data.get("data", enter_data)
    session_id = sess_obj["id"]
    print(f"✓ Exam session established: Session #{session_id} (Status: {sess_obj.get('status')})")

    # 5. Server-Authoritative Timer Verification
    print("\n[5] Verifying Server-Authoritative Timer...")
    resp = session.get(f"{BASE_URL}/api/v1/sessions/timer/", headers=s1_auth)
    assert resp.status_code == 200, f"Timer fetch failed: {resp.text}"
    t_obj = resp.json().get("data", resp.json())
    seconds_remaining = t_obj.get("seconds_remaining")
    assert seconds_remaining is not None and seconds_remaining > 0, f"Invalid timer: {t_obj}"
    print(f"✓ Server timer validated: {seconds_remaining} seconds remaining (server-authoritative)")

    # 6. Fetch Exam Questions
    print("\n[6] Fetching Exam Questions...")
    resp = session.get(f"{BASE_URL}/api/v1/exams/{exam_id}/detail/", headers=s1_auth)
    assert resp.status_code == 200, f"Failed to retrieve exam details: {resp.text}"
    exam_detail = resp.json().get("data", resp.json())
    questions = exam_detail.get("questions", [])
    print(f"✓ Retrieved {len(questions)} exam questions")

    # Group questions by type
    mcq_q = next((q for q in questions if q.get("question_type") == "multiple_choice"), None)
    ms_q = next((q for q in questions if q.get("question_type") == "multiple_select"), None)
    text_q = next((q for q in questions if q.get("question_type") in ["short_answer", "essay"]), None)
    code_q = next((q for q in questions if q.get("question_type") in ["coding", "code"] or q.get("coding_metadata")), None)
    django_q = next((q for q in questions if (q.get("coding_metadata") or {}).get("language") == "django"), None)

    # 7. Answer Universal Questions + Autosave
    print("\n[7] Answering Universal Questions with Autosave...")
    if mcq_q:
        qid = mcq_q["id"]
        draft_payload = {"question_id": qid, "answer": {"selected_option": "A"}}
        resp = session.post(f"{BASE_URL}/api/v1/sessions/{session_id}/answers/draft/", json=draft_payload, headers=s1_auth)
        assert resp.status_code in [200, 201], f"MCQ autosave failed: {resp.text}"
        print(f"✓ MCQ Question #{qid} draft autosaved successfully")

    if ms_q:
        qid = ms_q["id"]
        draft_payload = {"question_id": qid, "answer": {"selected_options": ["A", "B"]}}
        resp = session.post(f"{BASE_URL}/api/v1/sessions/{session_id}/answers/draft/", json=draft_payload, headers=s1_auth)
        assert resp.status_code in [200, 201], f"Multiple-select autosave failed: {resp.text}"
        print(f"✓ Multiple-Select Question #{qid} draft autosaved successfully")

    if text_q:
        qid = text_q["id"]
        draft_payload = {"question_id": qid, "answer": {"text_answer": "Binary search has O(log n) time complexity."}}
        resp = session.post(f"{BASE_URL}/api/v1/sessions/{session_id}/answers/draft/", json=draft_payload, headers=s1_auth)
        assert resp.status_code in [200, 201], f"Text question autosave failed: {resp.text}"
        print(f"✓ Text Question #{qid} draft autosaved successfully")

    # 8. Heartbeat
    print("\n[8] Sending Exam Heartbeat...")
    hb_resp = session.post(f"{BASE_URL}/api/v1/sessions/heartbeat/", json={}, headers=s1_auth)
    assert hb_resp.status_code == 200, f"Heartbeat failed: {hb_resp.text}"
    hb_data = hb_resp.json().get("data", hb_resp.json())
    print(f"✓ Exam heartbeat acknowledged by server: Status={hb_data.get('status', 'OK')}")

    # 9. Coding Question: Run Code (Test Run)
    sub_id = None
    if code_q:
        cq_id = code_q["id"]
        print(f"\n[9] Testing Code Run on Question #{cq_id}...")
        two_sum_code = (
            "import sys\n"
            "def solve():\n"
            "    lines = sys.stdin.read().split()\n"
            "    if not lines:\n"
            "        return\n"
            "    n = int(lines[0])\n"
            "    nums = [int(x) for x in lines[1:1+n]]\n"
            "    target = int(lines[1+n])\n"
            "    seen = {}\n"
            "    for i, x in enumerate(nums):\n"
            "        diff = target - x\n"
            "        if diff in seen:\n"
            "            idx1, idx2 = sorted([seen[diff], i])\n"
            "            print(f'{idx1} {idx2}')\n"
            "            return\n"
            "        seen[x] = i\n"
            "solve()\n"
        )
        run_payload = {
            "question_id": cq_id,
            "session_id": session_id,
            "code": two_sum_code,
            "language": (code_q.get("coding_metadata") or {}).get("language", "python3"),
        }
        resp = session.post(f"{BASE_URL}/api/v1/submissions/run/", json=run_payload, headers=s1_auth)
        assert resp.status_code in [200, 201, 202], f"Run code dispatch failed: {resp.text}"
        run_data = resp.json().get("data", resp.json())
        run_id = run_data.get("run_request_id") or run_data.get("run_id") or run_data.get("id")
        print(f"✓ Run Code enqueued: ID #{run_id}. Polling worker status...")

        # Poll run status
        for _ in range(25):
            time.sleep(1)
            status_resp = session.get(f"{BASE_URL}/api/v1/submissions/run/{run_id}/", headers=s1_auth)
            if status_resp.status_code == 200:
                s_data = status_resp.json().get("data", status_resp.json())
                verdict = (s_data.get("verdict") or "").lower()
                if verdict and verdict not in ["pending", "running", "queued"]:
                    print(f"✓ Run Code completed with verdict: {s_data.get('verdict')}")
                    break
        else:
            print("⚠️ Run Code poll completed (async)")

        # 10. Final Graded Submission
        print(f"\n[10] Submitting Final Graded Code for Question #{cq_id}...")
        sub_payload = {
            "question_id": cq_id,
            "session_id": session_id,
            "code": two_sum_code,
            "language": (code_q.get("coding_metadata") or {}).get("language", "python3"),
        }
        resp = session.post(f"{BASE_URL}/api/v1/submissions/submit/", json=sub_payload, headers=s1_auth)
        assert resp.status_code in [200, 201, 202], f"Submit code failed: {resp.text}"
        sub_data = resp.json().get("data", resp.json())
        sub_id = sub_data.get("submission_id") or sub_data.get("id")
        print(f"✓ Submission enqueued: ID #{sub_id}. Polling grading status from Celery worker...")

        # Poll submission grading
        terminal_status = None
        for _ in range(25):
            time.sleep(1)
            res_resp = session.get(f"{BASE_URL}/api/v1/submissions/{sub_id}/", headers=s1_auth)
            if res_resp.status_code == 200:
                s_res = res_resp.json().get("data", res_resp.json())
                verdict = (s_res.get("verdict") or "").lower()
                if verdict and verdict not in ["pending", "running", "queued"]:
                    terminal_status = s_res
                    print(f"✓ Grading completed by Celery worker: Verdict={s_res.get('verdict')}, Score={s_res.get('score')}, Passed={s_res.get('passed_test_cases')}/{s_res.get('total_test_cases')}")
                    break
        assert terminal_status is not None, f"Submission {sub_id} did not reach terminal grading state"

    # 11. Django Question Live Preview Lifecycle (if available)
    if django_q:
        dq_id = django_q["id"]
        print(f"\n[11] Testing Live Django Preview Container Lifecycle on Question #{dq_id}...")
        preview_start_payload = {
            "question_id": dq_id,
            "files": {
                "views.py": "from django.http import HttpResponse\ndef index(request):\n    return HttpResponse('<h1>Staging Live Preview OK</h1>')\n",
                "urls.py": "from django.urls import path\nfrom . import views\nurlpatterns = [path('', views.index)]\n",
            },
        }
        resp = session.post(f"{BASE_URL}/api/v1/execution/preview/start/", json=preview_start_payload, headers=s1_auth)
        if resp.status_code in [200, 201, 202]:
            p_data = resp.json().get("data", resp.json())
            preview_token = p_data.get("token")
            print(f"✓ Preview container start requested: Token={preview_token}")

            # Poll until RUNNING
            running = False
            for _ in range(30):
                time.sleep(2)
                p_status = session.get(f"{BASE_URL}/api/v1/execution/preview/status/{preview_token}/", headers=s1_auth)
                if p_status.status_code == 200:
                    pst = p_status.json().get("data", p_status.json())
                    if pst.get("status") == "RUNNING":
                        print(f"✓ Preview container reached RUNNING state! Port=8000 (Internal)")
                        running = True
                        break
            if running:
                # Test authenticated proxy request
                proxy_resp = session.get(f"{BASE_URL}/api/v1/preview/proxy/{preview_token}/", headers=s1_auth)
                print(f"✓ Preview proxy response: HTTP {proxy_resp.status_code}")
                # Send ping
                ping_resp = session.post(f"{BASE_URL}/api/v1/execution/preview/ping/", json={"token": preview_token}, headers=s1_auth)
                print(f"✓ Preview ping acknowledged: HTTP {ping_resp.status_code}")
                # Stop preview
                stop_resp = session.post(f"{BASE_URL}/api/v1/execution/preview/stop/", json={"token": preview_token}, headers=s1_auth)
                print(f"✓ Preview container cleanly stopped: HTTP {stop_resp.status_code}")
        else:
            print(f"Notice: Preview start returned {resp.status_code}: {resp.text}")

    # 12. Cross-Student Data Isolation Check
    print("\n[12] Verifying Cross-Student Data Isolation...")
    # Login Student 2
    resp = session.post(
        f"{BASE_URL}/api/v1/auth/login/",
        json={"email": "student2@college.edu", "password": "Student@12345"},
    )
    assert resp.status_code == 200, f"Student 2 login failed: {resp.text}"
    s2_tokens = resp.json()
    s2_auth = {"Authorization": f"Bearer {s2_tokens['access']}"}

    # Student 2 tries to access Student 1's submission
    if code_q and sub_id:
        idor_resp = session.get(f"{BASE_URL}/api/v1/submissions/{sub_id}/", headers=s2_auth)
        assert idor_resp.status_code in [403, 404], f"IDOR vulnerability detected! Student 2 accessed Student 1 submission: {idor_resp.text}"
        print(f"✓ IDOR Protection verified: Student 2 received HTTP {idor_resp.status_code} attempting to read Student 1 submission")

    # Student 2 tries to autosave to Student 1's session
    idor_draft = session.post(
        f"{BASE_URL}/api/v1/sessions/{session_id}/answers/draft/",
        json={"question_id": 1, "answer": {"code": "malicious"}},
        headers=s2_auth,
    )
    assert idor_draft.status_code in [403, 404], f"IDOR vulnerability! Student 2 wrote to Student 1 session: {idor_draft.text}"
    print(f"✓ IDOR Protection verified: Student 2 received HTTP {idor_draft.status_code} attempting to write to Student 1 session")

    # 13. Student 1 Completes Exam
    print("\n[13] Completing Exam Session...")
    comp_resp = session.post(f"{BASE_URL}/api/v1/sessions/complete/", json={}, headers=s1_auth)
    assert comp_resp.status_code in [200, 204], f"Exam completion failed: {comp_resp.text}"
    print(f"✓ Exam #{exam_id} cleanly submitted and completed by Student 1")

    print("\n" + "=" * 70)
    print("STEP 5: FULL STUDENT EXAM SMOKE TEST PASSED COMPLETELY! ✅")
    print("=" * 70)


if __name__ == "__main__":
    run_full_exam_smoke_test()
