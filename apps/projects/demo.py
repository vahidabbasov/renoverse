"""A demo project in progress, built from the signed demo estimate."""

from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import User
from apps.estimates.models import Estimate, Trade

from .models import Project, Stage, Task, Update


def create_demo_projects(stdout=None) -> int:
    if Project.objects.exists():
        if stdout:
            stdout.write("Demo projects already exist — skipped.")
        return 0
    estimate = Estimate.objects.filter(status=Estimate.Status.SIGNED).first()
    if estimate is None:
        return 0
    users = {u.username: u for u in User.objects.all()}
    sam, crew = users.get("sam"), users.get("brightline")
    today = timezone.localdate()

    project = Project.create_from_estimate(estimate, users.get("nora"))
    project.project_manager = sam
    project.start_date = today - timedelta(days=14)
    project.target_end_date = today + timedelta(days=30)
    project.access_notes = "Gate code 4471. Customer works from home — use the side door."
    project.stage = Stage.ROUGH_IN
    project.save()

    project.scope_lines.filter(trade__in=[Trade.ELECTRICAL, Trade.HVAC]).update(assigned_to=crew)
    for line in project.scope_lines.filter(trade__in=[Trade.DEMO, Trade.PERMITS]):
        line.set_done(True, sam)
    first_electrical = project.scope_lines.filter(trade=Trade.ELECTRICAL).first()
    if first_electrical:
        first_electrical.set_done(True, crew)

    tasks = [
        ("Demolition and haul-away", Task.Kind.WORK, Trade.DEMO, -14, -12, sam, Task.Status.DONE),
        ("Building permit approved", Task.Kind.INSPECTION, Trade.PERMITS, -10, -10, sam,
         Task.Status.DONE),
        ("Order quartz countertop", Task.Kind.DELIVERY, Trade.COUNTERTOPS, -3, -1, sam,
         Task.Status.TODO),
        ("Electrical rough-in", Task.Kind.WORK, Trade.ELECTRICAL, 0, 1, crew, Task.Status.DOING),
        ("Rough-in inspection", Task.Kind.INSPECTION, Trade.ELECTRICAL, 2, 2, sam,
         Task.Status.TODO),
        ("Hood vent through siding", Task.Kind.WORK, Trade.HVAC, 3, 3, crew, Task.Status.TODO),
        ("Cabinet delivery", Task.Kind.DELIVERY, Trade.CABINETS, 9, 9, users.get("jordan"),
         Task.Status.TODO),
        ("Cabinet installation", Task.Kind.WORK, Trade.CABINETS, 10, 13, sam, Task.Status.TODO),
    ]  # fmt: skip
    for title, kind, trade, start, end, who, status in tasks:
        Task.objects.create(
            project=project, title=title, kind=kind, trade=trade, assigned_to=who, status=status,
            starts_on=today + timedelta(days=start), ends_on=today + timedelta(days=end),
        )  # fmt: skip

    now = timezone.now()
    for days_ago, author, body in [
        (12, sam, "Demo finished. Found old knob-and-tube wiring in the soffit; electrician "
                  "will replace it as part of rough-in."),
        (5, sam, "Permit card posted in the front window. Dumpster swapped."),
        (0, crew, "Ran the new 120V GFCI line. Starting recessed lights tomorrow."),
    ]:  # fmt: skip
        Update.objects.create(project=project, author=author, kind=Update.Kind.LOG, body=body,
                              created_at=now - timedelta(days=days_ago))  # fmt: skip
    if stdout:
        stdout.write("Created 1 demo project.")
    return 1
