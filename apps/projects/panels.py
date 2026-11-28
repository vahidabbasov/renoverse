"""Live jobs in the sidebar, for people who work on projects."""

from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.permissions import Area, can

from .models import Project

RING = 81.7  # circumference of the r=13 progress ring


def panel_items(user) -> list[dict] | None:
    """Live jobs for PMs and crews; None means 'not my panel'."""
    if user.effective_role not in {Role.PROJECT_MANAGER, Role.CREW} or not can(user, Area.PROJECTS):
        return None
    items = []
    for project in Project.objects.visible_to(user).active().select_related("lead__customer")[:5]:
        pct = project.progress()
        label, tone = project.health()
        items.append({
            "title": project.lead.customer.name,
            "sub": f"{project.get_stage_display()} · {pct}%",
            "badge": {"On track": "OK", "At risk": "Risk", "Behind": "Late"}.get(label, label),
            "tone": tone,
            "url": reverse("projects:detail", args=[project.pk]),
            "ring": True,
            "pct": pct,
            "dash": f"{round(RING * pct / 100)} {round(RING) + 1}",
        })  # fmt: skip
    return items
