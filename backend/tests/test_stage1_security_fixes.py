"""
Student Portal Stage 1 — Security & Correctness Tests
======================================================

Covers:
  Fix 2 — QuestionStudentSerializer / sanitize_type_config_for_student
           must strip ALL grading-internal fields server-side.

Backend-testable assertions:
  * All answer keys are absent from student API responses.
  * All grading-evaluation metadata is absent from student API responses.
  * Safe (display-only) fields are preserved for UX.
  * Admin serializer still exposes everything.
  * Existing anti-leakage tests remain green.
"""

import copy
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import Department, Subject
from exams.models import (
    Exam,
    Question,
    TestCase as CodingTestCase,
    QuestionType,
    QuestionPaper,
    ExamEnrollment,
)
from exams.validators import sanitize_type_config_for_student
from exams.serializers import QuestionStudentSerializer, QuestionAdminSerializer


def _sanitize(q_type, config):
    return sanitize_type_config_for_student(q_type, copy.deepcopy(config))


class SanitizeTypeConfigStudentTests(TestCase):
    """Direct unit tests for sanitize_type_config_for_student."""

    def test_mcq_single_strips_is_correct(self):
        config = {"options": [
            {"id": "a", "text": "Paris", "is_correct": True},
            {"id": "b", "text": "Berlin", "is_correct": False},
        ]}
        result = _sanitize("mcq_single", config)
        for opt in result["options"]:
            self.assertNotIn("is_correct", opt)
        self.assertEqual(result["options"][0]["text"], "Paris")

    def test_mcq_multi_strips_is_correct(self):
        config = {"options": [
            {"id": "a", "text": "A", "is_correct": True},
            {"id": "b", "text": "B", "is_correct": False},
        ]}
        result = _sanitize("mcq_multi", config)
        for opt in result["options"]:
            self.assertNotIn("is_correct", opt)

    def test_true_false_strips_correct_answer(self):
        result = _sanitize("true_false", {"correct_answer": True, "hint": "think again"})
        self.assertNotIn("correct_answer", result)
        self.assertIn("hint", result)

    def test_fill_blank_strips_accepted_answers_and_strategy(self):
        config = {"blanks": [
            {"id": "b1", "accepted_answers": ["hello"], "match_strategy": "exact_normalized", "case_sensitive": False},
            {"id": "b2", "accepted_answers": ["^world$"], "match_strategy": "regex", "case_sensitive": True},
        ]}
        result = _sanitize("fill_blank", config)
        for blank in result["blanks"]:
            self.assertNotIn("accepted_answers", blank)
            self.assertNotIn("match_strategy", blank)
            self.assertNotIn("case_sensitive", blank)
            self.assertIn("id", blank)

    def test_short_answer_strips_all_grading_metadata(self):
        config = {
            "accepted_answers": ["^[A-Z][a-z]+$"],
            "match_strategy": "regex",
            "case_sensitive": False,
            "keywords": ["noun"],
        }
        result = _sanitize("short_answer", config)
        self.assertNotIn("accepted_answers", result)
        self.assertNotIn("match_strategy", result)
        self.assertNotIn("case_sensitive", result)
        self.assertNotIn("keywords", result)

    def test_long_answer_strips_rubric_and_flag(self):
        config = {"min_words": 100, "max_words": 500, "rubric_guide": "secret", "requires_manual_grading": True}
        result = _sanitize("long_answer", config)
        self.assertNotIn("rubric_guide", result)
        self.assertNotIn("requires_manual_grading", result)
        self.assertEqual(result["min_words"], 100)
        self.assertEqual(result["max_words"], 500)

    def test_numerical_strips_correct_value_tolerance_and_type(self):
        config = {"correct_value": 9.81, "tolerance": 0.05, "tolerance_type": "absolute", "unit": "m/s2"}
        result = _sanitize("numerical", config)
        self.assertNotIn("correct_value", result)
        self.assertNotIn("tolerance", result)
        self.assertNotIn("tolerance_type", result)
        self.assertEqual(result["unit"], "m/s2")

    def test_numerical_percentage_type_stripped(self):
        config = {"correct_value": 42.0, "tolerance": 5.0, "tolerance_type": "percentage"}
        result = _sanitize("numerical", config)
        self.assertNotIn("tolerance_type", result)

    def test_coding_strips_hidden_fields(self):
        config = {
            "starter_code": "# write here",
            "hidden_solution": "secret",
            "solution_code": "also secret",
            "private_tests": [{"input": "x", "output": "y"}],
            "rubric_guide": "rubric",
        }
        result = _sanitize("coding", config)
        self.assertNotIn("hidden_solution", result)
        self.assertNotIn("solution_code", result)
        self.assertNotIn("private_tests", result)
        self.assertNotIn("rubric_guide", result)
        self.assertEqual(result["starter_code"], "# write here")

    def test_sql_strips_hidden_fields(self):
        config = {"starter_code": "SELECT", "hidden_solution": "secret", "private_tests": []}
        result = _sanitize("sql", config)
        self.assertNotIn("hidden_solution", result)
        self.assertNotIn("private_tests", result)

    def test_django_strips_hidden_fields(self):
        config = {
            "starter_files": [{"path": "views.py", "content": "# ok"}],
            "hidden_solution": "secret views",
            "private_tests": [],
        }
        result = _sanitize("django", config)
        self.assertNotIn("hidden_solution", result)
        self.assertNotIn("private_tests", result)
        self.assertIn("starter_files", result)

    def test_non_dict_returns_empty(self):
        self.assertEqual(_sanitize("mcq_single", None), {})
        self.assertEqual(_sanitize("numerical", "bad"), {})

    def test_deepcopy_does_not_mutate_original(self):
        original = {"options": [{"id": "a", "text": "A", "is_correct": True}]}
        _sanitize("mcq_single", original)
        self.assertTrue(original["options"][0]["is_correct"])


class QuestionStudentSerializerLeakageTests(TestCase):
    """End-to-end serializer tests for all question types."""

    def setUp(self):
        self.dept = Department.objects.create(name="Sec Test Dept", code="SECDEPT")
        self.subject = Subject.objects.create(name="Sec Subject", code="SEC01", department=self.dept)
        self.admin = User.objects.create_superuser("secadmin@test.edu", "AdminPass123!", role="admin")
        self.paper = QuestionPaper.objects.create(
            title="Security Paper",
            subject=self.subject,
            department=self.dept,
            created_by=self.admin,
            total_marks=100,
        )

    def _q(self, order, q_type, config, **kw):
        return Question.objects.create(
            paper=self.paper, order=order, title=f"Q{order}",
            statement="stmt", question_type=q_type, type_config=config, marks=10, **kw
        )

    def test_mcq_no_is_correct(self):
        q = self._q(1, "mcq_single", {"options": [{"id": "a", "text": "Y", "is_correct": True}, {"id": "b", "text": "N", "is_correct": False}]})
        data = QuestionStudentSerializer(q).data
        for opt in data["type_config"]["options"]:
            self.assertNotIn("is_correct", opt)

    def test_fill_blank_no_grading_metadata(self):
        q = self._q(2, "fill_blank", {"blanks": [{"id": "b1", "accepted_answers": ["yes"], "match_strategy": "exact_normalized", "case_sensitive": False}]})
        data = QuestionStudentSerializer(q).data
        blank = data["type_config"]["blanks"][0]
        self.assertNotIn("accepted_answers", blank)
        self.assertNotIn("match_strategy", blank)
        self.assertNotIn("case_sensitive", blank)

    def test_short_answer_no_grading_metadata(self):
        q = self._q(3, "short_answer", {"accepted_answers": ["x"], "match_strategy": "regex", "case_sensitive": True, "keywords": ["k"]})
        data = QuestionStudentSerializer(q).data
        cfg = data["type_config"]
        self.assertNotIn("accepted_answers", cfg)
        self.assertNotIn("match_strategy", cfg)
        self.assertNotIn("case_sensitive", cfg)
        self.assertNotIn("keywords", cfg)

    def test_long_answer_no_rubric_no_flag(self):
        q = self._q(4, "long_answer", {"min_words": 50, "rubric_guide": "secret", "requires_manual_grading": True})
        data = QuestionStudentSerializer(q).data
        self.assertNotIn("rubric_guide", data["type_config"])
        self.assertNotIn("requires_manual_grading", data["type_config"])
        self.assertEqual(data["type_config"]["min_words"], 50)

    def test_numerical_no_correct_value_no_tolerance(self):
        q = self._q(5, "numerical", {"correct_value": 3.14, "tolerance": 0.01, "tolerance_type": "absolute", "unit": "rad"})
        data = QuestionStudentSerializer(q).data
        cfg = data["type_config"]
        self.assertNotIn("correct_value", cfg)
        self.assertNotIn("tolerance", cfg)
        self.assertNotIn("tolerance_type", cfg)
        self.assertEqual(cfg["unit"], "rad")

    def test_coding_no_hidden_solution(self):
        q = self._q(6, "coding", {"starter_code": "# start", "hidden_solution": "secret", "private_tests": []})
        data = QuestionStudentSerializer(q).data
        self.assertNotIn("hidden_solution", data["type_config"])
        self.assertNotIn("private_tests", data["type_config"])

    def test_no_explanation_in_student_payload(self):
        q = self._q(7, "true_false", {"correct_answer": True}, explanation="The answer is True.")
        data = QuestionStudentSerializer(q).data
        self.assertNotIn("explanation", data)
        self.assertNotIn("correct_answer", data["type_config"])

    def test_hidden_test_cases_excluded(self):
        q = self._q(8, "coding", {})
        CodingTestCase.objects.create(question=q, input_data="vis_in", expected_output="vis_out", is_hidden=False, order=1)
        CodingTestCase.objects.create(question=q, input_data="hid_in", expected_output="hid_out", is_hidden=True, order=2)
        data = QuestionStudentSerializer(q).data
        inputs = [tc["input_data"] for tc in data["sample_test_cases"]]
        self.assertIn("vis_in", inputs)
        self.assertNotIn("hid_in", inputs)

    def test_admin_serializer_still_exposes_answers(self):
        q = self._q(9, "mcq_single", {
            "options": [{"id": "a", "text": "Yes", "is_correct": True}, {"id": "b", "text": "No", "is_correct": False}]
        }, explanation="Because yes.")
        data = QuestionAdminSerializer(q).data
        self.assertTrue(data["type_config"]["options"][0]["is_correct"])
        self.assertEqual(data["explanation"], "Because yes.")

    def test_admin_numerical_exposes_correct_value(self):
        q = self._q(10, "numerical", {"correct_value": 42.0, "tolerance": 0.5, "tolerance_type": "percentage"})
        data = QuestionAdminSerializer(q).data
        self.assertEqual(data["type_config"]["correct_value"], 42.0)
        self.assertEqual(data["type_config"]["tolerance_type"], "percentage")
