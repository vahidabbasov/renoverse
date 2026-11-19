"""Live items for the sidebar panel, per role."""

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.permissions import Area, can

from .models import Lead, Stage
from .templatetags.crm_tags import money_short


def _item(lead, sub, badge="", tone="neutral"):
    return {
        "title": lead.customer.name,
        "sub": sub,
        "badge": badge,
        "tone": tone,
        "url": reverse("crm:lead", args=[lead.pk]),
    }


def panel_items(user) -> list[dict]:
    role = user.effective_role
    if not can(user, Area.LEADS):
        return []
    leads = Lead.objects.visible_to(user).select_related("customer")
    show_values = can(user, Area.SALE_PRICES)
    today = timezone.localdate()

    if role in {Role.STORE_MANAGER, Role.CEO}:
        hot = leads.filter(stage__in=[Stage.PROPOSAL, Stage.SHOWROOM, Stage.DESIGNING]).order_by(
            F("estimated_value").desc(nulls_last=True)
        )[:3]
        return [
            _item(
                lead,
                lead.next_step or lead.get_stage_display(),
                money_short(lead.estimated_value) if show_values else "",
                "warn",
            )
            for lead in hot
        ]
    if role == Role.SALES_COORDINATOR:
        booked = leads.filter(next_step_date=today).order_by("next_step")[:4]
        return [_item(lead, lead.next_step or "Today") for lead in booked]
    if role == Role.DESIGNER:
        mine = leads.open().filter(designer=user).order_by(F("next_step_date").asc(nulls_last=True))
        items = []
        for lead in mine[:4]:
            reason = lead.follow_up_reason(today)
            items.append(
                _item(lead, reason or lead.next_step or lead.get_stage_display(),
                      "Follow up" if reason else "", "warn" if reason else "neutral")
            )  # fmt: skip
        return items
    return []
