"""
Comprehensive tests for Exam & Question Paper archival, lifecycle separation,
date window filtering, cross-midnight overlap, timezone correctness,
authorization, historical integrity, and performance.
"""

import datetime
import zoneinfo
from decimal import Decimal
from django.utils import timezone
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    Exam,
    Question,
    TestCase as ExamTestCase,
    ExamEnrollment,
    QuestionPaper,
    QuestionPaperVersion,
    PaperStatus,
    QuestionType,
    Difficulty,
)
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionVerdict


class ExamAndPaperArchivalTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.now = timezone.now()

        # Users
        self.admin = User.objects.create_user(
            email="admin_archive@univ.edu",
            password="adminpassword123",
            full_name="Admin Archiver",
            role=UserRole.ADMIN,
        )
        self.faculty = User.objects.create_user(
            email="faculty_archive@univ.edu",
            password="facpassword123",
            full_name="Faculty Archiver",
            role=UserRole.FACULTY,
        )
        self.student = User.objects.create_user(
            email="student_archive@univ.edu",
            password="stupassword123",
            full_name="Student Archiver",
            role=UserRole.STUDENT,
        )

        # Academic hierarchy
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.prog = Program.objects.create(department=self.dept, code="BTECH_CSE", name="B.Tech CSE")
        self.subj = Subject.objects.create(
            department=self.dept, program=self.prog, code="CS301", name="Database Systems", semester=5
        )

        StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept,
            program=self.prog,
            current_semester=5,
            section="A",
            batch_year=2024,
            is_active=True,
        )

    def _create_paper(self, title="Test Paper", status_val=PaperStatus.APPROVED, version=1, is_archived=False):
        paper = QuestionPaper.objects.create(
            title=title,
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            semester=5,
            created_by=self.faculty,
            status=status_val,
            version=version,
            is_archived=is_archived,
        )
        paper.create_version_snapshot(self.admin)
        return paper

    def _create_exam(self, title="Test Exam", start=None, end=None, is_published=True, is_archived=False, paper=None):
        if not start:
            start = self.now - datetime.timedelta(hours=2)
        if not end:
            end = self.now - datetime.timedelta(hours=1)
        return Exam.objects.create(
            title=title,
            description="Test exam description",
            instructions="Exam instructions",
            scheduled_start=start,
            scheduled_end=end,
            duration_seconds=3600,
            is_published=is_published,
            is_archived=is_archived,
            question_paper=paper,
            question_paper_version=paper.version if paper else None,
            subject=self.subj,
            created_by=self.admin,
        )

    # ─── 1-4. Exam Archival Visibility & Restoration ──────────────────────────

    def test_01_active_exam_visible_in_default_list(self):
        """Active non-archived exam appears in default active list."""
        exam = self._create_exam(title="Active Exam", is_archived=False)
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(exam.id, ids)

    def test_02_archived_exam_hidden_from_default_active_list(self):
        """Archived exam is strictly excluded from default active list."""
        archived_exam = self._create_exam(title="Archived Exam", is_archived=True)
        active_exam = self._create_exam(title="Active Exam", is_archived=False)

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertNotIn(archived_exam.id, ids)
        self.assertIn(active_exam.id, ids)

    def test_03_archived_exam_visible_in_archived_filter(self):
        """Archived exams appear when status=archived or is_archived=true is requested."""
        archived_exam = self._create_exam(title="Archived Exam", is_archived=True)
        active_exam = self._create_exam(title="Active Exam", is_archived=False)

        self.client.force_authenticate(user=self.admin)
        # Using status=archived
        res = self.client.get("/api/v1/exams/?status=archived")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(archived_exam.id, ids)
        self.assertNotIn(active_exam.id, ids)

        # Using is_archived=true
        res2 = self.client.get("/api/v1/exams/?is_archived=true")
        items2 = res2.data.get("results", res2.data.get("data", res2.data))
        ids2 = [e["id"] for e in items2]
        self.assertIn(archived_exam.id, ids2)
        self.assertNotIn(active_exam.id, ids2)

    def test_04_restore_returns_exam_to_active_list(self):
        """Restoring an archived exam returns it to the default active list."""
        exam = self._create_exam(title="Restore Me", is_archived=True)
        self.client.force_authenticate(user=self.admin)

        # Call restore endpoint
        res = self.client.post(f"/api/v1/exams/{exam.id}/restore/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        exam.refresh_from_db()
        self.assertFalse(exam.is_archived)

        # Check default list now includes it
        res_list = self.client.get("/api/v1/exams/")
        items = res_list.data.get("results", res_list.data.get("data", res_list.data))
        ids = [e["id"] for e in items]
        self.assertIn(exam.id, ids)

    # ─── 5-7. Authorization & Safe State Handling ─────────────────────────────

    def test_05_only_authorized_admin_can_archive_exam(self):
        """Chief admin can successfully archive an ended exam."""
        exam = self._create_exam(title="Ended Exam", is_archived=False)
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/exams/{exam.id}/archive/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        exam.refresh_from_db()
        self.assertTrue(exam.is_archived)

    def test_06_unauthorized_user_cannot_archive_exam(self):
        """Faculty and Student users cannot archive exams."""
        exam = self._create_exam(title="Ended Exam", is_archived=False)

        # Faculty
        self.client.force_authenticate(user=self.faculty)
        res_fac = self.client.post(f"/api/v1/exams/{exam.id}/archive/")
        self.assertEqual(res_fac.status_code, status.HTTP_403_FORBIDDEN)

        # Student
        self.client.force_authenticate(user=self.student)
        res_stu = self.client.post(f"/api/v1/exams/{exam.id}/archive/")
        self.assertEqual(res_stu.status_code, status.HTTP_403_FORBIDDEN)

        exam.refresh_from_db()
        self.assertFalse(exam.is_archived)

    def test_07_invalid_state_cannot_be_archived(self):
        """Live exam and upcoming scheduled exam cannot be archived."""
        # 1. Live exam
        live_exam = self._create_exam(
            title="Live Now Exam",
            start=self.now - datetime.timedelta(minutes=30),
            end=self.now + datetime.timedelta(minutes=30),
            is_published=True,
            is_archived=False,
        )
        self.client.force_authenticate(user=self.admin)
        res_live = self.client.post(f"/api/v1/exams/{live_exam.id}/archive/")
        self.assertEqual(res_live.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("live", res_live.data["errors"]["detail"].lower())

        # 2. Upcoming published exam
        upcoming_exam = self._create_exam(
            title="Upcoming Exam",
            start=self.now + datetime.timedelta(days=2),
            end=self.now + datetime.timedelta(days=2, hours=2),
            is_published=True,
            is_archived=False,
        )
        res_up = self.client.post(f"/api/v1/exams/{upcoming_exam.id}/archive/")
        self.assertEqual(res_up.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("upcoming", res_up.data["errors"]["detail"].lower())

    # ─── 8-12. Date Window Filtering & Cross-Midnight Overlap ─────────────────

    def test_08_date_filter_today(self):
        """Date preset 'today' includes exams overlapping today in application timezone."""
        today_exam = self._create_exam(
            title="Today Exam",
            start=self.now - datetime.timedelta(minutes=10),
            end=self.now + datetime.timedelta(minutes=50),
        )
        tomorrow_exam = self._create_exam(
            title="Tomorrow Exam",
            start=self.now + datetime.timedelta(days=1, hours=2),
            end=self.now + datetime.timedelta(days=1, hours=4),
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/?date_preset=today")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(today_exam.id, ids)
        self.assertNotIn(tomorrow_exam.id, ids)

    def test_09_date_filter_tomorrow(self):
        """Date preset 'tomorrow' includes exams overlapping tomorrow."""
        today_exam = self._create_exam(
            title="Today Exam",
            start=self.now - datetime.timedelta(minutes=10),
            end=self.now + datetime.timedelta(minutes=50),
        )
        tomorrow_exam = self._create_exam(
            title="Tomorrow Exam",
            start=self.now + datetime.timedelta(days=1, hours=2),
            end=self.now + datetime.timedelta(days=1, hours=4),
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/?date_preset=tomorrow")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertNotIn(today_exam.id, ids)
        self.assertIn(tomorrow_exam.id, ids)

    def test_10_date_filter_custom_date(self):
        """Custom date YYYY-MM-DD includes exams overlapping that specific day."""
        target_date_str = "2026-11-15"
        dt_start = datetime.datetime(2026, 11, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
        dt_end = datetime.datetime(2026, 11, 15, 12, 0, 0, tzinfo=datetime.timezone.utc)
        exam_target = self._create_exam(title="Nov 15 Exam", start=dt_start, end=dt_end)

        dt_other = datetime.datetime(2026, 11, 16, 10, 0, 0, tzinfo=datetime.timezone.utc)
        exam_other = self._create_exam(title="Nov 16 Exam", start=dt_other, end=dt_other + datetime.timedelta(hours=2))

        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/exams/?date={target_date_str}")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(exam_target.id, ids)
        self.assertNotIn(exam_other.id, ids)

    def test_11_date_range_filtering(self):
        """Date range (date_from and date_to) returns exams overlapping the range."""
        exam_in_range = self._create_exam(
            title="In Range",
            start=datetime.datetime(2026, 11, 10, 10, 0, tzinfo=datetime.timezone.utc),
            end=datetime.datetime(2026, 11, 10, 12, 0, tzinfo=datetime.timezone.utc),
        )
        exam_out_range = self._create_exam(
            title="Out Range",
            start=datetime.datetime(2026, 11, 20, 10, 0, tzinfo=datetime.timezone.utc),
            end=datetime.datetime(2026, 11, 20, 12, 0, tzinfo=datetime.timezone.utc),
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/?date_from=2026-11-09&date_to=2026-11-12")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(exam_in_range.id, ids)
        self.assertNotIn(exam_out_range.id, ids)

    def test_12_cross_midnight_exam_window_handling(self):
        """
        Cross-midnight examination:
        Exam starts 23:00 on 4 Oct and ends 01:00 on 5 Oct.
        Filtering for 5 Oct MUST include this exam because its window overlaps 5 Oct.
        """
        cross_exam = self._create_exam(
            title="Cross Midnight Exam",
            start=datetime.datetime(2026, 10, 4, 23, 0, 0, tzinfo=datetime.timezone.utc),
            end=datetime.datetime(2026, 10, 5, 1, 0, 0, tzinfo=datetime.timezone.utc),
        )

        self.client.force_authenticate(user=self.admin)
        # Filter for 5 Oct 2026
        res = self.client.get("/api/v1/exams/?date=2026-10-05")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(cross_exam.id, ids)

        # Also overlaps 4 Oct 2026
        res4 = self.client.get("/api/v1/exams/?date=2026-10-04")
        items4 = res4.data.get("results", res4.data.get("data", res4.data))
        ids4 = [e["id"] for e in items4]
        self.assertIn(cross_exam.id, ids4)

        # Does NOT overlap 6 Oct 2026
        res6 = self.client.get("/api/v1/exams/?date=2026-10-06")
        items6 = res6.data.get("results", res6.data.get("data", res6.data))
        ids6 = [e["id"] for e in items6]
        self.assertNotIn(cross_exam.id, ids6)

    # ─── 13-16. Combined Filtering & Timezone Correctness ─────────────────────

    def test_13_combined_status_and_date_filtering(self):
        """Combined status (e.g. ended) and date filter apply concurrently."""
        ended_today = self._create_exam(
            title="Ended Today",
            start=self.now - datetime.timedelta(hours=3),
            end=self.now - datetime.timedelta(hours=1),
            is_published=True,
        )
        live_today = self._create_exam(
            title="Live Today",
            start=self.now - datetime.timedelta(minutes=30),
            end=self.now + datetime.timedelta(minutes=30),
            is_published=True,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/?status=ended&date_preset=today")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(ended_today.id, ids)
        self.assertNotIn(live_today.id, ids)

    def test_14_combined_archive_and_date_filtering(self):
        """Combined archive filter and date filter apply concurrently."""
        archived_today = self._create_exam(
            title="Archived Today",
            start=self.now - datetime.timedelta(hours=4),
            end=self.now - datetime.timedelta(hours=2),
            is_archived=True,
        )
        active_today = self._create_exam(
            title="Active Today",
            start=self.now - datetime.timedelta(hours=4),
            end=self.now - datetime.timedelta(hours=2),
            is_archived=False,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/?status=archived&date_preset=today")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertIn(archived_today.id, ids)
        self.assertNotIn(active_today.id, ids)

    def test_15_search_status_date_archive_combined(self):
        """Search query + status + date + archive filter work in unison."""
        target = self._create_exam(
            title="Comprehensive Algorithms Midterm",
            start=self.now - datetime.timedelta(hours=4),
            end=self.now - datetime.timedelta(hours=2),
            is_archived=True,
        )
        distractor = self._create_exam(
            title="Comprehensive Algorithms Quiz",
            start=self.now - datetime.timedelta(hours=4),
            end=self.now - datetime.timedelta(hours=2),
            is_archived=False,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/?search=Midterm&status=archived&date_preset=today")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [e["id"] for e in items]
        self.assertEqual(ids, [target.id])

    def test_16_timezone_correctness(self):
        """Date filtering correctly evaluates date boundaries against requested/configured timezone."""
        # Create an exam at 2026-10-05 20:00 UTC
        # In Asia/Kolkata (UTC+5:30), this is 2026-10-06 01:30 AM!
        dt_utc = datetime.datetime(2026, 10, 5, 20, 0, 0, tzinfo=datetime.timezone.utc)
        exam = self._create_exam(title="Timezone Exam", start=dt_utc, end=dt_utc + datetime.timedelta(hours=2))

        self.client.force_authenticate(user=self.admin)

        # In UTC, it falls on 2026-10-05
        res_utc = self.client.get("/api/v1/exams/?date=2026-10-05&tz=UTC")
        items_utc = res_utc.data.get("results", res_utc.data.get("data", res_utc.data))
        self.assertIn(exam.id, [e["id"] for e in items_utc])

        # In Asia/Kolkata, it falls on 2026-10-06
        res_ist = self.client.get("/api/v1/exams/?date=2026-10-06&tz=Asia/Kolkata")
        items_ist = res_ist.data.get("results", res_ist.data.get("data", res_ist.data))
        self.assertIn(exam.id, [e["id"] for e in items_ist])

    def test_17_exam_sessions_and_submissions_intact_after_archival(self):
        """Archiving an exam preserves all downstream sessions, enrollments, and submissions."""
        exam = self._create_exam(title="Historical Exam", is_archived=False)
        enrollment = ExamEnrollment.objects.create(exam=exam, student=self.student, status="completed")
        session = ExamSession.objects.create(
            enrollment=enrollment,
            status=ExamSession.Status.COMPLETED,
            expires_at=self.now + datetime.timedelta(hours=2),
            score=Decimal("85.00"),
        )
        q = Question.objects.create(exam=exam, order=1, title="Q1", statement="Stmt", marks=Decimal("10.00"))
        sub = Submission.objects.create(
            session=session,
            question=q,
            verdict=SubmissionVerdict.ACCEPTED,
            score=Decimal("10.00"),
            max_score=Decimal("10.00"),
        )

        # Archive the exam
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/exams/{exam.id}/archive/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # Confirm all downstream objects remain 100% intact
        exam.refresh_from_db()
        self.assertTrue(exam.is_archived)
        self.assertTrue(ExamEnrollment.objects.filter(pk=enrollment.pk).exists())
        self.assertTrue(ExamSession.objects.filter(pk=session.pk).exists())
        self.assertTrue(Submission.objects.filter(pk=sub.pk).exists())

        # Submissions API still resolves them
        res_sub = self.client.get(f"/api/v1/exams/{exam.id}/submissions/")
        self.assertEqual(res_sub.status_code, status.HTTP_200_OK)
        sub_list = res_sub.data.get("data", [])
        self.assertEqual(len(sub_list), 1)

    # ─── 18-25. Question Paper Archival & Integrity ───────────────────────────

    def test_18_archived_paper_hidden_from_default_list(self):
        """Archived question paper is excluded from the default question paper list."""
        archived_paper = self._create_paper(title="Archived Paper", is_archived=True)
        active_paper = self._create_paper(title="Active Paper", is_archived=False)

        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/exams/papers/")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [p["id"] for p in items]
        self.assertNotIn(archived_paper.id, ids)
        self.assertIn(active_paper.id, ids)

    def test_19_archived_paper_visible_in_archived_filter(self):
        """Archived question paper appears under status=archived or archived=true."""
        archived_paper = self._create_paper(title="Archived Paper", is_archived=True)
        active_paper = self._create_paper(title="Active Paper", is_archived=False)

        self.client.force_authenticate(user=self.admin)
        # Using status=archived
        res = self.client.get("/api/v1/exams/papers/?status=archived")
        items = res.data.get("results", res.data.get("data", res.data))
        ids = [p["id"] for p in items]
        self.assertIn(archived_paper.id, ids)
        self.assertNotIn(active_paper.id, ids)

        # Using archived=true
        res2 = self.client.get("/api/v1/exams/papers/?archived=true")
        items2 = res2.data.get("results", res2.data.get("data", res2.data))
        ids2 = [p["id"] for p in items2]
        self.assertIn(archived_paper.id, ids2)
        self.assertNotIn(active_paper.id, ids2)

    def test_20_question_paper_restore(self):
        """Restoring an archived question paper returns it to the active pool."""
        paper = self._create_paper(title="Restore Paper", is_archived=True)
        self.client.force_authenticate(user=self.admin)

        res = self.client.post(f"/api/v1/exams/papers/{paper.id}/restore/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertFalse(paper.is_archived)

        res_list = self.client.get("/api/v1/exams/papers/")
        items = res_list.data.get("results", res_list.data.get("data", res_list.data))
        ids = [p["id"] for p in items]
        self.assertIn(paper.id, ids)

    def test_21_paper_frozen_snapshot_remains_intact_after_archive(self):
        """Archiving a question paper keeps its frozen versions & snapshots fully intact."""
        paper = self._create_paper(title="Snapshot Paper", is_archived=False)
        self.assertEqual(paper.versions.count(), 1)
        snapshot_before = paper.versions.first().snapshot

        self.client.force_authenticate(user=self.admin)
        self.client.post(f"/api/v1/exams/papers/{paper.id}/archive/")
        paper.refresh_from_db()
        self.assertTrue(paper.is_archived)

        self.assertEqual(paper.versions.count(), 1)
        self.assertEqual(paper.versions.first().snapshot, snapshot_before)

    def test_22_exam_references_remain_valid_after_paper_archival(self):
        """An exam referencing an archived paper version continues to function seamlessly."""
        paper = self._create_paper(title="Bound Paper", is_archived=False)
        exam = self._create_exam(title="Bound Exam", paper=paper)

        self.client.force_authenticate(user=self.admin)
        self.client.post(f"/api/v1/exams/papers/{paper.id}/archive/")

        exam.refresh_from_db()
        self.assertEqual(exam.question_paper_id, paper.id)
        self.assertEqual(exam.question_paper_version, paper.version)

    def test_23_results_and_submissions_valid_after_paper_archival(self):
        """Downstream results and submissions remain fully resolvable when paper is archived."""
        paper = self._create_paper(title="Historical Paper", is_archived=False)
        exam = self._create_exam(title="Historical Exam", paper=paper)
        enrollment = ExamEnrollment.objects.create(exam=exam, student=self.student, status="completed", final_score=Decimal("92.00"))
        session = ExamSession.objects.create(
            enrollment=enrollment,
            status=ExamSession.Status.COMPLETED,
            expires_at=self.now + datetime.timedelta(hours=2),
            score=Decimal("92.00"),
        )

        self.client.force_authenticate(user=self.admin)
        self.client.post(f"/api/v1/exams/papers/{paper.id}/archive/")

        # Verify results endpoint resolves enrollment score
        res_res = self.client.get(f"/api/v1/exams/{exam.id}/results/")
        self.assertEqual(res_res.status_code, status.HTTP_200_OK)
        results = res_res.data.get("data", [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["final_score"], 92.0)

    def test_24_paper_archival_authorization(self):
        """Only administrators can archive/restore question papers."""
        paper = self._create_paper(title="Auth Paper", is_archived=False)

        # Faculty cannot archive
        self.client.force_authenticate(user=self.faculty)
        res_fac = self.client.post(f"/api/v1/exams/papers/{paper.id}/archive/")
        self.assertEqual(res_fac.status_code, status.HTTP_403_FORBIDDEN)

        # Student cannot archive
        self.client.force_authenticate(user=self.student)
        res_stu = self.client.post(f"/api/v1/exams/papers/{paper.id}/archive/")
        self.assertEqual(res_stu.status_code, status.HTTP_403_FORBIDDEN)

        paper.refresh_from_db()
        self.assertFalse(paper.is_archived)

    def test_25_paper_version_specific_behavior(self):
        """Archiving paper v1 does not interfere with v2 or new versions."""
        paper = self._create_paper(title="Multi-Version Paper", version=1, is_archived=False)
        self.client.force_authenticate(user=self.admin)
        self.client.post(f"/api/v1/exams/papers/{paper.id}/archive/")
        paper.refresh_from_db()
        self.assertTrue(paper.is_archived)

        # Creating a separate paper v2 remains active
        paper_v2 = self._create_paper(title="Multi-Version Paper v2", version=2, is_archived=False)
        self.assertFalse(paper_v2.is_archived)

        res_list = self.client.get("/api/v1/exams/papers/")
        items = res_list.data.get("results", res_list.data.get("data", res_list.data))
        ids = [p["id"] for p in items]
        self.assertNotIn(paper.id, ids)
        self.assertIn(paper_v2.id, ids)

    # ─── 26-27. Performance & N+1 Prevention ──────────────────────────────────

    def test_26_no_n_plus_one_on_exam_list(self):
        """Admin Exam list executes constant queries regardless of item count."""
        # Create 5 exams
        for i in range(5):
            self._create_exam(title=f"Perf Exam {i}")

        self.client.force_authenticate(user=self.admin)
        with self.assertNumQueries(5):
            # Paginated query + joins + prefetches (academic_assignments, enrollments, questions)
            res = self.client.get("/api/v1/exams/")
            self.assertEqual(res.status_code, status.HTTP_200_OK)

        # Add 5 more exams
        for i in range(5, 10):
            self._create_exam(title=f"Perf Exam {i}")

        with self.assertNumQueries(5):
            # Count must remain exactly 5 queries, demonstrating constant O(1) complexity
            res2 = self.client.get("/api/v1/exams/")
            self.assertEqual(res2.status_code, status.HTTP_200_OK)

    def test_27_no_n_plus_one_on_paper_list(self):
        """Question Paper list executes constant 3 queries regardless of item count."""
        for i in range(5):
            self._create_paper(title=f"Paper Perf {i}")

        self.client.force_authenticate(user=self.admin)
        with self.assertNumQueries(3):
            res = self.client.get("/api/v1/exams/papers/")
            self.assertEqual(res.status_code, status.HTTP_200_OK)

        for i in range(5, 10):
            self._create_paper(title=f"Paper Perf {i}")

        with self.assertNumQueries(3):
            res2 = self.client.get("/api/v1/exams/papers/")
            self.assertEqual(res2.status_code, status.HTTP_200_OK)
