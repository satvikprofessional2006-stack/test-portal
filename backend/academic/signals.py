"""
Signals for academic models.
Triggers automatic reconciliation for pending student academic mappings when
new Programs or EnrollmentProgramMapping records are created or updated.
"""

import logging
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Program, EnrollmentProgramMapping

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Program)
def on_program_saved(sender, instance, created, **kwargs):
    """
    When a Program is created or activated, trigger reconciliation for any students
    with matching pending academic mappings.
    """
    if not instance.is_active:
        return

    try:
        from .mapping_service import reconcile_pending_academic_mappings
        reconcile_pending_academic_mappings(program=instance)
    except Exception as exc:
        logger.exception("Failed to reconcile pending mappings for program %s: %s", instance.code, exc)


@receiver(post_save, sender=EnrollmentProgramMapping)
def on_enrollment_mapping_saved(sender, instance, created, **kwargs):
    """
    When an EnrollmentProgramMapping rule is created or updated, trigger reconciliation
    for any pending students matching that enrollment code.
    """
    if not instance.is_active or not instance.program:
        return

    try:
        from .mapping_service import reconcile_pending_academic_mappings
        reconcile_pending_academic_mappings(
            code=instance.enrollment_code,
            program=instance.program,
        )
    except Exception as exc:
        logger.exception(
            "Failed to reconcile pending mappings for enrollment rule %s: %s",
            instance.enrollment_code,
            exc,
        )
