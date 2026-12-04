import os
import logging
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from admin_panel.models import AdminSecurityProfile

logger = logging.getLogger('cloud_storage.admin_bootstrap')


class AdminBootstrapNotConfiguredError(RuntimeError):
    """Raised when ADMIN_EMAIL is missing from configuration."""


def get_configured_admin_email() -> str:
    """
    Returns the configured Master Admin email address from Django settings or environment.
    Never hardcodes an email literal in source code.
    """
    email = (
        getattr(settings, 'ADMIN_EMAIL', '')
        or os.getenv('ADMIN_EMAIL')
        or ''
    ).strip().lower()
    if not email or '@' not in email:
        raise AdminBootstrapNotConfiguredError(
            "Master Admin email is not configured. Set ADMIN_EMAIL in backend/.env."
        )
    return email


def get_or_create_security_profile(admin_user, *, default_must_change: bool = False) -> AdminSecurityProfile:
    profile, _ = AdminSecurityProfile.objects.get_or_create(
        user=admin_user,
        defaults={'must_change_password': default_must_change},
    )
    return profile


def ensure_master_admin_for_email(admin_email: str):
    """
    Resolves or safely initializes the passwordless Django Master Admin superuser
    for the configured ADMIN_EMAIL, preserving existing DB user records and audit logs.
    """
    email_clean = admin_email.strip().lower()
    AuthUser = get_user_model()

    # 1. Exact email match among active Django superusers
    existing_by_email = AuthUser.objects.filter(
        email__iexact=email_clean,
        is_active=True,
        is_staff=True,
        is_superuser=True,
    ).order_by('id').first()
    if existing_by_email:
        get_or_create_security_profile(existing_by_email, default_must_change=False)
        return existing_by_email

    # 2. Preserve existing bootstrapped 'Admin' account by syncing its email cleanly
    bootstrap_username = (os.getenv('ADMIN_BOOTSTRAP_USERNAME') or 'Admin').strip() or 'Admin'
    with transaction.atomic():
        existing_admin = AuthUser.objects.filter(
            username=bootstrap_username,
            is_staff=True,
            is_superuser=True,
        ).first()
        if existing_admin:
            existing_admin.email = email_clean
            existing_admin.is_active = True
            existing_admin.set_unusable_password()
            existing_admin.save(update_fields=['email', 'is_active', 'password'])
            profile = get_or_create_security_profile(existing_admin, default_must_change=False)
            if profile.must_change_password:
                profile.must_change_password = False
                profile.save(update_fields=['must_change_password', 'updated_at'])
            logger.info("Synchronized existing Master Admin account email for passwordless OTP login.")
            return existing_admin

        # Refuse to silently promote a non-privileged account sharing that username
        conflict = AuthUser.objects.filter(username=bootstrap_username).first()
        if conflict:
            raise AdminBootstrapNotConfiguredError(
                f"Cannot initialize Master Admin: username '{bootstrap_username}' exists without superuser privileges."
            )

        # 3. Fresh database: create passwordless superuser (unusable password)
        admin_user = AuthUser.objects.create_superuser(
            username=bootstrap_username,
            email=email_clean,
            password=None,
        )
        admin_user.set_unusable_password()
        admin_user.save(update_fields=['password'])
        AdminSecurityProfile.objects.create(
            user=admin_user,
            must_change_password=False,
            token_version=1,
        )
        logger.info("Initialized passwordless Master Admin account for configured ADMIN_EMAIL.")
        return admin_user


def ensure_initial_master_admin() -> bool:
    """Compatibility helper for bootstrap_admin management command."""
    email = get_configured_admin_email()
    ensure_master_admin_for_email(email)
    return True
