from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = (
        "Deprecated: Master Admin authentication uses passwordless email OTP. "
        "Delegates to `recover_admin` for shell-only administrator recovery."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--issue-recovery-otp',
            action='store_true',
            help='Issue a single-use 5-minute recovery OTP on the server terminal.',
        )
        parser.add_argument(
            '--status',
            action='store_true',
            help='Show Master Admin configuration and active OTP status.',
        )

    def handle(self, *args, **options):
        self.stdout.write(
            self.style.WARNING(
                "Password login is disabled for Master Admin; use `python manage.py recover_admin` "
                "for emergency recovery."
            )
        )
        if options['issue_recovery_otp']:
            call_command('recover_admin', issue_recovery_otp=True)
        else:
            call_command('recover_admin', status=True)
