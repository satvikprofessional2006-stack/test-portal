"""
Test Suite: Question Paper -> Exam publication visibility & traceability.

Verifies:
1. Approved paper with no exam -> linked_exam is None.
2. Approved paper with draft exam -> linked_exam status is 'draft' (is_published=False).
3. Approved paper with published/upcoming exam -> linked_exam status is 'upcoming', display 'Published'.
4. Approved paper with live exam -> linked_exam status is 'live', display 'Live'.
5. Approved paper with ended exam -> linked_exam status is 'ended', display 'Ended'.
6. Version-specific linkage -> Exam linked to v1 does NOT show on v2.
7. Authorization -> Admin has can_view=True; Faculty has can_view=False.
8. Unpublished exam -> Correctly transitions back to 'draft'.
9. Archived exam -> Safely ignored; fails safe to None.
10. No N+1 queries -> O(1) query execution via prefetch.
"""

import datetime
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole
from academic.models import Department, Program, Subject, FacultySubjectAssignment
from exams.models import QuestionPaper, QuestionPaperVersion, Exam, PaperStatus


class PaperExamTraceabilityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.now = timezone.now()

        # Admin
        self.admin = User.objects.create_user(
            email="admin_trace@test.edu",
            password="AdminPassword123!",
            full_name="Admin Traceability",
            role=UserRole.ADMIN,
        )

        # Faculty
        self.faculty = User.objects.create_user(
            email="fac_trace@test.edu",
            password="FacPassword123!",
            full_name="Prof Traceability",
            role=UserRole.FACULTY,
        )

        # Academic hierarchy
        self.dept = Department.objects.create(name="Computer Science", code="CS")
        self.prog = Program.objects.create(name="B.Tech CS", code="BTCS", department=self.dept)
        self.subj = Subject.objects.create(
            name="Operating Systems",
            code="CS301",
            department=self.dept,
            program=self.prog,
            semester=5,
        )

        # Assign subject to faculty
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty,
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            semester=5,
            is_active=True,
        )

    def _create_paper(self, title="OS Paper", version=1, status=PaperStatus.APPROVED):
        paper = QuestionPaper.objects.create(
            title=title,
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            semester=5,
            version=version,
            status=status,
            total_marks=100,
            created_by=self.faculty,
            approved_by=self.admin if status == PaperStatus.APPROVED else None,
            approved_at=self.now if status == PaperStatus.APPROVED else None,
        )
        if status == PaperStatus.APPROVED:
            QuestionPaperVersion.objects.create(
                paper=paper,
                version_number=version,
                status=status,
                snapshot={"version": version, "questions": []},
                created_by=self.admin,
            )
        return paper

    def _get_list(self, url="/api/v1/exams/papers/"):
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        if isinstance(res.data, dict):
            return res.data.get("data", res.data.get("results", res.data))
        return res.data

    def _get_detail(self, paper_id):
        res = self.client.get(f"/api/v1/exams/papers/{paper_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        if isinstance(res.data, dict) and "data" in res.data:
            return res.data["data"]
        return res.data

    def test_approved_paper_with_no_exam(self):
        """Paper with no exam reports linked_exam as None."""
        paper = self._create_paper(title="No Exam Paper", version=1)

        self.client.force_authenticate(user=self.admin)
        items = self._get_list()
        paper_data = next((p for p in items if p["id"] == paper.id), None)
        self.assertIsNotNone(paper_data)
        self.assertIsNone(paper_data["linked_exam"])

    def test_approved_paper_with_draft_exam(self):
        """Paper with draft exam reports linked_exam status as 'draft'."""
        paper = self._create_paper(title="Draft Exam Paper", version=1)
        exam = Exam.objects.create(
            title="OS Draft Midterm",
            scheduled_start=self.now + datetime.timedelta(days=1),
            scheduled_end=self.now + datetime.timedelta(days=1, hours=2),
            duration_seconds=7200,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=False,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        detail = self._get_detail(paper.id)

        linked = detail["linked_exam"]
        self.assertIsNotNone(linked)
        self.assertEqual(linked["id"], exam.id)
        self.assertEqual(linked["title"], "OS Draft Midterm")
        self.assertEqual(linked["status"], "draft")
        self.assertEqual(linked["status_display"], "Draft")
        self.assertFalse(linked["is_published"])
        self.assertTrue(linked["can_view"])

    def test_approved_paper_with_published_upcoming_exam(self):
        """Paper with published upcoming exam reports status 'upcoming' and display 'Published'."""
        paper = self._create_paper(title="Upcoming Exam Paper", version=1)
        exam = Exam.objects.create(
            title="OS Upcoming Final",
            scheduled_start=self.now + datetime.timedelta(days=2),
            scheduled_end=self.now + datetime.timedelta(days=2, hours=3),
            duration_seconds=10800,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        detail = self._get_detail(paper.id)

        linked = detail["linked_exam"]
        self.assertIsNotNone(linked)
        self.assertEqual(linked["id"], exam.id)
        self.assertEqual(linked["status"], "upcoming")
        self.assertEqual(linked["status_display"], "Published")
        self.assertTrue(linked["is_published"])

    def test_approved_paper_with_live_exam(self):
        """Paper with active running exam reports status 'live' and display 'Live'."""
        paper = self._create_paper(title="Live Exam Paper", version=1)
        exam = Exam.objects.create(
            title="OS Live Exam",
            scheduled_start=self.now - datetime.timedelta(minutes=30),
            scheduled_end=self.now + datetime.timedelta(minutes=90),
            duration_seconds=7200,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        detail = self._get_detail(paper.id)

        linked = detail["linked_exam"]
        self.assertIsNotNone(linked)
        self.assertEqual(linked["id"], exam.id)
        self.assertEqual(linked["status"], "live")
        self.assertEqual(linked["status_display"], "Live")
        self.assertTrue(linked["is_published"])

    def test_approved_paper_with_ended_exam(self):
        """Paper with concluded exam reports status 'ended' and display 'Ended'."""
        paper = self._create_paper(title="Ended Exam Paper", version=1)
        exam = Exam.objects.create(
            title="OS Past Exam",
            scheduled_start=self.now - datetime.timedelta(hours=3),
            scheduled_end=self.now - datetime.timedelta(hours=1),
            duration_seconds=7200,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        detail = self._get_detail(paper.id)

        linked = detail["linked_exam"]
        self.assertIsNotNone(linked)
        self.assertEqual(linked["id"], exam.id)
        self.assertEqual(linked["status"], "ended")
        self.assertEqual(linked["status_display"], "Ended")
        self.assertTrue(linked["is_published"])

    def test_version_specific_linkage(self):
        """Exam created for Paper v1 does NOT show as linked to Paper v2."""
        paper_v1 = self._create_paper(title="OS Common Paper", version=1)
        paper_v2 = self._create_paper(title="OS Common Paper", version=2, status=PaperStatus.DRAFT)

        exam_v1 = Exam.objects.create(
            title="OS v1 Examination",
            scheduled_start=self.now + datetime.timedelta(days=1),
            scheduled_end=self.now + datetime.timedelta(days=1, hours=2),
            duration_seconds=7200,
            question_paper=paper_v1,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        items = self._get_list()

        v1_data = next((p for p in items if p["id"] == paper_v1.id), None)
        v2_data = next((p for p in items if p["id"] == paper_v2.id), None)

        self.assertIsNotNone(v1_data)
        self.assertIsNotNone(v2_data)

        # v1 has linked exam
        self.assertIsNotNone(v1_data["linked_exam"])
        self.assertEqual(v1_data["linked_exam"]["id"], exam_v1.id)
        self.assertEqual(v1_data["linked_exam"]["status"], "upcoming")

        # v2 does NOT have linked exam
        self.assertIsNone(v2_data["linked_exam"])

    def test_authorization_faculty_vs_admin(self):
        """Admin can_view is True, while Faculty can_view is False."""
        paper = self._create_paper(title="OS Auth Paper", version=1)
        Exam.objects.create(
            title="OS Exam for Auth",
            scheduled_start=self.now + datetime.timedelta(days=1),
            scheduled_end=self.now + datetime.timedelta(days=1, hours=2),
            duration_seconds=7200,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            created_by=self.admin,
        )

        # Admin request
        self.client.force_authenticate(user=self.admin)
        detail_admin = self._get_detail(paper.id)
        self.assertTrue(detail_admin["linked_exam"]["can_view"])

        # Faculty request
        self.client.force_authenticate(user=self.faculty)
        detail_fac = self._get_detail(paper.id)
        self.assertFalse(detail_fac["linked_exam"]["can_view"])

    def test_unpublished_exam_reverts_to_draft(self):
        """Unpublishing an exam causes linked_exam status to reflect 'draft'."""
        paper = self._create_paper(title="Unpublish Paper", version=1)
        exam = Exam.objects.create(
            title="OS Toggle Exam",
            scheduled_start=self.now + datetime.timedelta(days=1),
            scheduled_end=self.now + datetime.timedelta(days=1, hours=2),
            duration_seconds=7200,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        detail1 = self._get_detail(paper.id)
        self.assertEqual(detail1["linked_exam"]["status"], "upcoming")

        # Unpublish exam
        exam.is_published = False
        exam.save(update_fields=["is_published"])

        detail2 = self._get_detail(paper.id)
        self.assertEqual(detail2["linked_exam"]["status"], "draft")
        self.assertEqual(detail2["linked_exam"]["status_display"], "Draft")

    def test_archived_exam_is_ignored(self):
        """Archived exams are ignored and do not falsely report an active exam."""
        paper = self._create_paper(title="Archived Exam Paper", version=1)
        Exam.objects.create(
            title="OS Old Exam",
            scheduled_start=self.now - datetime.timedelta(days=30),
            scheduled_end=self.now - datetime.timedelta(days=30, hours=-2),
            duration_seconds=7200,
            question_paper=paper,
            question_paper_version=1,
            subject=self.subj,
            is_published=True,
            is_archived=True,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        detail = self._get_detail(paper.id)
        self.assertIsNone(detail["linked_exam"])

    def test_no_n_plus_one_regression(self):
        """Listing question papers with prefetched exams executes constant O(1) queries."""
        # Create 5 papers each with an exam
        for i in range(5):
            p = self._create_paper(title=f"N+1 Paper {i}", version=1)
            Exam.objects.create(
                title=f"Exam for Paper {i}",
                scheduled_start=self.now + datetime.timedelta(days=1),
                scheduled_end=self.now + datetime.timedelta(days=1, hours=2),
                duration_seconds=7200,
                question_paper=p,
                question_paper_version=1,
                subject=self.subj,
                is_published=True,
                created_by=self.admin,
            )

        self.client.force_authenticate(user=self.admin)
        # Verify query count is constant O(1) regardless of number of papers:
        # 1 pagination count query + 1 question paper query + 1 prefetched exams query
        with self.assertNumQueries(3):
            items = self._get_list()
            self.assertEqual(len(items), 5)
            for item in items:
                self.assertIsNotNone(item["linked_exam"])

        # Add 5 more papers and ensure query count remains exactly 3
        for i in range(5, 10):
            p = self._create_paper(title=f"N+1 Paper {i}", version=1)
            Exam.objects.create(
                title=f"Exam for Paper {i}",
                scheduled_start=self.now + datetime.timedelta(days=1),
                scheduled_end=self.now + datetime.timedelta(days=1, hours=2),
                duration_seconds=7200,
                question_paper=p,
                question_paper_version=1,
                subject=self.subj,
                is_published=True,
                created_by=self.admin,
            )

        with self.assertNumQueries(3):
            items_10 = self._get_list()
            self.assertEqual(len(items_10), 10)
