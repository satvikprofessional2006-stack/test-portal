"""
Phase 10 — Stage 4 Tests: Universal Evaluation Dispatcher & Scoring.

Covers all 32 minimum requirements:
1. MCQ correct
2. MCQ incorrect
3. MCQ negative marking
4. MCQ missing answer
5. MCQ multi all-or-nothing correct
6. MCQ multi all-or-nothing incorrect
7. MCQ multi proportional
8. MCQ multi extra wrong option
9. True/False correct
10. True/False incorrect
11. Fill blank exact
12. Fill blank case-insensitive
13. Fill blank whitespace normalization
14. Fill blank partial behavior
15. Short answer exact normalized
16. Short answer regex
17. Short answer keywords
18. invalid regex protection
19. Long answer pending review
20. Numerical absolute tolerance
21. Numerical percentage tolerance
22. Numerical boundary case
23. Numerical NaN/Infinity protection
24. Coding dispatch
25. Coding existing judge compatibility
26. score never exceeds max marks
27. negative marks behavior
28. mixed-question exam aggregation
29. repeated evaluation idempotency
30. unauthorized client score injection rejected
31. correct-answer injection rejected
32. manual-review result persistence
"""

from decimal import Decimal
import math
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    Exam,
    Question,
    QuestionType,
    ExamAssignment,
    ExamEnrollment,
    TestCase as CodingTestCase,
)
from sessions.models import ExamSession, CodeDraft, AnswerDraft
from submissions.models import Submission, SubmissionVerdict
from evaluation.dispatcher import evaluate_answer
from evaluation.aggregation import aggregate_exam_score


class EvaluationDispatcherTests(TestCase):
    def setUp(self):
        self.dept_cse = Department.objects.create(name="Computer Science", code="CSE")
        self.dept_ece = Department.objects.create(name="Electronics", code="ECE")
        self.prog_cse = Program.objects.create(name="B.Tech CSE", code="BTECH_CSE", department=self.dept_cse)
        self.prog_ece = Program.objects.create(name="B.Tech ECE", code="BTECH_ECE", department=self.dept_ece)

        self.subject = Subject.objects.create(name="Computer Science Core", code="CS101", department=self.dept_cse)
        self.admin = User.objects.create_superuser("admin@eval.univ", "AdminPass123!", role="admin")

        self.student_cse = User.objects.create_user("student_cse@eval.univ", "StudentPass123!", role="student", full_name="CSE Student")
        self.student_ece = User.objects.create_user("student_ece@eval.univ", "StudentPass123!", role="student", full_name="ECE Student")

        StudentAcademicEnrollment.objects.create(
            student=self.student_cse,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=4,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )
        StudentAcademicEnrollment.objects.create(
            student=self.student_ece,
            department=self.dept_ece,
            program=self.prog_ece,
            current_semester=4,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )

        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Comprehensive Evaluation Exam",
            scheduled_start=now - timezone.timedelta(minutes=10),
            scheduled_end=now + timezone.timedelta(hours=2),
            duration_seconds=7200,
            created_by=self.admin,
            is_published=True,
        )
        ExamAssignment.objects.create(
            exam=self.exam,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=4,
            academic_year="2026-27",
        )

        self.enr_cse = ExamEnrollment.objects.create(exam=self.exam, student=self.student_cse)
        self.session_cse = ExamSession.objects.create(
            enrollment=self.enr_cse,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timezone.timedelta(minutes=5),
            expires_at=now + timezone.timedelta(hours=2),
        )

        self.client = APIClient()

    # 1. MCQ correct
    def test_mcq_correct(self):
        q = Question.objects.create(
            exam=self.exam,
            order=1,
            title="MCQ 1",
            statement="What is 2+2?",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "opt_1", "text": "3", "is_correct": False}, {"id": "opt_2", "text": "4", "is_correct": True}]},
            marks=5,
            negative_marks=1,
        )
        res = evaluate_answer(q, {"selected_option_id": "opt_2"})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("5.00"))
        self.assertEqual(res["max_score"], Decimal("5.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 2. MCQ incorrect
    def test_mcq_incorrect_without_negative_marks(self):
        q = Question.objects.create(
            exam=self.exam,
            order=2,
            title="MCQ 2",
            statement="What is 2+2?",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "opt_1", "text": "3", "is_correct": False}, {"id": "opt_2", "text": "4", "is_correct": True}]},
            marks=5,
            negative_marks=0,
        )
        res = evaluate_answer(q, {"selected_option_id": "opt_1"})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("0.00"))
        self.assertEqual(res["verdict"], "WRONG_ANSWER")

    # 3. MCQ negative marking
    def test_mcq_negative_marking(self):
        q = Question.objects.create(
            exam=self.exam,
            order=3,
            title="MCQ 3",
            statement="Negative marking test",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "opt_1", "text": "Wrong", "is_correct": False}, {"id": "opt_2", "text": "Right", "is_correct": True}]},
            marks=4,
            negative_marks=1,
        )
        res = evaluate_answer(q, {"selected_option_id": "opt_1"})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("-1.00"))
        self.assertEqual(res["verdict"], "WRONG_ANSWER")

    # 4. MCQ missing answer
    def test_mcq_missing_answer(self):
        q = Question.objects.create(
            exam=self.exam,
            order=4,
            title="MCQ 4",
            statement="Unanswered",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "opt_1", "text": "Option", "is_correct": True}]},
            marks=5,
            negative_marks=1,
        )
        res = evaluate_answer(q, {})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("0.00"))
        self.assertEqual(res["verdict"], "UNANSWERED")

    # 5. MCQ multi all-or-nothing correct
    def test_mcq_multi_all_or_nothing_correct(self):
        q = Question.objects.create(
            exam=self.exam,
            order=5,
            title="MCQ Multi 1",
            statement="Select primes",
            question_type=QuestionType.MCQ_MULTI,
            type_config={
                "options": [
                    {"id": "p2", "text": "2", "is_correct": True},
                    {"id": "p3", "text": "3", "is_correct": True},
                    {"id": "p4", "text": "4", "is_correct": False},
                ],
                "scoring_strategy": "all_or_nothing",
            },
            marks=6,
            negative_marks=2,
        )
        res = evaluate_answer(q, {"selected_option_ids": ["p2", "p3"]})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("6.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 6. MCQ multi all-or-nothing incorrect
    def test_mcq_multi_all_or_nothing_incorrect(self):
        q = Question.objects.create(
            exam=self.exam,
            order=6,
            title="MCQ Multi 2",
            statement="Select primes",
            question_type=QuestionType.MCQ_MULTI,
            type_config={
                "options": [
                    {"id": "p2", "text": "2", "is_correct": True},
                    {"id": "p3", "text": "3", "is_correct": True},
                    {"id": "p4", "text": "4", "is_correct": False},
                ],
                "scoring_strategy": "all_or_nothing",
            },
            marks=6,
            negative_marks=2,
        )
        # Missing one correct option
        res = evaluate_answer(q, {"selected_option_ids": ["p2"]})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("-2.00"))
        self.assertEqual(res["verdict"], "WRONG_ANSWER")

    # 7. MCQ multi proportional
    def test_mcq_multi_proportional(self):
        q = Question.objects.create(
            exam=self.exam,
            order=7,
            title="MCQ Multi Proportional",
            statement="Select primes",
            question_type=QuestionType.MCQ_MULTI,
            type_config={
                "options": [
                    {"id": "p2", "text": "2", "is_correct": True},
                    {"id": "p3", "text": "3", "is_correct": True},
                    {"id": "p4", "text": "4", "is_correct": False},
                ],
                "scoring_strategy": "proportional",
            },
            marks=6,
            negative_marks=2,
        )
        # 1 of 2 correct selected, no wrong options
        res = evaluate_answer(q, {"selected_option_ids": ["p2"]})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("3.00"))
        self.assertEqual(res["verdict"], "PARTIAL")

    # 8. MCQ multi extra wrong option
    def test_mcq_multi_extra_wrong_option(self):
        q = Question.objects.create(
            exam=self.exam,
            order=8,
            title="MCQ Multi Extra Wrong",
            statement="Select primes",
            question_type=QuestionType.MCQ_MULTI,
            type_config={
                "options": [
                    {"id": "p2", "text": "2", "is_correct": True},
                    {"id": "p3", "text": "3", "is_correct": True},
                    {"id": "p4", "text": "4", "is_correct": False},
                ],
                "scoring_strategy": "proportional",
            },
            marks=6,
            negative_marks=2,
        )
        # 1 correct (3.00) and 1 wrong option (-2.00 penalty) -> net 1.00
        res = evaluate_answer(q, {"selected_option_ids": ["p2", "p4"]})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("1.00"))
        self.assertEqual(res["verdict"], "PARTIAL")

    # 9. True/False correct
    def test_true_false_correct(self):
        q = Question.objects.create(
            exam=self.exam,
            order=9,
            title="TF 1",
            statement="Earth is round",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": True},
            marks=2,
            negative_marks=Decimal("0.50"),
        )
        res = evaluate_answer(q, {"selected_boolean": True})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("2.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 10. True/False incorrect
    def test_true_false_incorrect(self):
        q = Question.objects.create(
            exam=self.exam,
            order=10,
            title="TF 2",
            statement="Earth is flat",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": False},
            marks=2,
            negative_marks=Decimal("0.50"),
        )
        res = evaluate_answer(q, {"selected_boolean": True})
        self.assertEqual(res["status"], "EVALUATED")
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("-0.50"))
        self.assertEqual(res["verdict"], "WRONG_ANSWER")

    # 11. Fill blank exact
    def test_fill_blank_exact(self):
        q = Question.objects.create(
            exam=self.exam,
            order=11,
            title="FIB 1",
            statement="Blank 1 is [b1]",
            question_type=QuestionType.FILL_BLANK,
            type_config={
                "blanks": [
                    {"id": "b1", "accepted_answers": ["sun", "sol"], "case_sensitive": True},
                ]
            },
            marks=4,
        )
        res = evaluate_answer(q, {"answers": {"b1": "sun"}})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("4.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 12. Fill blank case-insensitive
    def test_fill_blank_case_insensitive(self):
        q = Question.objects.create(
            exam=self.exam,
            order=12,
            title="FIB 2",
            statement="Blank 1 is [b1]",
            question_type=QuestionType.FILL_BLANK,
            type_config={
                "blanks": [
                    {"id": "b1", "accepted_answers": ["Photosynthesis"], "case_sensitive": False},
                ]
            },
            marks=4,
        )
        res = evaluate_answer(q, {"answers": {"b1": "photosynthesis"}})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("4.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 13. Fill blank whitespace normalization
    def test_fill_blank_whitespace_normalization(self):
        q = Question.objects.create(
            exam=self.exam,
            order=13,
            title="FIB 3",
            statement="Blank 1 is [b1]",
            question_type=QuestionType.FILL_BLANK,
            type_config={
                "blanks": [
                    {"id": "b1", "accepted_answers": ["operating system"], "ignore_whitespace": True},
                ]
            },
            marks=4,
        )
        res = evaluate_answer(q, {"answers": {"b1": "   operating    system   "}})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("4.00"))

    # 14. Fill blank partial behavior
    def test_fill_blank_partial_behavior(self):
        q = Question.objects.create(
            exam=self.exam,
            order=14,
            title="FIB 4",
            statement="[b1] and [b2]",
            question_type=QuestionType.FILL_BLANK,
            type_config={
                "blanks": [
                    {"id": "b1", "accepted_answers": ["alpha"]},
                    {"id": "b2", "accepted_answers": ["beta"]},
                ]
            },
            marks=6,
        )
        # 1 correct, 1 incorrect
        res = evaluate_answer(q, {"answers": {"b1": "alpha", "b2": "gamma"}})
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["score"], Decimal("3.00"))
        self.assertEqual(res["verdict"], "PARTIAL")

    # 15. Short answer exact normalized
    def test_short_answer_exact_normalized(self):
        q = Question.objects.create(
            exam=self.exam,
            order=15,
            title="Short 1",
            statement="Define HTTP",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={
                "match_strategy": "exact_normalized",
                "accepted_answers": ["Hypertext Transfer Protocol"],
                "case_sensitive": False,
                "ignore_whitespace": True,
            },
            marks=5,
        )
        res = evaluate_answer(q, {"text_answer": "  hypertext   transfer   protocol  "})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("5.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 16. Short answer regex
    def test_short_answer_regex(self):
        q = Question.objects.create(
            exam=self.exam,
            order=16,
            title="Short Regex",
            statement="Enter IPv4",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={
                "match_strategy": "regex",
                "regex_pattern": r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$",
            },
            marks=5,
        )
        res_match = evaluate_answer(q, {"text_answer": "192.168.1.1"})
        self.assertTrue(res_match["is_correct"])
        self.assertEqual(res_match["score"], Decimal("5.00"))

        res_nomatch = evaluate_answer(q, {"text_answer": "invalid-ip"})
        self.assertFalse(res_nomatch["is_correct"])
        self.assertEqual(res_nomatch["score"], Decimal("0.00"))

    # 17. Short answer keywords
    def test_short_answer_keywords(self):
        q = Question.objects.create(
            exam=self.exam,
            order=17,
            title="Short Keywords",
            statement="Explain encapsulation",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={
                "match_strategy": "contains_keywords",
                "keywords": ["data", "methods"],
                "case_sensitive": False,
            },
            marks=5,
        )
        res = evaluate_answer(q, {"text_answer": "Binding data and methods together"})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("5.00"))

    # 18. Invalid regex protection
    def test_invalid_regex_protection(self):
        q = Question.objects.create(
            exam=self.exam,
            order=18,
            title="Invalid Regex",
            statement="Edge regex",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={
                "match_strategy": "regex",
                "regex_pattern": "[a-z(",  # Unclosed parenthesis invalid regex
            },
            marks=5,
        )
        res = evaluate_answer(q, {"text_answer": "test"})
        self.assertFalse(res["is_correct"])
        self.assertEqual(res["verdict"], "WRONG_ANSWER")

    # 19. Long answer pending review
    def test_long_answer_pending_review(self):
        q = Question.objects.create(
            exam=self.exam,
            order=19,
            title="Long Essay",
            statement="Write an essay on distributed systems",
            question_type=QuestionType.LONG_ANSWER,
            type_config={"min_words": 50, "max_words": 1000},
            marks=10,
        )
        res = evaluate_answer(q, {"text_answer": "Distributed systems coordinate multiple independent nodes..."})
        self.assertEqual(res["status"], "PENDING_REVIEW")
        self.assertIsNone(res["score"])
        self.assertEqual(res["max_score"], Decimal("10.00"))
        self.assertEqual(res["verdict"], "MANUAL_REVIEW")

    # 20. Numerical absolute tolerance
    def test_numerical_absolute_tolerance(self):
        q = Question.objects.create(
            exam=self.exam,
            order=20,
            title="Numerical Abs",
            statement="Value of g",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 9.80, "tolerance": 0.05, "tolerance_type": "absolute"},
            marks=5,
        )
        # 9.82 is within 0.05
        res = evaluate_answer(q, {"numerical_value": 9.82})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("5.00"))

        # 9.90 is outside 0.05
        res_fail = evaluate_answer(q, {"numerical_value": 9.90})
        self.assertFalse(res_fail["is_correct"])
        self.assertEqual(res_fail["score"], Decimal("0.00"))

    # 21. Numerical percentage tolerance
    def test_numerical_percentage_tolerance(self):
        q = Question.objects.create(
            exam=self.exam,
            order=21,
            title="Numerical Pct",
            statement="Speed of sound",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 340.0, "tolerance": 5.0, "tolerance_type": "percentage"},
            marks=5,
        )
        # 5% of 340 is 17. 350 is within 340 +- 17
        res = evaluate_answer(q, {"numerical_value": 350.0})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("5.00"))

    # 22. Numerical boundary case
    def test_numerical_boundary_case(self):
        q = Question.objects.create(
            exam=self.exam,
            order=22,
            title="Numerical Boundary",
            statement="Boundary test",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 100.0, "tolerance": 2.0, "tolerance_type": "absolute"},
            marks=5,
        )
        # Exact boundary 102.0
        res = evaluate_answer(q, {"numerical_value": 102.0})
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("5.00"))

    # 23. Numerical NaN/Infinity protection
    def test_numerical_nan_infinity_protection(self):
        q = Question.objects.create(
            exam=self.exam,
            order=23,
            title="Numerical NaN",
            statement="Reject non-finite",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 10.0, "tolerance": 1.0},
            marks=5,
        )
        res_nan = evaluate_answer(q, {"numerical_value": "nan"})
        self.assertFalse(res_nan["is_correct"])
        self.assertEqual(res_nan["verdict"], "WRONG_ANSWER")

        res_inf = evaluate_answer(q, {"numerical_value": "inf"})
        self.assertFalse(res_inf["is_correct"])
        self.assertEqual(res_inf["verdict"], "WRONG_ANSWER")

    # 24. Coding dispatch
    def test_coding_dispatch(self):
        q = Question.objects.create(
            exam=self.exam,
            order=24,
            title="Coding Dispatch",
            statement="Solve",
            question_type=QuestionType.CODING,
            allowed_languages=["python3"],
            marks=10,
        )
        res = evaluate_answer(q, {"language": "python3", "code": "def f(): return 1"}, session=self.session_cse)
        self.assertEqual(res["status"], "PENDING")
        self.assertEqual(res["verdict"], "PENDING")
        self.assertEqual(res["max_score"], Decimal("10.00"))

    # 25. Coding existing judge compatibility
    def test_coding_existing_judge_compatibility(self):
        q = Question.objects.create(
            exam=self.exam,
            order=25,
            title="Coding Judged",
            statement="Solve",
            question_type=QuestionType.CODING,
            allowed_languages=["python3"],
            marks=10,
        )
        sub = Submission.objects.create(
            session=self.session_cse,
            question=q,
            language="python3",
            code="print(42)",
            verdict=SubmissionVerdict.ACCEPTED,
            score=Decimal("10.00"),
            passed_test_cases=3,
            total_test_cases=3,
        )
        res = evaluate_answer(q, {"language": "python3", "code": "print(42)"}, session=self.session_cse)
        self.assertEqual(res["status"], "EVALUATED")
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["score"], Decimal("10.00"))
        self.assertEqual(res["verdict"], "CORRECT")

    # 26. Score never exceeds max marks
    def test_score_never_exceeds_max_marks(self):
        q = Question.objects.create(
            exam=self.exam,
            order=26,
            title="Max Marks Cap",
            statement="Cap test",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "A", "is_correct": True}]},
            marks=5,
        )
        res = evaluate_answer(q, {"selected_option_id": "o1"})
        self.assertLessEqual(res["score"], q.marks)

    # 27. Negative marks behavior
    def test_negative_marks_behavior(self):
        q = Question.objects.create(
            exam=self.exam,
            order=27,
            title="Negative Marks Test",
            statement="Penalty test",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "Wrong", "is_correct": False}, {"id": "o2", "text": "Right", "is_correct": True}]},
            marks=3,
            negative_marks=Decimal("1.50"),
        )
        res = evaluate_answer(q, {"selected_option_id": "o1"})
        self.assertEqual(res["score"], Decimal("-1.50"))

    # 28. Mixed-question exam aggregation
    def test_mixed_question_exam_aggregation(self):
        # Q1: MCQ (5 marks) -> student gets correct (+5)
        q1 = Question.objects.create(
            exam=self.exam,
            order=28,
            title="Mixed Q1 MCQ",
            statement="2+2",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "a", "text": "4", "is_correct": True}]},
            marks=5,
        )
        AnswerDraft.objects.create(session=self.session_cse, question=q1, answer_payload={"selected_option_id": "a"})

        # Q2: Numerical (5 marks) -> student gets correct (+5)
        q2 = Question.objects.create(
            exam=self.exam,
            order=29,
            title="Mixed Q2 Num",
            statement="pi",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 3.14, "tolerance": 0.01},
            marks=5,
        )
        AnswerDraft.objects.create(session=self.session_cse, question=q2, answer_payload={"numerical_value": 3.14})

        # Q3: Long Answer (10 marks) -> manual review
        q3 = Question.objects.create(
            exam=self.exam,
            order=30,
            title="Mixed Q3 Long",
            statement="Essay",
            question_type=QuestionType.LONG_ANSWER,
            type_config={},
            marks=10,
        )
        AnswerDraft.objects.create(session=self.session_cse, question=q3, answer_payload={"text_answer": "My long essay answer"})

        agg = aggregate_exam_score(self.session_cse)
        self.assertEqual(agg["total_score"], 10.0)  # 5 + 5
        self.assertTrue(agg["has_pending_review"])

        self.session_cse.refresh_from_db()
        self.enr_cse.refresh_from_db()
        self.assertEqual(self.session_cse.score, Decimal("10.00"))
        self.assertEqual(self.enr_cse.final_score, Decimal("10.00"))

    # 29. Repeated evaluation idempotency
    def test_repeated_evaluation_idempotency(self):
        self.client.force_authenticate(user=self.student_cse)
        q = Question.objects.create(
            exam=self.exam,
            order=31,
            title="Idempotency Q",
            statement="Choice",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "opt_a", "text": "A", "is_correct": True}]},
            marks=5,
        )
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/submit/"
        payload = {"question_id": q.pk, "answer": {"selected_option_id": "opt_a"}, "idempotency_key": "fixed-key-123"}

        res1 = self.client.post(url, payload, format="json")
        self.assertEqual(res1.status_code, 200)

        res2 = self.client.post(url, payload, format="json")
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.data["data"].get("idempotent_replay"))

        # Database contains exactly ONE submission for this idempotency key
        self.assertEqual(Submission.objects.filter(session=self.session_cse, idempotency_key="fixed-key-123").count(), 1)

    # 30. Unauthorized client score injection rejected
    def test_unauthorized_client_score_injection_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        q = Question.objects.create(
            exam=self.exam,
            order=32,
            title="Injection Test",
            statement="No hacking",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "A", "is_correct": False}]},
            marks=5,
        )
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/submit/"
        # Client tries to inject score: 100
        payload = {"question_id": q.pk, "answer": {"selected_option_id": "o1"}, "score": 100}
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("score", str(res.data))

    # 31. Correct-answer injection rejected
    def test_correct_answer_injection_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        q = Question.objects.create(
            exam=self.exam,
            order=33,
            title="Injection Test 2",
            statement="No hacking",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "A", "is_correct": False}]},
            marks=5,
        )
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/submit/"
        # Client tries to inject correct_answer inside answer payload
        payload = {"question_id": q.pk, "answer": {"selected_option_id": "o1", "correct_answer": "o1"}}
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("correct_answer", str(res.data))

    # 32. Manual-review result persistence
    def test_manual_review_result_persistence(self):
        self.client.force_authenticate(user=self.student_cse)
        q = Question.objects.create(
            exam=self.exam,
            order=34,
            title="Manual Review Persist",
            statement="Explain consensus protocols",
            question_type=QuestionType.LONG_ANSWER,
            type_config={"rubric_guide": "Check for Raft and Paxos"},
            marks=10,
        )
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/submit/"
        payload = {"question_id": q.pk, "answer": {"text_answer": "Raft is a consensus algorithm..."}}
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)

        sub = Submission.objects.get(session=self.session_cse, question=q)
        self.assertEqual(sub.status, "PENDING_REVIEW")
        self.assertEqual(sub.verdict, SubmissionVerdict.MANUAL_REVIEW)
        self.assertIsNone(sub.score)
        self.assertEqual(sub.max_score, Decimal("10.00"))
        self.assertEqual(sub.answer_payload["text_answer"], "Raft is a consensus algorithm...")

    # 33. Unauthorized academic cohort cannot submit
    def test_unauthorized_cohort_cannot_submit(self):
        enr_ece = ExamEnrollment.objects.create(exam=self.exam, student=self.student_ece)
        session_ece = ExamSession.objects.create(
            enrollment=enr_ece,
            status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(hours=2),
        )
        q = Question.objects.create(
            exam=self.exam,
            order=35,
            title="Cohort Q",
            statement="Restricted",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "A", "is_correct": True}]},
            marks=5,
        )
        self.client.force_authenticate(user=self.student_ece)
        url = f"/api/v1/sessions/{session_ece.pk}/answers/submit/"
        res = self.client.post(url, {"question_id": q.pk, "answer": {"selected_option_id": "o1"}}, format="json")
        self.assertEqual(res.status_code, 403)

    # 34. Client branch spoof rejected
    def test_client_branch_spoof_rejected(self):
        enr_ece = ExamEnrollment.objects.create(exam=self.exam, student=self.student_ece)
        session_ece = ExamSession.objects.create(
            enrollment=enr_ece,
            status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(hours=2),
        )
        q = Question.objects.create(
            exam=self.exam,
            order=36,
            title="Spoof Q",
            statement="Restricted",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "A", "is_correct": True}]},
            marks=5,
        )
        self.client.force_authenticate(user=self.student_ece)
        url = f"/api/v1/sessions/{session_ece.pk}/answers/submit/"
        # Client tries to claim CSE program/department
        res = self.client.post(url, {"question_id": q.pk, "answer": {"selected_option_id": "o1"}, "department": "CSE"}, format="json")
        self.assertEqual(res.status_code, 403)

    # 35. Submitted / Expired session write rejected
    def test_submitted_session_write_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        self.session_cse.status = ExamSession.Status.SUBMITTED
        self.session_cse.save()
        q = Question.objects.create(
            exam=self.exam,
            order=37,
            title="Expired Q",
            statement="Restricted",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "o1", "text": "A", "is_correct": True}]},
            marks=5,
        )
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/submit/"
        res = self.client.post(url, {"question_id": q.pk, "answer": {"selected_option_id": "o1"}}, format="json")
        self.assertEqual(res.status_code, 403)

