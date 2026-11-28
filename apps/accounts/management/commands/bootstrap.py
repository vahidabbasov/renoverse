"""Set up a fresh online portal: the first store and the CEO account.

Runs every time the server starts on Render and does nothing once things exist, so it's
safe to repeat. The CEO's details come from environment variables you fill in on Render
(ADMIN_USERNAME, ADMIN_EMAIL, ADMIN_PASSWORD) — never from code. The CEO must choose a
new password at their first sign-in.
"""

import os

from django.core.management.base import BaseCommand

from apps.accounts.models import Role, Store, User


class Command(BaseCommand):
    help = "Create the first store and CEO account if they don't exist yet."

    def handle(self, *args, **options):
        if not Store.objects.exists():
            name = os.environ.get("FIRST_STORE_NAME", "").strip() or "Main showroom"
            city = os.environ.get("FIRST_STORE_CITY", "").strip() or "—"
            Store.objects.create(name=name, city=city)
            self.stdout.write(f"Created store: {name}")

        if (
            User.objects.filter(role=Role.CEO).exists()
            or User.objects.filter(is_superuser=True).exists()
        ):
            self.stdout.write("CEO account already exists — nothing to do.")
            return

        username = os.environ.get("ADMIN_USERNAME", "").strip()
        password = os.environ.get("ADMIN_PASSWORD", "")
        if not username or not password:
            self.stdout.write(
                self.style.WARNING(
                    "No CEO account yet. Fill in ADMIN_USERNAME and ADMIN_PASSWORD on Render, "
                    "then redeploy."
                )
            )
            return
        User.objects.create_superuser(
            username=username,
            email=os.environ.get("ADMIN_EMAIL", "").strip(),
            password=password,
            role=Role.CEO,
            first_name=os.environ.get("ADMIN_FIRST_NAME", "").strip(),
            must_change_password=True,
        )
        self.stdout.write(self.style.SUCCESS(f"Created CEO account: {username}"))
