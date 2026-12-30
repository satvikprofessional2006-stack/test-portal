#!/usr/bin/env python3
"""
Seed 50 test students enrolled in Exam #1 for controlled load testing.
"""

import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from accounts.models import User, UserRole
from exams.models import Exam, ExamEnrollment
from academic.models import Department, Program

def seed_load_students(count=50):
    exam = Exam.objects.first()
    if not exam:
        print("No exam found!")
        return

    print(f"Seeding {count} load test students for Exam: {exam.title}...")
    created_count = 0
    for i in range(1, count + 1):
        email = f"loadstudent{i}@college.edu"
        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "full_name": f"Load Student {i}",
                "role": UserRole.STUDENT,
                "roll_number": f"LD-2026-{i:03d}",
                "enrollment_id": f"ENR-LD-{i:03d}",
                "institution": "Institute of Engineering & Technology",
            }
        )
        if created:
            user.set_password("LoadTest@12345")
            user.save()
            created_count += 1
        
        ExamEnrollment.objects.get_or_create(
            exam=exam,
            student=user,
            defaults={"status": ExamEnrollment.Status.ENROLLED}
        )

    print(f"✓ {count} Load test students ready (Created: {created_count}, Total enrolled: {count}).")

if __name__ == "__main__":
    seed_load_students(50)
