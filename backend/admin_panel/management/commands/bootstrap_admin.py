from django.core.management.base import BaseCommand, CommandError
from admin_panel.bootstrap import (
    ensure_master_admin_for_email,
    get_configured_admin_email,
    AdminBootstrapNotConfiguredError,
)


class Command(BaseCommand):
    help = (
        "Initializes or synchronizes the passwordless Master Admin account "
        "from ADMIN_EMAIL in environment variables."
    )

    def handle(self, *args, **options):
        try:
            email = get_configured_admin_email()
            admin_user = ensure_master_admin_for_email(email)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Passwordless Master Admin account '{admin_user.username}' synchronized "
                    f"for configured email '{admin_user.email}'."
                )
            )
        except AdminBootstrapNotConfiguredError as exc:
            raise CommandError(str(exc))
