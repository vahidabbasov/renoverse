"""A demo project in progress, built from the signed demo estimate."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import User
from apps.estimates.models import Estimate, Trade

from .models import ChangeOrder, ChangeOrderLine, Message, Project, Stage, Task, Update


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
    create_demo_change_orders(project, users)
    create_demo_messages(project, users)
    if stdout:
        stdout.write("Created 1 demo project with 3 change orders.")
    return 1


def _line(order, kind, trade, description, unit, qty, cost, price):
    ChangeOrderLine.objects.create(
        change_order=order, kind=kind, trade=trade, description=description, unit=unit,
        quantity=Decimal(qty), unit_cost=Decimal(cost), unit_price=Decimal(price),
    )  # fmt: skip


def create_demo_change_orders(project, users):
    """One signed, one waiting for a manager, one draft — so every role sees the flow."""
    sam, jamie, nora = users.get("sam"), users.get("jamie"), users.get("nora")
    lighting = ChangeOrder.objects.create(
        project=project, title="Under-cabinet LED lighting", created_by=jamie,
        reason=ChangeOrder.Reason.CUSTOMER, schedule_days=1,
        notes="Warm white (2700K) strips under all upper cabinets, on a dimmer by the sink.",
    )  # fmt: skip
    _line(lighting, "material", Trade.ELECTRICAL, "LED tape light kit with drivers", "each", 4,
          "38", "95")  # fmt: skip
    _line(lighting, "labor", Trade.ELECTRICAL, "Install lighting and dimmer", "hour", 6, "55",
          "110")  # fmt: skip
    lighting.approve(nora)
    lighting.mark_signed(sam, project.customer.name)

    subfloor = ChangeOrder.objects.create(
        project=project, title="Replace water-damaged subfloor", created_by=sam,
        reason=ChangeOrder.Reason.HIDDEN, schedule_days=2,
        notes="Found soft, stained plywood under the old sink base during demo. Photos on file.",
    )  # fmt: skip
    _line(subfloor, "material", Trade.FRAMING, "3/4 in. tongue-and-groove plywood", "sqft", 48,
          "2.10", "4.50")  # fmt: skip
    _line(subfloor, "labor", Trade.FRAMING, "Remove and replace subfloor", "hour", 8, "48",
          "95")  # fmt: skip
    subfloor.submit(sam)

    credit = ChangeOrder.objects.create(
        project=project, title="Keep existing pantry door", created_by=jamie,
        reason=ChangeOrder.Reason.CREDIT,
    )  # fmt: skip
    _line(credit, "material", Trade.FRAMING, "Pantry door slab and hardware (removed)", "each",
          1, "0", "-420")  # fmt: skip


# hours ago, author username, text
DEMO_MESSAGES = [
    (50, "sam", "Morning all. Demo is done; dumpster swap is booked for Thursday."),
    (49, "brightline", "Found knob-and-tube in the soffit. We'll replace it during rough-in, "
                       "no change to the price. @sam fyi"),
    (47, "sam", "Thanks. @jamie the old sink base had water damage underneath — I'm writing up "
                "a change order for the subfloor."),
    (46, "jamie", "Got it. Ellen asked about under-cabinet lights too, I'll add that "
                  "as its own CO."),
    (30, "nora", "Approved the lighting CO. @sam please get the subfloor one to me today."),
    (20, "jordan", "Cabinets confirmed for delivery on the 7th, morning window. Who's on site?"),
    (19, "sam", "I'll be there. @jordan side door please — the customer works from home."),
    (3, "brightline", "GFCI line is in. Starting recessed lights tomorrow, about 2 days."),
    (1, "nora", "@sam rough-in inspection is Monday — can you confirm the inspector's time?"),
]  # fmt: skip


def create_demo_messages(project, users):
    from .messages import find_mentions, people_on

    people = people_on(project)
    now = timezone.now()
    for hours, username, body in DEMO_MESSAGES:
        author = users.get(username)
        if author is None:
            continue
        message = Message.objects.create(
            project=project, author=author, body=body, created_at=now - timedelta(hours=hours)
        )
        mentioned = [p for p in find_mentions(body, people) if p != author]
        if mentioned:
            message.mentions.set(mentioned)
