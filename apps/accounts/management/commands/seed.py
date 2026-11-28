"""Create demo stores and one person for every role.

Run it on any machine to get the same starting data:

    python manage.py seed

Development only: it refuses to run when DEBUG is off unless you pass --force.
Running it again updates the same records instead of creating duplicates.
"""

import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Role, Store, User

STORES = [
    {"name": "Columbia showroom", "city": "Columbia"},
    {"name": "Towson showroom", "city": "Towson"},
]

# username, first, last, role, store names, company
PEOPLE = [
    ("dana", "Dana", "Brooks", Role.CEO, [], ""),
    ("nora", "Nora", "Ellis", Role.STORE_MANAGER, ["Columbia showroom"], ""),
    ("omar", "Omar", "Haddad", Role.STORE_MANAGER, ["Towson showroom"], ""),
    ("maya", "Maya", "Lin", Role.SALES_COORDINATOR, ["Columbia showroom"], ""),
    ("jamie", "Jamie", "Torres", Role.DESIGNER, ["Columbia showroom"], ""),
    ("sam", "Sam", "Rivera", Role.PROJECT_MANAGER, ["Columbia showroom"], ""),
    ("jordan", "Jordan", "Ortiz", Role.WAREHOUSE_MANAGER, [], ""),
    ("priya", "Priya", "Nair", Role.ACCOUNTANT, [], ""),
    ("brightline", "", "", Role.CREW, ["Columbia showroom"], "Brightline Electric"),
]


class Command(BaseCommand):
    help = "Create demo stores and a demo user for every role (development only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force", action="store_true", help="Run even when DEBUG is off (never in production)."
        )

    @transaction.atomic
    def handle(self, *args, force=False, **options):
        if not settings.DEBUG and not force:
            raise CommandError("Refusing to seed demo data while DEBUG is off.")
        password = os.environ.get("SEED_PASSWORD")
        if not password:
            raise CommandError("Set SEED_PASSWORD in your .env file first (see .env.example).")

        stores = {}
        for data in STORES:
            store, _ = Store.objects.update_or_create(name=data["name"], defaults=data)
            stores[store.name] = store

        for username, first, last, role, store_names, company in PEOPLE:
            user, created = User.objects.update_or_create(
                username=username,
                defaults={
                    "first_name": first,
                    "last_name": last,
                    "role": role,
                    "company": company,
                    "email": f"{username}@example.com",
                    "is_staff": role == Role.CEO,
                    "is_superuser": role == Role.CEO,
                },
            )
            user.set_password(password)
            user.save()
            user.stores.set([stores[name] for name in store_names])
            verb = "Created" if created else "Updated"
            self.stdout.write(f"{verb} {user.role_label}: {user.display_name} ({username})")

        from apps.crm.demo import create_demo_leads

        create_demo_leads(self.stdout)

        from apps.estimates.demo import create_demo_estimates, create_demo_price_list

        create_demo_price_list(self.stdout)
        create_demo_estimates(self.stdout)

        from apps.projects.demo import create_demo_projects

        create_demo_projects(self.stdout)

        from apps.schedule.demo import create_demo_appointments

        create_demo_appointments(self.stdout)
        self.stdout.write(
            self.style.SUCCESS(f"Seeded {len(STORES)} stores and {len(PEOPLE)} people.")
        )
