"""
Institutional Email Service (Phase P6).

Provides a provider-agnostic, template-driven abstraction for dispatching
multipart (plain-text and HTML) transactional emails across the platform.

Supported providers:
- Local console backend (development default)
- In-memory backend (automated tests / locmem)
- Standard SMTP (staging & production: Google Workspace, Microsoft 365, Institutional MTA)
"""

import logging
from typing import Any
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string, TemplateDoesNotExist
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

logger = logging.getLogger(__name__)


def _sanitize_log_context(context: dict[str, Any]) -> dict[str, Any]:
    """Sanitize context dictionary for safe diagnostic logging, stripping secrets."""
    sanitized = {}
    for k, v in context.items():
        k_lower = k.lower()
        if any(secret_term in k_lower for secret_term in ("password", "token", "secret", "otp")):
            sanitized[k] = "[REDACTED]"
        else:
            sanitized[k] = v
    return sanitized


def send_templated_email(
    to_email: str,
    subject: str,
    template_prefix: str,
    context: dict[str, Any] | None = None,
    from_email: str | None = None,
    fail_silently: bool = False,
) -> bool:
    """
    Renders and sends a multipart (text + HTML) email.

    Looks for:
      - templates/emails/{template_prefix}.txt (required plain-text fallback)
      - templates/emails/{template_prefix}.html (optional rich HTML content)

    Args:
        to_email: Destination email address.
        subject: Subject line for the message.
        template_prefix: Template base name inside templates/emails/ (without extension).
        context: Dictionary of context variables passed to the templates.
        from_email: Sender email (defaults to settings.DEFAULT_FROM_EMAIL).
        fail_silently: When False, re-raises any communication or configuration errors.

    Returns:
        True if the message was accepted by the configured backend, False otherwise.
    """
    context = context or {}
    clean_email = to_email.strip().lower() if to_email else ""

    try:
        validate_email(clean_email)
    except ValidationError as err:
        logger.error("Invalid recipient email provided for templated message: %s", clean_email)
        if not fail_silently:
            raise
        return False

    sender = from_email or getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@university.edu")

    # 1. Render required plain-text alternative
    txt_template = f"emails/{template_prefix}.txt"
    try:
        body_text = render_to_string(txt_template, context).strip()
    except TemplateDoesNotExist as exc:
        logger.error("Required plain-text email template missing: %s", txt_template)
        if not fail_silently:
            raise
        return False

    # 2. Build email message
    msg = EmailMultiAlternatives(
        subject=subject.strip(),
        body=body_text,
        from_email=sender,
        to=[clean_email],
    )

    # 3. Render and attach HTML alternative if available
    html_template = f"emails/{template_prefix}.html"
    try:
        body_html = render_to_string(html_template, context).strip()
        msg.attach_alternative(body_html, "text/html")
    except TemplateDoesNotExist:
        logger.debug("No HTML template found for %s; dispatching plain-text only.", template_prefix)
    except Exception as exc:
        logger.warning("Error rendering HTML email template %s: %s", html_template, exc)
        if not fail_silently:
            raise

    # 4. Dispatch through configured backend
    try:
        sent_count = msg.send(fail_silently=False)
        sanitized_ctx = _sanitize_log_context(context)
        logger.info(
            "Dispatched email [template=%s] to %s (subject='%s', context_keys=%s)",
            template_prefix,
            clean_email,
            subject,
            list(sanitized_ctx.keys()),
        )
        return sent_count > 0
    except Exception as exc:
        logger.error(
            "Failed to dispatch email [template=%s] to %s: %s",
            template_prefix,
            clean_email,
            exc,
        )
        if not fail_silently:
            raise
        return False


def send_account_invitation_email(
    to_email: str,
    user_name: str,
    setup_url: str,
    institution_name: str = "DHRONA Exam Portal",
    expires_hours: int = 24,
    fail_silently: bool = False,
) -> bool:
    """
    Sends an account provisioning invitation email with a secure setup URL.

    Security rule: NEVER includes plaintext passwords or temporary credentials.
    The recipient establishes their own confidential password via the setup URL.
    """
    context = {
        "user_name": user_name,
        "email": to_email,
        "setup_url": setup_url,
        "institution_name": institution_name,
        "expires_hours": expires_hours,
    }
    subject = f"Account Setup Invitation — {institution_name}"
    return send_templated_email(
        to_email=to_email,
        subject=subject,
        template_prefix="account_invitation",
        context=context,
        fail_silently=fail_silently,
    )


def send_password_reset_otp_email(
    to_email: str,
    user_name: str,
    otp: str,
    expires_minutes: int = 10,
    institution_name: str = "DHRONA Exam Portal",
    fail_silently: bool = False,
) -> bool:
    """
    Sends a 6-digit password recovery OTP email.

    Security rule: NEVER logs the plaintext OTP or exposes internal hashes.
    """
    context = {
        "user_name": user_name,
        "email": to_email,
        "otp": otp,
        "expires_minutes": expires_minutes,
        "institution_name": institution_name,
    }
    subject = f"{institution_name} — Password Recovery Verification Code"
    return send_templated_email(
        to_email=to_email,
        subject=subject,
        template_prefix="password_reset_otp",
        context=context,
        fail_silently=fail_silently,
    )


def send_password_reset_email(
    to_email: str,
    user_name: str,
    reset_url: str,
    institution_name: str = "DHRONA Exam Portal",
    expires_minutes: int = 30,
    fail_silently: bool = False,
) -> bool:
    """
    Sends a secure password reset link email.

    Security rule: NEVER includes plaintext passwords or OTPs.
    The recipient establishes their own confidential password via the reset URL.
    """
    context = {
        "user_name": user_name,
        "email": to_email,
        "reset_url": reset_url,
        "institution_name": institution_name,
        "expires_minutes": expires_minutes,
    }
    subject = f"{institution_name} — Password Reset Request"
    return send_templated_email(
        to_email=to_email,
        subject=subject,
        template_prefix="password_reset_link",
        context=context,
        fail_silently=fail_silently,
    )
