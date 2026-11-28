"""Rebuild the showcase sample data and demo logins (only when DEMO_MODE is on).

    python manage.py demo_reset              # rebuild now
    python manage.py demo_reset --if-stale   # rebuild only if older than DEMO_RESET_HOURS

Safe to run on every start: with demo mode off it does nothing.
"""

from django.core.management.base import BaseCommand

from apps.accounts.demo import demo_enabled, needs_reset, reset_demo


class Command(BaseCommand):
    help = "Rebuild the showcase sample data and demo logins (DEMO_MODE only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--if-stale", action="store_true", help="Only rebuild when the data is old."
        )

    def handle(self, *args, if_stale=False, **options):
        if not demo_enabled():
            self.stdout.write("Demo mode is off: nothing to do.")
            return
        if if_stale and not needs_reset():
            self.stdout.write("Demo data is fresh: skipped.")
            return
        reset_demo(self.stdout)
        self.stdout.write(self.style.SUCCESS("Demo logins and sample data are ready."))
