"""
Test Suite: Stage 3 Extension — Question Paper Review + Feedback Workflow.

Verifies:
1. Faculty cannot see another faculty's DRAFT.
2. Faculty cannot see another faculty's SUBMITTED candidate before approval.
3. IDOR cannot expose private candidate paper.
4. Faculty can see an approved paper in their academic subject scope in Review Queue.
5. Faculty outside the subject scope cannot see the approved paper in Review Queue.
6. Author cannot review their own paper (excluded from Review Queue, review attempt returns 403).
7. Reviewer cannot edit the paper (PATCH /papers/{id}/ returns 400/403).
8. Reviewer cannot create a paper version (POST /papers/{id}/new-version/ returns 403).
9. Reviewer cannot approve the paper (POST /papers/{id}/approve/ returns 403).
10. Reviewer can create valid overall feedback and save draft (in_progress).
11. Reviewer can create valid question feedback and submit review (submitted).
12. Reviewer cannot attach feedback to a question belonging to another paper/version.
13. Reviewer cannot modify another reviewer's feedback.
14. Author can read feedback on own paper/version in Feedback Received.
15. Unrelated faculty cannot read another author's feedback.
16. Feedback remains attached to the exact paper version.
17. Creating v2 does not alter v1 feedback.
18. Existing exam snapshot remains unchanged after v2 approval.
19. Review queue properly reports review statuses: pending, in_progress, submitted.
20. Admin global review and feedback visibility.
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
)
from exams.models import (
    Exam,
    Question,
    QuestionType,
    QuestionPaper,
    QuestionPaperVersion,
    PaperStatus,
    PaperReview,
    PaperQuestionFeedback,
    ReviewStatus,
    Language,
)


class PaperReviewFeedbackWorkflowTests(TestCase):
    """Full workflow and security test suite for paper review and feedback."""

    def setUp(self):
        self.client = APIClient()

        # Users
        self.admin = User.objects.create_user(
            email="admin_rf@university.edu",
            password="AdminPass123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )
        self.faculty_author = User.objects.create_user(
            email="author_rf@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Author (DBMS Sec A)",
            role=UserRole.FACULTY,
        )
        self.faculty_reviewer_b = User.objects.create_user(
            email="reviewer_b@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Bob Reviewer (DBMS Sec B)",
            role=UserRole.FACULTY,
        )
        self.faculty_reviewer_c = User.objects.create_user(
            email="reviewer_c@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Charlie Reviewer (DBMS Sec C)",
            role=UserRole.FACULTY,
        )
        self.faculty_unrelated = User.objects.create_user(
            email="unrelated@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Unrelated (OS Faculty)",
            role=UserRole.FACULTY,
        )

        # Academic Hierarchy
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
        self.subj_os = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS302",
            name="Operating Systems",
            semester=3,
            credits=4,
        )

        # Faculty Assignments: Author -> DBMS, Reviewer B -> DBMS, Reviewer C -> DBMS, Unrelated -> OS
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_author,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_reviewer_b,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="B",
            academic_year="2026-27",
            is_active=True,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_reviewer_c,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="C",
            academic_year="2026-27",
            is_active=True,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_unrelated,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_os,
            semester=3,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )

        # 1. Approved Question Paper (v1) Authored by faculty_author
        self.approved_paper = QuestionPaper.objects.create(
            title="DBMS Midterm 2026",
            subject=self.subj_dbms,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=3,
            created_by=self.faculty_author,
            status=PaperStatus.APPROVED,
            version=1,
            total_marks=20,
            approved_by=self.admin,
            approved_at=timezone.now() - datetime.timedelta(days=2),
        )
        self.q1 = Question.objects.create(
            paper=self.approved_paper,
            order=1,
            title="ER Modeling",
            statement="Explain entity-relationship modeling and primary keys.",
            marks=10,
            question_type=QuestionType.SHORT_ANSWER,
            type_config={},
        )
        self.q2 = Question.objects.create(
            paper=self.approved_paper,
            order=2,
            title="Relational Algebra",
            statement="Write relational algebra expressions for natural join.",
            marks=10,
            question_type=QuestionType.LONG_ANSWER,
            type_config={},
        )
        # Snapshot for v1
        self.approved_paper_v1_snapshot = self.approved_paper.create_version_snapshot(self.admin)

        # 2. Private Candidate Paper: DRAFT by faculty_author
        self.draft_paper = QuestionPaper.objects.create(
            title="DBMS Surprise Quiz (Draft Candidate)",
            subject=self.subj_dbms,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=3,
            created_by=self.faculty_author,
            status=PaperStatus.DRAFT,
            version=1,
            total_marks=10,
        )

        # 3. Private Candidate Paper: SUBMITTED by faculty_author
        self.submitted_paper = QuestionPaper.objects.create(
            title="DBMS Final Candidate (Submitted)",
            subject=self.subj_dbms,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=3,
            created_by=self.faculty_author,
            status=PaperStatus.SUBMITTED,
            version=1,
            total_marks=50,
        )

        # 4. Another unrelated paper for another subject
        self.os_paper = QuestionPaper.objects.create(
            title="OS Midterm Paper",
            subject=self.subj_os,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=3,
            created_by=self.faculty_unrelated,
            status=PaperStatus.APPROVED,
            version=1,
            total_marks=30,
            approved_by=self.admin,
            approved_at=timezone.now() - datetime.timedelta(days=1),
        )
        self.os_q1 = Question.objects.create(
            paper=self.os_paper,
            order=1,
            title="Process Scheduling",
            statement="Explain Round Robin vs SJF.",
            marks=15,
            question_type=QuestionType.SHORT_ANSWER,
            type_config={},
        )

    # ─── 1. Private Candidate Privacy & IDOR ───────────────────────────────────

    def test_01_faculty_cannot_see_another_facultys_draft(self):
        """Reviewer B cannot view Author's DRAFT candidate paper in list or detail."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)

        # List papers
        res_list = self.client.get("/api/v1/exams/papers/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        results = res_list.data.get("results", res_list.data) if isinstance(res_list.data, dict) else res_list.data
        ids = [p["id"] for p in results]
        self.assertNotIn(self.draft_paper.id, ids)

        # Direct detail access (IDOR)
        res_detail = self.client.get(f"/api/v1/exams/papers/{self.draft_paper.id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_403_FORBIDDEN)

    def test_02_faculty_cannot_see_another_facultys_submitted_candidate_before_approval(self):
        """Reviewer B cannot view Author's SUBMITTED candidate paper before Admin approval."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)

        # List papers
        res_list = self.client.get("/api/v1/exams/papers/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        results = res_list.data.get("results", res_list.data) if isinstance(res_list.data, dict) else res_list.data
        ids = [p["id"] for p in results]
        self.assertNotIn(self.submitted_paper.id, ids)

        # Direct detail access (IDOR)
        res_detail = self.client.get(f"/api/v1/exams/papers/{self.submitted_paper.id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_403_FORBIDDEN)

    def test_03_idor_cannot_expose_private_candidate_paper_questions(self):
        """Reviewer B cannot access questions of a private candidate paper."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)
        res = self.client.get(f"/api/v1/exams/papers/{self.draft_paper.id}/questions/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 2. Review Queue Visibility ───────────────────────────────────────────

    def test_04_faculty_can_see_approved_paper_in_review_queue(self):
        """Reviewer B (assigned to DBMS) sees the approved DBMS paper in Review Queue."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)
        res = self.client.get("/api/v1/exams/papers/review-queue/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        queue_paper_ids = [p["id"] for p in res.data["data"]]
        self.assertIn(self.approved_paper.id, queue_paper_ids)
        # Should not include draft or submitted papers
        self.assertNotIn(self.draft_paper.id, queue_paper_ids)
        self.assertNotIn(self.submitted_paper.id, queue_paper_ids)
        # Review status should default to 'pending'
        paper_item = next(p for p in res.data["data"] if p["id"] == self.approved_paper.id)
        self.assertEqual(paper_item["review_status"], ReviewStatus.PENDING)

    def test_05_faculty_outside_subject_scope_cannot_see_approved_paper(self):
        """Reviewer Unrelated (assigned only to OS) cannot see approved DBMS paper in Review Queue."""
        self.client.force_authenticate(user=self.faculty_unrelated)
        res = self.client.get("/api/v1/exams/papers/review-queue/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        queue_paper_ids = [p["id"] for p in res.data["data"]]
        self.assertNotIn(self.approved_paper.id, queue_paper_ids)

    def test_06_author_excluded_from_own_review_queue_and_cannot_review_own_paper(self):
        """Paper author cannot review their own paper and is excluded from Review Queue."""
        self.client.force_authenticate(user=self.faculty_author)

        # Excluded from review queue
        res_queue = self.client.get("/api/v1/exams/papers/review-queue/")
        self.assertEqual(res_queue.status_code, status.HTTP_200_OK)
        queue_paper_ids = [p["id"] for p in res_queue.data["data"]]
        self.assertNotIn(self.approved_paper.id, queue_paper_ids)

        # Direct GET review attempt returns 403
        res_get_rev = self.client.get(f"/api/v1/exams/papers/{self.approved_paper.id}/review/")
        self.assertEqual(res_get_rev.status_code, status.HTTP_403_FORBIDDEN)

        # Direct POST review attempt returns 403
        res_post_rev = self.client.post(
            f"/api/v1/exams/papers/{self.approved_paper.id}/review/",
            {"overall_feedback": "Self-review"},
        )
        self.assertEqual(res_post_rev.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 3. Reviewer Mutation Prevention ──────────────────────────────────────

    def test_07_reviewer_cannot_edit_paper(self):
        """Reviewer B cannot edit the approved paper (title, marks, questions)."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)

        res_patch = self.client.patch(
            f"/api/v1/exams/papers/{self.approved_paper.id}/",
            {"title": "Modified Title by Reviewer"},
        )
        self.assertIn(res_patch.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

        res_add_q = self.client.post(
            f"/api/v1/exams/papers/{self.approved_paper.id}/questions/",
            {"title": "Injected Question", "statement": "test", "marks": 5, "order": 3},
        )
        self.assertIn(res_add_q.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

    def test_08_reviewer_cannot_create_paper_version(self):
        """Only original author or admin can create a new version; reviewer is rejected."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)
        res = self.client.post(f"/api/v1/exams/papers/{self.approved_paper.id}/new-version/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_09_reviewer_cannot_approve_paper(self):
        """Faculty reviewer cannot approve a paper (admin privilege)."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)
        res = self.client.post(f"/api/v1/exams/papers/{self.submitted_paper.id}/approve/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 4. Feedback Submission & Validation ───────────────────────────────────

    def test_10_reviewer_can_save_draft_and_submit_review(self):
        """Reviewer B saves a draft review (in_progress), then submits it (submitted)."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)

        # 1. Save Draft Review
        res_save = self.client.post(
            f"/api/v1/exams/papers/{self.approved_paper.id}/review/",
            {
                "overall_feedback": "Overall good paper. May need slight wording adjustment.",
                "question_feedbacks": [
                    {"question_id": self.q1.id, "comment": "Clear and concise."},
                    {"question_id": self.q2.id, "comment": "Check marks distribution."},
                ],
                "submit": False,
            },
            format="json",
        )
        self.assertEqual(res_save.status_code, status.HTTP_200_OK)
        self.assertEqual(res_save.data["data"]["status"], ReviewStatus.IN_PROGRESS)

        # Verify Review Queue status shows 'in_progress'
        res_q = self.client.get("/api/v1/exams/papers/review-queue/")
        item = next(p for p in res_q.data["data"] if p["id"] == self.approved_paper.id)
        self.assertEqual(item["review_status"], ReviewStatus.IN_PROGRESS)

        # 2. Submit Review
        res_submit = self.client.post(
            f"/api/v1/exams/papers/{self.approved_paper.id}/review/",
            {
                "overall_feedback": "Final Review: Comprehensive and balanced paper.",
                "question_feedbacks": [
                    {"question_id": self.q1.id, "comment": "Excellent question."},
                    {"question_id": self.q2.id, "comment": "Difficulty is appropriate."},
                ],
                "submit": True,
            },
            format="json",
        )
        self.assertEqual(res_submit.status_code, status.HTTP_200_OK)
        self.assertEqual(res_submit.data["data"]["status"], ReviewStatus.SUBMITTED)

        # Verify Review Queue status shows 'submitted'
        res_q2 = self.client.get("/api/v1/exams/papers/review-queue/")
        item2 = next(p for p in res_q2.data["data"] if p["id"] == self.approved_paper.id)
        self.assertEqual(item2["review_status"], ReviewStatus.SUBMITTED)

    def test_11_reviewer_cannot_attach_feedback_to_question_of_another_paper(self):
        """Passing a question_id from another paper (e.g. OS paper) is rejected server-side."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)

        res = self.client.post(
            f"/api/v1/exams/papers/{self.approved_paper.id}/review/",
            {
                "overall_feedback": "Tampering attempt",
                "question_feedbacks": [
                    {"question_id": self.os_q1.id, "comment": "Injected OS question comment"},
                ],
                "submit": False,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("does not belong", str(res.data["errors"]))

    def test_12_reviewer_cannot_modify_another_reviewers_feedback(self):
        """Reviewer C submitting review does not overwrite Reviewer B's review."""
        # Reviewer B submits review
        PaperReview.objects.create(
            paper=self.approved_paper,
            paper_version=1,
            reviewer=self.faculty_reviewer_b,
            status=ReviewStatus.SUBMITTED,
            overall_feedback="Reviewer B feedback",
        )

        # Reviewer C submits review
        self.client.force_authenticate(user=self.faculty_reviewer_c)
        res = self.client.post(
            f"/api/v1/exams/papers/{self.approved_paper.id}/review/",
            {
                "overall_feedback": "Reviewer C feedback",
                "submit": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # Verify both reviews exist independently
        rev_b = PaperReview.objects.get(paper=self.approved_paper, reviewer=self.faculty_reviewer_b)
        rev_c = PaperReview.objects.get(paper=self.approved_paper, reviewer=self.faculty_reviewer_c)
        self.assertEqual(rev_b.overall_feedback, "Reviewer B feedback")
        self.assertEqual(rev_c.overall_feedback, "Reviewer C feedback")

    # ─── 5. Feedback Received Tab & Question-Grouped Layout ─────────────────────

    def test_13_author_can_view_feedback_received_on_own_paper(self):
        """
        Author views Feedback Received tab and opens the question-grouped detail.
        All comments for Q1 appear grouped under Q1.
        All comments for Q2 appear grouped under Q2.
        Overall comments appear grouped under Overall.
        """
        # Create feedback from Reviewer B and Reviewer C
        rev_b = PaperReview.objects.create(
            paper=self.approved_paper,
            paper_version=1,
            reviewer=self.faculty_reviewer_b,
            status=ReviewStatus.SUBMITTED,
            overall_feedback="Reviewer B: Overall paper is balanced.",
        )
        PaperQuestionFeedback.objects.create(
            review=rev_b,
            question=self.q1,
            comment="Reviewer B: Clarify wording on primary keys.",
        )
        PaperQuestionFeedback.objects.create(
            review=rev_b,
            question=self.q2,
            comment="Reviewer B: Good join question.",
        )

        rev_c = PaperReview.objects.create(
            paper=self.approved_paper,
            paper_version=1,
            reviewer=self.faculty_reviewer_c,
            status=ReviewStatus.SUBMITTED,
            overall_feedback="Reviewer C: Well structured exam.",
        )
        PaperQuestionFeedback.objects.create(
            review=rev_c,
            question=self.q1,
            comment="Reviewer C: Question 1 is clear.",
        )

        # 1. Author views Feedback Received list
        self.client.force_authenticate(user=self.faculty_author)
        res_list = self.client.get("/api/v1/exams/papers/feedback-received/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_list.data["data"]), 1)
        item = res_list.data["data"][0]
        self.assertEqual(item["id"], self.approved_paper.id)
        self.assertEqual(item["total_feedback_count"], 5)  # 2 overall + 3 question comments
        self.assertEqual(item["commented_questions_count"], 2)  # Q1 and Q2 both commented
        self.assertEqual(item["reviewers_count"], 2)

        # 2. Author views Feedback Detail (Question-grouped)
        res_detail = self.client.get(f"/api/v1/exams/papers/{self.approved_paper.id}/feedback/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        data = res_detail.data["data"]

        # Questions feedback
        questions = data["questions"]
        self.assertEqual(len(questions), 2)

        # Q1 has comments from B and C
        q1_data = next(q for q in questions if q["id"] == self.q1.id)
        q1_comments = [f["comment"] for f in q1_data["feedbacks"]]
        self.assertEqual(len(q1_comments), 2)
        self.assertIn("Reviewer B: Clarify wording on primary keys.", q1_comments)
        self.assertIn("Reviewer C: Question 1 is clear.", q1_comments)

        # Q2 has comment from B only
        q2_data = next(q for q in questions if q["id"] == self.q2.id)
        q2_comments = [f["comment"] for f in q2_data["feedbacks"]]
        self.assertEqual(len(q2_comments), 1)
        self.assertIn("Reviewer B: Good join question.", q2_comments)

        # Overall feedbacks has 2 comments
        overall = data["overall_feedbacks"]
        self.assertEqual(len(overall), 2)
        overall_texts = [o["overall_feedback"] for o in overall]
        self.assertIn("Reviewer B: Overall paper is balanced.", overall_texts)
        self.assertIn("Reviewer C: Well structured exam.", overall_texts)

    def test_14_unrelated_faculty_cannot_read_another_authors_feedback(self):
        """Unrelated faculty (or Reviewer B) cannot access Author's feedback endpoint (403 Forbidden)."""
        self.client.force_authenticate(user=self.faculty_reviewer_b)
        res = self.client.get(f"/api/v1/exams/papers/{self.approved_paper.id}/feedback/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.faculty_unrelated)
        res2 = self.client.get(f"/api/v1/exams/papers/{self.approved_paper.id}/feedback/")
        self.assertEqual(res2.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 6. Version Isolation & Author Versioning ──────────────────────────────

    def test_15_author_creates_v2_and_v1_feedback_remains_untouched(self):
        """
        After reviewing feedback, author creates v2 via existing versioning flow.
        v1 feedback remains intact and attached to v1.
        v2 starts clean as DRAFT without v1 feedback.
        """
        # Create review on v1
        rev_b = PaperReview.objects.create(
            paper=self.approved_paper,
            paper_version=1,
            reviewer=self.faculty_reviewer_b,
            status=ReviewStatus.SUBMITTED,
            overall_feedback="v1 needs revision",
        )
        PaperQuestionFeedback.objects.create(
            review=rev_b,
            question=self.q1,
            comment="Revise Q1 wording",
        )

        # Author creates v2
        self.client.force_authenticate(user=self.faculty_author)
        res_v2 = self.client.post(f"/api/v1/exams/papers/{self.approved_paper.id}/new-version/")
        self.assertEqual(res_v2.status_code, status.HTTP_201_CREATED)
        v2_paper_id = res_v2.data["data"]["id"]
        v2_paper = QuestionPaper.objects.get(id=v2_paper_id)
        self.assertEqual(v2_paper.version, 2)
        self.assertEqual(v2_paper.status, PaperStatus.DRAFT)

        # Verify v1 reviews are still present on v1
        v1_reviews = PaperReview.objects.filter(paper=self.approved_paper, paper_version=1)
        self.assertEqual(v1_reviews.count(), 1)
        self.assertEqual(v1_reviews.first().overall_feedback, "v1 needs revision")

        # Verify v2 has zero reviews
        v2_reviews = PaperReview.objects.filter(paper=v2_paper)
        self.assertEqual(v2_reviews.count(), 0)

        # Feedback detail for v1 still returns historical feedback
        res_fb_v1 = self.client.get(f"/api/v1/exams/papers/{self.approved_paper.id}/feedback/")
        self.assertEqual(res_fb_v1.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_fb_v1.data["data"]["overall_feedbacks"]), 1)

    def test_16_existing_exam_snapshot_remains_unchanged_after_new_version(self):
        """
        Exam linked to v1 snapshot does not change when author creates or branches v2.
        """
        now = timezone.now()
        exam = Exam.objects.create(
            title="Active Exam with v1 Paper",
            subject=self.subj_dbms,
            question_paper=self.approved_paper,
            question_paper_version=1,
            scheduled_start=now - datetime.timedelta(hours=1),
            scheduled_end=now + datetime.timedelta(hours=1),
            duration_seconds=3600,
            created_by=self.faculty_author,
            is_published=True,
        )

        # Author creates v2
        self.client.force_authenticate(user=self.faculty_author)
        res_v2 = self.client.post(f"/api/v1/exams/papers/{self.approved_paper.id}/new-version/")
        self.assertEqual(res_v2.status_code, status.HTTP_201_CREATED)

        # Exam still points to v1
        exam.refresh_from_db()
        self.assertEqual(exam.question_paper_version, 1)
        self.assertEqual(exam.question_paper_id, self.approved_paper.id)

    # ─── 7. Admin Global Authority ────────────────────────────────────────────

    def test_17_admin_can_view_all_reviews_and_feedback(self):
        """Chief Admin can view all reviews and all paper feedbacks across all subjects."""
        PaperReview.objects.create(
            paper=self.approved_paper,
            paper_version=1,
            reviewer=self.faculty_reviewer_b,
            status=ReviewStatus.SUBMITTED,
            overall_feedback="Reviewer B notes",
        )

        self.client.force_authenticate(user=self.admin)

        # Admin can view review queue
        res_queue = self.client.get("/api/v1/exams/papers/review-queue/")
        self.assertEqual(res_queue.status_code, status.HTTP_200_OK)

        # Admin can view feedback on author's paper
        res_fb = self.client.get(f"/api/v1/exams/papers/{self.approved_paper.id}/feedback/")
        self.assertEqual(res_fb.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_fb.data["data"]["overall_feedbacks"]), 1)
