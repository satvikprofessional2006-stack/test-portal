"""
STAGE 2 — QUESTION PAPER AUTHORSHIP, VERSIONING & READ-ONLY FACULTY ACCESS TEST SUITE.

Validates all 36 required scenarios across 6 test groups:
A. Paper Authorship (1–12)
B. Multiple Candidate Papers (13–15)
C. Admin Approval / Common Exam (16–20)
D. Read-Only Visibility (21–25)
E. Versioning (26–30)
F. Security / IDOR (31–36)
"""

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
)
from exams.models import (
    QuestionPaper,
    QuestionPaperVersion,
    Question,
    TestCase as QuestionTestCase,
    Exam,
    ExamAssignment,
    PaperStatus,
    QuestionType,
)


class Stage2PaperAuthorshipTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin
        self.admin = User.objects.create_user(
            email="chief_admin@university.edu",
            password="AdminPass123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        # Academic Hierarchy
        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.prog = Program.objects.create(
            name="B.Tech Computer Science", code="BT-CSE", department=self.dept, total_semesters=8
        )
        self.subject = Subject.objects.create(
            name="Database Management Systems",
            code="DBMS",
            department=self.dept,
            program=self.prog,
            semester=3,
        )

        # 4 Faculty Members assigned to DBMS in 4 different sections
        self.faculty_a = User.objects.create_user(
            email="faculty_a@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Alice",
            role=UserRole.FACULTY,
        )
        self.faculty_b = User.objects.create_user(
            email="faculty_b@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Bob",
            role=UserRole.FACULTY,
        )
        self.faculty_c = User.objects.create_user(
            email="faculty_c@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Charlie",
            role=UserRole.FACULTY,
        )
        self.faculty_d = User.objects.create_user(
            email="faculty_d@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Diana",
            role=UserRole.FACULTY,
        )

        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a, subject=self.subject, department=self.dept,
            program=self.prog, semester=3, section="A"
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_b, subject=self.subject, department=self.dept,
            program=self.prog, semester=3, section="B"
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_c, subject=self.subject, department=self.dept,
            program=self.prog, semester=3, section="C"
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_d, subject=self.subject, department=self.dept,
            program=self.prog, semester=3, section="D"
        )

    # =========================================================================
    # A. PAPER AUTHORSHIP (Tests 1–12)
    # =========================================================================

    def test_01_faculty_a_can_create_paper_in_assigned_subject_scope(self):
        """1. Faculty A can create a paper in assigned subject scope."""
        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.post("/api/v1/exams/papers/", {
            "title": "DBMS Midterm - Set A",
            "subject": self.subject.id,
            "total_marks": 100,
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["created_by"], self.faculty_a.id)
        self.assertEqual(res.data["author"], self.faculty_a.id)

    def test_02_faculty_a_can_edit_own_draft_where_lifecycle_permits(self):
        """2. Faculty A can edit own draft where lifecycle permits."""
        paper = QuestionPaper.objects.create(
            title="Paper A Draft",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {
            "title": "Paper A Draft - Updated",
            "total_marks": 80,
        })
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.title, "Paper A Draft - Updated")
        self.assertEqual(paper.total_marks, 80)

    def test_03_faculty_a_can_submit_own_paper(self):
        """3. Faculty A can submit own paper."""
        paper = QuestionPaper.objects.create(
            title="Paper A To Submit",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.post(f"/api/v1/exams/papers/{paper.id}/submit/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.SUBMITTED)

    def test_04_faculty_b_cannot_edit_faculty_a_paper(self):
        """4. Faculty B cannot edit Faculty A's paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A by Alice",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.patch(f"/api/v1/exams/papers/{paper_a.id}/", {
            "title": "Hacked by Bob",
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        paper_a.refresh_from_db()
        self.assertEqual(paper_a.title, "Paper A by Alice")

    def test_05_faculty_b_cannot_add_questions_to_faculty_a_paper(self):
        """5. Faculty B cannot add questions to Faculty A's paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/questions/", {
            "title": "Unauthorized Question",
            "statement": "What is normal form?",
            "marks": 10,
            "order": 1,
            "question_type": QuestionType.SHORT_ANSWER,
            "type_config": {"accepted_answers": ["BCNF"]},
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Question.objects.filter(paper=paper_a).count(), 0)

    def test_06_faculty_b_cannot_remove_questions(self):
        """6. Faculty B cannot remove questions from Faculty A's paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        q = Question.objects.create(
            paper=paper_a,
            title="Alice's Question",
            statement="Explain ACID properties.",
            marks=10,
            order=1,
            question_type=QuestionType.SHORT_ANSWER,
            type_config={"accepted_answers": ["Atomicity"]},
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.delete(f"/api/v1/exams/papers/{paper_a.id}/questions/{q.id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Question.objects.filter(id=q.id).exists())

    def test_07_faculty_b_cannot_modify_test_cases(self):
        """7. Faculty B cannot modify test cases on Faculty A's paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        q = Question.objects.create(
            paper=paper_a,
            title="Coding Q",
            statement="SQL Query",
            marks=20,
            order=1,
            question_type=QuestionType.CODING,
            type_config={"initial_code": "-- sql", "allowed_languages": ["sql", "python"]},
        )
        tc = QuestionTestCase.objects.create(
            question=q,
            input_data="SELECT * FROM students;",
            expected_output="1 Alice",
            is_hidden=False,
            order=1,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.patch(
            f"/api/v1/exams/papers/{paper_a.id}/questions/{q.id}/testcases/{tc.id}/",
            {"expected_output": "Hacked output"}
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        tc.refresh_from_db()
        self.assertEqual(tc.expected_output, "1 Alice")

    def test_08_faculty_b_cannot_modify_marking_configuration(self):
        """8. Faculty B cannot modify marking configuration."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        q = Question.objects.create(
            paper=paper_a,
            title="Alice's Question",
            statement="Explain indexing.",
            marks=10,
            order=1,
            question_type=QuestionType.SHORT_ANSWER,
            type_config={"accepted_answers": ["B+ Tree"]},
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.patch(f"/api/v1/exams/papers/{paper_a.id}/questions/{q.id}/", {
            "marks": 100,
            "negative_marks": 50,
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        q.refresh_from_db()
        self.assertEqual(q.marks, 10)

    def test_09_faculty_b_cannot_create_a_new_version(self):
        """9. Faculty B cannot create a new version of Faculty A's paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.APPROVED,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_10_faculty_b_cannot_submit_a_new_version(self):
        """10. Faculty B cannot submit a new version belonging to Faculty A."""
        paper_a_v2 = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            version=2,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a_v2.id}/submit/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        paper_a_v2.refresh_from_db()
        self.assertEqual(paper_a_v2.status, PaperStatus.DRAFT)

    def test_11_faculty_c_and_d_have_same_restrictions(self):
        """11. Faculty C and D have the same restrictions."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.DRAFT,
        )
        for faculty in (self.faculty_c, self.faculty_d):
            self.client.force_authenticate(user=faculty)
            edit_res = self.client.patch(f"/api/v1/exams/papers/{paper_a.id}/", {"title": "Compromised"})
            self.assertEqual(edit_res.status_code, status.HTTP_403_FORBIDDEN)

            submit_res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/submit/")
            self.assertEqual(submit_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_12_chief_admin_retains_existing_authority(self):
        """12. Chief Admin retains existing authority."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A Submitted",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.SUBMITTED,
        )
        self.client.force_authenticate(user=self.admin)
        # Admin can view
        detail_res = self.client.get(f"/api/v1/exams/papers/{paper_a.id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)

        # Admin can approve
        app_res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/approve/", {"review_notes": "Well structured"})
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)
        paper_a.refresh_from_db()
        self.assertEqual(paper_a.status, PaperStatus.APPROVED)

    # =========================================================================
    # B. MULTIPLE CANDIDATE PAPERS (Tests 13–15)
    # =========================================================================

    def test_13_multiple_faculty_can_independently_submit_candidate_papers(self):
        """13. Multiple faculty can independently submit candidate papers for same subject/context."""
        papers = []
        for faculty, label in [
            (self.faculty_a, "Candidate Paper A"),
            (self.faculty_b, "Candidate Paper B"),
            (self.faculty_c, "Candidate Paper C"),
            (self.faculty_d, "Candidate Paper D"),
        ]:
            self.client.force_authenticate(user=faculty)
            res_create = self.client.post("/api/v1/exams/papers/", {
                "title": label,
                "subject": self.subject.id,
                "total_marks": 100,
            })
            self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
            pid = res_create.data["id"]

            res_submit = self.client.post(f"/api/v1/exams/papers/{pid}/submit/")
            self.assertEqual(res_submit.status_code, status.HTTP_200_OK)
            papers.append(QuestionPaper.objects.get(id=pid))

        self.assertEqual(len(papers), 4)
        for p in papers:
            self.assertEqual(p.status, PaperStatus.SUBMITTED)

    def test_14_each_paper_retains_its_correct_author(self):
        """14. Each paper retains its correct author."""
        paper_a = QuestionPaper.objects.create(
            title="Candidate A", subject=self.subject, department=self.dept, created_by=self.faculty_a,
        )
        paper_b = QuestionPaper.objects.create(
            title="Candidate B", subject=self.subject, department=self.dept, created_by=self.faculty_b,
        )
        self.assertEqual(paper_a.author, self.faculty_a)
        self.assertEqual(paper_b.author, self.faculty_b)
        self.assertNotEqual(paper_a.author, paper_b.author)

    def test_15_one_faculty_cannot_mutate_another_faculty_candidate_paper(self):
        """15. One faculty cannot mutate another faculty's candidate paper."""
        paper_a = QuestionPaper.objects.create(
            title="Candidate A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.patch(f"/api/v1/exams/papers/{paper_a.id}/", {"title": "Altered Candidate"})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # C. ADMIN APPROVAL / COMMON EXAM (Tests 16–20)
    # =========================================================================

    def test_16_admin_can_approve_selected_paper_version(self):
        """16. Admin can approve selected paper/version."""
        paper_a = QuestionPaper.objects.create(
            title="Candidate A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.SUBMITTED,
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/approve/", {"review_notes": "Chosen for Final Exam"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        paper_a.refresh_from_db()
        self.assertEqual(paper_a.status, PaperStatus.APPROVED)
        self.assertEqual(paper_a.approved_by, self.admin)

    def test_17_approved_paper_version_can_be_bound_to_an_exam(self):
        """17. Approved paper/version can be bound to an exam."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.APPROVED,
        )
        Question.objects.create(paper=paper_a, title="Q1", statement="Stmt 1", marks=10, order=1)
        paper_a.create_version_snapshot(self.admin)

        exam = Exam.objects.create(
            title="DBMS Midterm 2026",
            subject=self.subject,
            question_paper=paper_a,
            question_paper_version=1,
            duration_seconds=3600,
            scheduled_start=timezone.now(),
            scheduled_end=timezone.now() + timezone.timedelta(hours=2),
        )
        self.assertEqual(exam.question_paper, paper_a)
        self.assertEqual(exam.question_paper_version, 1)

    def test_18_one_exam_can_have_multiple_section_assignments(self):
        """18. One exam can have multiple section assignments."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.APPROVED,
        )
        exam = Exam.objects.create(
            title="DBMS Midterm 2026",
            subject=self.subject,
            question_paper=paper_a,
            question_paper_version=1,
            duration_seconds=3600,
            scheduled_start=timezone.now(),
            scheduled_end=timezone.now() + timezone.timedelta(hours=2),
        )

        for sec in ("A", "B", "C", "D"):
            ExamAssignment.objects.create(
                exam=exam,
                department=self.dept,
                program=self.prog,
                semester=3,
                section=sec,
            )

        self.assertEqual(exam.academic_assignments.count(), 4)
        sections = set(exam.academic_assignments.values_list("section", flat=True))
        self.assertEqual(sections, {"A", "B", "C", "D"})

    def test_19_sections_a_b_c_d_receive_the_same_approved_paper_version(self):
        """19. Sections A/B/C/D receive the same approved paper/version via common exam."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.APPROVED,
        )
        Question.objects.create(paper=paper_a, title="Q1", statement="Define 3NF", marks=10, order=1)
        paper_a.create_version_snapshot(self.admin)

        exam = Exam.objects.create(
            title="DBMS Midterm 2026",
            subject=self.subject,
            question_paper=paper_a,
            question_paper_version=1,
            duration_seconds=3600,
            scheduled_start=timezone.now(),
            scheduled_end=timezone.now() + timezone.timedelta(hours=2),
        )
        for sec in ("A", "B", "C", "D"):
            ExamAssignment.objects.create(
                exam=exam, department=self.dept, program=self.prog, semester=3, section=sec,
            )

        # Each section's assignment points to the single common exam and paper
        assignments = exam.academic_assignments.all()
        for assignment in assignments:
            self.assertEqual(assignment.exam.question_paper_id, paper_a.id)
            self.assertEqual(assignment.exam.question_paper_version, 1)

    def test_20_no_duplicate_question_paper_is_created_per_section(self):
        """20. No duplicate QuestionPaper is created per section."""
        paper_count_before = QuestionPaper.objects.count()
        paper_a = QuestionPaper.objects.create(
            title="Paper A Common", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.APPROVED,
        )
        exam = Exam.objects.create(
            title="DBMS Midterm 2026",
            subject=self.subject,
            question_paper=paper_a,
            question_paper_version=1,
            duration_seconds=3600,
            scheduled_start=timezone.now(),
            scheduled_end=timezone.now() + timezone.timedelta(hours=2),
        )
        for sec in ("A", "B", "C", "D"):
            ExamAssignment.objects.create(
                exam=exam, department=self.dept, program=self.prog, semester=3, section=sec,
            )

        # Exactly 1 paper was created in total
        self.assertEqual(QuestionPaper.objects.count(), paper_count_before + 1)

    # =========================================================================
    # D. READ-ONLY VISIBILITY (Tests 21–25)
    # =========================================================================

    def test_21_22_23_faculty_b_c_d_can_view_finalized_approved_paper(self):
        """21, 22, 23. Faculty B, C, D can view the finalized approved paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A Approved",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.APPROVED,
        )
        Question.objects.create(paper=paper_a, title="Q1", statement="Define BCNF", marks=10, order=1)
        paper_a.create_version_snapshot(self.admin)

        for faculty in (self.faculty_b, self.faculty_c, self.faculty_d):
            self.client.force_authenticate(user=faculty)
            res = self.client.get(f"/api/v1/exams/papers/{paper_a.id}/")
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data["title"], "Paper A Approved")

            # Questions endpoint also readable
            q_res = self.client.get(f"/api/v1/exams/papers/{paper_a.id}/questions/")
            self.assertEqual(q_res.status_code, status.HTTP_200_OK)

    def test_24_faculty_b_c_d_cannot_mutate_approved_paper(self):
        """24. Faculty B, C, D cannot mutate the finalized paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A Approved",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.APPROVED,
        )
        for faculty in (self.faculty_b, self.faculty_c, self.faculty_d):
            self.client.force_authenticate(user=faculty)
            res_edit = self.client.patch(f"/api/v1/exams/papers/{paper_a.id}/", {"title": "Mutated Title"})
            self.assertEqual(res_edit.status_code, status.HTTP_403_FORBIDDEN)

            res_add_q = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/questions/", {
                "title": "Injected Q",
                "statement": "Stmt",
                "marks": 5,
                "order": 2,
                "question_type": QuestionType.SHORT_ANSWER,
                "type_config": {"accepted_answers": ["test"]},
            }, format="json")
            self.assertEqual(res_add_q.status_code, status.HTTP_403_FORBIDDEN)

    def test_25_faculty_b_c_d_cannot_create_versions_from_it(self):
        """25. Faculty B, C, D cannot create versions from Faculty A's approved paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A Approved",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            status=PaperStatus.APPROVED,
        )
        for faculty in (self.faculty_b, self.faculty_c, self.faculty_d):
            self.client.force_authenticate(user=faculty)
            res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # E. VERSIONING (Tests 26–30)
    # =========================================================================

    def test_26_original_author_can_create_next_version(self):
        """26. Original author can create next version where lifecycle permits."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A Approved",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            version=1,
            status=PaperStatus.APPROVED,
        )
        Question.objects.create(paper=paper_a, title="Q1", statement="Define Normalization", marks=10, order=1)
        paper_a.create_version_snapshot(self.admin)

        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["data"]["version"], 2)
        self.assertEqual(res.data["data"]["status"], "draft")
        self.assertEqual(res.data["data"]["created_by"], self.faculty_a.id)

    def test_27_original_author_can_edit_and_submit_next_version(self):
        """27. Original author can edit and submit next version."""
        paper_a_v2 = QuestionPaper.objects.create(
            title="Paper A v2",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            version=2,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_a)
        # Edit v2
        edit_res = self.client.patch(f"/api/v1/exams/papers/{paper_a_v2.id}/", {"title": "Paper A v2 Revised"})
        self.assertEqual(edit_res.status_code, status.HTTP_200_OK)

        # Submit v2
        submit_res = self.client.post(f"/api/v1/exams/papers/{paper_a_v2.id}/submit/")
        self.assertEqual(submit_res.status_code, status.HTTP_200_OK)
        paper_a_v2.refresh_from_db()
        self.assertEqual(paper_a_v2.status, PaperStatus.SUBMITTED)

    def test_28_other_faculty_cannot_create_that_version(self):
        """28. Other faculty cannot create next version."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A Approved",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            version=1,
            status=PaperStatus.APPROVED,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_29_admin_can_review_and_approve_v2(self):
        """29. Admin can review/approve v2."""
        paper_a_v2 = QuestionPaper.objects.create(
            title="Paper A v2",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            version=2,
            status=PaperStatus.SUBMITTED,
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a_v2.id}/approve/", {"review_notes": "v2 Approved"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        paper_a_v2.refresh_from_db()
        self.assertEqual(paper_a_v2.status, PaperStatus.APPROVED)

    def test_30_existing_exams_remain_bound_to_original_immutable_snapshot(self):
        """30. Existing exams remain bound to their original immutable snapshot when v2 is created."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A",
            subject=self.subject,
            department=self.dept,
            program=self.prog,
            semester=3,
            created_by=self.faculty_a,
            version=1,
            status=PaperStatus.APPROVED,
        )
        q1 = Question.objects.create(paper=paper_a, title="Q1 v1", statement="v1 Statement", marks=10, order=1)
        paper_a.create_version_snapshot(self.admin)

        # Exam bound to v1
        exam_1 = Exam.objects.create(
            title="Exam Bound to v1",
            subject=self.subject,
            question_paper=paper_a,
            question_paper_version=1,
            duration_seconds=3600,
            scheduled_start=timezone.now(),
            scheduled_end=timezone.now() + timezone.timedelta(hours=2),
        )
        exam_1.populate_from_paper(paper_a, version_number=1)

        # Faculty A creates v2 and changes statement
        self.client.force_authenticate(user=self.faculty_a)
        res_v2 = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/")
        self.assertEqual(res_v2.status_code, status.HTTP_201_CREATED)
        v2_id = res_v2.data["data"]["id"]
        v2_paper = QuestionPaper.objects.get(id=v2_id)
        v2_q = Question.objects.filter(paper=v2_paper).first()
        v2_q.statement = "MODIFIED STATEMENT IN V2"
        v2_q.save()

        # Check existing Exam 1: its questions and bound version are completely untouched
        exam_1.refresh_from_db()
        self.assertEqual(exam_1.question_paper_version, 1)
        exam_q = exam_1.questions.first()
        self.assertEqual(exam_q.statement, "v1 Statement")
        self.assertNotEqual(exam_q.statement, "MODIFIED STATEMENT IN V2")

    # =========================================================================
    # F. SECURITY / IDOR (Tests 31–36)
    # =========================================================================

    def test_31_author_id_spoofing_fails(self):
        """31. Author-ID spoofing fails: client cannot set author to another user."""
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.post("/api/v1/exams/papers/", {
            "title": "Bob Paper Claiming Alice Author",
            "subject": self.subject.id,
            "created_by": self.faculty_a.id,
            "author": self.faculty_a.id,
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        new_paper = QuestionPaper.objects.get(id=res.data["id"])
        # Server derives authenticated user; spoofed author ID is ignored
        self.assertEqual(new_paper.created_by, self.faculty_b)
        self.assertEqual(new_paper.author, self.faculty_b)
        self.assertNotEqual(new_paper.author, self.faculty_a)

    def test_32_paper_id_substitution_fails(self):
        """32. Paper-ID substitution fails: substituting paper_a id in Faculty B's request."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_b)
        # Attempt to delete paper A
        res_del = self.client.delete(f"/api/v1/exams/papers/{paper_a.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(QuestionPaper.objects.filter(id=paper_a.id).exists())

    def test_33_question_id_substitution_fails(self):
        """33. Question-ID substitution fails across papers."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.DRAFT,
        )
        q_a = Question.objects.create(
            paper=paper_a, title="Q A", statement="Stmt A", marks=10, order=1,
            question_type=QuestionType.SHORT_ANSWER, type_config={"accepted_answers": ["A"]}
        )

        paper_b = QuestionPaper.objects.create(
            title="Paper B", subject=self.subject, department=self.dept, created_by=self.faculty_b, status=PaperStatus.DRAFT,
        )

        self.client.force_authenticate(user=self.faculty_b)
        # Attempting to access or mutate Alice's question under Bob's paper endpoint
        res = self.client.patch(f"/api/v1/exams/papers/{paper_b.id}/questions/{q_a.id}/", {
            "title": "Substituted Q"
        })
        # Must be 404 because q_a does not belong to paper_b
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        q_a.refresh_from_db()
        self.assertEqual(q_a.title, "Q A")

    def test_34_version_id_substitution_fails(self):
        """34. Version-ID substitution fails: unauthorized faculty cannot request version creation on another paper."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.APPROVED,
        )
        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_35_test_case_id_substitution_fails(self):
        """35. Test-case-ID substitution fails."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.DRAFT,
        )
        q_a = Question.objects.create(
            paper=paper_a, title="Q A", statement="Stmt A", marks=10, order=1,
            question_type=QuestionType.CODING, type_config={"initial_code": "code", "allowed_languages": ["python"]}
        )
        tc_a = QuestionTestCase.objects.create(question=q_a, input_data="in", expected_output="out", order=1)

        paper_b = QuestionPaper.objects.create(
            title="Paper B", subject=self.subject, department=self.dept, created_by=self.faculty_b, status=PaperStatus.DRAFT,
        )
        q_b = Question.objects.create(
            paper=paper_b, title="Q B", statement="Stmt B", marks=10, order=1,
            question_type=QuestionType.CODING, type_config={"initial_code": "code", "allowed_languages": ["python"]}
        )

        self.client.force_authenticate(user=self.faculty_b)
        # Attempting to delete Alice's testcase using Bob's paper/question URL
        res = self.client.delete(f"/api/v1/exams/papers/{paper_b.id}/questions/{q_b.id}/testcases/{tc_a.id}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(QuestionTestCase.objects.filter(id=tc_a.id).exists())

    def test_36_section_manipulation_cannot_grant_authoring_privileges(self):
        """36. Section manipulation cannot grant authoring privileges."""
        paper_a = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject, department=self.dept, created_by=self.faculty_a, status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.faculty_b)

        # Faculty B supplying section='A' in payload or query params cannot bypass paper authorship
        res = self.client.patch(
            f"/api/v1/exams/papers/{paper_a.id}/?section=A",
            {"title": "Hacked", "section": "A"}
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        paper_a.refresh_from_db()
        self.assertEqual(paper_a.title, "Paper A")
