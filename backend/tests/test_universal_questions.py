"""
Comprehensive Phase 10 Tests for Universal Question Engine (Stage 1 & Stage 2).

Test coverage:
1. MODEL & VALIDATION (20+ tests):
   - Coding backward compatibility
   - MCQ single valid and error cases
   - MCQ multi valid and error cases
   - True/False valid and error cases
   - Fill in Blank valid and error cases
   - Short Answer valid and error cases
   - Long Answer valid and error cases
   - Numerical valid and error cases (finite, NaN, Inf, tolerance)
   - Negative marks validation (0 <= negative_marks <= marks)

2. SNAPSHOT & VERSIONING (9+ tests):
   - Single-type snapshot
   - Mixed-question snapshot (all 8 types)
   - Exam cloning preserves type_config, marks, negative_marks, difficulty, explanation
   - Editing master question does not mutate exam cloned copy
   - Coding test cases preserved

3. SECURITY & SANITIZATION (11+ tests):
   - Student cannot see MCQ answer keys
   - Student cannot see multi-select answer keys
   - Student cannot see true/false answer key
   - Student cannot see fill-blank accepted answers
   - Student cannot see short-answer accepted answers or keywords
   - Student cannot see long-answer rubric guide
   - Student cannot see numerical correct value or tolerance
   - Student cannot see hidden coding test cases
   - Student cannot see explanation
   - Faculty scope remains enforced on question CRUD
   - Academic cohort restrictions remain strictly enforced
"""

from decimal import Decimal
import math
from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    QuestionPaper,
    QuestionPaperVersion,
    Exam,
    Question,
    TestCase as CodingTestCase,
    QuestionType,
    Difficulty,
    PaperStatus,
    ExamAssignment,
)
from exams.validators import (
    validate_question_config,
    sanitize_type_config_for_student,
)
from exams.serializers import (
    QuestionAdminSerializer,
    QuestionStudentSerializer,
    QuestionCreateSerializer,
)


class UniversalQuestionModelAndValidationTests(TestCase):
    """Unit tests for Question model and modular type validators."""

    def setUp(self):
        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.subject = Subject.objects.create(name="Data Structures", code="CS201", department=self.dept)
        self.faculty = User.objects.create_user(
            email="prof.sharma@university.edu",
            password="FacultyPassword123!",
            role="faculty",
            full_name="Prof Sharma",
        )
        self.paper = QuestionPaper.objects.create(
            title="Midterm Exam Master",
            subject=self.subject,
            department=self.dept,
            created_by=self.faculty,
            total_marks=100,
        )

    # 1. Coding backward compatibility
    def test_coding_backward_compatible(self):
        q = Question.objects.create(
            paper=self.paper,
            order=1,
            title="Two Sum Problem",
            statement="Find indices of two numbers that add up to target.",
            time_limit_ms=2000,
            memory_limit_mb=256,
            marks=10,
        )
        self.assertEqual(q.question_type, QuestionType.CODING)
        self.assertEqual(q.negative_marks, Decimal("0.00"))
        self.assertEqual(q.difficulty, Difficulty.MEDIUM)
        self.assertEqual(q.type_config, {})
        self.assertEqual(q.explanation, "")
        q.clean()  # Must not raise

        tc = CodingTestCase.objects.create(
            question=q,
            input_data="4\n2 7 11 15\n9",
            expected_output="0 1",
            is_hidden=True,
            order=1,
        )
        self.assertEqual(q.test_cases.count(), 1)
        self.assertTrue(tc.is_hidden)

    # 2. MCQ Single Choice Valid
    def test_mcq_single_valid(self):
        config = {
            "options": [
                {"id": "opt_1", "text": "O(1)", "is_correct": False},
                {"id": "opt_2", "text": "O(log n)", "is_correct": True},
                {"id": "opt_3", "text": "O(n)", "is_correct": False},
                {"id": "opt_4", "text": "O(n^2)", "is_correct": False},
            ],
            "shuffle_options": True,
        }
        q = Question(
            paper=self.paper,
            order=2,
            title="Binary Search Complexity",
            statement="What is the worst-case time complexity of binary search?",
            question_type=QuestionType.MCQ_SINGLE,
            type_config=config,
            marks=2,
            negative_marks=Decimal("0.50"),
            difficulty=Difficulty.EASY,
        )
        q.clean()
        q.save()
        self.assertEqual(q.question_type, "mcq_single")
        self.assertEqual(len(q.type_config["options"]), 4)

    # 3. MCQ Single Zero Correct Rejected
    def test_mcq_single_zero_correct_rejected(self):
        config = {
            "options": [
                {"id": "opt_1", "text": "Option A", "is_correct": False},
                {"id": "opt_2", "text": "Option B", "is_correct": False},
            ]
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.MCQ_SINGLE, config)

    # 4. MCQ Single Multiple Correct Rejected
    def test_mcq_single_multiple_correct_rejected(self):
        config = {
            "options": [
                {"id": "opt_1", "text": "Option A", "is_correct": True},
                {"id": "opt_2", "text": "Option B", "is_correct": True},
            ]
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.MCQ_SINGLE, config)

    # 5. MCQ Single Duplicate Option IDs Rejected
    def test_mcq_single_duplicate_option_ids_rejected(self):
        config = {
            "options": [
                {"id": "opt_1", "text": "Option A", "is_correct": True},
                {"id": "opt_1", "text": "Option B", "is_correct": False},
            ]
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.MCQ_SINGLE, config)

    # 6. MCQ Multi Valid
    def test_mcq_multi_valid(self):
        config = {
            "options": [
                {"id": "opt_1", "text": "TCP is connection-oriented", "is_correct": True},
                {"id": "opt_2", "text": "UDP guarantees delivery", "is_correct": False},
                {"id": "opt_3", "text": "TCP has flow control", "is_correct": True},
            ],
            "scoring_strategy": "proportional",
        }
        validate_question_config(QuestionType.MCQ_MULTI, config)

    # 7. MCQ Multi Zero Correct Rejected
    def test_mcq_multi_zero_correct_rejected(self):
        config = {
            "options": [
                {"id": "opt_1", "text": "Option A", "is_correct": False},
                {"id": "opt_2", "text": "Option B", "is_correct": False},
            ]
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.MCQ_MULTI, config)

    # 8. True / False Valid
    def test_true_false_valid(self):
        config_true = {"correct_answer": True}
        validate_question_config(QuestionType.TRUE_FALSE, config_true)
        config_false = {"correct_answer": False}
        validate_question_config(QuestionType.TRUE_FALSE, config_false)

    def test_true_false_invalid_type_rejected(self):
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.TRUE_FALSE, {"correct_answer": "true"})
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.TRUE_FALSE, {"correct_answer": 1})

    # 9. Fill in the Blank Valid
    def test_fill_blank_valid(self):
        config = {
            "blanks": [
                {
                    "id": "blank_1",
                    "accepted_answers": ["polymorphism", "dynamic dispatch"],
                    "case_sensitive": False,
                    "ignore_whitespace": True,
                }
            ]
        }
        validate_question_config(QuestionType.FILL_BLANK, config)

    # 10. Fill Blank No Accepted Answers Rejected
    def test_fill_blank_no_accepted_answers_rejected(self):
        config = {
            "blanks": [
                {
                    "id": "blank_1",
                    "accepted_answers": [],
                }
            ]
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.FILL_BLANK, config)

    # 11. Short Answer Valid
    def test_short_answer_valid(self):
        config = {
            "accepted_answers": ["HTTP", "Hypertext Transfer Protocol"],
            "match_strategy": "exact_normalized",
            "case_sensitive": False,
        }
        validate_question_config(QuestionType.SHORT_ANSWER, config)

    # 12. Short Answer Invalid Match Strategy Rejected
    def test_short_answer_invalid_match_strategy_rejected(self):
        config = {
            "accepted_answers": ["HTTP"],
            "match_strategy": "fuzzy_ai",
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.SHORT_ANSWER, config)

    def test_short_answer_invalid_regex_rejected(self):
        config = {
            "accepted_answers": ["[unclosed-bracket"],
            "match_strategy": "regex",
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.SHORT_ANSWER, config)

    # 13. Long Answer Valid
    def test_long_answer_valid(self):
        config = {
            "min_words": 100,
            "max_words": 500,
            "rubric_guide": "Evaluate explanation of ACID transactions.",
            "requires_manual_grading": True,
        }
        validate_question_config(QuestionType.LONG_ANSWER, config)

    # 14. Long Answer Invalid Word Limits Rejected
    def test_long_answer_invalid_word_limits_rejected(self):
        config = {
            "min_words": 500,
            "max_words": 100,
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.LONG_ANSWER, config)

    # 15. Numerical Valid
    def test_numerical_valid(self):
        config = {
            "correct_value": 9.81,
            "tolerance": 0.05,
            "tolerance_type": "absolute",
            "unit": "m/s^2",
        }
        validate_question_config(QuestionType.NUMERICAL, config)

    # 16. Numerical Negative Tolerance Rejected
    def test_numerical_negative_tolerance_rejected(self):
        config = {
            "correct_value": 9.81,
            "tolerance": -0.05,
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.NUMERICAL, config)

    # 17. Numerical NaN Rejected
    def test_numerical_nan_rejected(self):
        config = {
            "correct_value": float("nan"),
            "tolerance": 0.05,
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.NUMERICAL, config)

    # 18. Numerical Infinity Rejected
    def test_numerical_infinity_rejected(self):
        config = {
            "correct_value": float("inf"),
            "tolerance": 0.05,
        }
        with self.assertRaises(DRFValidationError):
            validate_question_config(QuestionType.NUMERICAL, config)

    # 19. Negative Marks <= Marks
    def test_negative_marks_less_equal_marks(self):
        # Valid: negative marks = 2.00, marks = 10
        q = Question(
            paper=self.paper,
            order=10,
            title="Q10",
            statement="Stmt",
            marks=10,
            negative_marks=Decimal("2.00"),
        )
        q.clean()  # Should not raise

        # Invalid: negative marks 15.00 > marks 10
        q_invalid = Question(
            paper=self.paper,
            order=11,
            title="Q11",
            statement="Stmt",
            marks=10,
            negative_marks=Decimal("15.00"),
        )
        with self.assertRaises(DjangoValidationError):
            q_invalid.clean()

    # 20. Negative Marks Cannot Be Negative
    def test_negative_marks_cannot_be_negative(self):
        q = Question(
            paper=self.paper,
            order=12,
            title="Q12",
            statement="Stmt",
            marks=10,
            negative_marks=Decimal("-1.00"),
        )
        with self.assertRaises(DjangoValidationError):
            q.clean()


class UniversalQuestionSnapshotAndVersioningTests(TestCase):
    """Tests for QuestionPaperVersion frozen snapshots and Exam cloning across all question types."""

    def setUp(self):
        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.subject = Subject.objects.create(name="Algorithms", code="CS301", department=self.dept)
        self.admin = User.objects.create_superuser("admin@university.edu", "AdminPass123!", role="admin")
        self.paper = QuestionPaper.objects.create(
            title="All Question Types Master Paper",
            subject=self.subject,
            department=self.dept,
            created_by=self.admin,
            total_marks=80,
        )

        # Create 1 question of each of the 8 types
        # 1. MCQ Single
        Question.objects.create(
            paper=self.paper,
            order=1,
            title="Q1 MCQ Single",
            statement="Pick one",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "1", "text": "A", "is_correct": True}, {"id": "2", "text": "B", "is_correct": False}]},
            marks=5,
            negative_marks=Decimal("1.00"),
            difficulty=Difficulty.EASY,
            explanation="Explanation for Q1",
        )
        # 2. MCQ Multi
        Question.objects.create(
            paper=self.paper,
            order=2,
            title="Q2 MCQ Multi",
            statement="Pick multiple",
            question_type=QuestionType.MCQ_MULTI,
            type_config={"options": [{"id": "1", "text": "A", "is_correct": True}, {"id": "2", "text": "B", "is_correct": True}], "scoring_strategy": "all_or_nothing"},
            marks=5,
            negative_marks=Decimal("1.00"),
            difficulty=Difficulty.MEDIUM,
            explanation="Explanation for Q2",
        )
        # 3. True/False
        Question.objects.create(
            paper=self.paper,
            order=3,
            title="Q3 True False",
            statement="Is this true?",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": True},
            marks=2,
            negative_marks=Decimal("0.50"),
            difficulty=Difficulty.EASY,
            explanation="Explanation for Q3",
        )
        # 4. Fill Blank
        Question.objects.create(
            paper=self.paper,
            order=4,
            title="Q4 Fill Blank",
            statement="Fill the ___",
            question_type=QuestionType.FILL_BLANK,
            type_config={"blanks": [{"id": "b1", "accepted_answers": ["blank"]}]},
            marks=3,
            negative_marks=Decimal("0.00"),
            difficulty=Difficulty.MEDIUM,
            explanation="Explanation for Q4",
        )
        # 5. Short Answer
        Question.objects.create(
            paper=self.paper,
            order=5,
            title="Q5 Short Answer",
            statement="Define HTTP",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={"accepted_answers": ["HTTP"], "match_strategy": "exact_normalized"},
            marks=5,
            negative_marks=Decimal("0.00"),
            difficulty=Difficulty.MEDIUM,
            explanation="Explanation for Q5",
        )
        # 6. Long Answer
        Question.objects.create(
            paper=self.paper,
            order=6,
            title="Q6 Long Answer",
            statement="Explain MapReduce",
            question_type=QuestionType.LONG_ANSWER,
            type_config={"min_words": 100, "max_words": 500, "rubric_guide": "Check architecture details."},
            marks=15,
            negative_marks=Decimal("0.00"),
            difficulty=Difficulty.HARD,
            explanation="Explanation for Q6",
        )
        # 7. Numerical
        Question.objects.create(
            paper=self.paper,
            order=7,
            title="Q7 Numerical",
            statement="Compute speed of light in 10^8 m/s",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 3.0, "tolerance": 0.01, "tolerance_type": "absolute", "unit": "10^8 m/s"},
            marks=5,
            negative_marks=Decimal("1.00"),
            difficulty=Difficulty.EASY,
            explanation="Explanation for Q7",
        )
        # 8. Coding
        q_code = Question.objects.create(
            paper=self.paper,
            order=8,
            title="Q8 Coding",
            statement="Print Hello World",
            question_type=QuestionType.CODING,
            type_config={"starter_code": {"python": "print('hello')"}},
            marks=40,
            negative_marks=Decimal("0.00"),
            difficulty=Difficulty.HARD,
            explanation="Explanation for Q8",
        )
        CodingTestCase.objects.create(
            question=q_code,
            input_data="",
            expected_output="Hello World",
            is_hidden=True,
            order=1,
        )

    # 21, 22, 23. Snapshot creation preserving all 8 types
    def test_mixed_question_snapshot_all_8_types(self):
        snapshot_version = self.paper.create_version_snapshot(self.admin)
        self.assertEqual(snapshot_version.version_number, 1)
        questions_in_snapshot = snapshot_version.snapshot["questions"]
        self.assertEqual(len(questions_in_snapshot), 8)

        # Check types preserved
        recorded_types = [q["question_type"] for q in questions_in_snapshot]
        expected_types = [
            "mcq_single",
            "mcq_multi",
            "true_false",
            "fill_blank",
            "short_answer",
            "long_answer",
            "numerical",
            "coding",
        ]
        self.assertEqual(recorded_types, expected_types)

        # Check type_config and negative marks preserved
        for q in questions_in_snapshot:
            self.assertIn("type_config", q)
            self.assertIn("negative_marks", q)
            self.assertIn("difficulty", q)
            self.assertIn("explanation", q)

    # 24, 25, 26, 27, 28, 29. Exam population and immutability
    def test_exam_cloning_and_immutability(self):
        self.paper.create_version_snapshot(self.admin)
        self.paper.status = PaperStatus.APPROVED
        self.paper.save()

        now = timezone.now()
        exam = Exam.objects.create(
            title="Midterm 2026",
            scheduled_start=now + timezone.timedelta(hours=1),
            scheduled_end=now + timezone.timedelta(hours=4),
            duration_seconds=3600,
            created_by=self.admin,
        )

        exam.populate_from_paper(self.paper, version_number=1)
        cloned_questions = exam.questions.order_by("order")
        self.assertEqual(cloned_questions.count(), 8)

        # Verify attributes on cloned questions
        q1_clone = cloned_questions.get(order=1)
        self.assertEqual(q1_clone.question_type, QuestionType.MCQ_SINGLE)
        self.assertEqual(q1_clone.marks, 5)
        self.assertEqual(q1_clone.negative_marks, Decimal("1.00"))
        self.assertEqual(q1_clone.difficulty, Difficulty.EASY)
        self.assertEqual(len(q1_clone.type_config["options"]), 2)
        self.assertIsNone(q1_clone.paper)
        self.assertEqual(q1_clone.exam, exam)

        # Coding question testcases cloned
        q8_clone = cloned_questions.get(order=8)
        self.assertEqual(q8_clone.question_type, QuestionType.CODING)
        self.assertEqual(q8_clone.test_cases.count(), 1)
        self.assertTrue(q8_clone.test_cases.first().is_hidden)

        # Immutability verification: Editing master question does NOT modify exam cloned question
        master_q1 = self.paper.questions.get(order=1)
        master_q1.title = "TAMPERED TITLE BY FACULTY"
        master_q1.marks = 99
        master_q1.negative_marks = Decimal("0.00")
        master_q1.type_config = {"options": [{"id": "99", "text": "Hacked", "is_correct": True}, {"id": "100", "text": "Hacked 2", "is_correct": False}]}
        master_q1.save()

        q1_clone.refresh_from_db()
        self.assertEqual(q1_clone.title, "Q1 MCQ Single")
        self.assertEqual(q1_clone.marks, 5)
        self.assertEqual(q1_clone.negative_marks, Decimal("1.00"))
        self.assertEqual(q1_clone.type_config["options"][0]["text"], "A")


class UniversalQuestionSecurityAndSanitizationTests(TestCase):
    """Tests guaranteeing student endpoints never expose answer keys, rubrics, or hidden test cases."""

    def setUp(self):
        self.dept_cse = Department.objects.create(name="Computer Science", code="CSE")
        self.dept_ece = Department.objects.create(name="Electronics", code="ECE")
        self.prog_cse = Program.objects.create(name="B.Tech CSE", code="BTECH_CSE", department=self.dept_cse)
        self.prog_ece = Program.objects.create(name="B.Tech ECE", code="BTECH_ECE", department=self.dept_ece)
        self.subject_cse = Subject.objects.create(name="Data Structures", code="CS201", department=self.dept_cse)

        self.admin = User.objects.create_superuser("admin@univ.edu", "AdminPass123!", role="admin")
        self.faculty_cse = User.objects.create_user("prof_cse@univ.edu", "ProfPass123!", role="faculty", full_name="Prof CSE")
        self.faculty_ece = User.objects.create_user("prof_ece@univ.edu", "ProfPass123!", role="faculty", full_name="Prof ECE")

        self.student_cse = User.objects.create_user("student_cse@univ.edu", "StudentPass123!", role="student", full_name="Student CSE")
        self.student_ece = User.objects.create_user("student_ece@univ.edu", "StudentPass123!", role="student", full_name="Student ECE")

        # Academic enrollments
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
            title="Live Universal Exam",
            scheduled_start=now - timezone.timedelta(minutes=10),
            scheduled_end=now + timezone.timedelta(hours=2),
            duration_seconds=7200,
            created_by=self.admin,
            is_published=True,
        )
        # Assign only to CSE
        ExamAssignment.objects.create(
            exam=self.exam,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=4,
            academic_year="2026-27",
        )

        # Questions of each type on this exam
        self.q_mcq = Question.objects.create(
            exam=self.exam,
            order=1,
            title="MCQ Question",
            statement="Select the correct answer",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={
                "options": [
                    {"id": "opt_1", "text": "Wrong", "is_correct": False},
                    {"id": "opt_2", "text": "Correct Secret", "is_correct": True},
                ]
            },
            explanation="Secret explanation why opt_2 is correct",
            marks=5,
        )

        self.q_multi = Question.objects.create(
            exam=self.exam,
            order=2,
            title="Multi Select Question",
            statement="Select multiple",
            question_type=QuestionType.MCQ_MULTI,
            type_config={
                "options": [
                    {"id": "m1", "text": "A Correct", "is_correct": True},
                    {"id": "m2", "text": "B Wrong", "is_correct": False},
                ]
            },
            explanation="Secret explanation for multi",
            marks=5,
        )

        self.q_tf = Question.objects.create(
            exam=self.exam,
            order=3,
            title="True False Question",
            statement="Is Earth flat?",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": False},
            explanation="Earth is an oblate spheroid",
            marks=2,
        )

        self.q_fib = Question.objects.create(
            exam=self.exam,
            order=4,
            title="FIB Question",
            statement="CPU stands for ___",
            question_type=QuestionType.FILL_BLANK,
            type_config={"blanks": [{"id": "b1", "accepted_answers": ["Central Processing Unit", "CPU"]}]},
            explanation="Secret FIB explanation",
            marks=5,
        )

        self.q_short = Question.objects.create(
            exam=self.exam,
            order=5,
            title="Short Answer Question",
            statement="Define DNS",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={
                "accepted_answers": ["Domain Name System"],
                "keywords": ["Domain", "Name", "System"],
                "match_strategy": "exact_normalized",
            },
            marks=5,
        )

        self.q_long = Question.objects.create(
            exam=self.exam,
            order=6,
            title="Long Answer Question",
            statement="Discuss relational vs non-relational databases",
            question_type=QuestionType.LONG_ANSWER,
            type_config={"min_words": 100, "max_words": 500, "rubric_guide": "Award 5 marks for CAP theorem discussion."},
            marks=10,
        )

        self.q_num = Question.objects.create(
            exam=self.exam,
            order=7,
            title="Numerical Question",
            statement="Calculate gravitational acceleration",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 9.80665, "tolerance": 0.05, "unit": "m/s^2"},
            marks=5,
        )

        self.q_code = Question.objects.create(
            exam=self.exam,
            order=8,
            title="Coding Question",
            statement="Write a function",
            question_type=QuestionType.CODING,
            type_config={"starter_code": {"python": "def solution(): pass"}},
            marks=10,
        )
        CodingTestCase.objects.create(
            question=self.q_code,
            input_data="sample_in",
            expected_output="sample_out",
            is_hidden=False,
            order=1,
        )
        CodingTestCase.objects.create(
            question=self.q_code,
            input_data="hidden_in",
            expected_output="hidden_out",
            is_hidden=True,
            order=2,
        )

    # 30. Student cannot see MCQ answer
    def test_student_cannot_see_mcq_answer(self):
        data = QuestionStudentSerializer(self.q_mcq).data
        for opt in data["type_config"]["options"]:
            self.assertNotIn("is_correct", opt)
        self.assertNotIn("explanation", data)

    # 31. Student cannot see multi-select answer
    def test_student_cannot_see_multi_select_answer(self):
        data = QuestionStudentSerializer(self.q_multi).data
        for opt in data["type_config"]["options"]:
            self.assertNotIn("is_correct", opt)
        self.assertNotIn("explanation", data)

    # 32. Student cannot see true/false answer
    def test_student_cannot_see_true_false_answer(self):
        data = QuestionStudentSerializer(self.q_tf).data
        self.assertNotIn("correct_answer", data["type_config"])
        self.assertNotIn("explanation", data)

    # 33. Student cannot see fill-blank answers
    def test_student_cannot_see_fill_blank_answers(self):
        data = QuestionStudentSerializer(self.q_fib).data
        for blank in data["type_config"]["blanks"]:
            self.assertNotIn("accepted_answers", blank)
        self.assertNotIn("explanation", data)

    # 34. Student cannot see short-answer answers or keywords
    def test_student_cannot_see_short_answer_answers(self):
        data = QuestionStudentSerializer(self.q_short).data
        self.assertNotIn("accepted_answers", data["type_config"])
        self.assertNotIn("keywords", data["type_config"])

    # 35. Student cannot see long-answer rubric
    def test_student_cannot_see_long_answer_rubric(self):
        data = QuestionStudentSerializer(self.q_long).data
        self.assertNotIn("rubric_guide", data["type_config"])
        self.assertEqual(data["type_config"]["min_words"], 100)
        self.assertEqual(data["type_config"]["max_words"], 500)

    # 36. Student cannot see numerical answer or tolerance
    def test_student_cannot_see_numerical_answer_and_tolerance(self):
        data = QuestionStudentSerializer(self.q_num).data
        self.assertNotIn("correct_value", data["type_config"])
        self.assertNotIn("tolerance", data["type_config"])
        self.assertEqual(data["type_config"]["unit"], "m/s^2")

    # 37. Student cannot see hidden coding tests
    def test_student_cannot_see_hidden_coding_tests(self):
        data = QuestionStudentSerializer(self.q_code).data
        sample_tests = data["sample_test_cases"]
        self.assertEqual(len(sample_tests), 1)
        self.assertEqual(sample_tests[0]["input_data"], "sample_in")
        self.assertNotIn("hidden_in", [tc["input_data"] for tc in sample_tests])

    # 38. Faculty scope remains enforced on question endpoints
    def test_faculty_scope_remains_enforced(self):
        client = APIClient()
        # Create paper in CSE
        paper_cse = QuestionPaper.objects.create(
            title="CSE Paper",
            subject=self.subject_cse,
            department=self.dept_cse,
            created_by=self.faculty_cse,
            total_marks=50,
        )

        # Faculty from ECE attempts to add a question to CSE paper
        client.force_authenticate(user=self.faculty_ece)
        payload = {
            "title": "Unauthorized Question",
            "statement": "Hacked",
            "question_type": "mcq_single",
            "type_config": {
                "options": [
                    {"id": "1", "text": "A", "is_correct": True},
                    {"id": "2", "text": "B", "is_correct": False},
                ]
            },
            "marks": 5,
            "order": 1,
        }
        res = client.post(f"/api/v1/exams/papers/{paper_cse.pk}/questions/", payload, format="json")
        self.assertEqual(res.status_code, 403)

    # 39. Student academic cohort invariant preserved
    def test_academic_cohort_invariants_preserved(self):
        from academic.services import is_student_eligible_for_exam
        # CSE student should be eligible for CSE exam
        self.assertTrue(is_student_eligible_for_exam(self.student_cse, self.exam))
        # ECE student should NOT be eligible for CSE exam
        self.assertFalse(is_student_eligible_for_exam(self.student_ece, self.exam))


class UniversalQuestionSerializerTests(TestCase):
    """Tests for QuestionCreateSerializer, QuestionAdminSerializer, and QuestionStudentSerializer."""

    def setUp(self):
        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.subject = Subject.objects.create(name="Databases", code="CS302", department=self.dept)
        self.admin = User.objects.create_superuser("admin@univ.edu", "AdminPass123!", role="admin")
        self.paper = QuestionPaper.objects.create(
            title="Database Systems Paper",
            subject=self.subject,
            department=self.dept,
            created_by=self.admin,
            total_marks=50,
        )

    def test_serializer_create_mcq_success(self):
        payload = {
            "paper": self.paper.pk,
            "order": 1,
            "title": "SQL Join Question",
            "statement": "What does INNER JOIN return?",
            "question_type": "mcq_single",
            "type_config": {
                "options": [
                    {"id": "o1", "text": "Matching rows only", "is_correct": True},
                    {"id": "o2", "text": "All rows", "is_correct": False},
                ]
            },
            "marks": 5,
            "negative_marks": Decimal("1.00"),
            "difficulty": "EASY",
            "explanation": "INNER JOIN returns only matching tuples.",
        }
        serializer = QuestionCreateSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        q = serializer.save()
        self.assertEqual(q.question_type, "mcq_single")
        self.assertEqual(q.negative_marks, Decimal("1.00"))
        self.assertEqual(q.explanation, "INNER JOIN returns only matching tuples.")

    def test_serializer_create_numerical_success(self):
        payload = {
            "paper": self.paper.pk,
            "order": 2,
            "title": "B-Tree Depth",
            "statement": "Calculate minimum depth",
            "question_type": "numerical",
            "type_config": {
                "correct_value": 4.0,
                "tolerance": 0.0,
                "tolerance_type": "absolute",
                "unit": "levels",
            },
            "marks": 4,
            "negative_marks": Decimal("0.00"),
        }
        serializer = QuestionCreateSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        q = serializer.save()
        self.assertEqual(q.question_type, "numerical")
        self.assertEqual(q.type_config["correct_value"], 4.0)

    def test_serializer_rejects_invalid_type_config(self):
        payload = {
            "paper": self.paper.pk,
            "order": 3,
            "title": "Bad MCQ",
            "statement": "Stmt",
            "question_type": "mcq_single",
            "type_config": {
                "options": [
                    {"id": "o1", "text": "Opt 1", "is_correct": False},
                    {"id": "o2", "text": "Opt 2", "is_correct": False},  # 0 correct!
                ]
            },
            "marks": 5,
        }
        serializer = QuestionCreateSerializer(data=payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn("type_config", serializer.errors)

    def test_serializer_rejects_negative_negative_marks(self):
        payload = {
            "paper": self.paper.pk,
            "order": 4,
            "title": "Negative Pen",
            "statement": "Stmt",
            "question_type": "mcq_single",
            "type_config": {
                "options": [
                    {"id": "o1", "text": "Opt 1", "is_correct": True},
                    {"id": "o2", "text": "Opt 2", "is_correct": False},
                ]
            },
            "marks": 5,
            "negative_marks": Decimal("-2.00"),
        }
        serializer = QuestionCreateSerializer(data=payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn("negative_marks", serializer.errors)

    def test_serializer_rejects_excessive_negative_marks(self):
        payload = {
            "paper": self.paper.pk,
            "order": 5,
            "title": "Excessive Pen",
            "statement": "Stmt",
            "question_type": "mcq_single",
            "type_config": {
                "options": [
                    {"id": "o1", "text": "Opt 1", "is_correct": True},
                    {"id": "o2", "text": "Opt 2", "is_correct": False},
                ]
            },
            "marks": 5,
            "negative_marks": Decimal("10.00"),
        }
        serializer = QuestionCreateSerializer(data=payload)
        self.assertFalse(serializer.is_valid())
        self.assertIn("negative_marks", serializer.errors)

    def test_admin_serializer_exposes_answers_and_explanation(self):
        q = Question.objects.create(
            paper=self.paper,
            order=6,
            title="Admin View Q",
            statement="Statement",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": True},
            explanation="Secret explanation",
            marks=2,
            negative_marks=Decimal("0.50"),
        )
        data = QuestionAdminSerializer(q).data
        self.assertEqual(data["question_type"], "true_false")
        self.assertEqual(data["type_config"]["correct_answer"], True)
        self.assertEqual(data["explanation"], "Secret explanation")
        self.assertEqual(Decimal(str(data["negative_marks"])), Decimal("0.50"))

    def test_student_serializer_excludes_explanation_and_sanitizes(self):
        q = Question.objects.create(
            paper=self.paper,
            order=7,
            title="Student View Q",
            statement="Statement",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": True},
            explanation="Secret explanation",
            marks=2,
            negative_marks=Decimal("0.50"),
        )
        data = QuestionStudentSerializer(q).data
        self.assertNotIn("explanation", data)
        self.assertNotIn("correct_answer", data["type_config"])
        self.assertEqual(data["question_type"], "true_false")
        self.assertEqual(Decimal(str(data["negative_marks"])), Decimal("0.50"))

