"""
Comprehensive Manual QA & Stabilization Tests for Faculty & User Offboarding.

Covers all 18 test dimensions:
- Clean offboarding (no dependencies)
- Mandatory administrative note
- Pre-offboard impact analysis
- Question paper transfer vs archive retention
- Invalid transfer target validation
- Teaching assignment reassignment vs revocation
- Complete access revocation (access token & refresh token blacklisting)
- Login attempt after deactivation & audit trail
- Atomic rollback under partial failure conditions
- Self and privilege protection (RBAC + anti-self-lockout)
- Inactive target guards
- Repeat / duplicate offboard requests
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.tokens import RefreshToken

from academic.models import Department, Program, Subject, FacultySubjectAssignment
from exams.models import QuestionPaper, QuestionPaperVersion
from accounts.models import AuthAuditLog, AuthAuditEventType

User = get_user_model()


class FacultyOffboardingComprehensiveTestSuite(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Chief Admin
        self.admin = User.objects.create_user(
            email="chief_admin@university.edu",
            password="AdminPassword123!",
            full_name="Chief Administrator",
            role="admin",
        )

        # Faculty A (Offboard target)
        self.faculty_a = User.objects.create_user(
            email="faculty_a@university.edu",
            password="FacultyPassword123!",
            full_name="Prof. Alice Sharma",
            role="faculty",
        )

        # Faculty B (Valid reassignment target)
        self.faculty_b = User.objects.create_user(
            email="faculty_b@university.edu",
            password="FacultyPassword123!",
            full_name="Prof. Bob Verma",
            role="faculty",
        )

        # Faculty C (Another active faculty)
        self.faculty_c = User.objects.create_user(
            email="faculty_c@university.edu",
            password="FacultyPassword123!",
            full_name="Prof. Charlie Patel",
            role="faculty",
        )

        # Inactive Faculty
        self.faculty_inactive = User.objects.create_user(
            email="inactive_faculty@university.edu",
            password="FacultyPassword123!",
            full_name="Prof. Inactive User",
            role="faculty",
            is_active=False,
        )

        # Student user
        self.student = User.objects.create_user(
            email="student@university.edu",
            password="StudentPassword123!",
            full_name="Student Candidate",
            role="student",
        )

        # Proctor user
        self.proctor = User.objects.create_user(
            email="proctor@university.edu",
            password="ProctorPassword123!",
            full_name="Proctor Officer",
            role="proctor",
        )

        # Academic structure
        self.dept = Department.objects.create(name="Computer Science & Engineering", code="CSE")
        self.prog = Program.objects.create(department=self.dept, name="B.Tech CSE", code="BTECH-CSE", total_semesters=8)
        self.subject_1 = Subject.objects.create(department=self.dept, program=self.prog, name="Database Systems", code="CS301", semester=5)
        self.subject_2 = Subject.objects.create(department=self.dept, program=self.prog, name="Operating Systems", code="CS302", semester=5)

    # ─── 1. Clean Offboarding ───────────────────────────────────────────────
    def test_clean_offboarding(self):
        """Clean offboarding of a faculty member with no active assignments or papers."""
        clean_faculty = User.objects.create_user(
            email="clean_faculty@university.edu",
            password="Password123!",
            full_name="Clean Faculty",
            role="faculty",
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            f"/api/v1/auth/users/{clean_faculty.id}/offboard/",
            data={"reason": "Completed contract period cleanly."},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        clean_faculty.refresh_from_db()
        self.assertFalse(clean_faculty.is_active)
        self.assertTrue(User.objects.filter(id=clean_faculty.id).exists())

        audit = AuthAuditLog.objects.filter(
            event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED, email=clean_faculty.email
        ).first()
        self.assertIsNotNone(audit)
        self.assertEqual(audit.details.get("reason"), "Completed contract period cleanly.")

    # ─── 2. Mandatory Admin Note ─────────────────────────────────────────────
    def test_mandatory_admin_note(self):
        """Offboarding without a reason/note must be rejected and must not alter state."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "   "},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("reason", res.data.get("errors", {}).get("detail", "").lower())

        self.faculty_a.refresh_from_db()
        self.assertTrue(self.faculty_a.is_active)

        # Successful when valid note provided
        res2 = self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "Faculty resigned"},
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.faculty_a.refresh_from_db()
        self.assertFalse(self.faculty_a.is_active)

    # ─── 3. Impact Analysis ──────────────────────────────────────────────────
    def test_impact_analysis(self):
        """Pre-offboarding impact report correctly computes papers, assignments, and warnings without mutating data."""
        # Create papers in different statuses
        p1 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_1, created_by=self.faculty_a,
            title="Paper 1 Submitted", total_marks=100, status="submitted"
        )
        p2 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_2, created_by=self.faculty_a,
            title="Paper 2 Draft", total_marks=100, status="draft"
        )
        # Create assignment
        a1 = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a, subject=self.subject_1, department=self.dept, program=self.prog,
            semester=5, academic_year="2026-2027", is_active=True
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/auth/users/{self.faculty_a.id}/offboard-impact/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        data = res.data.get("data", {})
        self.assertEqual(data["papers"]["total"], 2)
        self.assertEqual(data["papers"]["by_status"].get("submitted"), 1)
        self.assertEqual(data["papers"]["by_status"].get("draft"), 1)
        self.assertEqual(len(data["assignments"]), 1)
        self.assertEqual(data["assignments"][0]["subject_code"], "CS301")
        self.assertTrue(len(data["warnings"]) >= 2)

        # Verify impact endpoint DID NOT mutate data
        self.faculty_a.refresh_from_db()
        self.assertTrue(self.faculty_a.is_active)
        p1.refresh_from_db()
        self.assertEqual(p1.created_by, self.faculty_a)

    # ─── 4. Question Paper Transfer & Archive ────────────────────────────────
    def test_question_paper_transfer_and_archive(self):
        """Paper 1 transferred to Faculty B; Paper 2 kept archived under Faculty A."""
        p1 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_1, created_by=self.faculty_a,
            title="Paper 1 Transfer", total_marks=100, status="approved"
        )
        p2 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_2, created_by=self.faculty_a,
            title="Paper 2 Archive", total_marks=100, status="approved"
        )
        v1 = QuestionPaperVersion.objects.create(
            paper=p1, version_number=1, status="approved", snapshot={"questions": []}, created_by=self.faculty_a
        )

        self.client.force_authenticate(user=self.admin)
        payload = {
            "reason": "Departmental transfer",
            "paper_transfers": [
                {"subject_id": self.subject_1.id, "to_faculty_id": self.faculty_b.id}
                # subject_2 not transferred -> archived under faculty_a
            ]
        }
        res = self.client.post(f"/api/v1/auth/users/{self.faculty_a.id}/offboard/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p1.created_by, self.faculty_b)
        self.assertEqual(p2.created_by, self.faculty_a)
        # Version author history preserved
        v1.refresh_from_db()
        self.assertEqual(v1.created_by, self.faculty_a)

    # ─── 5. Invalid Transfer Target Rejection ────────────────────────────────
    def test_invalid_transfer_target_rejection(self):
        """Attempting to transfer to nonexistent, inactive, or non-faculty role fails safely."""
        p1 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_1, created_by=self.faculty_a,
            title="Paper 1", total_marks=100, status="draft"
        )
        self.client.force_authenticate(user=self.admin)

        # 1. Nonexistent faculty ID
        res_nonexistent = self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "Test", "paper_transfers": [{"subject_id": self.subject_1.id, "to_faculty_id": 999999}]},
            format="json",
        )
        self.assertEqual(res_nonexistent.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Inactive faculty ID
        res_inactive = self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "Test", "paper_transfers": [{"subject_id": self.subject_1.id, "to_faculty_id": self.faculty_inactive.id}]},
            format="json",
        )
        self.assertEqual(res_inactive.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Student role recipient
        res_student = self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "Test", "paper_transfers": [{"subject_id": self.subject_1.id, "to_faculty_id": self.student.id}]},
            format="json",
        )
        self.assertEqual(res_student.status_code, status.HTTP_400_BAD_REQUEST)

        # Verify no mutations
        self.faculty_a.refresh_from_db()
        self.assertTrue(self.faculty_a.is_active)
        p1.refresh_from_db()
        self.assertEqual(p1.created_by, self.faculty_a)

    # ─── 6. Teaching Assignment Reassignment & Revocation ────────────────────
    def test_teaching_assignment_reassignment(self):
        """Assignment 1 reassigned to Faculty B; Assignment 2 revoked cleanly."""
        a1 = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a, subject=self.subject_1, department=self.dept, program=self.prog,
            semester=5, academic_year="2026-2027", is_active=True
        )
        a2 = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a, subject=self.subject_2, department=self.dept, program=self.prog,
            semester=5, academic_year="2026-2027", is_active=True
        )

        self.client.force_authenticate(user=self.admin)
        payload = {
            "reason": "Faculty resignation",
            "assignment_transfers": [
                {"assignment_id": a1.id, "to_faculty_id": self.faculty_b.id}
                # a2 omitted -> revoked
            ]
        }
        res = self.client.post(f"/api/v1/auth/users/{self.faculty_a.id}/offboard/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # Faculty B receives assignment
        b_asgn = FacultySubjectAssignment.objects.filter(faculty=self.faculty_b, subject=self.subject_1).first()
        self.assertIsNotNone(b_asgn)
        self.assertTrue(b_asgn.is_active)

        # Faculty A has no active assignments remaining
        self.assertEqual(FacultySubjectAssignment.objects.filter(faculty=self.faculty_a, is_active=True).count(), 0)

    # ─── 7. Access Revocation ────────────────────────────────────────────────
    def test_access_revocation(self):
        """Tokens issued prior to offboarding cannot be used or refreshed after offboarding."""
        # 1. Obtain valid tokens for Faculty A
        refresh = RefreshToken.for_user(self.faculty_a)
        access_token = str(refresh.access_token)
        refresh_token = str(refresh)

        # Verify access token works initially
        faculty_client = APIClient()
        faculty_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        res_before = faculty_client.get("/api/v1/auth/me/")
        self.assertEqual(res_before.status_code, status.HTTP_200_OK)

        # 2. Chief Admin offboards Faculty A
        self.client.force_authenticate(user=self.admin)
        offboard_res = self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "Immediate security separation"},
            format="json",
        )
        self.assertEqual(offboard_res.status_code, status.HTTP_200_OK)

        # 3. Test API call with existing access token -> 401 Unauthorized
        res_after = faculty_client.get("/api/v1/auth/me/")
        self.assertEqual(res_after.status_code, status.HTTP_401_UNAUTHORIZED)

        # 4. Test refreshing the token -> 401 Unauthorized (token is blacklisted / user inactive)
        res_refresh = self.client.post(
            "/api/v1/auth/refresh/",
            data={"refresh": refresh_token},
            format="json",
        )
        self.assertEqual(res_refresh.status_code, status.HTTP_401_UNAUTHORIZED)

    # ─── 8. Login After Offboarding ──────────────────────────────────────────
    def test_login_after_offboarding(self):
        """Offboarded user cannot log in. Proper LOGIN_FAILED audit log recorded."""
        self.client.force_authenticate(user=self.admin)
        self.client.post(
            f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
            data={"reason": "Tenure ended"},
            format="json",
        )

        unauth_client = APIClient()
        login_res = unauth_client.post(
            "/api/v1/auth/login/",
            data={"email": self.faculty_a.email, "password": "FacultyPassword123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertNotIn("access", login_res.data)

        # Audit log verification
        failed_audit = AuthAuditLog.objects.filter(
            event_type=AuthAuditEventType.LOGIN_FAILED, email=self.faculty_a.email
        ).first()
        self.assertIsNotNone(failed_audit)

    # ─── 9. Atomic Rollback Under Partial Failure ────────────────────────────
    def test_atomic_rollback_under_partial_failure(self):
        """If any transfer in the request is invalid, entire transaction aborts without partial mutation."""
        p1 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_1, created_by=self.faculty_a,
            title="Paper 1", total_marks=100, status="draft"
        )
        p2 = QuestionPaper.objects.create(
            department=self.dept, subject=self.subject_2, created_by=self.faculty_a,
            title="Paper 2", total_marks=100, status="draft"
        )
        a1 = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a, subject=self.subject_1, department=self.dept, program=self.prog,
            semester=5, academic_year="2026-2027", is_active=True
        )

        self.client.force_authenticate(user=self.admin)
        # 1 valid transfer (subject_1 -> faculty_b) + 1 invalid transfer (subject_2 -> nonexistent 999999)
        payload = {
            "reason": "Test atomic rollback",
            "paper_transfers": [
                {"subject_id": self.subject_1.id, "to_faculty_id": self.faculty_b.id},
                {"subject_id": self.subject_2.id, "to_faculty_id": 999999},
            ],
            "assignment_transfers": [
                {"assignment_id": a1.id, "to_faculty_id": self.faculty_b.id}
            ]
        }
        res = self.client.post(f"/api/v1/auth/users/{self.faculty_a.id}/offboard/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # Verify ZERO partial mutations
        self.faculty_a.refresh_from_db()
        self.assertTrue(self.faculty_a.is_active)

        p1.refresh_from_db()
        p2.refresh_from_db()
        self.assertEqual(p1.created_by, self.faculty_a)
        self.assertEqual(p2.created_by, self.faculty_a)

        a1.refresh_from_db()
        self.assertTrue(a1.is_active)
        self.assertEqual(a1.faculty, self.faculty_a)

        # Verify no success audit log
        self.assertFalse(
            AuthAuditLog.objects.filter(
                event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED, email=self.faculty_a.email
            ).exists()
        )

    # ─── 10. Self and Privilege Protection ───────────────────────────────────
    def test_self_and_privilege_protection(self):
        """Admin cannot offboard self, admin accounts cannot be offboarded, non-admins cannot call endpoints."""
        self.client.force_authenticate(user=self.admin)

        # Admin cannot offboard own account
        res_self = self.client.post(
            f"/api/v1/auth/users/{self.admin.id}/offboard/",
            data={"reason": "Self offboard"},
            format="json",
        )
        self.assertEqual(res_self.status_code, status.HTTP_400_BAD_REQUEST)

        # Admin cannot offboard another admin
        other_admin = User.objects.create_user(
            email="other_admin@university.edu",
            password="AdminPassword123!",
            full_name="Second Admin",
            role="admin",
        )
        res_admin_target = self.client.post(
            f"/api/v1/auth/users/{other_admin.id}/offboard/",
            data={"reason": "Offboard admin"},
            format="json",
        )
        self.assertEqual(res_admin_target.status_code, status.HTTP_400_BAD_REQUEST)

        # Non-admin users cannot call offboard or impact endpoints (403 Forbidden)
        for user in [self.faculty_b, self.proctor, self.student]:
            non_admin_client = APIClient()
            non_admin_client.force_authenticate(user=user)

            res_impact = non_admin_client.get(f"/api/v1/auth/users/{self.faculty_a.id}/offboard-impact/")
            self.assertEqual(res_impact.status_code, status.HTTP_403_FORBIDDEN)

            res_offboard = non_admin_client.post(
                f"/api/v1/auth/users/{self.faculty_a.id}/offboard/",
                data={"reason": "Unauthorized call"},
                format="json",
            )
            self.assertEqual(res_offboard.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 11. Inactive Target Guard ───────────────────────────────────────────
    def test_inactive_target_guard(self):
        """Attempting to offboard an already deactivated account fails safely with 400 Bad Request."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            f"/api/v1/auth/users/{self.faculty_inactive.id}/offboard/",
            data={"reason": "Re-offboard inactive user"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already deactivated", res.data.get("errors", {}).get("detail", "").lower())

    # ─── 12. Repeat Offboard Request ─────────────────────────────────────────
    def test_repeat_offboard_request(self):
        """Submitting duplicate offboard requests rejects the second call without corrupting data."""
        self.client.force_authenticate(user=self.admin)
        payload = {"reason": "Faculty resignation"}

        res_1 = self.client.post(f"/api/v1/auth/users/{self.faculty_a.id}/offboard/", data=payload, format="json")
        self.assertEqual(res_1.status_code, status.HTTP_200_OK)

        res_2 = self.client.post(f"/api/v1/auth/users/{self.faculty_a.id}/offboard/", data=payload, format="json")
        self.assertEqual(res_2.status_code, status.HTTP_400_BAD_REQUEST)

    # ─── 13. Faculty Deletion Rule (Never Permanent Deletion) ────────────────
    def test_delete_faculty_rejects_permanent_deletion(self):
        """Direct permanent deletion of faculty accounts is blocked. Must use Offboarding workflow."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/auth/users/{self.faculty_a.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cannot be permanently deleted", res.data.get("errors", {}).get("detail", ""))
        self.assertIn("Offboarding workflow", res.data.get("errors", {}).get("detail", ""))

        # Verify faculty record remains in database
        self.faculty_a.refresh_from_db()
        self.assertTrue(self.faculty_a.is_active)
        self.assertTrue(User.objects.filter(id=self.faculty_a.id).exists())
