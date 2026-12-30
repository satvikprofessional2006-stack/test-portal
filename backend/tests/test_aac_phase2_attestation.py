"""Tests for AAC Phase 2 Cryptographic Lockdown Attestation and Anti-Spoofing."""

import time
import base64
import hmac
import hashlib
from datetime import timedelta
from django.test import TestCase, override_settings
from django.utils import timezone
from django.conf import settings
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole
from academic.models import Department, Program, StudentAcademicEnrollment
from exams.models import Exam, ExamAssignment, ExamEnrollment
from sessions.models import ExamSession
from django.core.cache import cache
from sessions.views import (
    generate_lockdown_challenge,
    verify_lockdown_attestation,
)
from security.models import DeviceRegistration, DeviceRegistrationStatus
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes, serialization

# Approved test keypair
APPROVED_PRIV_BYTES = bytes.fromhex("dbba7f1b66d998967705ccbb733014743025160e9dfe1c1f4ed30a135eb9ddb7")
APPROVED_PUB_HEX = "04591910a186b58780ac91848c57cb2c5d225a0ea2dfaf7b406ff1de76c271ac23f5b93769d6de96a3d00c5265b1fff476db2aa50d8fb5a60bf4f6523f0179a777"


def generate_test_native_attestation(
    nonce: str,
    user_id: int,
    exam_id: int,
    timestamp: int = None,
    private_key_bytes: bytes = None,
    public_key_hex: str = None,
    state: str = "ACTIVE",
    is_active: bool = True,
    client_id: str = "desktop-exam-client-mac-v1",
    tamper_sig: bool = False,
    tamper_msg: bool = False,
) -> dict:
    """Helper to generate a cryptographic native attestation payload for testing."""
    if timestamp is None:
        timestamp = int(time.time())

    priv_bytes = private_key_bytes or APPROVED_PRIV_BYTES
    pub_hex = public_key_hex or APPROVED_PUB_HEX

    canonical_msg = f"aac_attestation:v1:{nonce}:{user_id}:{exam_id}:{state}:{1 if is_active else 0}:{timestamp}:{client_id}"

    priv_key = ec.derive_private_key(int.from_bytes(priv_bytes, "big"), ec.SECP256R1())
    sig_bytes = priv_key.sign(canonical_msg.encode("utf-8"), ec.ECDSA(hashes.SHA256()))

    if tamper_sig:
        # Flip bytes in DER signature
        b = bytearray(sig_bytes)
        b[-1] ^= 0xFF
        sig_bytes = bytes(b)

    reported_msg = canonical_msg
    if tamper_msg:
        reported_msg = canonical_msg + "_tampered"

    return {
        "signature": base64.b64encode(sig_bytes).decode("ascii"),
        "public_key": pub_hex,
        "key_id": "mac-native-ecdsa-p256",
        "canonical_message": reported_msg,
        "timestamp": timestamp,
        "client_id": client_id,
        "native_state": state,
        "is_active": is_active,
    }


class AACPhase2AttestationTests(TestCase):
    """Test cryptographic nonce generation, native ECDSA attestation, and anti-spoofing."""

    def setUp(self):
        self.client = APIClient()
        cache.clear()

        # Build academic structure
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.prog = Program.objects.create(department=self.dept, code="BTECH_CSE", name="B.Tech CSE")

        # Create student user
        self.student = User.objects.create_user(
            email="student_attest@university.edu",
            password="TestPassword123!",
            full_name="Alice Attestation Student",
            roll_number="CSE-2026-ATT",
            role=UserRole.STUDENT,
        )

        StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept,
            program=self.prog,
            current_semester=3,
            section="A",
            roll_number="CSE-2026-ATT",
            academic_year="2026-27",
        )

        # Create admin user
        self.admin = User.objects.create_user(
            email="admin_attest@university.edu",
            password="AdminPassword123!",
            full_name="Prof Admin",
            role=UserRole.ADMIN,
        )

        # Create active exam
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="AAC Phase 2 Attestation Exam",
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=2),
            duration_seconds=3600,
            allowed_languages=["python3"],
            is_published=True,
            created_by=self.student,
        )
        ExamAssignment.objects.create(
            exam=self.exam,
            department=self.dept,
            program=self.prog,
            semester=3,
        )
        ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student,
        )

    def _build_valid_attestation(self, challenge=None, **kwargs):
        if challenge is None:
            challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        native_att = generate_test_native_attestation(
            nonce=challenge["nonce"],
            user_id=self.student.id,
            exam_id=self.exam.id,
            timestamp=challenge["timestamp"],
            **kwargs,
        )
        return {
            "challenge": challenge,
            "native_attestation": native_att,
            "native_status": {"isActive": True, "state": "ACTIVE"},
            "displays": {"passed": True, "count": 1},
            "client_timestamp": timezone.now().isoformat(),
        }

    def test_challenge_generation_structure_and_signature(self):
        """Challenge must contain user_id, exam_id, nonce, timestamp, and valid HMAC signature."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        self.assertEqual(challenge["user_id"], self.student.id)
        self.assertEqual(challenge["exam_id"], self.exam.id)
        self.assertIn("nonce", challenge)
        self.assertIn("timestamp", challenge)
        self.assertIn("signature", challenge)
        self.assertEqual(len(challenge["nonce"]), 32)
        self.assertEqual(len(challenge["signature"]), 64)

    def test_valid_attestation_verification_passes(self):
        """Valid attestation with matching challenge, active native ECDSA signature, and single display passes."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(challenge)
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertTrue(is_valid, f"Expected valid, got: {reason}")
        self.assertIn("verified", reason)

    def test_tampered_challenge_signature_fails(self):
        """Attestation with tampered challenge HMAC signature is rejected."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        challenge["signature"] = "0" * 64
        attestation = self._build_valid_attestation(challenge)
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Invalid challenge signature.")

    def test_stale_challenge_rejection(self):
        """Attestation using a challenge older than 300 seconds is rejected."""
        stale_time = int(time.time() - 301)
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        raw = f"aac_challenge:{self.student.id}:{self.exam.id}:{challenge['nonce']}:{stale_time}"
        stale_sig = hmac.new(settings.SECRET_KEY.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
        challenge["timestamp"] = stale_time
        challenge["signature"] = stale_sig

        attestation = self._build_valid_attestation(challenge)
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Lockdown challenge expired.")

    def test_mismatched_session_binding(self):
        """Attestation minted for user A cannot be replayed by user B or for a different exam."""
        challenge = generate_lockdown_challenge(999, self.exam.id)
        attestation = self._build_valid_attestation(challenge)
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Challenge session mismatch.")

    def test_renderer_spoofed_native_status_without_crypto_rejected(self):
        """Attestation containing only renderer JS native_status without native ECDSA signature is strictly rejected."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = {
            "challenge": challenge,
            "native_status": {"isActive": True, "state": "ACTIVE"},
            "displays": {"passed": True, "count": 1},
        }
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Cryptographic native lockdown attestation required.")

    def test_invalid_signature_rejected(self):
        """Native attestation with corrupted signature bytes is rejected."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(challenge, tamper_sig=True)
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Invalid native attestation signature.")

    def test_modified_payload_rejected(self):
        """Native attestation with modified canonical message is rejected."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(challenge, tamper_msg=True)
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Modified attestation payload.")

    def test_untrusted_public_key_rejected(self):
        """Native attestation signed by a rogue/untrusted public key is rejected."""
        # Generate rogue EC keypair
        rogue_priv = ec.generate_private_key(ec.SECP256R1())
        rogue_pub = rogue_priv.public_key()
        from cryptography.hazmat.primitives import serialization
        rogue_pub_hex = rogue_pub.public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint,
        ).hex()
        rogue_priv_bytes = rogue_priv.private_numbers().private_value.to_bytes(32, "big")

        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(
            challenge,
            private_key_bytes=rogue_priv_bytes,
            public_key_hex=rogue_pub_hex,
        )
        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Untrusted lockdown client public key.")

    def test_replay_attack_prevention(self):
        """Replay of the same valid attestation nonce is rejected on second attempt."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(challenge)

        # First verification succeeds
        is_valid_1, _ = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertTrue(is_valid_1)

        # Second verification with same nonce MUST fail
        is_valid_2, reason_2 = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid_2)
        self.assertEqual(reason_2, "Attestation challenge has already been used.")

    def test_multiple_displays_rejected(self):
        """Attestation indicating multiple displays is rejected."""
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(challenge)
        attestation["displays"] = {"passed": False, "count": 2}

        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Multiple displays detected during attestation.")

    def test_lockdown_challenge_api_endpoint(self):
        """POST /api/v1/sessions/lockdown-challenge/<exam_id>/ returns signed challenge."""
        self.client.force_authenticate(user=self.student)
        response = self.client.post(f"/api/v1/sessions/lockdown-challenge/{self.exam.id}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertEqual(data["user_id"], self.student.id)
        self.assertEqual(data["exam_id"], self.exam.id)
        self.assertIn("nonce", data)
        self.assertIn("signature", data)

    def test_enter_exam_with_valid_attestation_persists_device_info(self):
        """POST /api/v1/sessions/enter/<exam_id>/ with cryptographic attestation succeeds and stores verified info."""
        self.client.force_authenticate(user=self.student)
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(challenge)

        response = self.client.post(
            f"/api/v1/sessions/enter/{self.exam.id}/",
            data={
                "lockdown_status": "active",
                "device_info": {"client": "desktop-exam-client", "os": "macOS"},
                "attestation": attestation,
            },
            format="json",
        )
        self.assertIn(response.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        session = ExamSession.objects.get(enrollment__exam=self.exam, enrollment__student=self.student)
        self.assertIn("lockdown_attestation", session.device_info)
        self.assertTrue(session.device_info["lockdown_attestation"]["verified"])
        self.assertEqual(session.device_info["lockdown_attestation"]["public_key"], APPROVED_PUB_HEX)

    def test_enter_exam_with_spoofed_renderer_attestation_rejected(self):
        """POST /api/v1/sessions/enter/<exam_id>/ with spoofed plain JSON attestation is rejected with 403."""
        self.client.force_authenticate(user=self.student)
        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        spoofed_attestation = {
            "challenge": challenge,
            "native_status": {"isActive": True, "state": "ACTIVE"},
            "displays": {"passed": True, "count": 1},
        }

        response = self.client.post(
            f"/api/v1/sessions/enter/{self.exam.id}/",
            data={
                "lockdown_status": "active",
                "device_info": {"client": "desktop-exam-client", "os": "macOS"},
                "attestation": spoofed_attestation,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("Cryptographic native lockdown attestation required", response.data["errors"]["detail"])
        self.assertFalse(ExamSession.objects.filter(enrollment__exam=self.exam, enrollment__student=self.student).exists())

    def test_admin_device_enrollment_succeeds(self):
        """Admin can successfully enroll and approve a hardware device key."""
        self.client.force_authenticate(user=self.admin)
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()

        response = self.client.post(
            "/api/v1/security/devices/enroll/",
            data={
                "device_id": "TEST-MAC-SERIAL-001",
                "public_key": pub_hex,
                "label": "MacBook Pro Lab 1",
                "model_name": "MacBookPro18,1",
                "client_version": "1.0.0",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.json()["success"])
        reg = DeviceRegistration.objects.get(public_key__iexact=pub_hex)
        self.assertEqual(reg.device_id, "TEST-MAC-SERIAL-001")
        self.assertEqual(reg.status, DeviceRegistrationStatus.APPROVED)
        self.assertEqual(reg.enrolled_by, self.admin)

    def test_student_self_registration_strictly_forbidden(self):
        """Arbitrary student cannot self-register or enroll device keys (returns 403)."""
        self.client.force_authenticate(user=self.student)
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()

        response = self.client.post(
            "/api/v1/security/devices/enroll/",
            data={
                "device_id": "ROGUE-DEVICE-UUID",
                "public_key": pub_hex,
                "label": "Student Rogue Laptop",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(DeviceRegistration.objects.filter(public_key__iexact=pub_hex).exists())

    def test_attestation_with_registered_device_succeeds(self):
        """Attestation signed by a registered approved device key passes verification."""
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()
        priv_bytes = priv.private_numbers().private_value.to_bytes(32, "big")

        DeviceRegistration.objects.create(
            device_id="APPROVED-MAC-01",
            public_key=pub_hex,
            status=DeviceRegistrationStatus.APPROVED,
            enrolled_by=self.admin,
        )

        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(
            challenge,
            private_key_bytes=priv_bytes,
            public_key_hex=pub_hex,
        )
        attestation["native_attestation"]["device_id"] = "APPROVED-MAC-01"

        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertTrue(is_valid, f"Expected verification to succeed, got error: {reason}")

    def test_attestation_with_unregistered_device_rejected(self):
        """Attestation signed by an unknown device key is rejected."""
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()
        priv_bytes = priv.private_numbers().private_value.to_bytes(32, "big")

        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(
            challenge,
            private_key_bytes=priv_bytes,
            public_key_hex=pub_hex,
        )

        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Untrusted lockdown client public key.")

    def test_attestation_with_revoked_device_rejected(self):
        """Attestation signed by a revoked device key is rejected."""
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()
        priv_bytes = priv.private_numbers().private_value.to_bytes(32, "big")

        DeviceRegistration.objects.create(
            device_id="COMPROMISED-MAC-02",
            public_key=pub_hex,
            status=DeviceRegistrationStatus.REVOKED,
            enrolled_by=self.admin,
            revoked_by=self.admin,
            revocation_reason="Reported stolen / binary tampered",
        )

        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(
            challenge,
            private_key_bytes=priv_bytes,
            public_key_hex=pub_hex,
        )

        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Lockdown device key has been revoked.")

    def test_admin_device_revocation_endpoint(self):
        """Admin can immediately revoke a compromised device via the API."""
        self.client.force_authenticate(user=self.admin)
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()

        device = DeviceRegistration.objects.create(
            device_id="LAB-MAC-55",
            public_key=pub_hex,
            status=DeviceRegistrationStatus.APPROVED,
            enrolled_by=self.admin,
        )

        response = self.client.post(
            f"/api/v1/security/devices/{device.id}/revoke/",
            data={"reason": "Security violation investigation"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        device.refresh_from_db()
        self.assertEqual(device.status, DeviceRegistrationStatus.REVOKED)
        self.assertEqual(device.revoked_by, self.admin)
        self.assertEqual(device.revocation_reason, "Security violation investigation")

    def test_device_id_mismatch_rejected(self):
        """Attestation claiming a different device ID than registered for the key is rejected."""
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()
        priv_bytes = priv.private_numbers().private_value.to_bytes(32, "big")

        DeviceRegistration.objects.create(
            device_id="GENUINE-DEVICE-UUID",
            public_key=pub_hex,
            status=DeviceRegistrationStatus.APPROVED,
            enrolled_by=self.admin,
        )

        challenge = generate_lockdown_challenge(self.student.id, self.exam.id)
        attestation = self._build_valid_attestation(
            challenge,
            private_key_bytes=priv_bytes,
            public_key_hex=pub_hex,
        )
        attestation["native_attestation"]["device_id"] = "SPOOFED-DEVICE-UUID"

        is_valid, reason = verify_lockdown_attestation(self.student.id, self.exam.id, attestation)
        self.assertFalse(is_valid)
        self.assertEqual(reason, "Device identifier does not match registered public key.")

    def test_admin_re_enrollment_updates_and_restores_device(self):
        """Re-enrolling a revoked device by an admin re-approves the device."""
        self.client.force_authenticate(user=self.admin)
        priv = ec.generate_private_key(ec.SECP256R1())
        pub_hex = priv.public_key().public_bytes(
            encoding=serialization.Encoding.X962,
            format=serialization.PublicFormat.UncompressedPoint
        ).hex()

        device = DeviceRegistration.objects.create(
            device_id="MAC-REPAIR-99",
            public_key=pub_hex,
            status=DeviceRegistrationStatus.REVOKED,
            enrolled_by=self.admin,
            revocation_reason="Temporarily disabled",
        )

        response = self.client.post(
            "/api/v1/security/devices/enroll/",
            data={
                "device_id": "MAC-REPAIR-99",
                "public_key": pub_hex,
                "label": "Repaired and Verified Mac",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        device.refresh_from_db()
        self.assertEqual(device.status, DeviceRegistrationStatus.APPROVED)
        self.assertEqual(device.revocation_reason, "")


