import os
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone as dj_timezone

from admin_panel.audit import log_admin_event
from admin_panel.bootstrap import (
    AdminBootstrapNotConfiguredError,
    ensure_master_admin_for_email,
    get_configured_admin_email,
    get_or_create_security_profile,
)
from admin_panel.models import AdminAuditLog, AdminLoginOTP
from admin_panel.otp_manager import ADMIN_OTP_PURPOSE, issue_admin_login_otp


class Command(BaseCommand):
    help = (
        "Shell-only emergency recovery for passwordless Master Admin login. "
        "Supports inspecting status, updating admin email, clearing OTP cooldowns, "
        "revoking all active sessions, or issuing a single-use 5-minute OTP on the terminal."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--status',
            action='store_true',
            help='Show configured ADMIN_EMAIL, Django Master Admin record status, and active OTP state.',
        )
        parser.add_argument(
            '--update-email',
            dest='update_email',
            default='',
            help='Update the Django Master Admin user email to match a new ADMIN_EMAIL.',
        )
        parser.add_argument(
            '--clear-cooldown',
            action='store_true',
            help='Invalidate active/recent OTP challenges and clear rate cooldowns.',
        )
        parser.add_argument(
            '--revoke-sessions',
            action='store_true',
            help='Immediately invalidate all existing Master Admin JWT sessions.',
        )
        parser.add_argument(
            '--issue-recovery-otp',
            action='store_true',
            help=(
                'Emergency fallback when SMTP/email delivery is unavailable: generates one single-use '
                '5-minute 6-digit OTP on this server terminal only (never stored in plaintext or logged).'
            ),
        )

    def handle(self, *args, **options):
        if not any(
            [
                options['status'],
                options['update_email'],
                options['clear_cooldown'],
                options['revoke_sessions'],
                options['issue_recovery_otp'],
            ]
        ):
            options['status'] = True

        target_email = (options['update_email'] or '').strip().lower()
        if target_email:
            if '@' not in target_email:
                raise CommandError("Provide a valid email address for --update-email.")
            admin_user = ensure_master_admin_for_email(target_email)
            log_admin_event(
                actor='cli:recover_admin',
                actor_id=str(admin_user.pk),
                action='ADMIN_RECOVERY_EMAIL_UPDATED',
                target_account=target_email,
                result='SUCCESS',
                details='Master Admin email updated via local shell command.',
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Updated Master Admin '{admin_user.username}' email to '{target_email}'. "
                    "Ensure ADMIN_EMAIL in backend/.env matches this address."
                )
            )
            configured_email = target_email
        else:
            try:
                configured_email = get_configured_admin_email()
            except AdminBootstrapNotConfiguredError as exc:
                raise CommandError(str(exc))
            admin_user = ensure_master_admin_for_email(configured_email)

        profile = get_or_create_security_profile(admin_user, default_must_change=False)

        if options['clear_cooldown']:
            now = dj_timezone.now()
            updated = AdminLoginOTP.objects.filter(
                email=configured_email,
                purpose=ADMIN_OTP_PURPOSE,
            ).exclude(invalidated_reason='DELIVERY_FAILED').update(
                is_used=True,
                used_at=now,
                invalidated_reason='DELIVERY_FAILED',
            )
            profile.failed_login_attempts = 0
            profile.locked_until = None
            profile.save(update_fields=['failed_login_attempts', 'locked_until', 'updated_at'])
            log_admin_event(
                actor='cli:recover_admin',
                actor_id=str(admin_user.pk),
                action='ADMIN_RECOVERY_COOLDOWN_CLEARED',
                target_account=configured_email,
                result='SUCCESS',
                details=f'Cleared {updated} OTP challenge cooldown(s) via local shell.',
            )
            self.stdout.write(self.style.SUCCESS("Cleared active OTP cooldowns and lockouts."))

        if options['revoke_sessions']:
            profile.token_version += 1
            profile.save(update_fields=['token_version', 'updated_at'])
            log_admin_event(
                actor='cli:recover_admin',
                actor_id=str(admin_user.pk),
                action='ADMIN_SESSIONS_REVOKED',
                target_account=configured_email,
                result='SUCCESS',
                details='All Master Admin JWT sessions revoked via local shell.',
            )
            self.stdout.write(
                self.style.SUCCESS(f"Revoked all active sessions (token_version={profile.token_version}).")
            )

        if options['issue_recovery_otp']:
            _challenge, raw_otp = issue_admin_login_otp(
                admin_user=admin_user,
                email=configured_email,
                request=None,
                bypass_email_delivery=True,
            )
            self.stdout.write(
                self.style.WARNING(
                    "\n[EMERGENCY RECOVERY OTP — SINGLE-USE, EXPIRES IN 5 MINUTES]\n"
                    f"Admin Email : {configured_email}\n"
                    f"6-Digit OTP : {raw_otp}\n"
                    "Enter this code on the /Admin OTP Verification screen.\n"
                )
            )

        if options['status']:
            active_otps = AdminLoginOTP.objects.filter(
                email=configured_email,
                purpose=ADMIN_OTP_PURPOSE,
                is_used=False,
                expires_at__gt=dj_timezone.now(),
            ).count()
            self.stdout.write(
                f"Configured ADMIN_EMAIL : {configured_email}\n"
                f"Django Superuser ID   : {admin_user.pk} ({admin_user.username})\n"
                f"Active Unexpired OTPs : {active_otps}\n"
                f"Token Version         : {profile.token_version}\n"
                f"Total Audit Records   : {AdminAuditLog.objects.count()}"
            )
