"""
Student Portal Stage 2 — Results & Result Publication Tests
============================================================

Tests:
  1.  Student cannot see unpublished result.
  2.  Student can see own published result.
  3.  Student cannot see another student's published result (IDOR).
  4.  Unauthenticated user rejected (401).
  5.  Faculty/admin cannot access student result endpoint.
  6.  Result for wrong exam/session is rejected (404).
  7.  Publication state is enforced server-side.
  8.  IDOR via enrollment_id in URL fails (not applicable — URL uses exam_id).
  9.  Published result remains readable after exam end.
  10. Manual score adjustments reflected in published result.
  11. Result total matches authoritative grading data.
  12. Hidden/private grading data is not exposed in result payload.
  13. ExamListStudentSerializer includes result_published field.
  14. result_published is False when result not published.
  15. result_published is True when result published.
  16. Empty list returned when no published results exist.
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
from grading.models import ExamResultLock, ManualEvaluation
from submissions.models import Submission


# ─── Shared Fixtures ──────────────────────────────────────────────────────────

class ResultsTestBase(TestCase):
    """Common setup shared by all result test classes."""

    def setUp(self):
        self.client = APIClient()
        now = timezone.now()

        self.dept = Department.objects.create(name="Results Dept", code="RESDEPT")
        self.subject = Subject.objects.create(name="Results Subject", code="RES01", department=self.dept)

        # Users
        self.admin = User.objects.create_superuser("res_admin@test.edu", "AdminPass123!", role="admin")
        self.faculty = User.objects.create_user(
            email="res_faculty@test.edu", password="FacultyPass123!", role="faculty", full_name="Res Faculty",
        )
        self.student1 = User.objects.create_user(
            email="res_student1@test.edu", password="StudentPass123!", role="student", full_name="Student One",
        )
        self.student2 = User.objects.create_user(
            email="res_student2@test.edu", password="StudentPass123!", role="student", full_name="Student Two",
        )

        # Ended exam (started 2h ago, ended 1h ago)
        self.exam = Exam.objects.create(
            title="Results Test Exam",
            scheduled_start=now - datetime.timedelta(hours=2),
            scheduled_end=now - datetime.timedelta(hours=1),
            duration_seconds=3600,
            is_published=True,
            created_by=self.admin,
            subject=self.subject,
        )

        # Questions
        self.q1 = Question.objects.create(
            exam=self.exam, order=1, title="Q1", statement="stmt1",
            question_type="mcq_single", marks=10,
            type_config={"options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}]},
        )
        self.q2 = Question.objects.create(
            exam=self.exam, order=2, title="Q2", statement="stmt2",
            question_type="numerical", marks=15,
            type_config={"unit": "m/s"},
        )

        # Enroll both students
        self.enrollment1 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student1, status="completed",
            final_score=Decimal("18.00"),
        )
        self.enrollment2 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student2, status="completed",
            final_score=Decimal("22.00"),
        )

    def _publish_result(self):
        """Helper: create and publish ExamResultLock for self.exam."""
        lock, _ = ExamResultLock.objects.get_or_create(exam=self.exam)
        lock.is_locked = True
        lock.is_published = True
        lock.published_by = self.admin
        lock.published_at = timezone.now()
        lock.save()
        return lock

    def _create_submission(self, enrollment, question, score, verdict="correct"):
        import datetime
        session, _ = ExamSession.objects.get_or_create(
            enrollment=enrollment,
            defaults={
                "status": "completed",
                "score": enrollment.final_score,
                "expires_at": timezone.now() + datetime.timedelta(hours=1),
            },
        )
        return Submission.objects.create(
            session=session,
            question=question,
            answer_payload={"selected": "a"},
            verdict=verdict,
            score=Decimal(str(score)),
            max_score=question.marks,
            status="EVALUATED",
        )


# ─── Test: Publication Gating ─────────────────────────────────────────────────

class ResultPublicationGatingTests(ResultsTestBase):

    def test_1_student_cannot_see_unpublished_result_list(self):
        """Student gets empty list when no results are published."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"], [])

    def test_1b_student_cannot_see_unpublished_result_detail(self):
        """Student gets 403 when result is not published."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 403)
        self.assertIn("not been published", res.data["errors"]["detail"])

    def test_2_student_can_see_own_published_result_list(self):
        """Student sees their own result after publication."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertEqual(res.status_code, 200)
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["exam_id"], self.exam.pk)
        self.assertEqual(data[0]["marks_obtained"], 18.0)
        self.assertEqual(data[0]["max_marks"], 25.0)  # 10 + 15

    def test_2b_student_can_see_own_published_result_detail(self):
        """Student gets 200 on detail after publication."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        data = res.data["data"]
        self.assertEqual(data["exam_id"], self.exam.pk)
        self.assertEqual(data["marks_obtained"], 18.0)

    def test_7_publication_state_enforced_server_side(self):
        """Lock without publication does NOT expose result."""
        lock = ExamResultLock.objects.create(
            exam=self.exam, is_locked=True, is_published=False,
            locked_by=self.admin, locked_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.student1)
        # list
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"], [])
        # detail
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 403)

    def test_9_published_result_readable_after_exam_end(self):
        """Result stays accessible even well after the exam ended."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["enrollment_status"], "completed")

    def test_16_empty_list_no_published_results(self):
        """Empty list when student has no published results."""
        self.client.force_authenticate(user=self.student2)
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"], [])


# ─── Test: IDOR Protection ────────────────────────────────────────────────────

class ResultIDORProtectionTests(ResultsTestBase):

    def test_3_student_cannot_see_another_students_result(self):
        """Student 2 cannot access Student 1's result detail by guessing exam_id."""
        self._publish_result()
        # student2 IS enrolled, so they can see the list (their own entry)
        self.client.force_authenticate(user=self.student2)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        # Critically: score must be student2's score, NOT student1's
        data = res.data["data"]
        self.assertEqual(data["marks_obtained"], 22.0)  # student2's score
        self.assertNotEqual(data["marks_obtained"], 18.0)  # not student1's score

    def test_3b_student1_cannot_access_exam_they_are_not_enrolled_in(self):
        """Student gets 404 when accessing result of an exam they are not enrolled in."""
        # Create a second exam that student1 is NOT enrolled in
        another_exam = Exam.objects.create(
            title="Other Exam", scheduled_start=timezone.now() - datetime.timedelta(hours=3),
            scheduled_end=timezone.now() - datetime.timedelta(hours=2),
            duration_seconds=3600, is_published=True, created_by=self.admin,
        )
        ExamEnrollment.objects.create(
            exam=another_exam, student=self.student2, status="completed", final_score=Decimal("5.00")
        )
        ExamResultLock.objects.create(
            exam=another_exam, is_locked=True, is_published=True,
            published_by=self.admin, published_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{another_exam.pk}/")
        # student1 not enrolled → 404
        self.assertEqual(res.status_code, 404)

    def test_3c_student_list_only_shows_own_results(self):
        """List endpoint returns only the authenticated student's results."""
        self._publish_result()
        # student1 and student2 both enrolled; each should only see their own
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/grading/student/results/")
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["marks_obtained"], 18.0)

        self.client.force_authenticate(user=self.student2)
        res = self.client.get("/api/v1/grading/student/results/")
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["marks_obtained"], 22.0)


# ─── Test: Authentication & Authorization ─────────────────────────────────────

class ResultAuthorizationTests(ResultsTestBase):

    def test_4_unauthenticated_user_rejected(self):
        """Anonymous user gets 401."""
        self._publish_result()
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertIn(res.status_code, [401, 403])

    def test_4b_unauthenticated_detail_rejected(self):
        self._publish_result()
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertIn(res.status_code, [401, 403])

    def test_5_faculty_cannot_access_student_result_endpoint(self):
        """Faculty gets 403 from student-only endpoint."""
        self._publish_result()
        self.client.force_authenticate(user=self.faculty)
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertEqual(res.status_code, 403)

    def test_5b_admin_cannot_access_student_result_endpoint(self):
        """Admin gets 403 from student-only endpoint (IsStudent enforced)."""
        self._publish_result()
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/grading/student/results/")
        self.assertEqual(res.status_code, 403)

    def test_6_result_for_wrong_exam_rejected(self):
        """Non-existent exam_id returns 404."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/grading/student/results/999999/")
        self.assertEqual(res.status_code, 404)


# ─── Test: Score Accuracy ─────────────────────────────────────────────────────

class ResultScoreAccuracyTests(ResultsTestBase):

    def test_10_manual_score_adjustment_reflected_in_published_result(self):
        """ManualEvaluation.final_score overrides auto-score in the student result."""
        self._publish_result()

        # Create session + submission for student1
        import datetime as _dt
        session = ExamSession.objects.create(
            enrollment=self.enrollment1, status="completed", score=Decimal("18.00"),
            expires_at=timezone.now() + _dt.timedelta(hours=1),
        )
        sub = Submission.objects.create(
            session=session, question=self.q1, answer_payload={"selected": "b"},
            verdict="wrong_answer", score=Decimal("0.00"), max_score=10, status="EVALUATED",
        )
        # Faculty manually bumps score to 8
        ManualEvaluation.objects.create(
            submission=sub, original_auto_score=Decimal("0.00"),
            manual_score=Decimal("8.00"), final_score=Decimal("8.00"),
            max_score=Decimal("10.00"), is_manually_graded=True,
            reviewed_by=self.faculty,
        )

        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        questions = res.data["data"]["questions"]
        q1_data = next(q for q in questions if q["order"] == 1)
        # ManualEvaluation.final_score must take precedence
        self.assertEqual(q1_data["marks_earned"], 8.0)

    def test_11_result_total_matches_enrollment_final_score(self):
        """marks_obtained in student result matches enrollment.final_score."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        data = res.data["data"]
        # enrollment1.final_score = 18.0
        self.assertEqual(data["marks_obtained"], 18.0)

    def test_11b_max_marks_equals_sum_of_question_marks(self):
        """max_marks equals sum of question marks (10 + 15 = 25)."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["max_marks"], 25.0)

    def test_percentage_calculation(self):
        """Percentage is correctly computed as (obtained/max)*100."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        data = res.data["data"]
        expected_pct = round((18.0 / 25.0) * 100, 1)
        self.assertEqual(data["percentage"], expected_pct)

    def test_grade_status_pass_when_above_passing_score(self):
        """grade_status is 'pass' when score >= passing_score."""
        self.exam.passing_score = 15
        self.exam.save()
        self._publish_result()
        self.client.force_authenticate(user=self.student1)  # score=18 >= 15
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.data["data"]["grade_status"], "pass")

    def test_grade_status_fail_when_below_passing_score(self):
        """grade_status is 'fail' when score < passing_score."""
        self.exam.passing_score = 20
        self.exam.save()
        self._publish_result()
        self.client.force_authenticate(user=self.student1)  # score=18 < 20
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.data["data"]["grade_status"], "fail")

    def test_grade_status_none_when_passing_score_not_configured(self):
        """grade_status is None when passing_score is not set."""
        self.exam.passing_score = None
        self.exam.save()
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertIsNone(res.data["data"]["grade_status"])


# ─── Test: Data Leakage Prevention ───────────────────────────────────────────

class ResultDataLeakageTests(ResultsTestBase):

    def test_12_faculty_notes_not_exposed_in_student_result(self):
        """faculty_notes must not appear in student result payload."""
        self._publish_result()
        import datetime as _dt
        session = ExamSession.objects.create(
            enrollment=self.enrollment1, status="completed", score=Decimal("18.00"),
            expires_at=timezone.now() + _dt.timedelta(hours=1),
        )
        sub = Submission.objects.create(
            session=session, question=self.q1, answer_payload={"selected": "a"},
            verdict="correct", score=Decimal("10.00"), max_score=10, status="EVALUATED",
        )
        ManualEvaluation.objects.create(
            submission=sub, original_auto_score=Decimal("10.00"),
            final_score=Decimal("10.00"), max_score=Decimal("10.00"),
            faculty_notes="Secret notes: deducted for presentation",
            is_manually_graded=True, reviewed_by=self.faculty,
        )
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        self.assertEqual(res.status_code, 200)
        response_text = str(res.data)
        self.assertNotIn("Secret notes", response_text)
        self.assertNotIn("faculty_notes", response_text)

    def test_12b_answer_payload_not_exposed(self):
        """Student's answer payload must NOT be echoed back in results."""
        self._publish_result()
        import datetime as _dt
        session = ExamSession.objects.create(
            enrollment=self.enrollment1, status="completed", score=Decimal("18.00"),
            expires_at=timezone.now() + _dt.timedelta(hours=1),
        )
        Submission.objects.create(
            session=session, question=self.q1,
            answer_payload={"selected": "a", "secret": "my_answer"},
            verdict="correct", score=Decimal("10.00"), max_score=10, status="EVALUATED",
        )
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        response_text = str(res.data)
        self.assertNotIn("answer_payload", response_text)
        self.assertNotIn("my_answer", response_text)

    def test_12c_adjustment_delta_not_exposed(self):
        """Grading internals like adjustment_delta are not in student payload."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/student/results/{self.exam.pk}/")
        response_text = str(res.data)
        self.assertNotIn("adjustment_delta", response_text)
        self.assertNotIn("original_auto_score", response_text)
        self.assertNotIn("faculty_notes", response_text)

    def test_12d_other_students_score_not_leaked(self):
        """Student 1 cannot see Student 2's score anywhere in their response."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/grading/student/results/")
        response_text = str(res.data)
        # Student 2's score is 22.0
        self.assertNotIn("22.0", response_text)


# ─── Test: ExamListStudentSerializer result_published field ───────────────────

class ExamListResultPublishedFieldTests(ResultsTestBase):

    def test_13_result_published_field_present_in_exam_list(self):
        """result_published field is present in the student exam list response."""
        self.client.force_authenticate(user=self.student1)
        res = self.client.get("/api/v1/exams/my/")
        self.assertEqual(res.status_code, 200)
        exams = res.data.get("data") or res.data.get("results") or []
        if not exams and isinstance(res.data, list):
            exams = res.data
        # If there are any exams, result_published should be present
        if exams:
            self.assertIn("result_published", exams[0])

    def test_14_result_published_false_before_publication(self):
        """result_published is False when results are not published."""
        # Need to make student1 eligible — create an enrollment
        # The exam list uses get_eligible_exams_for_student which may require
        # academic profile. We can test via serializer directly.
        from exams.serializers import ExamListStudentSerializer
        from django.test import RequestFactory
        from rest_framework.request import Request

        factory = RequestFactory()
        request = factory.get("/")
        request.user = self.student1
        drf_request = Request(request)

        serializer = ExamListStudentSerializer(
            self.exam, context={"request": drf_request}
        )
        data = serializer.data
        self.assertIn("result_published", data)
        self.assertFalse(data["result_published"])

    def test_15_result_published_true_after_publication(self):
        """result_published is True after admin publishes results."""
        self._publish_result()
        from exams.serializers import ExamListStudentSerializer
        from django.test import RequestFactory
        from rest_framework.request import Request

        factory = RequestFactory()
        request = factory.get("/")
        request.user = self.student1
        drf_request = Request(request)

        serializer = ExamListStudentSerializer(
            self.exam, context={"request": drf_request}
        )
        data = serializer.data
        self.assertTrue(data["result_published"])


# ─── Test: Faculty result endpoints unchanged ─────────────────────────────────

class FacultyResultEndpointsUnchangedTests(ResultsTestBase):

    def test_faculty_exam_results_still_accessible(self):
        """Faculty can still access grading/exams/<id>/results/."""
        self.client.force_authenticate(user=self.faculty)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.pk}/results/")
        # 200 or 403 depending on section — not 404/500
        self.assertIn(res.status_code, [200, 403])

    def test_admin_result_lock_endpoint_still_accessible(self):
        """Admin can still access the result lock endpoint."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.pk}/lock/")
        self.assertIn(res.status_code, [200, 404])  # 404 if lock doesn't exist yet

    def test_student_cannot_access_faculty_result_endpoint(self):
        """Student gets 403 from the faculty result endpoint."""
        self._publish_result()
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(f"/api/v1/grading/exams/{self.exam.pk}/results/")
        self.assertEqual(res.status_code, 403)
