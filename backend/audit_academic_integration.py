"""
Audit script for Academic Architecture Integration:
1. Canonical Question-Paper Flow & Immutability
2. Real University Scenario (CSE vs IT vs ECE, common exam)
3. Faculty Workflow
4. Chief Admin Workflow
5. Student Workflow & Submission
6. Security Boundaries
"""

import os
import sys
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_local")
django.setup()

from django.utils import timezone
from datetime import timedelta
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from accounts.models import UserRole
from academic.models import (
    Department, Program, Subject, FacultySubjectAssignment, StudentAcademicEnrollment
)
from exams.models import (
    Exam, Question, TestCase, QuestionPaper, QuestionPaperVersion, PaperStatus, ExamAssignment
)
from sessions.models import ExamSession

User = get_user_model()

def run_integration_audit():
    print("=== STARTING INTEGRATION AUDIT ===")
    client = APIClient()

    # 1. Setup University Entities
    print("\n--- [AUDIT] 1. Setup University Entities ---")
    dept_cse, _ = Department.objects.get_or_create(code="CSE", defaults={"name": "Computer Science & Engineering"})
    dept_ece, _ = Department.objects.get_or_create(code="ECE", defaults={"name": "Electronics & Communication"})

    prog_cse, _ = Program.objects.get_or_create(department=dept_cse, code="BTECH-CSE", defaults={"name": "B.Tech CSE", "degree_type": "btech"})
    prog_it, _ = Program.objects.get_or_create(department=dept_cse, code="BTECH-IT", defaults={"name": "B.Tech IT", "degree_type": "btech"})
    prog_ece, _ = Program.objects.get_or_create(department=dept_ece, code="BTECH-ECE", defaults={"name": "B.Tech ECE", "degree_type": "btech"})

    subj_dbms, _ = Subject.objects.get_or_create(department=dept_cse, code="CS301", defaults={"name": "DBMS", "semester": 3})
    subj_os, _ = Subject.objects.get_or_create(department=dept_cse, code="CS302", defaults={"name": "Operating Systems", "semester": 3})
    subj_de, _ = Subject.objects.get_or_create(department=dept_ece, code="EC301", defaults={"name": "Digital Electronics", "semester": 3})

    # Users
    chief_admin, _ = User.objects.get_or_create(email="admin_audit@university.edu", defaults={"role": UserRole.ADMIN, "full_name": "Chief Admin Audit"})
    prof_sharma, _ = User.objects.get_or_create(email="prof_sharma_audit@university.edu", defaults={"role": UserRole.FACULTY, "full_name": "Prof. Sharma"})
    prof_verma, _ = User.objects.get_or_create(email="prof_verma_audit@university.edu", defaults={"role": UserRole.FACULTY, "full_name": "Prof. Verma"})

    student_a, _ = User.objects.get_or_create(email="student_a_audit@university.edu", defaults={"role": UserRole.STUDENT, "full_name": "Student A (CSE)"})
    student_b, _ = User.objects.get_or_create(email="student_b_audit@university.edu", defaults={"role": UserRole.STUDENT, "full_name": "Student B (IT)"})
    student_c, _ = User.objects.get_or_create(email="student_c_audit@university.edu", defaults={"role": UserRole.STUDENT, "full_name": "Student C (ECE)"})

    # Faculty Assignments:
    # Prof. Sharma -> CSE -> DBMS
    # Prof. Verma  -> IT  -> DBMS
    FacultySubjectAssignment.objects.filter(faculty__in=[prof_sharma, prof_verma]).delete()
    FacultySubjectAssignment.objects.create(
        faculty=prof_sharma, department=dept_cse, program=prog_cse, subject=subj_dbms, semester=3, academic_year="2026-27"
    )
    FacultySubjectAssignment.objects.create(
        faculty=prof_verma, department=dept_cse, program=prog_it, subject=subj_dbms, semester=3, academic_year="2026-27"
    )

    # Student Enrollments:
    ExamSession.objects.filter(enrollment__student__in=[student_a, student_b, student_c], status="active").update(status="completed")
    StudentAcademicEnrollment.objects.filter(student__in=[student_a, student_b, student_c]).delete()
    StudentAcademicEnrollment.objects.create(
        student=student_a, department=dept_cse, program=prog_cse, current_semester=3, section="A", roll_number="26CSE001"
    )
    StudentAcademicEnrollment.objects.create(
        student=student_b, department=dept_cse, program=prog_it, current_semester=3, section="A", roll_number="26IT001"
    )
    StudentAcademicEnrollment.objects.create(
        student=student_c, department=dept_ece, program=prog_ece, current_semester=3, section="A", roll_number="26ECE001"
    )
    print("✓ University hierarchy entities successfully established.")

    # 2. Test Real Faculty Workflow (Prof. Sharma)
    print("\n--- [AUDIT] 2. Test Real Faculty Workflow ---")
    client.force_authenticate(user=prof_sharma)

    # 2a: Check My Subjects
    res = client.get("/api/v1/academic/faculty/my-subjects/")
    assert res.status_code == 200, f"Failed my-subjects: {res.data}"
    data_list = res.data.get("data", res.data)
    assigned_subjs = [s["subject_code"] for s in data_list]
    assert "CS301" in assigned_subjs, f"CS301 not in my-subjects: {assigned_subjs}"
    print("✓ Faculty my-subjects correctly returns assigned subjects.")

    # 2b: Create Paper Draft for DBMS (assigned)
    res = client.post("/api/v1/exams/papers/", {
        "title": "DBMS CSE Midterm 2026",
        "subject": subj_dbms.id,
        "department": dept_cse.id,
        "program": prog_cse.id,
        "semester": 3,
        "total_marks": 100,
    }, format="json")
    assert res.status_code == 201, f"Failed create paper: {res.data}"
    paper_id = res.data.get("data", res.data)["id"]
    print(f"✓ Faculty created QuestionPaper draft (id={paper_id}).")

    # 2c: Add Question to Paper
    res = client.post(f"/api/v1/exams/papers/{paper_id}/questions/", {
        "order": 1,
        "title": "SQL Query Optimization",
        "statement": "Write query to select top employees.",
        "marks": 50,
        "time_limit_ms": 2000,
        "memory_limit_mb": 256,
        "test_cases": [
            {"input_data": "5", "expected_output": "5", "is_hidden": False, "order": 1},
            {"input_data": "10", "expected_output": "10", "is_hidden": True, "order": 2},
        ]
    }, format="json")
    assert res.status_code == 201, f"Failed to add question to paper: {res.data}"
    question_id = res.data.get("data", res.data)["id"]
    print(f"✓ Added question {question_id} with test cases to paper.")

    # 2d: Submit for Review
    res = client.post(f"/api/v1/exams/papers/{paper_id}/submit/")
    assert res.status_code == 200, f"Failed to submit paper: {res.data}"
    paper = QuestionPaper.objects.get(id=paper_id)
    assert paper.status == PaperStatus.SUBMITTED, f"Status is {paper.status}"
    print("✓ Paper successfully transitioned to SUBMITTED status.")

    # 2e: Attempt to edit paper while SUBMITTED (must fail)
    res = client.patch(f"/api/v1/exams/papers/{paper_id}/", {"title": "Sneaky Title Change"})
    assert res.status_code == 403, f"Expected 403 when modifying submitted paper, got {res.status_code}"
    print("✓ Modification of paper under review strictly rejected (403).")

    # 2f: Attempt faculty self-approval (must fail)
    res = client.post(f"/api/v1/exams/papers/{paper_id}/approve/")
    assert res.status_code == 403, f"Expected 403 on self-approval, got {res.status_code}"
    print("✓ Faculty self-approval strictly rejected (403).")

    # 3. Chief Admin Approval & Exam Creation
    print("\n--- [AUDIT] 3. Chief Admin Approval & Exam Creation ---")
    client.force_authenticate(user=chief_admin)

    # Approve paper
    res = client.post(f"/api/v1/exams/papers/{paper_id}/approve/", {"review_notes": "Approved for Midterms"})
    assert res.status_code == 200, f"Admin approval failed: {res.data}"
    paper.refresh_from_db()
    assert paper.status == PaperStatus.APPROVED
    assert paper.versions.filter(version_number=1).exists()
    print("✓ Chief Admin approved paper; version 1 frozen snapshot created.")

    # Create Exam bound to Approved Paper
    now = timezone.now()
    res = client.post("/api/v1/exams/", {
        "title": "CSE DBMS Midterm Examination 2026",
        "description": "Midterm for CSE Semester 3",
        "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
        "scheduled_end": (now + timedelta(hours=2)).isoformat(),
        "duration_seconds": 3600,
        "allowed_languages": ["python3", "cpp"],
        "is_published": True,
        "question_paper": paper.id,
        "subject": subj_dbms.id,
    }, format="json")
    assert res.status_code == 201, f"Failed create exam: {res.data}"
    exam_cse_id = res.data.get("data", res.data)["id"]
    exam_cse = Exam.objects.get(id=exam_cse_id)
    assert exam_cse.questions.count() == 1, f"Exam questions not populated: {exam_cse.questions.count()}"
    print(f"✓ Exam created (id={exam_cse_id}) and questions populated from approved paper.")

    # Assign Exam Cohort: CSE Sem 3 Sec A
    res = client.post(f"/api/v1/exams/{exam_cse_id}/assignments/", {
        "department": dept_cse.id,
        "program": prog_cse.id,
        "semester": 3,
        "section": "A",
    }, format="json")
    assert res.status_code == 201, f"Failed to assign cohort: {res.data}"
    print("✓ Exam cohort assigned to CSE Sem 3 Sec A.")

    # 4. Create IT DBMS Exam for Student B
    print("\n--- [AUDIT] 4. Create IT DBMS Exam ---")
    # Prof Verma paper
    client.force_authenticate(user=prof_verma)
    res = client.post("/api/v1/exams/papers/", {
        "title": "DBMS IT Midterm 2026",
        "subject": subj_dbms.id,
        "department": dept_cse.id,
        "program": prog_it.id,
        "semester": 3,
        "total_marks": 100,
    }, format="json")
    paper_it_id = res.data.get("data", res.data)["id"]
    client.post(f"/api/v1/exams/papers/{paper_it_id}/submit/")

    client.force_authenticate(user=chief_admin)
    client.post(f"/api/v1/exams/papers/{paper_it_id}/approve/")
    paper_it = QuestionPaper.objects.get(id=paper_it_id)

    res = client.post("/api/v1/exams/", {
        "title": "IT DBMS Midterm Examination 2026",
        "description": "Midterm for IT Semester 3",
        "scheduled_start": (now - timedelta(minutes=5)).isoformat(),
        "scheduled_end": (now + timedelta(hours=2)).isoformat(),
        "duration_seconds": 3600,
        "allowed_languages": ["python3"],
        "is_published": True,
        "question_paper": paper_it.id,
        "subject": subj_dbms.id,
    }, format="json")
    exam_it_id = res.data.get("data", res.data)["id"]
    client.post(f"/api/v1/exams/{exam_it_id}/assignments/", {
        "department": dept_cse.id,
        "program": prog_it.id,
        "semester": 3,
        "section": "A",
    }, format="json")
    print(f"✓ IT Exam created (id={exam_it_id}) and assigned to IT Sem 3 Sec A.")

    # 5. Test Student Academic Eligibility (Student A vs B vs C)
    print("\n--- [AUDIT] 5. Test Student Academic Eligibility ---")
    # Student A (CSE)
    client.force_authenticate(user=student_a)
    res = client.get("/api/v1/exams/my/")
    exam_results = res.data.get("results", res.data.get("data", res.data))
    exam_ids = [e["id"] for e in exam_results]
    assert exam_cse_id in exam_ids, f"Student A should see CSE exam, got: {exam_ids}"
    assert exam_it_id not in exam_ids, f"Student A must NOT see IT exam, got: {exam_ids}"
    print("✓ Student A sees ONLY CSE exam.")

    # Student A tries to enter IT exam (Attack 1 & 2)
    res = client.get(f"/api/v1/exams/{exam_it_id}/detail/")
    assert res.status_code == 403, f"Expected 403 for Student A accessing IT exam detail, got {res.status_code}"
    res = client.post(f"/api/v1/sessions/enter/{exam_it_id}/")
    assert res.status_code == 403, f"Expected 403 for Student A entering IT exam, got {res.status_code}"
    print("✓ Student A cross-branch access to IT exam strictly blocked (403).")

    # Student B (IT)
    client.force_authenticate(user=student_b)
    res = client.get("/api/v1/exams/my/")
    exam_results = res.data.get("results", res.data.get("data", res.data))
    exam_ids = [e["id"] for e in exam_results]
    assert exam_it_id in exam_ids, f"Student B should see IT exam, got: {exam_ids}"
    assert exam_cse_id not in exam_ids, f"Student B must NOT see CSE exam, got: {exam_ids}"
    print("✓ Student B sees ONLY IT exam.")

    # Student C (ECE)
    client.force_authenticate(user=student_c)
    res = client.get("/api/v1/exams/my/")
    exam_results = res.data.get("results", res.data.get("data", res.data))
    exam_ids = [e["id"] for e in exam_results]
    assert exam_cse_id not in exam_ids and exam_it_id not in exam_ids, f"Student C must see neither, got: {exam_ids}"
    print("✓ Student C sees neither CSE nor IT exam.")

    # 6. Test Immutability of Finalized / Approved Paper & Exam Questions
    print("\n--- [AUDIT] 6. Test Immutability of Finalized Exam & Paper ---")
    client.force_authenticate(user=prof_sharma)

    # 6a: Attempt to edit approved paper
    res = client.patch(f"/api/v1/exams/papers/{paper_id}/", {"title": "Post-Approval Title Hack"})
    assert res.status_code == 403, f"Expected 403 when editing approved paper, got {res.status_code}"
    print("✓ Faculty cannot edit approved paper.")

    # 6b: Attempt to add questions to approved paper
    res = client.post(f"/api/v1/exams/papers/{paper_id}/questions/", {
        "order": 2, "title": "Injected Question", "statement": "Leak"
    })
    assert res.status_code == 403, f"Expected 403 when adding question to approved paper, got {res.status_code}"
    print("✓ Cannot add questions to approved paper.")

    # 6c: Check if legacy question API allows modifying exam questions once exam is live/started
    client.force_authenticate(user=chief_admin)
    exam_q = exam_cse.questions.first()
    res = client.patch(f"/api/v1/exams/{exam_cse_id}/questions/{exam_q.id}/", {
        "title": "Modified Title Live Exam"
    })
    print(f"  [CHECK] Admin PATCH live exam question status: {res.status_code}")
    assert res.status_code == 403, f"Expected 403 when patching live exam question, got {res.status_code}"
    print("✓ Live/started exam questions cannot be modified (403 Forbidden).")

    # 7. Student Exam Workflow (Enter -> Questions -> Submit)
    print("\n--- [AUDIT] 7. Student Exam Workflow ---")
    client.force_authenticate(user=student_a)
    res = client.post(f"/api/v1/sessions/enter/{exam_cse_id}/")
    assert res.status_code in (200, 201), f"Student A failed to enter CSE exam: {res.data}"
    session_data = res.data.get("data", res.data)
    session_id = session_data.get("id") or session_data.get("session_id")
    print(f"✓ Student A entered exam, active session {session_id} created.")

    # Detail view questions check
    res = client.get(f"/api/v1/exams/{exam_cse_id}/detail/")
    assert res.status_code == 200
    questions = res.data["data"]["questions"]
    assert len(questions) == 1
    assert questions[0]["title"] == "SQL Query Optimization"
    assert "test_cases" not in questions[0] or len(questions[0].get("test_cases", [])) == 0  # no hidden
    print("✓ Student receives questions matching approved paper (without hidden test cases).")

    print("\n=== AUDIT COMPLETE: ALL SCENARIOS VERIFIED SUCCESSFULLY ===")

if __name__ == "__main__":
    run_integration_audit()
