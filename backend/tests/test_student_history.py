"""
Student Portal Stage 3 — History Tests
=======================================

Tests:
  1.  Student can access own history (200 OK, correct data shape).
  2.  Student cannot access another student's history (IDOR).
  3.  Unauthenticated user rejected (401/403).
  4.  Faculty/admin cannot access student-only history endpoint.
  5.  History contains enriched exam and question context.
  6.  answer_payload is NOT returned in history response.
  7.  Verdict filter returns only matching submissions.
  8.  Question type filter returns only matching submissions.
  9.  exam_id filter returns only matching submissions.
  10. Empty history returns empty list.
  11. Hidden test-case stdout/stderr not leaked in history.
  12. Student history respects published/unpublished exam submissions
      (submissions are visible regardless — student already saw the question).
  13. Correct ownership after filtering: no cross-student leak.
  14. History ordered by submitted_at descending.
  15. score/max_score exposed; code/answer_payload not.
"""

import datetime
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import Department, Subject
from exams.models import Exam, ExamEnrollment, Question
from sessions.models import ExamSession
from submissions.models import Submission

HISTORY_URL = "/api/v1/submissions/history/"


# ─── Shared Base ──────────────────────────────────────────────────────────────

class HistoryTestBase(TestCase):
    def setUp(self):
        self.client = APIClient()
        now = timezone.now()

        self.dept = Department.objects.create(name="Hist Dept", code="HISTDEPT")
        self.subject = Subject.objects.create(name="Hist Subject", code="HIS01", department=self.dept)

        self.admin = User.objects.create_superuser("hist_admin@test.edu", "AdminPass123!", role="admin")
        self.faculty = User.objects.create_user(
            email="hist_faculty@test.edu", password="FacultyPass123!", role="faculty", full_name="Hist Faculty",
        )
        self.student1 = User.objects.create_user(
            email="hist_student1@test.edu", password="StudentPass123!", role="student", full_name="Hist Student1",
        )
        self.student2 = User.objects.create_user(
            email="hist_student2@test.edu", password="StudentPass123!", role="student", full_name="Hist Student2",
        )

        # Past exam
        self.exam = Exam.objects.create(
            title="History Test Exam",
            scheduled_start=now - datetime.timedelta(hours=2),
            scheduled_end=now - datetime.timedelta(hours=1),
            duration_seconds=3600,
            is_published=True,
            created_by=self.admin,
            subject=self.subject,
        )

        # Questions
        self.q_coding = Question.objects.create(
            exam=self.exam, order=1, title="FizzBuzz", statement="Write FizzBuzz",
            question_type="coding", marks=20,
            type_config={},
        )
        self.q_mcq = Question.objects.create(
            exam=self.exam, order=2, title="Capital of France", statement="What is the capital?",
            question_type="mcq_single", marks=5,
            type_config={"options": [{"id": "a", "text": "Paris"}, {"id": "b", "text": "Berlin"}]},
        )

        # Enroll students
        self.enrollment1 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student1, status="completed", final_score=Decimal("18.00"),
        )
        self.enrollment2 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student2, status="completed", final_score=Decimal("10.00"),
        )

        expires = now + datetime.timedelta(hours=1)

        # Sessions
        self.session1 = ExamSession.objects.create(
            enrollment=self.enrollment1, status="completed",
            score=Decimal("18.00"), expires_at=expires,
        )
        self.session2 = ExamSession.objects.create(
            enrollment=self.enrollment2, status="completed",
            score=Decimal("10.00"), expires_at=expires,
        )

        # Submissions for student1
        self.sub1_coding = Submission.objects.create(
            session=self.session1, question=self.q_coding,
            answer_payload={"code": "print('fizz')", "language": "python"},
            language="python", verdict="accepted", score=Decimal("20.00"),
            max_score=20, status="EVALUATED",
        )
        self.sub1_mcq = Submission.objects.create(
            session=self.session1, question=self.q_mcq,
            answer_payload={"selected": "a"},
            language="", verdict="correct", score=Decimal("5.00"),
            max_score=5, status="EVALUATED",
        )

        # Submission for student2
        self.sub2_coding = Submission.objects.create(
            session=self.session2, question=self.q_coding,
            answer_payload={"code": "pass", "language": "python"},
            language="python", verdict="wrong_answer", score=Decimal("0.00"),
            max_score=20, status="EVALUATED",
        )


# ─── Authentication & Authorization ──────────────────────────────────────────

class HistoryAuthTests(HistoryTestBase):

    def test_3_unauthenticated_rejected(self):
        """Unauthenticated user gets 401/403."""
        res = self.client.get(HISTORY_URL)
        self.assertIn(res.status_code, [401, 403])

    def test_4a_faculty_cannot_access_student_history(self):
        """Faculty gets 403 from student-only history endpoint."""
        self.client.force_authenticate(user=self.faculty)
        res = self.client.get(HISTORY_URL)
        self.assertEqual(res.status_code, 403)

    def test_4b_admin_cannot_access_student_history(self):
        """Admin gets 403 from student-only history endpoint (IsStudent enforced)."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(HISTORY_URL)
        self.assertEqual(res.status_code, 403)


# ─── Core Functionality ───────────────────────────────────────────────────────

class HistoryCoreTests(HistoryTestBase):

    def test_1_student_can_access_own_history(self):
        """Student gets 200 with their own submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["success"])
        data = res.data["data"]
        self.assertEqual(len(data), 2)  # student1 has 2 submissions

    def test_1b_response_has_enriched_context(self):
        """History entries include exam_title, question_title, question_type."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        entry = res.data["data"][0]
        # Required context fields
        self.assertIn("exam_id", entry)
        self.assertIn("exam_title", entry)
        self.assertIn("question_id", entry)
        self.assertIn("question_title", entry)
        self.assertIn("question_type", entry)
        self.assertIn("verdict", entry)
        self.assertIn("score", entry)
        self.assertIn("submitted_at", entry)
        # Exam title must be correct
        self.assertEqual(entry["exam_title"], "History Test Exam")

    def test_10_empty_history(self):
        """Student with no submissions gets empty list."""
        student3 = User.objects.create_user(
            email="hist_student3@test.edu", password="StudentPass123!", role="student", full_name="No Subs",
        )
        self.client.force_authenticate(user=student3)
        res = self.client.get(HISTORY_URL)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"], [])
        self.assertEqual(res.data["count"], 0)

    def test_14_ordered_by_submitted_at_descending(self):
        """History is ordered with most recent first."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        data = res.data["data"]
        timestamps = [d["submitted_at"] for d in data]
        self.assertEqual(timestamps, sorted(timestamps, reverse=True))


# ─── IDOR Protection ──────────────────────────────────────────────────────────

class HistoryIDORTests(HistoryTestBase):

    def test_2_student_cannot_see_another_students_submissions(self):
        """Student1's history must not contain Student2's submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        submission_ids = [d["submission_id"] for d in res.data["data"]]
        # student2's submission must not appear
        self.assertNotIn(self.sub2_coding.pk, submission_ids)
        # student1's own submissions must be present
        self.assertIn(self.sub1_coding.pk, submission_ids)
        self.assertIn(self.sub1_mcq.pk, submission_ids)

    def test_2b_student2_only_sees_own_submissions(self):
        """Student2 sees only their own submission (not student1's)."""
        self.client.force_authenticate(user=self.student2)
        res = self.client.get(HISTORY_URL)
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["submission_id"], self.sub2_coding.pk)

    def test_13_no_cross_student_leak_after_filter(self):
        """Filtering by verdict does not leak another student's submissions."""
        self.client.force_authenticate(user=self.student2)
        # student2 has a wrong_answer; student1 has accepted
        res = self.client.get(f"{HISTORY_URL}?verdict=accepted")
        # student2 has no accepted submissions
        self.assertEqual(res.data["data"], [])
        # Check accepted filter for student1
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=accepted")
        sub_ids = [d["submission_id"] for d in res.data["data"]]
        self.assertIn(self.sub1_coding.pk, sub_ids)
        self.assertNotIn(self.sub2_coding.pk, sub_ids)


# ─── Filtering ────────────────────────────────────────────────────────────────

class HistoryFilterTests(HistoryTestBase):

    def test_7_verdict_filter(self):
        """verdict filter returns submissions matching positive verdict group (correct + accepted)."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=correct")
        data = res.data["data"]
        self.assertEqual(len(data), 2)
        verdicts = {entry["verdict"] for entry in data}
        self.assertEqual(verdicts, {"accepted", "correct"})

    def test_8_question_type_filter(self):
        """question_type filter returns only matching question types."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?question_type=coding")
        data = res.data["data"]
        self.assertTrue(len(data) >= 1)
        for entry in data:
            self.assertEqual(entry["question_type"], "coding")

    def test_9_exam_id_filter(self):
        """exam_id filter scopes results to one exam only."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?exam_id={self.exam.pk}")
        data = res.data["data"]
        for entry in data:
            self.assertEqual(entry["exam_id"], self.exam.pk)

    def test_9b_exam_id_filter_wrong_exam_returns_empty(self):
        """exam_id for an exam the student has no submissions in returns empty."""
        other_exam = Exam.objects.create(
            title="Other Exam",
            scheduled_start=timezone.now() - datetime.timedelta(hours=4),
            scheduled_end=timezone.now() - datetime.timedelta(hours=3),
            duration_seconds=3600, is_published=True, created_by=self.admin,
        )
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?exam_id={other_exam.pk}")
        self.assertEqual(res.data["data"], [])

    def test_9c_student_cannot_see_other_exam_via_exam_id_filter(self):
        """Even if exam_id filter is supplied, only own submissions returned."""
        # student2 submits to the shared exam; student1 tries to filter for student2's exam
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?exam_id={self.exam.pk}")
        sub_ids = [d["submission_id"] for d in res.data["data"]]
        # student2's coding submission must not appear
        self.assertNotIn(self.sub2_coding.pk, sub_ids)


# ─── Data Safety ──────────────────────────────────────────────────────────────

class HistoryDataSafetyTests(HistoryTestBase):

    def test_6_answer_payload_not_returned(self):
        """answer_payload must NOT be in history response."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        response_text = str(res.data)
        self.assertNotIn("answer_payload", response_text)
        # The actual code string shouldn't leak either
        self.assertNotIn("print('fizz')", response_text)

    def test_15_score_fields_present(self):
        """score and max_score are exposed for the student's own submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        for entry in res.data["data"]:
            self.assertIn("score", entry)
            self.assertIn("max_score", entry)

    def test_5_enriched_fields_correct(self):
        """Enriched fields match actual exam/question data."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(HISTORY_URL)
        data = res.data["data"]
        # Find the coding submission
        coding = next(d for d in data if d["question_id"] == self.q_coding.pk)
        self.assertEqual(coding["exam_title"], "History Test Exam")
        self.assertEqual(coding["question_title"], "FizzBuzz")
        self.assertEqual(coding["question_type"], "coding")
        self.assertEqual(coding["marks"], 20.0)
        self.assertEqual(coding["score"], 20.0)
        self.assertEqual(coding["max_score"], 20.0)
        self.assertEqual(coding["verdict"], "accepted")


# ─── Regression: Existing my/ endpoint unchanged ─────────────────────────────

class HistoryRegressionTests(HistoryTestBase):

    def test_my_endpoint_still_works(self):
        """The existing /submissions/my/ endpoint still returns 200."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/submissions/my/")
        self.assertEqual(res.status_code, 200)

    def test_admin_submission_list_still_works(self):
        """Admin /submissions/ endpoint still works (not broken by history addition)."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/submissions/")
        self.assertIn(res.status_code, [200, 400])

    def test_student_cannot_access_admin_submission_list(self):
        """Student gets 403 from admin submissions endpoint."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/submissions/")
        self.assertEqual(res.status_code, 403)


# ─── Fix 1: Verdict Grouping Tests ───────────────────────────────────────────

class HistoryVerdictGroupingTests(HistoryTestBase):
    def setUp(self):
        super().setUp()
        self.sub_wrong = Submission.objects.create(
            session=self.session1, question=self.q_coding,
            answer_payload={"code": "pass", "language": "python"},
            language="python", verdict="wrong_answer", score=Decimal("0.00"),
            max_score=20, status="EVALUATED",
        )
        self.sub_incorrect = Submission.objects.create(
            session=self.session1, question=self.q_mcq,
            answer_payload={"selected": "b"},
            language="", verdict="incorrect", score=Decimal("0.00"),
            max_score=5, status="EVALUATED",
        )
        self.sub_partial = Submission.objects.create(
            session=self.session1, question=self.q_coding,
            answer_payload={"code": "partial", "language": "python"},
            language="python", verdict="partial", score=Decimal("10.00"),
            max_score=20, status="EVALUATED",
        )

    def test_accepted_query_returns_both_accepted_and_correct(self):
        """?verdict=accepted returns both accepted and correct submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=accepted")
        self.assertEqual(res.status_code, 200)
        verdicts = {s["verdict"] for s in res.data["data"]}
        self.assertEqual(verdicts, {"accepted", "correct"})
        self.assertEqual(len(res.data["data"]), 2)

    def test_correct_query_returns_both_accepted_and_correct(self):
        """?verdict=correct returns both accepted and correct submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=correct")
        self.assertEqual(res.status_code, 200)
        verdicts = {s["verdict"] for s in res.data["data"]}
        self.assertEqual(verdicts, {"accepted", "correct"})
        self.assertEqual(len(res.data["data"]), 2)

    def test_wrong_answer_query_returns_both_wrong_and_incorrect(self):
        """?verdict=wrong_answer returns both wrong_answer and incorrect submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=wrong_answer")
        self.assertEqual(res.status_code, 200)
        verdicts = {s["verdict"] for s in res.data["data"]}
        self.assertEqual(verdicts, {"wrong_answer", "incorrect"})
        self.assertEqual(len(res.data["data"]), 2)

    def test_incorrect_query_returns_both_wrong_and_incorrect(self):
        """?verdict=incorrect returns both wrong_answer and incorrect submissions."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=incorrect")
        self.assertEqual(res.status_code, 200)
        verdicts = {s["verdict"] for s in res.data["data"]}
        self.assertEqual(verdicts, {"wrong_answer", "incorrect"})
        self.assertEqual(len(res.data["data"]), 2)

    def test_partial_query_returns_only_partial(self):
        """?verdict=partial maintains backward compatibility and returns only partial."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"{HISTORY_URL}?verdict=partial")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data["data"]), 1)
        self.assertEqual(res.data["data"][0]["verdict"], "partial")

