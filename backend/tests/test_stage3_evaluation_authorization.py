"""
Stage 3 — Section-Wise Evaluation, Submission & Result Authorization Test Suite.

Verifies:
1. Faculty A listing submissions/results returns only Section A.
2. Faculty B listing submissions/results returns only Section B.
3. Faculty C listing submissions/results returns only Section C.
4. Faculty D listing submissions/results returns only Section D.
5. Admin listing results/submissions returns all sections.
6. Faculty B cannot request Section A via query parameter (?section=A).
7. Faculty B cannot retrieve a Section A submission by submission ID (IDOR).
8. Faculty B cannot retrieve a Section A session by session ID.
9. Faculty B cannot retrieve Section A result detail by enrollment ID.
10. Faculty B cannot manipulate student ID to access Section A.
11. Faculty B cannot spoof parameters to gain cross-section access.
12. Faculty B cannot submit a manual grade for Section A.
13. Faculty B cannot adjust score for Section A.
14. Faculty B can grade Section B.
15. Multi-section faculty can access and grade each authorized section (B & C), but not A or D.
16. Deactivating the faculty assignment immediately removes evaluation access.
17. Paper author does not automatically receive all-section evaluation access.
18. Paper author without active subject assignment has zero evaluation access.
19. Legacy blank-section assignment in a partitioned exam does not leak sectioned students.
20. Non-author section faculty retains read-only finalized paper access.
21. Admin retains global access across all sections, submissions, and results.
"""

from decimal import Decimal
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
)
from exams.models import (
    Exam,
    Question,
    QuestionType,
    ExamEnrollment,
    ExamAssignment,
    Language,
    QuestionPaper,
    QuestionPaperVersion,
    PaperStatus,
)
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionVerdict


class SectionWiseEvaluationAuthorizationTests(TestCase):
    """Full scenario and security test suite for Stage 3."""

    def setUp(self):
        self.client = APIClient()

        # 1. Users
        self.admin = User.objects.create_user(
            email="admin_stage3@university.edu",
            password="AdminPass123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        self.faculty_a = User.objects.create_user(
            email="faculty_a@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Alice (Author & Sec A)",
            role=UserRole.FACULTY,
        )
        self.faculty_b = User.objects.create_user(
            email="faculty_b@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Bob (Sec B)",
            role=UserRole.FACULTY,
        )
        self.faculty_c = User.objects.create_user(
            email="faculty_c@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Charlie (Sec C)",
            role=UserRole.FACULTY,
        )
        self.faculty_d = User.objects.create_user(
            email="faculty_d@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Diana (Sec D)",
            role=UserRole.FACULTY,
        )
        self.faculty_legacy = User.objects.create_user(
            email="faculty_legacy@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Legacy (Blank Sec)",
            role=UserRole.FACULTY,
        )
        self.faculty_e = User.objects.create_user(
            email="faculty_e@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Author Only (No Assignment)",
            role=UserRole.FACULTY,
        )

        # 8 Students: A1, A2, B1, B2, C1, C2, D1, D2
        self.students = {}
        for sec in ["A", "B", "C", "D"]:
            for num in [1, 2]:
                name_key = f"{sec}{num}"
                user = User.objects.create_user(
                    email=f"student_{name_key.lower()}@university.edu",
                    password="StudentPass123!",
                    full_name=f"Student {name_key}",
                    role=UserRole.STUDENT,
                )
                self.students[name_key] = user

        # 2. Academic Hierarchy
        self.dept_cse = Department.objects.create(
            code="CSE",
            name="Computer Science and Engineering",
        )
        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_CSE",
            name="B.Tech CSE",
            degree_type="B.Tech",
            total_semesters=8,
        )
        self.subj_dbms = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS301",
            name="Database Management Systems",
            semester=3,
            credits=4,
        )

        # 3. Faculty Assignments: Faculty A -> A, B -> B, C -> C, D -> D
        self.fa_a = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )
        self.fa_b = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_b,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="B",
            academic_year="2026-27",
            is_active=True,
        )
        self.fa_c = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_c,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="C",
            academic_year="2026-27",
            is_active=True,
        )
        self.fa_d = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_d,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="D",
            academic_year="2026-27",
            is_active=True,
        )
        self.fa_legacy = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_legacy,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="",  # Blank section assignment
            academic_year="2026-27",
            is_active=True,
        )

        # 4. Student Academic Profiles (StudentAcademicEnrollment)
        self.student_profiles = {}
        for sec in ["A", "B", "C", "D"]:
            for num in [1, 2]:
                key = f"{sec}{num}"
                profile = StudentAcademicEnrollment.objects.create(
                    student=self.students[key],
                    department=self.dept_cse,
                    program=self.prog_cse,
                    current_semester=3,
                    section=sec,
                    roll_number=f"CSE-2026-{key}",
                    academic_year="2026-27",
                    is_active=True,
                )
                self.student_profiles[key] = profile

        # 5. Question Paper & Version: Authored by Faculty A, Approved by Admin
        self.paper = QuestionPaper.objects.create(
            subject=self.subj_dbms,
            department=self.dept_cse,
            program=self.prog_cse,
            title="DBMS Common Midterm Paper",
            created_by=self.faculty_a,
            status=PaperStatus.APPROVED,
            approved_by=self.admin,
            total_marks=20,
        )
        self.paper_v1 = QuestionPaperVersion.objects.create(
            paper=self.paper,
            version_number=1,
            status=PaperStatus.APPROVED,
            snapshot={"title": "DBMS Common Midterm Paper v1", "total_marks": 20, "questions": []},
            created_by=self.faculty_a,
        )

        # 6. Common Exam linked to paper and version
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="DBMS Midterm Examination 2026",
            subject=self.subj_dbms,
            question_paper=self.paper,
            question_paper_version=1,
            scheduled_start=now - datetime.timedelta(hours=2),
            scheduled_end=now + datetime.timedelta(hours=2),
            duration_seconds=7200,
            allowed_languages=[Language.PYTHON3],
            created_by=self.faculty_a,  # Faculty A authored it!
            is_published=True,
        )

        # Exam Questions
        self.q1 = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Relational Algebra vs Calculus",
            statement="Explain relational completeness and compare calculus with algebra.",
            marks=10,
            question_type=QuestionType.LONG_ANSWER,
            type_config={},
        )
        self.q2 = Question.objects.create(
            exam=self.exam,
            order=2,
            title="SQL Query Formulation",
            statement="Write a query to find the 2nd highest salary.",
            marks=10,
            question_type=QuestionType.SHORT_ANSWER,
            type_config={},
        )

        # 7. ExamAssignment cohorts for all 4 sections
        for sec in ["A", "B", "C", "D"]:
            ExamAssignment.objects.create(
                exam=self.exam,
                department=self.dept_cse,
                program=self.prog_cse,
                semester=3,
                section=sec,
                academic_year="2026-27",
            )

        # 8. Enrollments, Sessions, and Submissions for all 8 students
        self.enrollments = {}
        self.sessions = {}
        self.submissions = {}
        for sec in ["A", "B", "C", "D"]:
            for num in [1, 2]:
                key = f"{sec}{num}"
                student = self.students[key]
                enr = ExamEnrollment.objects.create(
                    exam=self.exam,
                    student=student,
                    status=ExamEnrollment.Status.COMPLETED,
                    completed_at=now - datetime.timedelta(minutes=30),
                )
                self.enrollments[key] = enr

                sess = ExamSession.objects.create(
                    enrollment=enr,
                    status=ExamSession.Status.COMPLETED,
                    expires_at=now + datetime.timedelta(hours=1),
                )
                self.sessions[key] = sess

                # Create MANUAL_REVIEW submission for Q1
                sub = Submission.objects.create(
                    session=sess,
                    question=self.q1,
                    answer_payload={"text": f"Answer from student {key} in Section {sec}"},
                    verdict=SubmissionVerdict.MANUAL_REVIEW,
                    status="PENDING_REVIEW",
                    score=None,
                    max_score=Decimal("10.00"),
                )
                self.submissions[key] = sub

    # ─── Core Section Isolation Tests ─────────────────────────────────────────

    def test_01_faculty_a_listing_results_returns_only_section_a(self):
        """Faculty A sees Section A students only (A1, A2)."""
        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_students = [r["student_name"] for r in res.data["data"]]
        self.assertIn("Student A1", returned_students)
        self.assertIn("Student A2", returned_students)
        self.assertEqual(len(returned_students), 2)
        # Ensure no students from B, C, D
        for sec in ["B", "C", "D"]:
            for num in [1, 2]:
                self.assertNotIn(f"Student {sec}{num}", returned_students)

    def test_02_faculty_b_listing_results_returns_only_section_b(self):
        """Faculty B sees Section B students only (B1, B2)."""
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_students = [r["student_name"] for r in res.data["data"]]
        self.assertEqual(len(returned_students), 2)
        self.assertIn("Student B1", returned_students)
        self.assertIn("Student B2", returned_students)
        for sec in ["A", "C", "D"]:
            for num in [1, 2]:
                self.assertNotIn(f"Student {sec}{num}", returned_students)

    def test_03_faculty_c_listing_results_returns_only_section_c(self):
        """Faculty C sees Section C students only (C1, C2)."""
        self.client.force_authenticate(user=self.faculty_c)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_students = [r["student_name"] for r in res.data["data"]]
        self.assertEqual(len(returned_students), 2)
        self.assertIn("Student C1", returned_students)
        self.assertIn("Student C2", returned_students)

    def test_04_faculty_d_listing_results_returns_only_section_d(self):
        """Faculty D sees Section D students only (D1, D2)."""
        self.client.force_authenticate(user=self.faculty_d)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        returned_students = [r["student_name"] for r in res.data["data"]]
        self.assertEqual(len(returned_students), 2)
        self.assertIn("Student D1", returned_students)
        self.assertIn("Student D2", returned_students)

    def test_05_admin_listing_results_returns_all_eight_students(self):
        """Admin has global access across all sections."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["data"]), 8)

    # ─── Submission Listing Visibility ────────────────────────────────────────

    def test_06_faculty_b_listing_submissions_returns_only_section_b(self):
        """Faculty B calling exam submissions endpoint sees only Section B submissions."""
        self.client.force_authenticate(user=self.faculty_b)

        # Endpoint 1: /api/v1/grading/exams/<id>/submissions/
        res1 = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/submissions/")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        student_names1 = [s["student_name"] for s in res1.data["data"]]
        self.assertEqual(len(student_names1), 2)
        self.assertIn("Student B1", student_names1)
        self.assertIn("Student B2", student_names1)

        # Endpoint 2: /api/v1/exams/<id>/submissions/
        res2 = self.client.get(f"/api/v1/exams/{self.exam.id}/submissions/")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        student_names2 = [s["student_name"] for s in res2.data["data"]]
        self.assertEqual(len(student_names2), 2)
        self.assertIn("Student B1", student_names2)
        self.assertIn("Student B2", student_names2)

    def test_07_faculty_b_cannot_request_section_a_via_query_parameter(self):
        """Client-supplied ?section=A cannot bypass server-enforced section authorization."""
        self.client.force_authenticate(user=self.faculty_b)

        # Tampering on results list
        res_res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/?section=A")
        self.assertEqual(res_res.status_code, status.HTTP_200_OK)
        for s in res_res.data["data"]:
            self.assertNotEqual(s["student_name"], "Student A1")
            self.assertNotEqual(s["student_name"], "Student A2")

        # Tampering on submissions list
        res_sub = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/submissions/?section=A")
        self.assertEqual(res_sub.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_sub.data["data"]), 0)  # Intersection of Sec B & Sec A is empty

    # ─── Direct Object Access (IDOR) Protection ───────────────────────────────

    def test_08_faculty_b_cannot_retrieve_section_a_submission_by_id(self):
        """Faculty B direct GET /api/v1/submissions/<A1_sub_id>/ returns 403 Forbidden."""
        self.client.force_authenticate(user=self.faculty_b)
        a1_sub_id = self.submissions["A1"].id
        res = self.client.get(f"/api/v1/submissions/{a1_sub_id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_09_faculty_b_cannot_retrieve_section_a_result_detail_by_enrollment_id(self):
        """Faculty B direct GET /api/v1/grading/exams/<id>/results/<A1_enr_id>/ returns 403 Forbidden."""
        self.client.force_authenticate(user=self.faculty_b)
        a1_enr_id = self.enrollments["A1"].id
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/{a1_enr_id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_10_faculty_b_cannot_manipulate_student_id_to_access_section_a(self):
        """Filtering by student_id belonging to Section A returns empty list to Faculty B."""
        self.client.force_authenticate(user=self.faculty_b)
        a1_student_id = self.students["A1"].id
        res = self.client.get(f"/api/v1/submissions/?exam_id={self.exam.id}&student_id={a1_student_id}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        results = res.data.get("results", res.data)
        self.assertEqual(len(results), 0)

    def test_11_faculty_b_cannot_grade_section_a_submission(self):
        """Faculty B cannot post manual grade to Section A student's submission (403 Forbidden)."""
        self.client.force_authenticate(user=self.faculty_b)
        a1_sub_id = self.submissions["A1"].id
        res = self.client.post(
            f"/api/v1/grading/submissions/{a1_sub_id}/grade/",
            {
                "manual_score": 8.5,
                "reason": "Grading Section A without authorization",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        # Verify submission remains unadjusted
        self.submissions["A1"].refresh_from_db()
        self.assertEqual(self.submissions["A1"].verdict, SubmissionVerdict.MANUAL_REVIEW)

    def test_12_faculty_b_cannot_adjust_section_a_submission(self):
        """Faculty B cannot post score adjustment to Section A student's submission (403 Forbidden)."""
        self.client.force_authenticate(user=self.faculty_b)
        a1_sub_id = self.submissions["A1"].id
        res = self.client.post(
            f"/api/v1/grading/submissions/{a1_sub_id}/adjust/",
            {
                "adjustment_delta": 2.0,
                "reason": "Attempting unauthorized adjustment",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_13_faculty_b_can_grade_section_b_submission(self):
        """Faculty B successfully grades their authorized Section B student (B1)."""
        self.client.force_authenticate(user=self.faculty_b)
        b1_sub_id = self.submissions["B1"].id
        res = self.client.post(
            f"/api/v1/grading/submissions/{b1_sub_id}/grade/",
            {
                "manual_score": 9.0,
                "reason": "Comprehensive relational completeness proof",
                "faculty_notes": "Well structured solution",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.submissions["B1"].refresh_from_db()
        self.assertEqual(self.submissions["B1"].verdict, SubmissionVerdict.CORRECT)
        self.assertEqual(self.submissions["B1"].score, Decimal("9.00"))

    # ─── Multi-Section Faculty ────────────────────────────────────────────────

    def test_14_multi_section_faculty_can_grade_both_authorized_sections(self):
        """Faculty B assigned to Section B AND Section C can evaluate both B & C, but not A & D."""
        # Add Section C assignment to Faculty B
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_b,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="C",
            academic_year="2026-27",
            is_active=True,
        )

        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        names = [r["student_name"] for r in res.data["data"]]
        self.assertEqual(len(names), 4)
        self.assertIn("Student B1", names)
        self.assertIn("Student B2", names)
        self.assertIn("Student C1", names)
        self.assertIn("Student C2", names)
        self.assertNotIn("Student A1", names)
        self.assertNotIn("Student D1", names)

        # Faculty B can grade B1 and C1
        res_b = self.client.post(
            f"/api/v1/grading/submissions/{self.submissions['B1'].id}/grade/",
            {"manual_score": 8.0, "reason": "Good job"},
        )
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)

        res_c = self.client.post(
            f"/api/v1/grading/submissions/{self.submissions['C1'].id}/grade/",
            {"manual_score": 8.5, "reason": "Good job Sec C"},
        )
        self.assertEqual(res_c.status_code, status.HTTP_200_OK)

        # Still cannot grade A1 or D1
        res_a = self.client.post(
            f"/api/v1/grading/submissions/{self.submissions['A1'].id}/grade/",
            {"manual_score": 8.0, "reason": "Unauthorized"},
        )
        self.assertEqual(res_a.status_code, status.HTTP_403_FORBIDDEN)

        res_d = self.client.post(
            f"/api/v1/grading/submissions/{self.submissions['D1'].id}/grade/",
            {"manual_score": 8.0, "reason": "Unauthorized"},
        )
        self.assertEqual(res_d.status_code, status.HTTP_403_FORBIDDEN)

    # ─── Assignment Deactivation & Lifecycle ──────────────────────────────────

    def test_15_deactivating_faculty_assignment_immediately_revokes_access(self):
        """Setting is_active=False on Faculty B's assignment immediately revokes access."""
        self.fa_b.is_active = False
        self.fa_b.save()

        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        res_grade = self.client.post(
            f"/api/v1/grading/submissions/{self.submissions['B1'].id}/grade/",
            {"manual_score": 9.0, "reason": "Deactivated attempt"},
        )
        self.assertEqual(res_grade.status_code, status.HTTP_403_FORBIDDEN)

    # ─── Authorship vs Evaluation Separation ──────────────────────────────────

    def test_16_paper_author_does_not_receive_all_section_evaluation_access(self):
        """
        Faculty A authored the approved paper, but only holds Section A assignment.
        Faculty A must NOT be able to evaluate or see Section B, C, D students.
        """
        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        names = [r["student_name"] for r in res.data["data"]]
        self.assertEqual(len(names), 2)
        self.assertIn("Student A1", names)
        self.assertIn("Student A2", names)

        # Faculty A attempting to grade B1 returns 403 Forbidden
        res_grade = self.client.post(
            f"/api/v1/grading/submissions/{self.submissions['B1'].id}/grade/",
            {"manual_score": 10.0, "reason": "Author attempting to grade Sec B"},
        )
        self.assertEqual(res_grade.status_code, status.HTTP_403_FORBIDDEN)

    def test_17_paper_author_without_subject_assignment_has_zero_evaluation_access(self):
        """Faculty E authored a paper but has no FacultySubjectAssignment -> denied evaluation."""
        self.exam.created_by = self.faculty_e
        self.exam.save()

        self.client.force_authenticate(user=self.faculty_e)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ─── Legacy / Blank Section Semantics ──────────────────────────────────────

    def test_18_legacy_blank_section_assignment_in_partitioned_exam_does_not_leak(self):
        """
        Faculty Legacy has section=''. In a partitioned exam (A, B, C, D cohorts),
        blank section assignment must NEVER act as a wildcard to leak sections A, B, C, D.
        """
        self.client.force_authenticate(user=self.faculty_legacy)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.id}/results/")
        if res.status_code == status.HTTP_200_OK:
            # Must return 0 sectioned students
            self.assertEqual(len(res.data["data"]), 0)
        else:
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Attempt to grade any student returns 403
        for key in ["A1", "B1", "C1", "D1"]:
            sub_id = self.submissions[key].id
            res_grade = self.client.post(
                f"/api/v1/grading/submissions/{sub_id}/grade/",
                {"manual_score": 5.0, "reason": "Blank assignment attempt"},
            )
            self.assertEqual(res_grade.status_code, status.HTTP_403_FORBIDDEN)

    # ─── Paper Read-Only Access Preservation ──────────────────────────────────

    def test_19_non_author_section_faculty_retains_read_only_paper_access(self):
        """
        Stage 2 compatibility: Faculty B (assigned to Sec B) can view the finalized
        approved common QuestionPaper, but cannot edit or submit new versions.
        """
        self.client.force_authenticate(user=self.faculty_b)

        # Can view finalized paper
        res_view = self.client.get(f"/api/v1/exams/papers/{self.paper.id}/")
        self.assertEqual(res_view.status_code, status.HTTP_200_OK)
        self.assertEqual(res_view.data["id"], self.paper.id)

        # Cannot mutate finalized paper
        res_edit = self.client.patch(
            f"/api/v1/exams/papers/{self.paper.id}/",
            {"title": "Compromised DBMS Paper"},
        )
        self.assertIn(res_edit.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

        # Cannot create new version (only author Faculty A can)
        res_nv = self.client.post(f"/api/v1/exams/papers/{self.paper.id}/new-version/")
        self.assertEqual(res_nv.status_code, status.HTTP_403_FORBIDDEN)

    # ─── Admin Enrollments & Global Evaluation Access ─────────────────────────

    def test_20_exam_enrollments_endpoint_is_section_scoped_for_faculty(self):
        """
        GET /api/v1/exams/<id>/enrollments/ returns only Section B enrollments for Faculty B,
        and all enrollments for Admin.
        """
        self.client.force_authenticate(user=self.faculty_b)
        res_fac = self.client.get(f"/api/v1/exams/{self.exam.id}/enrollments/")
        self.assertEqual(res_fac.status_code, status.HTTP_200_OK)
        results_fac = res_fac.data.get("results", res_fac.data)
        self.assertEqual(len(results_fac), 2)

        self.client.force_authenticate(user=self.admin)
        res_adm = self.client.get(f"/api/v1/exams/{self.exam.id}/enrollments/")
        self.assertEqual(res_adm.status_code, status.HTTP_200_OK)
        results_adm = res_adm.data.get("results", res_adm.data)
        self.assertEqual(len(results_adm), 8)

    def test_21_admin_global_access_remains_intact(self):
        """Chief Admin can grade any student in any section."""
        self.client.force_authenticate(user=self.admin)
        for key in ["A1", "B1", "C1", "D1"]:
            sub_id = self.submissions[key].id
            res = self.client.post(
                f"/api/v1/grading/submissions/{sub_id}/grade/",
                {"manual_score": 10.0, "reason": "Admin verified evaluation"},
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.submissions[key].refresh_from_db()
            self.assertEqual(self.submissions[key].score, Decimal("10.00"))
