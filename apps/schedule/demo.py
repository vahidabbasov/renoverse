"""Sample appointments around today, matching the demo leads' next steps."""

from datetime import datetime, time, timedelta

from django.utils import timezone

from apps.accounts.models import Store, User
from apps.crm.models import Customer

from .models import Appointment

# customer first name (or None), kind, title, days from today, hour, minutes, who, store
DEMO_APPOINTMENTS = [
    ("Priya", Appointment.Kind.CONSULTATION, "", 2, 10, 90, "jamie", None),
    ("Tom", Appointment.Kind.CONSULTATION, "", 3, 14, 60, "nora", None),
    ("Daniel", Appointment.Kind.SHOWROOM, "", 4, 11, 90, "nora", None),
    ("Victor", Appointment.Kind.MEASURE, "Measure whole first floor", 1, 9, 120, "omar", None),
    ("Grace", Appointment.Kind.SHOWROOM, "Pick tile and vanity", 0, 15, 60, "jamie", None),
    ("Ellen", Appointment.Kind.WALKTHROUGH, "Rough-in walkthrough with Ellen", 2, 16, 30, "sam",
     None),
    (None, Appointment.Kind.MEETING, "Weekly sales meeting", 0, 8, 60, "nora",
     "Columbia showroom"),
    (None, Appointment.Kind.MEETING, "Weekly sales meeting", 7, 8, 60, "nora",
     "Columbia showroom"),
]  # fmt: skip


def create_demo_appointments(stdout=None) -> int:
    if Appointment.objects.exists():
        return 0
    from apps.projects.models import Project

    tz = timezone.get_current_timezone()
    today = timezone.localdate()
    users = {u.username: u for u in User.objects.all()}
    count = 0
    for first, kind, title, days, hour, minutes, who, store_name in DEMO_APPOINTMENTS:
        lead = project = None
        if first:
            customer = Customer.objects.filter(first_name=first).first()
            lead = customer and customer.leads.first()
            if lead is None:
                continue
            project = Project.objects.filter(lead=lead).first()
            if project:
                lead = None  # job appointments hang off the project
        store = (lead and lead.store) or (project and project.store) or Store.objects.filter(
            name=store_name).first()  # fmt: skip
        if store is None:
            continue
        home = (lead and lead.home) or (project and project.home)
        starts = datetime.combine(today + timedelta(days=days), time(hour), tzinfo=tz)
        customer_name = (lead or project).customer.name if (lead or project) else ""
        Appointment.objects.create(
            kind=kind, title=title or f"{Appointment.Kind(kind).label} · {customer_name}",
            store=store, lead=lead, project=project, starts_at=starts,
            ends_at=starts + timedelta(minutes=minutes), assigned_to=users.get(who),
            location=f"{home.street}, {home.city}" if home else store.name,
            created_by=users.get("maya") or users.get(who),
        )  # fmt: skip
        count += 1
    if stdout:
        stdout.write(f"Created {count} demo appointments.")
    return count
