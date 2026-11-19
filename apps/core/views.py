from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone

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
        },
    )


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


def design_system(request):
    """A gallery of the shared components, for building new pages. Development only."""
    if not settings.DEBUG:
        raise Http404
    return render(request, "core/design.html")
