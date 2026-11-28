"""Showcase mode: public demo logins and a daily rebuild of the sample data.

Turned on with DEMO_MODE=true plus a DEMO_PASSWORD (both set on Render). Then:

- the sign-in page lists one demo login per role, with the shared public password;
- demo logins are ordinary role accounts flagged `is_demo`: they never get the admin
  area, can't change passwords and can't manage the Team page;
- `python manage.py demo_reset --if-stale` (run on every start) wipes all customers,
  leads, estimates, price list and projects and rebuilds the sample data when it is
  older than DEMO_RESET_HOURS. Real (non-demo) accounts and stores are never touched.
"""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import User

# The logins shown on the sign-in page, in this order (one per role).
SHOWN = ["dana", "nora", "maya", "jamie", "sam", "jordan", "priya", "brightline"]


def demo_enabled() -> bool:
    return bool(settings.DEMO_MODE and settings.DEMO_PASSWORD)


def demo_logins() -> list[User]:
    if not demo_enabled():
        return []
    people = {
        u.username: u for u in User.objects.filter(is_demo=True, is_active=True, username__in=SHOWN)
    }
    return [people[name] for name in SHOWN if name in people]


def needs_reset(now=None) -> bool:
    """Rebuild when the sample data is old, or when part of it is missing (a visitor
    deleted it, or a new feature added sample records the current data doesn't have)."""
    from apps.crm.models import Lead
    from apps.estimates.models import Estimate
    from apps.projects.models import ChangeOrder, Message, Project
    from apps.schedule.models import Appointment

    now = now or timezone.now()
    oldest = User.objects.filter(is_demo=True).order_by("date_joined").first()
    limit = timedelta(hours=settings.DEMO_RESET_HOURS)
    if oldest is None or oldest.date_joined < now - limit:
        return True
    return not all(
        model.objects.exists()
        for model in (Lead, Estimate, Project, ChangeOrder, Appointment, Message)
    )


@transaction.atomic
def reset_demo(stdout=None) -> None:
    from apps.accounts.management.commands.seed import PEOPLE, STORES
    from apps.accounts.models import Role, Store
    from apps.crm.demo import create_demo_leads
    from apps.crm.models import Customer, Lead
    from apps.estimates.demo import create_demo_estimates, create_demo_price_list
    from apps.estimates.models import Estimate, PriceChange, PriceItem
    from apps.projects.demo import create_demo_projects
    from apps.projects.models import Project
    from apps.schedule.demo import create_demo_appointments
    from apps.schedule.models import Appointment

    def say(text):
        if stdout:
            stdout.write(text)

    # Order matters: projects protect estimates and leads, estimates protect leads,
    # leads protect customers.
    Appointment.objects.all().delete()
    Project.objects.all().delete()
    Estimate.objects.all().delete()
    PriceChange.objects.all().delete()
    PriceItem.objects.all().delete()
    Lead.objects.all().delete()
    Customer.objects.all().delete()
    User.objects.filter(is_demo=True).delete()

    stores = {}
    for data in STORES:
        store, _ = Store.objects.update_or_create(name=data["name"], defaults=data)
        stores[store.name] = store

    taken = set(User.objects.values_list("username", flat=True))
    for username, first, last, role, store_names, company in PEOPLE:
        if username in taken:
            say(f"Skipped demo login '{username}': a real account already uses that name.")
            continue
        user = User(
            username=username,
            first_name=first,
            last_name=last,
            role=role,
            company=company,
            email=f"{username}@example.test",
            is_demo=True,
            is_staff=False,
            is_superuser=False,
        )
        user.set_password(settings.DEMO_PASSWORD)
        user.save()
        if role not in {Role.CEO, Role.WAREHOUSE_MANAGER, Role.ACCOUNTANT}:
            user.stores.set([stores[name] for name in store_names])

    create_demo_leads(stdout)
    create_demo_price_list(stdout)
    create_demo_estimates(stdout)
    create_demo_projects(stdout)
    create_demo_appointments(stdout)
    say("Demo data rebuilt.")
