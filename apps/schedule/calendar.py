"""Everything that happens on a day, for one person: job tasks, appointments and lead
follow-ups, each limited to what their role is allowed to see."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.permissions import Area, can

from .models import Appointment

#: Colour family for each kind of entry (see .cal-dot--* in the stylesheet).
TONES = {
    "work": "work",
    "inspection": "inspection",
    "delivery": "delivery",
    "meeting": "meeting",
    "consultation": "sales",
    "showroom": "sales",
    "measure": "sales",
    "walkthrough": "meeting",
    "other": "meeting",
    "followup": "followup",
}

LEGEND = [
    ("sales", "Customer visits"),
    ("work", "Crew work"),
    ("inspection", "Inspections"),
    ("delivery", "Deliveries"),
    ("meeting", "Meetings and walkthroughs"),
    ("followup", "Lead follow-ups"),
]


@dataclass
class Entry:
    day: date
    source: str  # "task" | "appointment" | "followup"
    kind: str
    kind_label: str
    title: str
    subtitle: str
    url: str
    time_label: str = ""  # "" means all day
    start_label: str = ""  # just the start time, for tight spaces
    sort_time: time = time(0, 0)
    mine: bool = False
    done: bool = False
    span: str = ""  # "Day 2 of 4" for multi-day tasks
    lead_id: int | None = None

    @property
    def tone(self) -> str:
        return TONES.get(self.kind, "meeting")


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def clock(value: datetime) -> str:
    local = timezone.localtime(value)
    return local.strftime("%-I:%M %p").replace(":00 ", " ")


def entries_for(user, start: date, end: date, *, mine_only=False, store=None) -> list[Entry]:
    """All entries between start and end (inclusive) that this user may see."""
    entries: list[Entry] = []
    entries += _tasks(user, start, end, mine_only, store)
    entries += _appointments(user, start, end, mine_only, store)
    booked = {(e.lead_id, e.day) for e in entries if e.source == "appointment" and e.lead_id}
    # A follow-up that is already a booked appointment that day would show twice.
    entries += [
        e
        for e in _follow_ups(user, start, end, mine_only, store)
        if (e.lead_id, e.day) not in booked
    ]
    entries.sort(key=lambda e: (e.day, e.time_label != "", e.sort_time, e.title))
    return entries


def _tasks(user, start, end, mine_only, store):
    from apps.projects.models import Project, Task

    if not can(user, Area.PROJECTS):
        return []
    tasks = Task.objects.filter(
        project__in=Project.objects.visible_to(user), starts_on__lte=end, ends_on__gte=start
    ).select_related("project__lead__customer", "assigned_to")
    mine = Q(assigned_to=user) | Q(project__project_manager=user)
    if user.effective_role == Role.CREW:
        tasks = tasks.filter(assigned_to=user)  # crews only see their own work
    elif mine_only:
        tasks = tasks.filter(mine)
    if store:
        tasks = tasks.filter(project__store=store)
    result = []
    for task in tasks:
        length = (task.ends_on - task.starts_on).days + 1
        day = max(task.starts_on, start)
        while day <= min(task.ends_on, end):
            who = task.assigned_to.display_name if task.assigned_to else "Not assigned"
            result.append(Entry(
                day=day, source="task", kind=task.kind, kind_label=task.get_kind_display(),
                title=task.title, subtitle=f"{task.project.customer.name} · {who}",
                url=reverse("projects:detail", args=[task.project_id]) + "?tab=schedule",
                mine=task.assigned_to_id == user.pk or task.project.project_manager_id == user.pk,
                done=task.status == Task.Status.DONE,
                span=f"Day {(day - task.starts_on).days + 1} of {length}" if length > 1 else "",
            ))  # fmt: skip
            day += timedelta(days=1)
    return result


def _appointments(user, start, end, mine_only, store):
    tz = timezone.get_current_timezone()
    first = datetime.combine(start, time.min, tzinfo=tz)
    last = datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)
    items = Appointment.objects.visible_to(user).filter(starts_at__lt=last, ends_at__gt=first)
    items = items.select_related("lead__customer", "project__lead__customer", "assigned_to")
    if mine_only:
        items = items.filter(Q(assigned_to=user) | Q(created_by=user))
    if store:
        items = items.filter(store=store)
    result = []
    for item in items:
        local = timezone.localtime(item.starts_at)
        customer = item.customer
        parts = [
            customer.name if customer else "",
            item.assigned_to.display_name if item.assigned_to else "",
        ]
        result.append(Entry(
            day=local.date(), source="appointment", kind=item.kind,
            kind_label=item.get_kind_display(), title=item.title,
            subtitle=" · ".join(p for p in parts if p),
            url=reverse("schedule:edit", args=[item.pk]),
            time_label=f"{clock(item.starts_at)}–{clock(item.ends_at)}",
            start_label=clock(item.starts_at), lead_id=item.lead_id,
            sort_time=local.time(), mine=item.assigned_to_id == user.pk,
        ))  # fmt: skip
    return result


def _follow_ups(user, start, end, mine_only, store):
    from apps.crm.models import Lead

    if not can(user, Area.LEADS):
        return []
    leads = (
        Lead.objects.visible_to(user)
        .open()
        .filter(next_step_date__gte=start, next_step_date__lte=end)
        .select_related("customer", "designer")
    )
    if mine_only:
        leads = leads.filter(Q(designer=user) | Q(created_by=user))
    if store:
        leads = leads.filter(store=store)
    return [
        Entry(
            day=lead.next_step_date,
            source="followup",
            kind="followup",
            kind_label="Follow-up",
            title=lead.next_step or "Follow up",
            subtitle=lead.customer.name
            + (f" · {lead.designer.display_name}" if lead.designer else ""),
            url=reverse("crm:lead", args=[lead.pk]),
            mine=lead.designer_id == user.pk,
            lead_id=lead.pk,
        )  # fmt: skip
        for lead in leads
    ]
