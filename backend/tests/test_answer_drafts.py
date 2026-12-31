"""
Comprehensive Phase 10 — Stage 3 Tests: Universal Student Answer Draft & Autosave.

Covers:
1. create MCQ draft
2. update MCQ draft (idempotent)
3. create multi-select draft
4. create true/false draft
5. create fill-blank draft
6. create short-answer draft
7. create long-answer draft
8. create numerical draft
9. create coding draft
10. invalid MCQ option rejected
11. invalid multi-select option rejected
12. invalid true/false payload rejected
13. unknown fill-blank key rejected
14. oversized text rejected
15. NaN rejected
16. Infinity rejected
17. invalid numerical value rejected
18. invalid coding language rejected
19. question not belonging to exam rejected
20. question belonging to another exam rejected
21. another student's session rejected
22. unauthorized academic cohort rejected
23. client branch spoof rejected
24. inactive/expired session write rejected
25. submitted session write rejected
26. repeated autosave updates same row
27. draft recovery returns own drafts only
28. no answer keys leaked
29. coding compatibility preserved (bidirectional sync with CodeDraft)
30. atomic update behavior
"""

from decimal import Decimal
import math
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    QuestionPaper,
    Exam,
    Question,
    QuestionType,
    Difficulty,
    ExamAssignment,
    ExamEnrollment,
    TestCase as CodingTestCase,
)
from sessions.models import ExamSession, CodeDraft, AnswerDraft


class UniversalAnswerDraftTests(TestCase):
    def setUp(self):
        self.dept_cse = Department.objects.create(name="Computer Science", code="CSE")
        self.dept_ece = Department.objects.create(name="Electronics", code="ECE")
        self.prog_cse = Program.objects.create(name="B.Tech CSE", code="BTECH_CSE", department=self.dept_cse)
        self.prog_ece = Program.objects.create(name="B.Tech ECE", code="BTECH_ECE", department=self.dept_ece)

        self.subject_cse = Subject.objects.create(name="Data Structures", code="CS201", department=self.dept_cse)
        self.admin = User.objects.create_superuser("admin@univ.edu", "AdminPass123!", role="admin")

        self.student_cse = User.objects.create_user("student_cse@univ.edu", "StudentPass123!", role="student", full_name="CSE Student")
        self.student_ece = User.objects.create_user("student_ece@univ.edu", "StudentPass123!", role="student", full_name="ECE Student")
        self.other_student = User.objects.create_user("other_student@univ.edu", "StudentPass123!", role="student", full_name="Other Student")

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
        StudentAcademicEnrollment.objects.create(
            student=self.other_student,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=4,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )

        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Universal Final Exam",
            scheduled_start=now - timezone.timedelta(minutes=15),
            scheduled_end=now + timezone.timedelta(hours=3),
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

        # Another unrelated exam
        self.other_exam = Exam.objects.create(
            title="Unrelated Exam",
            scheduled_start=now - timezone.timedelta(minutes=15),
            scheduled_end=now + timezone.timedelta(hours=3),
            duration_seconds=7200,
            created_by=self.admin,
            is_published=True,
        )

        # Question on other exam
        self.other_q = Question.objects.create(
            exam=self.other_exam,
            order=1,
            title="Other Exam Q",
            statement="Foreign",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={"options": [{"id": "fx1", "text": "X", "is_correct": True}, {"id": "fx2", "text": "Y", "is_correct": False}]},
            marks=5,
        )

        # Create 1 question of each of the 8 types on self.exam
        self.q_mcq = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Q1 MCQ",
            statement="Pick option",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={
                "options": [
                    {"id": "opt_1", "text": "Option A", "is_correct": False},
                    {"id": "opt_2", "text": "Option B", "is_correct": True},
                ]
            },
            marks=5,
        )

        self.q_multi = Question.objects.create(
            exam=self.exam,
            order=2,
            title="Q2 Multi",
            statement="Pick multiple",
            question_type=QuestionType.MCQ_MULTI,
            type_config={
                "options": [
                    {"id": "m1", "text": "Multi A", "is_correct": True},
                    {"id": "m2", "text": "Multi B", "is_correct": True},
                    {"id": "m3", "text": "Multi C", "is_correct": False},
                ],
                "scoring_strategy": "all_or_nothing",
            },
            marks=5,
        )

        self.q_tf = Question.objects.create(
            exam=self.exam,
            order=3,
            title="Q3 TF",
            statement="True or False?",
            question_type=QuestionType.TRUE_FALSE,
            type_config={"correct_answer": True},
            marks=2,
        )

        self.q_fib = Question.objects.create(
            exam=self.exam,
            order=4,
            title="Q4 FIB",
            statement="Blank 1 is ___, blank 2 is ___",
            question_type=QuestionType.FILL_BLANK,
            type_config={
                "blanks": [
                    {"id": "b1", "accepted_answers": ["ans1"]},
                    {"id": "b2", "accepted_answers": ["ans2"]},
                ]
            },
            marks=5,
        )

        self.q_short = Question.objects.create(
            exam=self.exam,
            order=5,
            title="Q5 Short",
            statement="Define RAM",
            question_type=QuestionType.SHORT_ANSWER,
            type_config={"accepted_answers": ["Random Access Memory"], "match_strategy": "exact_normalized"},
            marks=5,
        )

        self.q_long = Question.objects.create(
            exam=self.exam,
            order=6,
            title="Q6 Long",
            statement="Explain Operating Systems",
            question_type=QuestionType.LONG_ANSWER,
            type_config={"min_words": 10, "max_words": 500, "rubric_guide": "Rubric guide here"},
            marks=10,
        )

        self.q_num = Question.objects.create(
            exam=self.exam,
            order=7,
            title="Q7 Num",
            statement="Value of pi to two decimals",
            question_type=QuestionType.NUMERICAL,
            type_config={"correct_value": 3.14, "tolerance": 0.01, "unit": ""},
            marks=5,
        )

        self.q_code = Question.objects.create(
            exam=self.exam,
            order=8,
            title="Q8 Code",
            statement="Return x squared",
            question_type=QuestionType.CODING,
            allowed_languages=["python3", "cpp17"],
            marks=10,
        )

        # Enroll student_cse in self.exam and create active session
        self.enr_cse = ExamEnrollment.objects.create(exam=self.exam, student=self.student_cse)
        self.session_cse = ExamSession.objects.create(
            enrollment=self.enr_cse,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timezone.timedelta(minutes=5),
            expires_at=now + timezone.timedelta(hours=2),
        )

        # Enroll other_student and create session
        self.enr_other = ExamEnrollment.objects.create(exam=self.exam, student=self.other_student)
        self.session_other = ExamSession.objects.create(
            enrollment=self.enr_other,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timezone.timedelta(minutes=5),
            expires_at=now + timezone.timedelta(hours=2),
        )

        self.client = APIClient()

    # 1. Create MCQ draft
    def test_create_mcq_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_mcq.pk,
            "answer": {"selected_option_id": "opt_2"},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["success"])
        self.assertEqual(res.data["data"]["answer"]["selected_option_id"], "opt_2")

        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_mcq)
        self.assertEqual(draft.answer_payload, {"selected_option_id": "opt_2"})

    # 2. Update MCQ draft (idempotent overwrite)
    def test_update_mcq_draft_idempotent(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_1"}}, format="json")
        res = self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_2"}}, format="json")
        self.assertEqual(res.status_code, 200)

        # Database contains exactly ONE row for (session, question)
        self.assertEqual(AnswerDraft.objects.filter(session=self.session_cse, question=self.q_mcq).count(), 1)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_mcq)
        self.assertEqual(draft.answer_payload["selected_option_id"], "opt_2")

    # 3. Create Multi-Select draft
    def test_create_multi_select_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_multi.pk,
            "answer": {"selected_option_ids": ["m1", "m2"]},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_multi)
        self.assertEqual(draft.answer_payload["selected_option_ids"], ["m1", "m2"])

    # 4. Create True/False draft
    def test_create_true_false_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_tf.pk,
            "answer": {"selected_boolean": True},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_tf)
        self.assertEqual(draft.answer_payload["selected_boolean"], True)

    # 5. Create Fill-Blank draft
    def test_create_fill_blank_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_fib.pk,
            "answer": {"answers": {"b1": "my_ans1", "b2": "my_ans2"}},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_fib)
        self.assertEqual(draft.answer_payload["answers"]["b1"], "my_ans1")

    # 6. Create Short Answer draft
    def test_create_short_answer_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_short.pk,
            "answer": {"text_answer": "Random Access Memory"},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_short)
        self.assertEqual(draft.answer_payload["text_answer"], "Random Access Memory")

    # 7. Create Long Answer draft
    def test_create_long_answer_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        essay = "An operating system manages hardware resources and provides common services for computer programs."
        payload = {
            "question_id": self.q_long.pk,
            "answer": {"text_answer": essay},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_long)
        self.assertEqual(draft.answer_payload["text_answer"], essay)

    # 8. Create Numerical draft
    def test_create_numerical_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_num.pk,
            "answer": {"numerical_value": 3.1415},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_num)
        self.assertEqual(draft.answer_payload["numerical_value"], 3.1415)

    # 9. Create Coding draft & bidirectional sync
    def test_create_coding_draft_and_sync(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_code.pk,
            "answer": {"language": "python3", "code": "def solve(x): return x * x"},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 200)

        # Verify AnswerDraft created
        draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_code)
        self.assertEqual(draft.answer_payload["code"], "def solve(x): return x * x")

        # Verify synchronized to CodeDraft
        code_draft = CodeDraft.objects.get(session=self.session_cse, question=self.q_code, language="python3")
        self.assertEqual(code_draft.code, "def solve(x): return x * x")

    # 10. Invalid MCQ option rejected
    def test_invalid_mcq_option_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        payload = {
            "question_id": self.q_mcq.pk,
            "answer": {"selected_option_id": "non_existent_opt"},
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("selected_option_id", str(res.data))

    # 11. Invalid Multi-Select option & duplicates rejected
    def test_invalid_multi_select_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"

        # Non-existent option ID
        res1 = self.client.post(url, {"question_id": self.q_multi.pk, "answer": {"selected_option_ids": ["m1", "ghost"]}}, format="json")
        self.assertEqual(res1.status_code, 400)

        # Duplicate option IDs
        res2 = self.client.post(url, {"question_id": self.q_multi.pk, "answer": {"selected_option_ids": ["m1", "m1"]}}, format="json")
        self.assertEqual(res2.status_code, 400)

    # 12. Invalid True/False payload rejected
    def test_invalid_true_false_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        res = self.client.post(url, {"question_id": self.q_tf.pk, "answer": {"selected_boolean": "true"}}, format="json")
        self.assertEqual(res.status_code, 400)

    # 13. Unknown Fill-Blank key rejected
    def test_unknown_fill_blank_key_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        res = self.client.post(url, {"question_id": self.q_fib.pk, "answer": {"answers": {"unknown_blank": "val"}}}, format="json")
        self.assertEqual(res.status_code, 400)

    # 14. Oversized text rejected
    def test_oversized_text_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"

        # Short answer > 1000 chars
        oversized_short = "a" * 1001
        res = self.client.post(url, {"question_id": self.q_short.pk, "answer": {"text_answer": oversized_short}}, format="json")
        self.assertEqual(res.status_code, 400)

        # Long answer > 20000 chars
        oversized_long = "a" * 20001
        res_long = self.client.post(url, {"question_id": self.q_long.pk, "answer": {"text_answer": oversized_long}}, format="json")
        self.assertEqual(res_long.status_code, 400)

    # 15, 16, 17. NaN, Infinity, invalid numerical rejected
    def test_invalid_numerical_values_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"

        # NaN
        res1 = self.client.post(url, {"question_id": self.q_num.pk, "answer": {"numerical_value": "nan"}}, format="json")
        self.assertEqual(res1.status_code, 400)

        # Infinity
        res2 = self.client.post(url, {"question_id": self.q_num.pk, "answer": {"numerical_value": "inf"}}, format="json")
        self.assertEqual(res2.status_code, 400)

        # String not a number
        res3 = self.client.post(url, {"question_id": self.q_num.pk, "answer": {"numerical_value": "not-a-number"}}, format="json")
        self.assertEqual(res3.status_code, 400)

    # 18. Invalid coding language rejected
    def test_invalid_coding_language_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        # Allowed on self.q_code: ["python3", "cpp17"]. "ruby" is forbidden.
        res = self.client.post(url, {"question_id": self.q_code.pk, "answer": {"language": "ruby", "code": "puts 1"}}, format="json")
        self.assertEqual(res.status_code, 400)

    # 19, 20. Question not belonging to exam rejected
    def test_question_not_belonging_to_exam_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"

        # Question on another exam
        res = self.client.post(url, {"question_id": self.other_q.pk, "answer": {"selected_option_id": "fx1"}}, format="json")
        self.assertEqual(res.status_code, 404)

        # Completely fictitious question ID
        res_fake = self.client.post(url, {"question_id": 999999, "answer": {"selected_option_id": "opt_1"}}, format="json")
        self.assertEqual(res_fake.status_code, 404)

    # 21. Another student's session rejected
    def test_another_students_session_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        # Attempt to write to other_student's session
        url = f"/api/v1/sessions/{self.session_other.pk}/answers/draft/"
        res = self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_1"}}, format="json")
        self.assertEqual(res.status_code, 403)

    # 22. Unauthorized academic cohort rejected
    def test_unauthorized_academic_cohort_rejected(self):
        # ECE student enrolled manually, but cohort is CSE
        enr_ece = ExamEnrollment.objects.create(exam=self.exam, student=self.student_ece)
        session_ece = ExamSession.objects.create(
            enrollment=enr_ece,
            status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(hours=2),
        )
        self.client.force_authenticate(user=self.student_ece)
        url = f"/api/v1/sessions/{session_ece.pk}/answers/draft/"
        res = self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_1"}}, format="json")
        self.assertEqual(res.status_code, 403)

    # 23. Client branch spoof rejected (authoritative cohort is enforced)
    def test_client_branch_spoof_rejected(self):
        self.client.force_authenticate(user=self.student_ece)
        # Student sends client branch parameter claiming CSE
        enr_ece = ExamEnrollment.objects.create(exam=self.exam, student=self.student_ece)
        session_ece = ExamSession.objects.create(
            enrollment=enr_ece,
            status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(hours=2),
        )
        url = f"/api/v1/sessions/{session_ece.pk}/answers/draft/"
        payload = {
            "question_id": self.q_mcq.pk,
            "answer": {"selected_option_id": "opt_1"},
            "department": "CSE",
            "program": "BTECH_CSE",
        }
        res = self.client.post(url, payload, format="json")
        self.assertEqual(res.status_code, 403)

    # 24. Inactive/expired session write rejected
    def test_expired_session_write_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        # Set session expires_at in the past
        self.session_cse.expires_at = timezone.now() - timezone.timedelta(minutes=5)
        self.session_cse.save()

        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        res = self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_1"}}, format="json")
        self.assertEqual(res.status_code, 403)

    # 25. Submitted session write rejected
    def test_submitted_session_write_rejected(self):
        self.client.force_authenticate(user=self.student_cse)
        self.session_cse.status = ExamSession.Status.SUBMITTED
        self.session_cse.save()

        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        res = self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_1"}}, format="json")
        self.assertEqual(res.status_code, 403)

    # 26. Repeated autosave updates same row
    def test_repeated_autosave_updates_same_row(self):
        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/draft/"
        for i in range(1, 4):
            self.client.post(url, {"question_id": self.q_mcq.pk, "answer": {"selected_option_id": "opt_1"}}, format="json")

        self.assertEqual(AnswerDraft.objects.filter(session=self.session_cse, question=self.q_mcq).count(), 1)

    # 27, 28. Draft recovery returns own drafts only without leaking answer keys
    def test_draft_recovery_isolation_and_no_leakage(self):
        # Create drafts for student_cse
        AnswerDraft.objects.create(session=self.session_cse, question=self.q_mcq, answer_payload={"selected_option_id": "opt_2"})
        AnswerDraft.objects.create(session=self.session_cse, question=self.q_tf, answer_payload={"selected_boolean": True})

        # Create draft for other_student
        AnswerDraft.objects.create(session=self.session_other, question=self.q_mcq, answer_payload={"selected_option_id": "opt_1"})

        self.client.force_authenticate(user=self.student_cse)
        url = f"/api/v1/sessions/{self.session_cse.pk}/answers/drafts/"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["success"])
        data = res.data["data"]

        # Only returns student_cse's 2 drafts
        self.assertEqual(len(data), 2)
        question_ids = [d["question_id"] for d in data]
        self.assertIn(self.q_mcq.pk, question_ids)
        self.assertIn(self.q_tf.pk, question_ids)

        # Verify no answer keys, explanations, or hidden tests leaked
        for item in data:
            raw_str = str(item)
            self.assertNotIn("is_correct", raw_str)
            self.assertNotIn("correct_answer", raw_str)
            self.assertNotIn("explanation", raw_str)
            self.assertNotIn("rubric_guide", raw_str)

    # 29. Coding bridge: legacy autosave synchronizes to AnswerDraft
    def test_legacy_autosave_synchronizes_to_answer_draft(self):
        self.client.force_authenticate(user=self.student_cse)
        legacy_url = "/api/v1/sessions/autosave/"
        payload = {
            "question_id": self.q_code.pk,
            "language": "python3",
            "code": "print('hello from legacy')",
        }
        res = self.client.post(legacy_url, payload, format="json")
        self.assertEqual(res.status_code, 200)

        # CodeDraft exists
        code_draft = CodeDraft.objects.get(session=self.session_cse, question=self.q_code, language="python3")
        self.assertEqual(code_draft.code, "print('hello from legacy')")

        # AnswerDraft synchronized
        answer_draft = AnswerDraft.objects.get(session=self.session_cse, question=self.q_code)
        self.assertEqual(answer_draft.answer_payload["language"], "python3")
        self.assertEqual(answer_draft.answer_payload["code"], "print('hello from legacy')")
