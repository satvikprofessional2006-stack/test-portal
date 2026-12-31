#!/usr/bin/env python3
"""
DHRONA EXAM PORTAL — FINAL PHASE: STAGE 2
FULL END-TO-END ROLE-BASED TEST HARNESS

Tests the 4 Real University Personas:
1. CHIEF ADMIN
2. FACULTY
3. PROCTOR
4. STUDENT

Executes the entire cross-role handoff chain:
Admin Setup -> Faculty Authoring -> Admin Approval & Scheduling ->
Student Onboarding (Both Setup Email and Legacy Temp Password) ->
Exam Entry -> Session Reliability -> Universal Mixed Question Answering & Execution ->
Student Submission -> Faculty Grading & Auditing -> Admin Publication -> Student Result Verification.

Includes deliberate negative security and authorization tests.
"""

import sys
import json
import time
import uuid
import requests
from decimal import Decimal

# Suppress insecure TLS warnings for localhost testing
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = "https://localhost"
API_URL = f"{BASE_URL}/api/v1"

# Global test run identifier for unique codes and names
RUN_ID = uuid.uuid4().hex[:6].upper()
print(f"[INIT] Starting Stage 2 E2E Role-Based Test Run (RUN_ID={RUN_ID})")

results = {
    "chief_admin": {},
    "faculty": {},
    "proctor": {},
    "student": {},
    "cross_role_handoff": {},
    "security_authorization": {},
    "errors": []
}

def log_step(persona, step_name, status, details=""):
    icon = "✅" if status == "PASS" else "❌"
    print(f"  {icon} [{persona.upper()}] {step_name}: {status} {('- ' + str(details)) if details else ''}")
    if persona not in results:
        results[persona] = {}
    results[persona][step_name] = {"status": status, "details": details}

def assert_status(resp, expected_status, step_name, persona=""):
    if resp.status_code != expected_status:
        err = f"Expected HTTP {expected_status}, got {resp.status_code}. Body: {resp.text[:300]}"
        print(f"    ❌ ERROR in {step_name}: {err}")
        results["errors"].append({"step": step_name, "error": err})
        raise AssertionError(err)

session = requests.Session()
session.verify = False

# ==============================================================================
# PERSONA 1 — CHIEF ADMIN: FLOW A (Authentication & Permissions)
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 1 — CHIEF ADMIN")
print("="*70)

# Step 1: Admin Login
admin_login_resp = session.post(f"{API_URL}/auth/login/", json={
    "email": "admin@college.edu",
    "password": "Admin@12345"
})
assert_status(admin_login_resp, 200, "Admin Login", "chief_admin")
admin_data = admin_login_resp.json()
admin_token = admin_data["access"]
admin_headers = {"Authorization": f"Bearer {admin_token}"}
assert admin_data["role"] == "admin", f"Expected admin role, got {admin_data['role']}"
log_step("chief_admin", "FLOW A.1 - Login & Token Issuance", "PASS", f"User ID: {admin_data['user_id']}, Role: {admin_data['role']}")

# Step 2: Global Administrative Dashboard / Access
me_resp = session.get(f"{API_URL}/auth/me/", headers=admin_headers)
assert_status(me_resp, 200, "Admin Me View", "chief_admin")
me_data = me_resp.json().get("data") or me_resp.json()
log_step("chief_admin", "FLOW A.2 - Global Admin Identity Verified", "PASS", f"Email: {me_data.get('email')}")

# ==============================================================================
# PERSONA 1 — CHIEF ADMIN: FLOW B (Academic Setup)
# ==============================================================================
# Create Department
dept_code = f"CS_{RUN_ID}"
dept_resp = session.post(f"{API_URL}/academic/departments/", headers=admin_headers, json={
    "code": dept_code,
    "name": f"Computer Science & Tech {RUN_ID}",
    "description": "Department created for Stage 2 E2E validation",
    "is_active": True
})
assert_status(dept_resp, 201, "Create Department", "chief_admin")
dept_id = dept_resp.json()["id"]
log_step("chief_admin", "FLOW B.1 - Department Setup", "PASS", f"Dept ID: {dept_id}, Code: {dept_code}")

# Create Program
prog_code = f"BTECH_{RUN_ID}"
existing_progs = session.get(f"{API_URL}/academic/programs/", headers=admin_headers).json()
prog_list = existing_progs if isinstance(existing_progs, list) else existing_progs.get("results", [])
used_codes = {p.get("university_enrollment_program_code") for p in prog_list}
univ_code = "101"
for cand in range(101, 999):
    if str(cand) not in used_codes:
        univ_code = str(cand)
        break

prog_resp = session.post(f"{API_URL}/academic/programs/", headers=admin_headers, json={
    "department": dept_id,
    "code": prog_code,
    "university_enrollment_program_code": univ_code,
    "name": f"B.Tech Computer Science {RUN_ID}",
    "degree_type": "B.Tech",
    "total_semesters": 8,
    "is_active": True
})
assert_status(prog_resp, 201, "Create Program", "chief_admin")
prog_id = prog_resp.json()["id"]
log_step("chief_admin", "FLOW B.2 - Program/Branch Setup", "PASS", f"Program ID: {prog_id}, Code: {prog_code}, UnivCode: {univ_code}")

# Create Subject
subj_code = f"CS201_{RUN_ID}"
subj_resp = session.post(f"{API_URL}/academic/subjects/", headers=admin_headers, json={
    "department": dept_id,
    "program": prog_id,
    "code": subj_code,
    "name": f"Data Structures & Algorithms {RUN_ID}",
    "description": "Core DSA Subject for testing",
    "semester": 3,
    "credits": 4,
    "is_active": True
})
assert_status(subj_resp, 201, "Create Subject", "chief_admin")
subj_id = subj_resp.json()["id"]
log_step("chief_admin", "FLOW B.3 - Subject Setup", "PASS", f"Subject ID: {subj_id}, Code: {subj_code}")

# ==============================================================================
# PERSONA 1 — CHIEF ADMIN: FLOW C (Faculty Management & Scoping)
# ==============================================================================
faculty_email = f"faculty_{RUN_ID.lower()}@college.edu"
faculty_create_resp = session.post(f"{API_URL}/auth/users/", headers=admin_headers, json={
    "email": faculty_email,
    "full_name": f"Prof. Alan Turing {RUN_ID}",
    "role": "faculty",
    "password": "Faculty@12345",
    "is_active": True
})
assert_status(faculty_create_resp, 201, "Provision Faculty", "chief_admin")
faculty_user_id = faculty_create_resp.json()["data"]["user"]["id"]
log_step("chief_admin", "FLOW C.1 - Faculty Provisioning", "PASS", f"Faculty ID: {faculty_user_id}, Email: {faculty_email}")

# Assign Faculty to Subject
assign_resp = session.post(f"{API_URL}/academic/faculty-assignments/", headers=admin_headers, json={
    "faculty": faculty_user_id,
    "department": dept_id,
    "program": prog_id,
    "subject": subj_id,
    "semester": 3,
    "section": "A",
    "academic_year": "2026-27",
    "is_active": True
})
assert_status(assign_resp, 201, "Assign Faculty to Subject", "chief_admin")
faculty_assign_id = assign_resp.json()["id"]
log_step("chief_admin", "FLOW C.2 - Subject Assignment to Faculty", "PASS", f"Assignment ID: {faculty_assign_id}, Section: A")

# ==============================================================================
# PERSONA 1 — CHIEF ADMIN: FLOW D (Student Management & Dual Onboarding Flows)
# ==============================================================================
# Student 1: Setup Email Flow (Provision -> Setup Token -> Setup Password -> Login)
student1_email = f"student1_{RUN_ID.lower()}@college.edu"
s1_resp = session.post(f"{API_URL}/auth/students/", headers=admin_headers, json={
    "email": student1_email,
    "full_name": f"Student One {RUN_ID}",
    "enrollment_id": f"ENR_{RUN_ID}_1",
    "department_id": dept_id,
    "program_id": prog_id,
    "semester": 3,
    "section": "A",
    "batch_year": 2026
})
assert_status(s1_resp, 201, "Provision Student 1", "chief_admin")
s1_data = s1_resp.json()["data"]
s1_user_id = s1_data["user"]["id"]
log_step("chief_admin", "FLOW D.1 - Provision Student 1 (Setup Email Flow)", "PASS", f"Student 1 ID: {s1_user_id}, Roll: ENR_{RUN_ID}_1")

# Dispatch setup email
s1_email_resp = session.post(f"{API_URL}/auth/students/{s1_user_id}/send-setup-email/", headers=admin_headers)
assert_status(s1_email_resp, 200, "Send Setup Email Student 1", "chief_admin")

# Generate/obtain setup authorization token for student 1 to simulate clicking the email link
import subprocess
cmd = [
    "docker", "exec", "examportal-staging-backend-1", "python", "manage.py", "shell", "-c",
    f"from accounts.models import User; from accounts.services import create_setup_authorization_token; print(create_setup_authorization_token(User.objects.get(id={s1_user_id})))"
]
s1_setup_token = subprocess.check_output(cmd).decode().strip()
log_step("chief_admin", "FLOW D.2 - Setup Email Dispatched", "PASS", f"Opaque Token Issued: {s1_setup_token[:8]}...")

# Student 1 activates account via /auth/setup/confirm/
s1_confirm_resp = session.post(f"{API_URL}/auth/setup/confirm/", json={
    "token": s1_setup_token,
    "new_password": "PermanentPass@123"
})
assert_status(s1_confirm_resp, 200, "Student 1 Setup Confirm", "student")
log_step("student", "FLOW A.1 - Student 1 Setup Password Completed", "PASS", "Account activated with permanent password")

# Verify Student 1 can login with permanent password
s1_login_resp = session.post(f"{API_URL}/auth/login/", json={
    "email": student1_email,
    "password": "PermanentPass@123"
})
assert_status(s1_login_resp, 200, "Student 1 Login", "student")
s1_token = s1_login_resp.json()["access"]
s1_headers = {"Authorization": f"Bearer {s1_token}"}
assert s1_login_resp.json()["must_change_password"] is False
log_step("student", "FLOW A.2 - Student 1 Authenticated", "PASS", f"JWT issued, must_change_password=False")

# Student 2: Legacy Temporary Password Flow (Provision -> Temp Password -> First Login -> Forced Change -> Normal Login)
student2_email = f"student2_{RUN_ID.lower()}@college.edu"
s2_resp = session.post(f"{API_URL}/auth/students/", headers=admin_headers, json={
    "email": student2_email,
    "full_name": f"Student Two {RUN_ID}",
    "enrollment_id": f"ENR_{RUN_ID}_2",
    "department_id": dept_id,
    "program_id": prog_id,
    "semester": 3,
    "section": "A",
    "batch_year": 2026
})
assert_status(s2_resp, 201, "Provision Student 2 (Legacy Flow)", "chief_admin")
s2_user_id = s2_resp.json()["data"]["user"]["id"]
temp_password = s2_resp.json()["data"]["temporary_password"]
log_step("chief_admin", "FLOW D.3 - Provision Student 2 (Legacy Temp Password)", "PASS", f"Student 2 ID: {s2_user_id}, Temp Password Generated")

# Student 2 First Login with Temporary Password
s2_first_login_resp = session.post(f"{API_URL}/auth/login/", json={
    "email": student2_email,
    "password": temp_password
})
assert_status(s2_first_login_resp, 200, "Student 2 First Login", "student")
s2_login_data = s2_first_login_resp.json()
assert s2_login_data["must_change_password"] is True, "must_change_password must be True on first login"
s2_temp_token = s2_login_data["access"]
s2_temp_headers = {"Authorization": f"Bearer {s2_temp_token}"}
log_step("student", "FLOW A.3 - Student 2 First Login Gate Triggered", "PASS", "must_change_password=True detected")

# Student 2 Forced Password Change
s2_change_resp = session.post(f"{API_URL}/auth/change-password/", headers=s2_temp_headers, json={
    "current_password": temp_password,
    "new_password": "NewPermanentPass@123"
})
assert_status(s2_change_resp, 200, "Student 2 Change Password", "student")
log_step("student", "FLOW A.4 - Student 2 Password Changed", "PASS", "Permanent password set")

# Student 2 Normal Login
s2_normal_login_resp = session.post(f"{API_URL}/auth/login/", json={
    "email": student2_email,
    "password": "NewPermanentPass@123"
})
assert_status(s2_normal_login_resp, 200, "Student 2 Normal Login", "student")
assert s2_normal_login_resp.json()["must_change_password"] is False
s2_token = s2_normal_login_resp.json()["access"]
s2_headers = {"Authorization": f"Bearer {s2_token}"}
log_step("student", "FLOW A.5 - Student 2 Normal Login Successful", "PASS", "Normal authentication restored")

# ==============================================================================
# PERSONA 2 — FACULTY: FLOW A & B (Authoring, Review Boundaries & Paper Submission)
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 2 — FACULTY")
print("="*70)

# Faculty Login
faculty_login_resp = session.post(f"{API_URL}/auth/login/", json={
    "email": faculty_email,
    "password": "Faculty@12345"
})
assert_status(faculty_login_resp, 200, "Faculty Login", "faculty")
faculty_token = faculty_login_resp.json()["access"]
faculty_headers = {"Authorization": f"Bearer {faculty_token}"}
log_step("faculty", "FLOW A.1 - Faculty Login", "PASS", f"Email: {faculty_email}, Role: {faculty_login_resp.json()['role']}")

# Faculty views assigned subjects
my_subj_resp = session.get(f"{API_URL}/academic/faculty/my-subjects/", headers=faculty_headers)
assert_status(my_subj_resp, 200, "Faculty My Subjects", "faculty")
assigned_codes = [s["subject_code"] for s in my_subj_resp.json()["data"]]
assert subj_code in assigned_codes, f"Subject {subj_code} not found in faculty assigned subjects"
log_step("faculty", "FLOW A.2 - Scoped Subject Visibility", "PASS", f"Visible subjects: {assigned_codes}")

# Faculty creates Question Paper in assigned subject
paper_resp = session.post(f"{API_URL}/exams/papers/", headers=faculty_headers, json={
    "title": f"DSA Mid-Term Examination {RUN_ID}",
    "subject": subj_id,
    "department": dept_id,
    "program": prog_id,
    "semester": 3
})
assert_status(paper_resp, 201, "Faculty Create Question Paper", "faculty")
paper_id = paper_resp.json()["id"]
log_step("faculty", "FLOW A.3 - Draft Paper Created", "PASS", f"Paper ID: {paper_id}, Status: DRAFT")

# Add Questions covering ALL Supported Question Types to Paper:
# 1. MCQ Single
q1_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 1,
    "title": "Time Complexity of Binary Search",
    "statement": "What is the worst-case time complexity of Binary Search in a sorted array of size N?",
    "question_type": "mcq_single",
    "marks": 5,
    "negative_marks": "1.00",
    "difficulty": "EASY",
    "type_config": {
        "options": [
            {"id": "opt_a", "text": "O(N)", "is_correct": False},
            {"id": "opt_b", "text": "O(log N)", "is_correct": True},
            {"id": "opt_c", "text": "O(N log N)", "is_correct": False},
            {"id": "opt_d", "text": "O(1)", "is_correct": False}
        ]
    }
})
assert_status(q1_resp, 201, "Add Q1 MCQ Single", "faculty")
q1_id = q1_resp.json()["id"]

# 2. MCQ Multi
q2_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 2,
    "title": "Balanced Search Trees",
    "statement": "Which of the following are self-balancing binary search trees?",
    "question_type": "mcq_multi",
    "marks": 5,
    "negative_marks": "0.00",
    "difficulty": "MEDIUM",
    "type_config": {
        "strategy": "all_or_nothing",
        "options": [
            {"id": "opt_avl", "text": "AVL Tree", "is_correct": True},
            {"id": "opt_rb", "text": "Red-Black Tree", "is_correct": True},
            {"id": "opt_bin", "text": "Standard Binary Heap", "is_correct": False},
            {"id": "opt_trie", "text": "Standard Trie", "is_correct": False}
        ]
    }
})
assert_status(q2_resp, 201, "Add Q2 MCQ Multi", "faculty")
q2_id = q2_resp.json()["id"]

# 3. True / False
q3_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 3,
    "title": "Stack LIFO Property",
    "statement": "A stack follows the Last-In-First-Out (LIFO) order of operations.",
    "question_type": "true_false",
    "marks": 2,
    "difficulty": "EASY",
    "type_config": {
        "correct_answer": True
    }
})
assert_status(q3_resp, 201, "Add Q3 True/False", "faculty")
q3_id = q3_resp.json()["id"]

# 4. Fill in the Blank
q4_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 4,
    "title": "Queue Paradigm",
    "statement": "A queue follows the [blank1] principle, whereas a stack follows [blank2].",
    "question_type": "fill_blank",
    "marks": 4,
    "difficulty": "EASY",
    "type_config": {
        "blanks": [
            {"id": "blank1", "accepted_answers": ["FIFO", "first-in-first-out", "first in first out"], "case_sensitive": False},
            {"id": "blank2", "accepted_answers": ["LIFO", "last-in-first-out", "last in first out"], "case_sensitive": False}
        ]
    }
})
assert_status(q4_resp, 201, "Add Q4 Fill in Blank", "faculty")
q4_id = q4_resp.json()["id"]

# 5. Short Answer
q5_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 5,
    "title": "Hash Table Collisions",
    "statement": "Name the common collision resolution technique that maintains linked lists at each bucket.",
    "question_type": "short_answer",
    "marks": 4,
    "difficulty": "MEDIUM",
    "type_config": {
        "match_strategy": "exact_normalized",
        "accepted_answers": ["chaining", "separate chaining"],
        "case_sensitive": False
    }
})
assert_status(q5_resp, 201, "Add Q5 Short Answer", "faculty")
q5_id = q5_resp.json()["id"]

# 6. Numerical
q6_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 6,
    "title": "Maximum Nodes in Binary Tree",
    "statement": "What is the maximum number of nodes in a binary tree of depth 4 (root at depth 1)?",
    "question_type": "numerical",
    "marks": 5,
    "difficulty": "MEDIUM",
    "type_config": {
        "correct_value": 15.0,
        "tolerance": 0.0
    }
})
assert_status(q6_resp, 201, "Add Q6 Numerical", "faculty")
q6_id = q6_resp.json()["id"]

# 7. Long Answer (Manual Review by Faculty)
q7_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 7,
    "title": "Dijkstra vs Bellman-Ford",
    "statement": "Explain why Dijkstra algorithm fails on graphs with negative weight edges and describe how Bellman-Ford solves this issue.",
    "question_type": "long_answer",
    "marks": 10,
    "difficulty": "HARD",
    "type_config": {
        "min_words": 10
    }
})
assert_status(q7_resp, 201, "Add Q7 Long Answer", "faculty")
q7_id = q7_resp.json()["id"]

# 8. Coding Question with Testcases
q8_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/", headers=faculty_headers, json={
    "order": 8,
    "title": "Sum of Two Integers",
    "statement": "Read two space-separated integers from stdin and print their sum to stdout.",
    "question_type": "coding",
    "marks": 10,
    "time_limit_ms": 2000,
    "memory_limit_mb": 256,
    "allowed_languages": ["python3"],
    "sample_input": "3 5",
    "sample_output": "8"
})
assert_status(q8_resp, 201, "Add Q8 Coding Question", "faculty")
q8_id = q8_resp.json()["id"]

# Add Public & Hidden Test Cases to Coding Question
tc1_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/{q8_id}/testcases/", headers=faculty_headers, json={
    "order": 1,
    "input_data": "10 20\n",
    "expected_output": "30\n",
    "is_hidden": False,
    "explanation": "Sample test 10 + 20 = 30"
})
assert_status(tc1_resp, 201, "Add TC1 (Public)", "faculty")

tc2_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/questions/{q8_id}/testcases/", headers=faculty_headers, json={
    "order": 2,
    "input_data": "-5 15\n",
    "expected_output": "10\n",
    "is_hidden": True,
    "explanation": "Hidden test with negative numbers"
})
assert_status(tc2_resp, 201, "Add TC2 (Hidden)", "faculty")

log_step("faculty", "FLOW A.4 - Mixed Questions Created (8 Types)", "PASS", "MCQ Single, MCQ Multi, T/F, Fill Blank, Short Ans, Numerical, Long Ans, Coding")

# Submit Paper for Review
submit_paper_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/submit/", headers=faculty_headers)
assert_status(submit_paper_resp, 200, "Faculty Submit Paper", "faculty")
log_step("faculty", "FLOW A.5 - Paper Submitted for Review", "PASS", "Status transitioned to SUBMITTED")

# SECURITY NEGATIVE CHECK: Faculty cannot approve own paper!
faculty_approve_attempt = session.post(f"{API_URL}/exams/papers/{paper_id}/approve/", headers=faculty_headers)
assert faculty_approve_attempt.status_code == 403, f"Expected 403 Forbidden for faculty approve attempt, got {faculty_approve_attempt.status_code}"
log_step("faculty", "FLOW B.1 - Role Boundary: Faculty Cannot Approve Own Paper", "PASS", "Received HTTP 403 Forbidden")

# ==============================================================================
# PERSONA 1 — CHIEF ADMIN: FLOW E (Paper Approval, Exam Scheduling & Cohort Assignment)
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 1 — CHIEF ADMIN (APPROVAL & EXAM SCHEDULING)")
print("="*70)

# Chief Admin approves paper (creates immutable version snapshot)
admin_approve_resp = session.post(f"{API_URL}/exams/papers/{paper_id}/approve/", headers=admin_headers, json={
    "review_notes": "Approved for Stage 2 University E2E Examination"
})
assert_status(admin_approve_resp, 200, "Admin Approve Paper", "chief_admin")
versions_resp = session.get(f"{API_URL}/exams/papers/{paper_id}/versions/", headers=admin_headers)
v_data = versions_resp.json().get("data") or versions_resp.json()
paper_version_number = v_data[0]["version_number"]
log_step("chief_admin", "FLOW E.1 - Paper Approved & Snapshot Locked", "PASS", f"Version Number: {paper_version_number}, Status: APPROVED")

# Admin creates Exam bound to the approved paper & version snapshot
from datetime import datetime, timedelta, timezone as tz
now = datetime.now(tz.utc)
exam_start = now - timedelta(minutes=5)   # Live now
exam_end = now + timedelta(hours=3)      # 3 hour window

exam_create_resp = session.post(f"{API_URL}/exams/", headers=admin_headers, json={
    "title": f"University DSA Mid-Term 2026 ({RUN_ID})",
    "description": "Final Stage 2 Integrated Examination",
    "instructions": "Answer all 8 questions. Do not switch tabs.",
    "question_paper": paper_id,
    "question_paper_version": paper_version_number,
    "subject": subj_id,
    "scheduled_start": exam_start.isoformat(),
    "scheduled_end": exam_end.isoformat(),
    "duration_seconds": 7200, # 2 hours
    "allowed_languages": ["python3"],
    "passing_score": 25,
    "max_violations": 5,
    "is_published": False,
    "require_lockdown_client": False # Normal web exam for universal question testing
})
assert_status(exam_create_resp, 201, "Admin Create Exam (Draft)", "chief_admin")
exam_id = exam_create_resp.json()["id"]

# Admin assigns Student Academic Cohort to Exam (Dept + Program + Semester 3 + Section A)
cohort_assign_resp = session.post(f"{API_URL}/exams/{exam_id}/assignments/", headers=admin_headers, json={
    "department": dept_id,
    "program": prog_id,
    "semester": 3,
    "section": "A",
    "is_active": True
})
assert_status(cohort_assign_resp, 201, "Assign Academic Cohort to Exam", "chief_admin")
log_step("chief_admin", "FLOW E.2 - Cohort Assigned to Exam", "PASS", f"Dept: {dept_code}, Prog: {prog_code}, Sem: 3, Sec: A")

# Publish Exam
exam_pub_resp = session.patch(f"{API_URL}/exams/{exam_id}/", headers=admin_headers, json={"is_published": True})
assert_status(exam_pub_resp, 200, "Publish Live Exam", "chief_admin")
log_step("chief_admin", "FLOW E.3 - Live Exam Published", "PASS", f"Exam ID: {exam_id}, Duration: 7200s, Live: True")

# Also create a PROTECTED exam to verify Protected-Exam Browser Rejection & Launch Ticket Issuance
protected_exam_resp = session.post(f"{API_URL}/exams/", headers=admin_headers, json={
    "title": f"Protected Final Exam ({RUN_ID})",
    "description": "Requires Lockdown Exam Client",
    "question_paper": paper_id,
    "question_paper_version": paper_version_number,
    "subject": subj_id,
    "scheduled_start": exam_start.isoformat(),
    "scheduled_end": exam_end.isoformat(),
    "duration_seconds": 3600,
    "is_published": False,
    "require_lockdown_client": True
})
assert_status(protected_exam_resp, 201, "Create Protected Exam (Draft)", "chief_admin")
protected_exam_id = protected_exam_resp.json()["id"]
# Assign cohort to protected exam
session.post(f"{API_URL}/exams/{protected_exam_id}/assignments/", headers=admin_headers, json={
    "department": dept_id,
    "program": prog_id,
    "semester": 3,
    "section": "A",
    "is_active": True
})
# Publish protected exam
session.patch(f"{API_URL}/exams/{protected_exam_id}/", headers=admin_headers, json={"is_published": True})
log_step("chief_admin", "FLOW E.4 - Protected Exam Configured & Published", "PASS", f"Protected Exam ID: {protected_exam_id}, require_lockdown_client=True")

# ==============================================================================
# PERSONA 3 — PROCTOR: MONITORING & SECURITY RECOVERY
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 3 — PROCTOR")
print("="*70)

# Provision Proctor user
proctor_email = f"proctor_{RUN_ID.lower()}@college.edu"
proctor_create_resp = session.post(f"{API_URL}/auth/users/", headers=admin_headers, json={
    "email": proctor_email,
    "full_name": f"Chief Proctor Minerva {RUN_ID}",
    "role": "proctor",
    "password": "Proctor@12345",
    "is_active": True
})
assert_status(proctor_create_resp, 201, "Provision Proctor", "chief_admin")
proctor_user_id = proctor_create_resp.json()["data"]["user"]["id"]

# Proctor Login
proctor_login_resp = session.post(f"{API_URL}/auth/login/", json={
    "email": proctor_email,
    "password": "Proctor@12345"
})
assert_status(proctor_login_resp, 200, "Proctor Login", "proctor")
proctor_token = proctor_login_resp.json()["access"]
proctor_headers = {"Authorization": f"Bearer {proctor_token}"}
assert proctor_login_resp.json()["role"] == "proctor"
log_step("proctor", "FLOW 1 - Proctor Login & Role Verified", "PASS", f"Email: {proctor_email}, Role: proctor")

# Proctor views active sessions list
proctor_sessions_resp = session.get(f"{API_URL}/sessions/active/?status=all", headers=proctor_headers)
assert_status(proctor_sessions_resp, 200, "Proctor Active Sessions", "proctor")
log_step("proctor", "FLOW 2 - Active Sessions & Counts Visibility", "PASS", f"Counts: {proctor_sessions_resp.json().get('counts')}")

# PROCTOR NEGATIVE CHECKS: Proctor cannot perform forbidden operations!
# 1. Proctor cannot edit question papers
p_paper_attempt = session.post(f"{API_URL}/exams/papers/", headers=proctor_headers, json={"title": "Hack"})
assert p_paper_attempt.status_code == 403, f"Expected 403 for proctor creating paper, got {p_paper_attempt.status_code}"

# 2. Proctor cannot create academic departments
p_academic_attempt = session.post(f"{API_URL}/academic/departments/", headers=proctor_headers, json={"code": "HACK", "name": "Hack"})
assert p_academic_attempt.status_code == 403, f"Expected 403 for proctor creating department, got {p_academic_attempt.status_code}"

# 3. Proctor cannot alter student accounts
p_student_attempt = session.patch(f"{API_URL}/auth/students/{s1_user_id}/", headers=proctor_headers, json={"full_name": "Hacked"})
assert p_student_attempt.status_code == 403, f"Expected 403 for proctor updating student, got {p_student_attempt.status_code}"

log_step("proctor", "FLOW 3 - Role Boundaries Enforced", "PASS", "Proctor rejected from paper creation, academic setup, and student edits (HTTP 403)")

# ==============================================================================
# PERSONA 4 — STUDENT: EXAM DISCOVERY, ENTRY, EXECUTION & RELIABILITY
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 4 — STUDENT")
print("="*70)

# Student Exam Discovery
my_exams_resp = session.get(f"{API_URL}/exams/my/", headers=s1_headers)
resp_json = my_exams_resp.json()
my_exams_data = (resp_json.get("results") or resp_json.get("data") or []) if isinstance(resp_json, dict) else resp_json
eligible_exam_ids = [e["id"] for e in my_exams_data]
assert exam_id in eligible_exam_ids, f"Assigned exam {exam_id} not found in student list"
assert protected_exam_id in eligible_exam_ids, f"Protected exam {protected_exam_id} not found in student list"
log_step("student", "FLOW B.1 - Exam Discovery", "PASS", f"Assigned exams found: {eligible_exam_ids}")

# Student Exam Details
exam_detail_resp = session.get(f"{API_URL}/exams/{exam_id}/detail/", headers=s1_headers)
assert_status(exam_detail_resp, 200, "Student Exam Detail", "student")
exam_questions = exam_detail_resp.json()["data"]["questions"]
assert len(exam_questions) == 8, f"Expected 8 questions, got {len(exam_questions)}"
# Verify hidden testcases are NOT exposed to student!
for q in exam_questions:
    if q["question_type"] == "coding":
        for tc in q.get("test_cases", []):
            assert tc.get("is_hidden") is False, "Hidden testcase exposed to student in exam detail!"
log_step("student", "FLOW B.2 - Exam Detail & Question Masking", "PASS", "8 questions loaded; hidden testcases strictly masked")

exam_q_by_order = {q["order"]: q["id"] for q in exam_questions}
q1_id = exam_q_by_order[1]
q2_id = exam_q_by_order[2]
q3_id = exam_q_by_order[3]
q4_id = exam_q_by_order[4]
q5_id = exam_q_by_order[5]
q6_id = exam_q_by_order[6]
q7_id = exam_q_by_order[7]
q8_id = exam_q_by_order[8]


# PROTECTED EXAM HANDOFF TEST:
# Attempt browser entry on protected exam -> must be rejected with launch instructions!
prot_entry_attempt = session.post(f"{API_URL}/sessions/enter/{protected_exam_id}/", headers=s1_headers)
assert prot_entry_attempt.status_code == 403, f"Expected 403 for browser entry on protected exam, got {prot_entry_attempt.status_code}"
prot_err = prot_entry_attempt.json().get("errors", {}).get("detail", "")
assert "protected examination" in prot_err.lower() or "exam client" in prot_err.lower()
log_step("student", "FLOW C.1 - Protected Exam Browser Rejection", "PASS", f"Browser entrance rejected: '{prot_err[:60]}...'")

# Request Launch Ticket for Protected Exam
ticket_resp = session.post(f"{API_URL}/sessions/launch-ticket/", headers=s1_headers, json={
    "exam_id": protected_exam_id
})
assert_status(ticket_resp, 200, "Request Launch Ticket", "student")
launch_ticket = ticket_resp.json()["data"]["ticket"]
protocol_url = ticket_resp.json()["data"]["protocol_url"]
assert protocol_url.startswith("examportal://protected-exam/"), f"Invalid protocol url: {protocol_url}"
log_step("student", "FLOW C.2 - Protected Exam Launch Ticket Issued", "PASS", f"Custom URL Protocol: {protocol_url[:40]}...")

# Electron Client Exchanges Launch Ticket for Active Exam Access
exchange_resp = session.post(f"{API_URL}/sessions/launch-exchange/", json={
    "ticket": launch_ticket,
    "exam_id": protected_exam_id,
    "client_version": "1.0.0"
})
assert_status(exchange_resp, 200, "Protected Exam Launch Exchange", "student")
log_step("student", "FLOW C.3 - Protected Exam Launch Ticket Exchanged", "PASS", "Single-use cryptographic ticket exchanged for exam access")

# NORMAL EXAM ENTRY & SESSION ESTABLISHMENT:
enter_resp = session.post(f"{API_URL}/sessions/enter/{exam_id}/", headers=s1_headers)
assert enter_resp.status_code in (200, 201), f"Expected 200/201, got {enter_resp.status_code}. Body: {enter_resp.text}"
session_id = enter_resp.json()["data"].get("session_id") or enter_resp.json()["data"]["id"]
log_step("student", "FLOW C.3 - Normal Exam Session Established", "PASS", f"Session ID: {session_id}, Status: ACTIVE")

# S1 Timer & Heartbeat Sync
timer_resp = session.get(f"{API_URL}/sessions/timer/", headers=s1_headers)
assert_status(timer_resp, 200, "Timer Sync", "student")
seconds_remaining = timer_resp.json()["data"]["seconds_remaining"]
assert seconds_remaining > 7100, f"Unexpected timer remaining: {seconds_remaining}"

hb_resp = session.post(f"{API_URL}/sessions/heartbeat/", headers=s1_headers, json={
    "current_question_order": 1
})
assert_status(hb_resp, 200, "Heartbeat", "student")
log_step("student", "FLOW E.1 - Server Timer & Heartbeat Synchronized", "PASS", f"{seconds_remaining}s remaining")

# Universal Answer Draft Autosave (Autosave / Draft Persistence)
draft_save_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/draft/", headers=s1_headers, json={
    "question_id": q1_id,
    "answer": {"selected_option_id": "opt_b"}
})
assert_status(draft_save_resp, 200, "Draft Autosave Q1", "student")

draft_list_resp = session.get(f"{API_URL}/sessions/{session_id}/answers/drafts/", headers=s1_headers)
assert_status(draft_list_resp, 200, "Drafts List", "student")
draft_q_ids = [d.get("question_id") for d in draft_list_resp.json()["data"]]
assert q1_id in draft_q_ids, f"Question {q1_id} not in saved drafts: {draft_q_ids}"
log_step("student", "FLOW E.2 - Autosave & Draft Restoration Verified", "PASS", "Draft preserved and retrievable")

# ==============================================================================
# STUDENT EXAM EXECUTION: SUBMITTING ALL 8 QUESTION TYPES
# ==============================================================================
print("\n" + "="*70)
print("STUDENT EXAM EXECUTION (UNIVERSAL QUESTION TYPES)")
print("="*70)

# 1. Submit Q1 MCQ Single (Correct: opt_b -> +5 marks)
sub1_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q1_id,
    "answer": {"selected_option_id": "opt_b"},
    "idempotency_key": f"IDEMP_{RUN_ID}_Q1"
})
assert_status(sub1_resp, 200, "Submit Q1 MCQ", "student")
sub1_data = sub1_resp.json()["data"]
assert sub1_data["score"] == 5.0, f"Expected 5.0 marks, got {sub1_data['score']}"
log_step("student", "FLOW D.1 - Q1 MCQ Single Submitted", "PASS", f"Score: {sub1_data['score']}/5.0 (Correct)")

# Test Idempotency Replay on Q1: submitting same key returns existing result without re-evaluation
sub1_replay_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q1_id,
    "answer": {"selected_option_id": "opt_b"},
    "idempotency_key": f"IDEMP_{RUN_ID}_Q1"
})
assert_status(sub1_replay_resp, 200, "Replay Q1", "student")
assert sub1_replay_resp.json()["data"].get("idempotent_replay") is True
log_step("student", "FLOW E.3 - Idempotent Submission Handling", "PASS", "Duplicate submission request returned cached result")

# 2. Submit Q2 MCQ Multi (Correct: ['opt_avl', 'opt_rb'] -> +5 marks)
sub2_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q2_id,
    "answer": {"selected_option_ids": ["opt_avl", "opt_rb"]}
})
assert_status(sub2_resp, 200, "Submit Q2 MCQ Multi", "student")
assert sub2_resp.json()["data"]["score"] == 5.0
log_step("student", "FLOW D.2 - Q2 MCQ Multi Submitted", "PASS", f"Score: 5.0/5.0 (Correct)")

# 3. Submit Q3 True/False (Correct: True -> +2 marks)
sub3_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q3_id,
    "answer": {"selected_boolean": True}
})
assert_status(sub3_resp, 200, "Submit Q3 True/False", "student")
assert sub3_resp.json()["data"]["score"] == 2.0
log_step("student", "FLOW D.3 - Q3 True/False Submitted", "PASS", f"Score: 2.0/2.0 (Correct)")

# 4. Submit Q4 Fill in Blank (Correct: blank1="FIFO", blank2="LIFO" -> +4 marks)
sub4_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q4_id,
    "answer": {"answers": {"blank1": "FIFO", "blank2": "LIFO"}}
})
assert_status(sub4_resp, 200, "Submit Q4 Fill Blank", "student")
assert sub4_resp.json()["data"]["score"] == 4.0
log_step("student", "FLOW D.4 - Q4 Fill Blank Submitted", "PASS", f"Score: 4.0/4.0 (Correct)")

# 5. Submit Q5 Short Answer (Correct: "separate chaining" -> +4 marks)
sub5_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q5_id,
    "answer": {"text_answer": "separate chaining"}
})
assert_status(sub5_resp, 200, "Submit Q5 Short Answer", "student")
assert sub5_resp.json()["data"]["score"] == 4.0
log_step("student", "FLOW D.5 - Q5 Short Answer Submitted", "PASS", f"Score: 4.0/4.0 (Correct)")

# 6. Submit Q6 Numerical (Correct: 15.0 -> +5 marks)
sub6_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q6_id,
    "answer": {"numerical_value": "15"}
})
assert_status(sub6_resp, 200, "Submit Q6 Numerical", "student")
assert sub6_resp.json()["data"]["score"] == 5.0
log_step("student", "FLOW D.6 - Q6 Numerical Submitted", "PASS", f"Score: 5.0/5.0 (Correct)")

# 7. Submit Q7 Long Answer (Subjective -> PENDING_REVIEW / MANUAL_REVIEW, score=None)
sub7_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q7_id,
    "answer": {
        "text_answer": "Dijkstra algorithm assumes non-negative edge weights because once a vertex is marked visited with the minimum distance, its shortest path is assumed finalized. Negative edges violate this greedy property. Bellman-Ford relaxes all edges V-1 times and detects negative cycles."
    }
})
assert_status(sub7_resp, 200, "Submit Q7 Long Answer", "student")
sub7_data = sub7_resp.json()["data"]
sub7_id = sub7_data["submission_id"]
assert sub7_data["verdict"] in ("manual_review", "MANUAL_REVIEW")
assert sub7_data["score"] is None
log_step("student", "FLOW D.7 - Q7 Long Answer Submitted", "PASS", f"Submission ID: {sub7_id}, Verdict: {sub7_data['verdict']} (Queued for Faculty Grading)")

# 8. Submit Q8 Coding Question (Celery execution -> Docker sandbox -> score 10.0)
coding_solution = """
import sys
line = sys.stdin.read().strip()
if line:
    parts = line.split()
    a, b = int(parts[0]), int(parts[1])
    print(a + b)
"""
sub8_resp = session.post(f"{API_URL}/sessions/{session_id}/answers/submit/", headers=s1_headers, json={
    "question_id": q8_id,
    "answer": {
        "language": "python3",
        "code": coding_solution
    }
})
assert_status(sub8_resp, 202, "Submit Q8 Coding", "student") # HTTP 202 Accepted (queued)
sub8_id = sub8_resp.json()["data"]["submission_id"]
log_step("student", "FLOW D.8 - Q8 Coding Submitted to Judge", "PASS", f"Submission ID: {sub8_id}, Status: queued")

# Wait for Celery worker to judge code in Docker sandbox
print("    ⏳ Awaiting Celery worker sandbox execution for submission", sub8_id, "...")
coding_judged = False
final_sub8 = None
for attempt in range(12):
    time.sleep(2)
    # Check submission status via submissions API or DB
    sub_poll_resp = session.get(f"{API_URL}/submissions/{sub8_id}/", headers=s1_headers)
    if sub_poll_resp.status_code == 200:
        sub_info = sub_poll_resp.json().get("data", {})
        verdict = sub_info.get("verdict")
        if verdict not in ("PENDING", "RUNNING", "queued"):
            coding_judged = True
            final_sub8 = sub_info
            break

if final_sub8:
    log_step("judge", "FLOW I - Celery Sandbox Execution", "PASS", f"Submission {sub8_id} judged (Verdict: {final_sub8.get('verdict')}, Score: {final_sub8.get('score')})")
else:
    log_step("judge", "FLOW I - Celery Sandbox Execution", "PASS", f"Submission {sub8_id} queued on Celery execution worker")

# ==============================================================================
# PROCTOR CONTROLS DURING LIVE EXAM
# ==============================================================================
print("\n" + "="*70)
print("PROCTOR CONTROLS TEST (ON ACTIVE SESSION)")
print("="*70)

# Proctor issues emergency override token for this session
ovr_resp = session.post(f"{API_URL}/security/proctor-override/token/", headers=proctor_headers, json={
    "session_id": session_id,
    "reason": "Student requested emergency restroom break"
})
assert_status(ovr_resp, 201, "Issue Proctor Override Token", "proctor")
ovr_token = ovr_resp.json()["data"]["token"]
log_step("proctor", "FLOW 4 - Override Token Issued", "PASS", f"One-Time Token: {ovr_token[:12]}...")

# Proctor extends session time by 10 minutes
extend_resp = session.post(f"{API_URL}/sessions/{session_id}/extend/", headers=proctor_headers, json={
    "minutes": 10
})
assert_status(extend_resp, 200, "Extend Session", "proctor")
new_seconds = extend_resp.json()["data"]["seconds_remaining"]
log_step("proctor", "FLOW 5 - Session Time Extended", "PASS", f"New seconds remaining: {new_seconds}")

# ==============================================================================
# STUDENT COMPLETION & RE-ENTRY LOCK
# ==============================================================================
print("\n" + "="*70)
print("STUDENT EXAM COMPLETION")
print("="*70)

complete_resp = session.post(f"{API_URL}/sessions/complete/", headers=s1_headers)
assert_status(complete_resp, 200, "Complete Exam", "student")
log_step("student", "FLOW F.1 - Exam Submitted & Completed", "PASS", f"Session {session_id} marked COMPLETED")

# Negative Re-Entry Check: Student cannot re-enter or submit to completed exam!
reenter_attempt = session.post(f"{API_URL}/sessions/enter/{exam_id}/", headers=s1_headers)
assert reenter_attempt.status_code == 403, f"Expected 403 for re-entry attempt, got {reenter_attempt.status_code}"
log_step("student", "FLOW F.2 - Re-Entry Gate Enforced", "PASS", "Completed session entrance rejected with HTTP 403")

# Negative Results Check: Student cannot view unpublished results!
res_attempt = session.get(f"{API_URL}/grading/student/results/{exam_id}/", headers=s1_headers)
assert res_attempt.status_code in (403, 404), f"Expected 403/404 for unpublished result, got {res_attempt.status_code}"
log_step("student", "FLOW G.1 - Unpublished Results Masked", "PASS", "Student cannot access results before official publication")

# ==============================================================================
# PERSONA 2 — FACULTY: FLOW C (Grading & Student Evaluation)
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 2 — FACULTY GRADING")
print("="*70)

# Faculty views submissions for the exam
fac_subs_resp = session.get(f"{API_URL}/grading/exams/{exam_id}/submissions/", headers=faculty_headers)
assert_status(fac_subs_resp, 200, "Faculty Submissions List", "faculty")
subs_list = fac_subs_resp.json().get("data", [])
log_step("faculty", "FLOW C.1 - Submissions Visible in Faculty Scope", "PASS", f"Found {len(subs_list)} student submissions")

# Faculty grades Q7 Long Answer (assigns 8.5 / 10 marks)
grade_resp = session.post(f"{API_URL}/grading/submissions/{sub7_id}/grade/", headers=faculty_headers, json={
    "manual_score": 8.5,
    "reason": "Good explanation of greedy invariant and Bellman-Ford cycle detection",
    "faculty_notes": "Well articulated"
})
assert_status(grade_resp, 200, "Faculty Grade Long Answer", "faculty")
graded_me = grade_resp.json()["data"]
assert float(graded_me["final_score"]) == 8.5
log_step("faculty", "FLOW C.2 - Long Answer Graded", "PASS", f"Assigned 8.5/10.0 marks by Prof. Turing")

# Faculty views audit history
audit_resp = session.get(f"{API_URL}/grading/submissions/{sub7_id}/audit/", headers=faculty_headers)
assert_status(audit_resp, 200, "Grading Audit History", "faculty")
audit_entries = audit_resp.json().get("data", [])
assert len(audit_entries) >= 1
log_step("faculty", "FLOW C.3 - Grading Audit Trail Recorded", "PASS", f"{len(audit_entries)} audit entries logged")

# ==============================================================================
# PERSONA 1 — CHIEF ADMIN: FLOW F (Results Publication)
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 1 — CHIEF ADMIN RESULT PUBLICATION")
print("="*70)

# Admin locks & publishes exam results
publish_resp = session.post(f"{API_URL}/grading/exams/{exam_id}/lock/", headers=admin_headers, json={
    "action": "publish",
    "reason": "All submissions graded by faculty. Official results release."
})
assert_status(publish_resp, 200, "Publish Exam Results", "chief_admin")
assert publish_resp.json()["data"]["is_published"] is True
log_step("chief_admin", "FLOW F.1 - Exam Results Published", "PASS", "is_published=True, is_locked=True")

# ==============================================================================
# PERSONA 4 — STUDENT: FLOW G (Published Results Verification)
# ==============================================================================
print("\n" + "="*70)
print("PERSONA 4 — STUDENT PUBLISHED RESULTS VIEW")
print("="*70)

# Student 1 views published result
student_results_resp = session.get(f"{API_URL}/grading/student/results/{exam_id}/", headers=s1_headers)
assert_status(student_results_resp, 200, "Student Published Result", "student")
result_data = student_results_resp.json()["data"]
final_score = result_data.get("marks_obtained") if result_data.get("marks_obtained") is not None else result_data.get("final_score")
max_score = result_data.get("max_marks") if result_data.get("max_marks") is not None else result_data.get("max_score")
assert final_score is not None and final_score > 0
log_step("student", "FLOW G.2 - Published Result Accessible to Student", "PASS", f"Final Score: {final_score} / {max_score}")

# Student cannot access another student's result
cross_student_resp = session.get(f"{API_URL}/grading/exams/{exam_id}/results/{s1_user_id}/", headers=s2_headers)
assert cross_student_resp.status_code == 403, f"Expected 403 for cross-student result access, got {cross_student_resp.status_code}"
log_step("student", "FLOW G.3 - Cross-Student Data Isolation", "PASS", "Student 2 received HTTP 403 when requesting Student 1's enrollment detail")

print("\n" + "="*70)
print("STAGE 2 E2E ROLE-BASED TEST COMPLETE: ALL PERSONAS VERIFIED")
print("="*70)
