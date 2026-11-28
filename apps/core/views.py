from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.accounts.permissions import Action, Area, can, rule_for

from .navigation import MODULES, MODULES_BY_SLUG

ACTION_LABELS = {
    Action.VIEW: "View",
    Action.CREATE: "Create",
    Action.EDIT: "Edit",
    Action.APPROVE: "Approve",
    Action.REQUEST: "Request",
    Action.EXPORT: "Export",
    Action.DELETE: "Delete",
}

AREA_LABELS = {
    Area.LEADS: "Leads and customers",
    Area.CONSULTATIONS: "Consultations and visits",
    Area.ESTIMATES: "Estimates and designs",
    Area.SALE_PRICES: "Sale prices",
    Area.COSTS: "Costs and margin",
    Area.PROJECTS: "Projects",
    Area.SCHEDULE: "Schedule and tasks",
    Area.CHANGE_ORDERS: "Change orders",
    Area.MATERIALS: "Materials and orders",
    Area.INVENTORY: "Inventory",
    Area.SUBCONTRACTORS: "Subcontractors and crews",
    Area.PAYMENTS: "Customer payments",
    Area.EXPENSES: "Expenses and payouts",
    Area.PRICE_LIST: "Price list",
    Area.SERVICE_CALLS: "Service calls",
    Area.REPORTS: "Reports",
    Area.USERS: "People and settings",
}

SCOPE_LABELS = {"own": "Assigned to you", "store": "Your store", "all": "All stores"}


def greeting(now) -> str:
    hour = now.hour
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


def access_summary(user) -> list[dict]:
    rows = []
    for area in Area:
        rule = rule_for(user, area)
        if rule is None:
            continue
        actions = [label for action, label in ACTION_LABELS.items() if action in rule.actions]
        rows.append(
            {
                "label": AREA_LABELS[area],
                "actions": actions,
                "scope": SCOPE_LABELS[rule.scope],
                "full": Action.DELETE in rule.actions,
            }
        )
    return rows


@login_required
def home(request):
    now = timezone.localtime()
    user = request.user
    upcoming = [m for m in MODULES if m.phase > 0 and not m.live and can(user, m.area)]
    ready = [m for m in MODULES if m.live and can(user, m.area)]
    return render(
        request,
        "core/home.html",
        {
            "greeting": greeting(now),
            "today": now,
            "access": access_summary(user),
            "upcoming": upcoming,
            "ready": ready,
            **work_summary(user, now.date()),
            "today_entries": today_on_calendar(user, now.date()),
            "new_messages": new_messages(user),
        },
    )


def work_summary(user, today) -> dict:
    """Jobs, this week's tasks and the one thing to focus on, for people who run projects."""
    from datetime import timedelta

    from django.db.models import Q

    from apps.projects.models import Project, Task

    if not can(user, Area.PROJECTS):
        return {"jobs": [], "my_tasks": [], "focus": None}
    projects = Project.objects.visible_to(user).active().select_related("lead__customer")
    if user.effective_role in {"ceo", "store_manager", "accountant", "warehouse_manager"}:
        projects = projects[:6]
    jobs = []
    for project in projects:
        label, tone = project.health(today)
        jobs.append({"project": project, "progress": project.progress(), "health": label,
                     "tone": tone})  # fmt: skip
    mine = Q(assigned_to=user) | Q(project__project_manager=user)
    open_tasks = (
        Task.objects.filter(mine, project__in=Project.objects.visible_to(user))
        .exclude(status=Task.Status.DONE)
        .select_related("project__lead__customer", "assigned_to")
        .order_by("starts_on")
    )
    overdue = [t for t in open_tasks if t.ends_on < today]
    week = [
        t for t in open_tasks if today <= t.ends_on and t.starts_on <= today + timedelta(days=7)
    ]
    focus = None
    if overdue:
        task = overdue[0]
        more = len(overdue) - 1
        focus = {
            "title": f"“{task.title}” at {task.project.lead.customer.name} is overdue.",
            "note": f"{more} more task{'s' if more != 1 else ''} also overdue." if more else
            "Update it or move the date so the schedule stays honest.",
            "url": task.project.pk,
        }  # fmt: skip
    elif week:
        task = week[0]
        focus = {
            "title": f"Next up: {task.title} at {task.project.lead.customer.name}.",
            "note": f"{task.starts_on:%A, %b %-d}. Nothing is overdue.",
            "url": task.project.pk,
        }
    return {"jobs": jobs, "my_tasks": overdue + week, "focus": focus, "today_date": today}


def new_messages(user) -> list[dict]:
    """Jobs with messages this person hasn't read, mentions first."""
    from apps.projects.messages import unread_by_project
    from apps.projects.models import Project

    unread = unread_by_project(user)
    if not unread:
        return []
    projects = Project.objects.filter(pk__in=unread).select_related("lead__customer")
    rows = []
    for project in projects:
        latest = project.messages.select_related("author").order_by("-pk").first()
        rows.append({"project": project, "latest": latest, **unread[project.pk]})
    rows.sort(key=lambda r: (-r["mentions"], -(r["latest"].pk if r["latest"] else 0)))
    return rows[:5]


def today_on_calendar(user, today) -> list:
    """Today's calendar for this person: everything for managers, their own for others."""
    from apps.accounts.permissions import Scope, scope_for
    from apps.schedule.calendar import entries_for

    scope = scope_for(user, Area.SCHEDULE)
    if scope is None:
        return []
    return entries_for(user, today, today, mine_only=scope == Scope.OWN)[:8]


@login_required
def module(request, slug):
    mod = MODULES_BY_SLUG.get(slug)
    if mod is None:
        raise Http404
    if not can(request.user, mod.area):
        raise PermissionDenied
    if mod.live:
        return redirect(mod.url)
    return render(request, "core/module.html", {"module": mod})


@never_cache
def healthz(request):
    """Render checks this to know the app is up. It also confirms the database answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error", "database": "unreachable"}, status=503)
    return JsonResponse({"status": "ok"})


def design_system(request):
    """A gallery of the shared components, for building new pages. Development only."""
    if not settings.DEBUG:
        raise Http404
    return render(request, "core/design.html")
