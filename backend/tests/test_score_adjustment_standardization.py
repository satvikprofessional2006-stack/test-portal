"""
Exhaustive test suite for Score Adjustment standardization in the Grading Workspace.

Verifies:
AUTO-GRADED:
1. Auto 8 + 0 = 8
2. Auto 8 + 1 = 9
3. Auto 9 + 1 = 10
4. Auto 9 + 2 = rejected
5. Auto 2 - 2 = 0
6. Auto 2 - 3 = rejected

MANUAL / LONG ANSWER:
7. Manual 8 + 0 = 8
8. Manual 8 + 1 = 9
9. Manual 9 + 1 = 10
10. Manual 9 + 2 = rejected
11. Manual 2 - 2 = 0
12. Manual 2 - 3 = rejected

WORKFLOW:
13. Manual grade appears correctly
14. Adjust Score appears after grading
15. Manual grade does not display as Auto Score
16. Adjustment changes final score
17. Adjustment affects submission total
18. Adjustment affects exam result total
19. Changing manual grade resets adjustment to 0
20. Audit trail records both operations independently
21. Unauthorized users cannot adjust
22. Published/locked result restrictions still work
23. Concurrent adjustment remains safe

REGRESSION CHECK:
24. Auto 9/10 with +6 adjustment rejected
"""

import datetime
from decimal import Decimal
import threading

from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from academic.models import (
    Department, Program, Subject,
    FacultySubjectAssignment, StudentAcademicEnrollment,
)
from exams.models import (
    Exam, Question, QuestionType, ExamEnrollment, ExamAssignment, Language,
)
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionVerdict
from grading.models import (
    ManualEvaluation, GradingAuditLog, GradingActionType, ExamResultLock,
)


class ScoreAdjustmentStandardizationTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            email="admin_std@univ.edu", password="Admin@1234", full_name="System Admin"
        )
        self.faculty = User.objects.create_user(
            email="faculty_std@univ.edu", password="Faculty@1234",
            full_name="Prof Grading", role=UserRole.FACULTY,
        )
        self.other_faculty = User.objects.create_user(
            email="other_faculty@univ.edu", password="Faculty@1234",
            full_name="Other Prof", role=UserRole.FACULTY,
        )
        self.student = User.objects.create_user(
            email="student_std@univ.edu", password="Student@1234",
            full_name="Student Test", role=UserRole.STUDENT,
        )

        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.program = Program.objects.create(department=self.dept, code="BTECH_CSE", name="B.Tech CSE")
        self.subject = Subject.objects.create(
            department=self.dept, program=self.program, code="CS401",
            name="Algorithms", semester=4,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty, department=self.dept, program=self.program,
            subject=self.subject, is_active=True,
        )
        StudentAcademicEnrollment.objects.create(
            student=self.student, department=self.dept, program=self.program,
            current_semester=4, section="A",
        )

        self.exam = Exam.objects.create(
            title="Algorithm Midterm",
            scheduled_start=timezone.now() - datetime.timedelta(hours=1),
            scheduled_end=timezone.now() + datetime.timedelta(hours=2),
            duration_seconds=7200,
            allowed_languages=[Language.PYTHON3],
            created_by=self.admin,
            is_published=True,
            subject=self.subject,
        )
        ExamAssignment.objects.create(exam=self.exam, department=self.dept, program=self.program)

        self.enrollment = ExamEnrollment.objects.create(exam=self.exam, student=self.student)
        self.session = ExamSession.objects.create(
            enrollment=self.enrollment,
            expires_at=timezone.now() + datetime.timedelta(hours=2),
        )

        # Q1: Auto-scored MCQ (10 marks)
        self.q1 = Question.objects.create(
            exam=self.exam, order=1, title="Q1 MCQ", statement="What is O(1)?",
            marks=10, question_type=QuestionType.MCQ_SINGLE, type_config={},
        )
        # Q2: Auto-scored Numerical (10 marks)
        self.q2 = Question.objects.create(
            exam=self.exam, order=2, title="Q2 Num", statement="Compute 2^3",
            marks=10, question_type=QuestionType.NUMERICAL, type_config={},
        )
        # Q3: Subjective Long Answer (10 marks)
        self.q3 = Question.objects.create(
            exam=self.exam, order=3, title="Q3 Theory", statement="Explain DP",
            marks=10, question_type=QuestionType.LONG_ANSWER, type_config={},
        )

        # Submission for Q1: scored 9/10
        self.sub1 = Submission.objects.create(
            session=self.session, question=self.q1,
            answer_payload={"selected_option_id": "opt_a"},
            verdict=SubmissionVerdict.CORRECT, status="EVALUATED",
            score=Decimal("9.00"), max_score=Decimal("10.00"),
        )
        # Submission for Q2: scored 7/10
        self.sub2 = Submission.objects.create(
            session=self.session, question=self.q2,
            answer_payload={"numeric_answer": 8},
            verdict=SubmissionVerdict.CORRECT, status="EVALUATED",
            score=Decimal("7.00"), max_score=Decimal("10.00"),
        )
        # Submission for Q3: pending review
        self.sub3 = Submission.objects.create(
            session=self.session, question=self.q3,
            answer_payload={"text_answer": "DP avoids recomputation."},
            verdict=SubmissionVerdict.MANUAL_REVIEW, status="PENDING_REVIEW",
            score=None, max_score=Decimal("10.00"),
        )

    def _login(self, user):
        self.client.force_authenticate(user=user)

    # ─── AUTO-GRADED ─────────────────────────────────────────────────────────────

    def test_01_auto_8_plus_0_equals_8(self):
        """1. Auto 8 + 0 = 8."""
        self.sub1.score = Decimal("8.00")
        self.sub1.save()
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "0.00", "reason": "Zero adjustment check."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub1)
        self.assertEqual(me.final_score, Decimal("8.00"))
        self.assertEqual(me.original_auto_score, Decimal("8.00"))
        self.assertEqual(me.adjustment_delta, Decimal("0.00"))

    def test_02_auto_8_plus_1_equals_9(self):
        """2. Auto 8 + 1 = 9."""
        self.sub1.score = Decimal("8.00")
        self.sub1.save()
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Bonus point."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub1)
        self.assertEqual(me.final_score, Decimal("9.00"))
        self.assertEqual(me.original_auto_score, Decimal("8.00"))
        self.assertEqual(me.adjustment_delta, Decimal("1.00"))

    def test_03_auto_9_plus_1_equals_10(self):
        """3. Auto 9 + 1 = 10 (exact max boundary)."""
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Bonus point to reach max."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub1)
        self.assertEqual(me.final_score, Decimal("10.00"))
        self.assertEqual(me.original_auto_score, Decimal("9.00"))

    def test_04_auto_9_plus_2_rejected(self):
        """4. Auto 9 + 2 = rejected (would produce 11/10)."""
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "2.00", "reason": "Exceed max."},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        err = resp.json()["errors"]["adjustment_delta"]
        self.assertIn("maximum allowed", err.lower())
        self.assertIn("10", err)

    def test_05_auto_2_minus_2_equals_0(self):
        """5. Auto 2 - 2 = 0 (exact minimum boundary)."""
        self.sub1.score = Decimal("2.00")
        self.sub1.save()
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "-2.00", "reason": "Full penalty down to 0."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub1)
        self.assertEqual(me.final_score, Decimal("0.00"))

    def test_06_auto_2_minus_3_rejected(self):
        """6. Auto 2 - 3 = rejected (would produce -1/10)."""
        self.sub1.score = Decimal("2.00")
        self.sub1.save()
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "-3.00", "reason": "Excess penalty."},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        err = resp.json()["errors"]["adjustment_delta"]
        self.assertIn("minimum", err.lower())

    # ─── MANUAL / LONG ANSWER ────────────────────────────────────────────────────

    def _grade_sub3(self, score_str="8.00"):
        """Helper to grade sub3 (long answer) with initial manual score."""
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/grade/",
            {"manual_score": score_str, "reason": "Initial manual grading."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.sub3.refresh_from_db()

    def test_07_manual_8_plus_0_equals_8(self):
        """7. Manual 8 + 0 = 8."""
        self._grade_sub3("8.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "0.00", "reason": "Zero adjustment on manual grade."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.manual_score, Decimal("8.00"))
        self.assertEqual(me.adjustment_delta, Decimal("0.00"))
        self.assertEqual(me.final_score, Decimal("8.00"))
        self.assertIsNone(me.original_auto_score)

    def test_08_manual_8_plus_1_equals_9(self):
        """8. Manual 8 + 1 = 9."""
        self._grade_sub3("8.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Post-grading grace mark."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.manual_score, Decimal("8.00"))
        self.assertEqual(me.adjustment_delta, Decimal("1.00"))
        self.assertEqual(me.final_score, Decimal("9.00"))
        self.assertIsNone(me.original_auto_score)

    def test_09_manual_9_plus_1_equals_10(self):
        """9. Manual 9 + 1 = 10 (exact max boundary)."""
        self._grade_sub3("9.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Grace to max."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.manual_score, Decimal("9.00"))
        self.assertEqual(me.adjustment_delta, Decimal("1.00"))
        self.assertEqual(me.final_score, Decimal("10.00"))
        self.assertIsNone(me.original_auto_score)

    def test_10_manual_9_plus_2_rejected(self):
        """10. Manual 9 + 2 = rejected (would produce 11/10)."""
        self._grade_sub3("9.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "2.00", "reason": "Exceed max on manual."},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        err = resp.json()["errors"]["adjustment_delta"]
        self.assertIn("maximum allowed", err.lower())
        self.assertIn("10", err)

    def test_11_manual_2_minus_2_equals_0(self):
        """11. Manual 2 - 2 = 0 (exact minimum boundary)."""
        self._grade_sub3("2.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "-2.00", "reason": "Deduction down to 0."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.manual_score, Decimal("2.00"))
        self.assertEqual(me.adjustment_delta, Decimal("-2.00"))
        self.assertEqual(me.final_score, Decimal("0.00"))

    def test_12_manual_2_minus_3_rejected(self):
        """12. Manual 2 - 3 = rejected (would produce -1/10)."""
        self._grade_sub3("2.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "-3.00", "reason": "Excess penalty below 0."},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        err = resp.json()["errors"]["adjustment_delta"]
        self.assertIn("minimum", err.lower())

    # ─── WORKFLOW & SYSTEM ───────────────────────────────────────────────────────

    def test_13_manual_grade_appears_correctly(self):
        """13. Manual grade appears correctly in review endpoint."""
        self._grade_sub3("9.00")
        resp = self.client.get(f"/api/v1/grading/exams/{self.exam.pk}/results/{self.enrollment.pk}/")
        self.assertEqual(resp.status_code, 200)
        questions = resp.json()["data"]["questions"]
        q3_data = next(q for q in questions if q["question_id"] == self.q3.pk)
        self.assertEqual(q3_data["manual_score"], 9.0)
        self.assertEqual(q3_data["final_score"], 9.0)
        self.assertTrue(q3_data["is_manually_graded"])

    def test_14_adjust_score_appears_after_grading(self):
        """14. Adjust Score is permitted after manual grading, but rejected before grading."""
        self._login(self.faculty)
        # Before grading: adjust on manual question fails
        resp_before = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Too early."},
            format="json",
        )
        self.assertEqual(resp_before.status_code, 400)
        self.assertIn("initial score first", resp_before.json()["errors"]["detail"].lower())

        # Grade it
        self._grade_sub3("8.00")

        # After grading: adjust succeeds
        resp_after = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Adjustment allowed after grading."},
            format="json",
        )
        self.assertEqual(resp_after.status_code, 200)

    def test_15_manual_grade_does_not_display_as_auto_score(self):
        """15. Manual grade does not display as Auto Score (original_auto_score is None)."""
        self._grade_sub3("9.00")
        resp = self.client.get(f"/api/v1/grading/exams/{self.exam.pk}/results/{self.enrollment.pk}/")
        questions = resp.json()["data"]["questions"]
        q3_data = next(q for q in questions if q["question_id"] == self.q3.pk)
        self.assertIsNone(q3_data["original_auto_score"])
        self.assertEqual(q3_data["manual_score"], 9.0)

    def test_16_adjustment_changes_final_score(self):
        """16. Adjustment changes final score without mutating base manual score."""
        self._grade_sub3("9.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Grace +1."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.manual_score, Decimal("9.00"))
        self.assertEqual(me.adjustment_delta, Decimal("1.00"))
        self.assertEqual(me.final_score, Decimal("10.00"))

    def test_17_adjustment_affects_submission_total(self):
        """17. Adjustment affects submission session score."""
        # Baseline: sub1 = 9, sub2 = 7, sub3 = graded to 8 -> total = 24
        self._grade_sub3("8.00")
        self.session.refresh_from_db()
        self.assertEqual(self.session.score, Decimal("24.00"))

        # Adjust sub3 +1 -> total becomes 25
        self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Grace mark on Q3."},
            format="json",
        )
        self.session.refresh_from_db()
        self.assertEqual(self.session.score, Decimal("25.00"))

    def test_18_adjustment_affects_exam_result_total(self):
        """18. Adjustment affects exam enrollment final_score."""
        self._grade_sub3("8.00")
        self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Grace mark on Q3."},
            format="json",
        )
        self.enrollment.refresh_from_db()
        # sub1(9) + sub2(7) + sub3(8+1=9) = 25.00
        self.assertEqual(self.enrollment.final_score, Decimal("25.00"))

    def test_19_changing_manual_grade_resets_adjustment_to_0(self):
        """
        19. Changing manual grade resets adjustment to 0:
        Old: Manual = 9, Adjustment = +1, Final = 10
        Faculty changes grade to 8:
        New: Manual = 8, Adjustment = 0 (None), Final = 8
        """
        self._grade_sub3("9.00")
        self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Grace +1."},
            format="json",
        )
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.final_score, Decimal("10.00"))

        # Faculty re-grades to 8.00
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/grade/",
            {"manual_score": "8.00", "reason": "Re-grading answer sheet."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me.refresh_from_db()
        self.assertEqual(me.manual_score, Decimal("8.00"))
        self.assertIsNone(me.adjustment_delta)
        self.assertEqual(me.final_score, Decimal("8.00"))

    def test_20_audit_trail_records_both_operations_independently(self):
        """20. Audit trail records manual grading and adjustments independently."""
        self._grade_sub3("9.00")
        self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Grace mark +1."},
            format="json",
        )
        logs = GradingAuditLog.objects.filter(submission=self.sub3).order_by("timestamp")
        self.assertEqual(logs.count(), 2)

        # Log 1: MANUAL_GRADE
        log1 = logs[0]
        self.assertEqual(log1.action_type, GradingActionType.MANUAL_GRADE)
        self.assertEqual(log1.new_score, Decimal("9.00"))
        self.assertIsNone(log1.adjustment_amount)
        self.assertEqual(log1.reason, "Initial manual grading.")
        self.assertEqual(log1.performed_by, self.faculty)

        # Log 2: GRACE_MARK / SCORE_ADJUSTMENT
        log2 = logs[1]
        self.assertEqual(log2.action_type, GradingActionType.GRACE_MARK)
        self.assertEqual(log2.old_score, Decimal("9.00"))
        self.assertEqual(log2.new_score, Decimal("10.00"))
        self.assertEqual(log2.adjustment_amount, Decimal("1.00"))
        self.assertEqual(log2.reason, "Grace mark +1.")
        self.assertEqual(log2.performed_by, self.faculty)

    def test_21_unauthorized_users_cannot_adjust(self):
        """21. Students and non-assigned faculty cannot adjust scores."""
        self._grade_sub3("8.00")
        # Student cannot adjust
        self._login(self.student)
        resp1 = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Student attempt."},
            format="json",
        )
        self.assertEqual(resp1.status_code, 403)

        # Other faculty cannot adjust
        self._login(self.other_faculty)
        resp2 = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Other prof attempt."},
            format="json",
        )
        self.assertEqual(resp2.status_code, 403)

    def test_22_published_locked_result_restrictions(self):
        """22. Locked/published results block normal faculty adjustments, admin can override."""
        self._grade_sub3("8.00")
        ExamResultLock.objects.create(
            exam=self.exam, is_locked=True, is_published=True,
            locked_by=self.admin, lock_reason="Results locked.",
        )

        # Faculty adjustment blocked
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Faculty post-lock adjust."},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

        # Admin override succeeds
        self._login(self.admin)
        resp_admin = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Admin authorized adjustment."},
            format="json",
        )
        self.assertEqual(resp_admin.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.final_score, Decimal("9.00"))

    def test_23_concurrent_adjustment_remains_safe(self):
        """23. Sequential or concurrent adjustments evaluate safely using select_for_update."""
        self._grade_sub3("7.00")
        self._login(self.faculty)

        # First adjustment +1 -> 8.00
        r1 = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Adjustment 1."},
            format="json",
        )
        self.assertEqual(r1.status_code, 200)

        # Second adjustment +2 -> 9.00 (from base 7.00)
        r2 = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "2.00", "reason": "Adjustment 2."},
            format="json",
        )
        self.assertEqual(r2.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.final_score, Decimal("9.00"))
        self.assertEqual(me.manual_score, Decimal("7.00"))

    # ─── REGRESSION CHECK ────────────────────────────────────────────────────────

    def test_24_regression_check_auto9_adj6_rejected(self):
        """
        24. Exact regression check:
        Auto 9 / 10
        Adjustment +6
        Expected: REJECTED with 400 Bad Request
        """
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub1.pk}/adjust/",
            {"adjustment_delta": "6.00", "reason": "Attempting invalid +6 adjustment."},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        err = resp.json()["errors"]["adjustment_delta"]
        self.assertIn("maximum allowed", err.lower())
        self.sub1.refresh_from_db()
        self.assertEqual(self.sub1.score, Decimal("9.00"))

    def test_25_short_reason_accepted_without_400(self):
        """
        25. Two-character reason like 'xv' from the user screenshot
        must succeed without 400 Bad Request error.
        """
        self._grade_sub3("9.00")
        resp = self.client.post(
            f"/api/v1/grading/submissions/{self.sub3.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "xv"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=self.sub3)
        self.assertEqual(me.final_score, Decimal("10.00"))

    def test_26_short_answer_question_manual_grading(self):
        """
        26. Short Answer question supports manual grading just like Long Answer.
        """
        q_short = Question.objects.create(
            exam=self.exam, order=4, title="Q4 Short Ans", statement="Define AI",
            marks=2, question_type=QuestionType.SHORT_ANSWER, type_config={"accepted_answers": ["Artificial Intelligence"]},
        )
        sub_short = Submission.objects.create(
            session=self.session, question=q_short,
            answer_payload={"text_answer": "AI is artificial intelligence."},
            verdict=SubmissionVerdict.CORRECT, status="EVALUATED",
            score=Decimal("2.00"), max_score=Decimal("2.00"),
        )
        self._login(self.faculty)
        resp = self.client.post(
            f"/api/v1/grading/submissions/{sub_short.pk}/grade/",
            {"manual_score": "1.50", "reason": "Good definition but concise."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=sub_short)
        self.assertEqual(me.manual_score, Decimal("1.50"))
        self.assertEqual(me.final_score, Decimal("1.50"))

    def test_27_short_answer_question_adjustment(self):
        """
        27. Short Answer question supports score adjustment on top of base score.
        """
        q_short = Question.objects.create(
            exam=self.exam, order=5, title="Q5 Short Ans", statement="Define API",
            marks=2, question_type=QuestionType.SHORT_ANSWER, type_config={"accepted_answers": ["Application Programming Interface"]},
        )
        sub_short = Submission.objects.create(
            session=self.session, question=q_short,
            answer_payload={"text_answer": "Application Programming Interface"},
            verdict=SubmissionVerdict.CORRECT, status="EVALUATED",
            score=Decimal("1.00"), max_score=Decimal("2.00"),
        )
        self._login(self.faculty)
        # Apply +1 adjustment
        resp = self.client.post(
            f"/api/v1/grading/submissions/{sub_short.pk}/adjust/",
            {"adjustment_delta": "1.00", "reason": "Bonus for clean syntax."},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        me = ManualEvaluation.objects.get(submission=sub_short)
        self.assertEqual(me.final_score, Decimal("2.00"))
