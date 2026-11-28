from datetime import timedelta

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import require
from apps.accounts.models import Role
from apps.accounts.permissions import Action, Area, can
from apps.schedule import access as schedule_access

from .forms import ActivityForm, EditLeadForm, MoveStageForm, NewLeadForm
from .models import (
    BOARD_STAGES,
    Activity,
    Customer,
    Lead,
    ProjectType,
    Property,
    Source,
    Stage,
)

STAGE_TONE = {
    Stage.NEW: "info",
    Stage.CONTACTED: "info",
    Stage.CONSULTATION: "info",
    Stage.SHOWROOM: "warn",
    Stage.DESIGNING: "warn",
    Stage.PROPOSAL: "warn",
    Stage.WON: "ok",
    Stage.LOST: "danger",
}


def visible_leads(user):
    return Lead.objects.visible_to(user).select_related("customer", "home", "designer", "store")


def get_lead_for(user, pk):
    """A lead the user may see, or 404 — never reveal leads outside their scope."""
    return get_object_or_404(visible_leads(user), pk=pk)


@require(Area.LEADS)
def board(request):
    user = request.user
    leads = visible_leads(user)
    today = timezone.localdate()

    designer = request.GET.get("designer", "")
    project_type = request.GET.get("type", "")
    source = request.GET.get("source", "")
    follow_up = request.GET.get("follow") == "1"

    if designer == "me":
        leads = leads.filter(designer=user)
    elif designer == "none":
        leads = leads.filter(designer=None)
    elif designer.isdigit():
        leads = leads.filter(designer_id=int(designer))
    if source in Source.values:
        leads = leads.filter(customer__source=source)
    if follow_up:
        leads = leads.needing_follow_up(today)

    month_start = today.replace(day=1)
    on_board = leads.filter(
        Q(stage__in=[s for s in BOARD_STAGES if s != Stage.WON])
        | Q(stage=Stage.WON, stage_changed_at__date__gte=month_start)
    )
    if project_type in ProjectType.values:
        # Project types are a small JSON list; SQLite can't search inside it, so filter here.
        on_board = [lead for lead in on_board if project_type in lead.project_types]
    columns = []
    for stage in BOARD_STAGES:
        cards = [lead for lead in on_board if lead.stage == stage]
        columns.append(
            {
                "stage": stage,
                "label": "Won this month" if stage == Stage.WON else stage.label,
                "tone": STAGE_TONE[stage],
                "cards": cards,
                "value": sum((c.estimated_value or 0) for c in cards),
            }
        )

    all_visible = Lead.objects.visible_to(user)
    open_leads = all_visible.open()
    since = timezone.now() - timedelta(days=90)
    closed = all_visible.filter(stage__in=[Stage.WON, Stage.LOST], stage_changed_at__gte=since)
    counts = closed.aggregate(won=Count("pk", filter=Q(stage=Stage.WON)), total=Count("pk"))
    close_rate = round(100 * counts["won"] / counts["total"]) if counts["total"] else None
    designers = (
        user.__class__.objects.filter(designed_leads__in=all_visible)
        .distinct()
        .order_by("first_name")
    )

    context = {
        "columns": columns,
        "show_values": can(user, Area.SALE_PRICES),
        "can_create": can(user, Area.LEADS, Action.CREATE),
        "stats": {
            "open": open_leads.count(),
            "pipeline": open_leads.aggregate(v=Sum("estimated_value"))["v"],
            "close_rate": close_rate,
            "follow_up": all_visible.needing_follow_up(today).count(),
        },
        "filters": {
            "designer": designer,
            "type": project_type,
            "source": source,
            "follow": follow_up,
        },
        "designers": designers,
        "project_types": ProjectType.choices,
        "sources": Source.choices,
        "is_designer": user.effective_role == Role.DESIGNER,
        "today": today,
    }
    return render(request, "crm/board.html", context)


@require(Area.LEADS, Action.CREATE)
def lead_create(request):
    form = NewLeadForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            customer = form.existing_customer()
            if customer is None:
                customer = Customer.objects.create(
                    first_name=data["first_name"],
                    last_name=data["last_name"],
                    phone=data["phone"],
                    email=data["email"],
                    store=data["store"],
                    source=data["source"],
                    referred_by=data["referred_by"],
                    created_by=request.user,
                )
            prop, _ = Property.objects.get_or_create(
                customer=customer,
                street__iexact=data["street"].strip(),
                defaults={
                    "street": data["street"].strip(),
                    "city": data["city"],
                    "state": data["state"],
                    "zip_code": data["zip_code"],
                },
            )
            lead = Lead.objects.create(
                customer=customer,
                home=prop,
                store=data["store"],
                designer=data["designer"],
                project_types=data["project_types"],
                estimated_value=data["estimated_value"],
                next_step=data["next_step"],
                next_step_date=data["next_step_date"],
                created_by=request.user,
            )
            Activity.objects.create(
                lead=lead,
                author=request.user,
                kind=Activity.Kind.NOTE,
                body=f"Lead created from {customer.get_source_display().lower()}.",
            )
        messages.success(request, f"Lead added for {customer.name}.")
        return redirect("crm:lead", pk=lead.pk)
    return render(request, "crm/lead_new.html", {"form": form})


@require(Area.LEADS)
def lead_detail(request, pk):
    lead = get_lead_for(request.user, pk)
    can_edit = can(request.user, Area.LEADS, Action.EDIT)
    stages = []
    reached = True
    for stage in BOARD_STAGES:
        stages.append(
            {"stage": stage, "label": stage.label, "done": reached and stage != lead.stage}
        )
        if stage == lead.stage:
            reached = False
    return render(
        request,
        "crm/lead_detail.html",
        {
            "lead": lead,
            "activities": lead.activities.select_related("author")[:50],
            "activity_form": ActivityForm(),
            "can_edit": can_edit,
            "can_book": schedule_access.can_book(request.user),
            "appointments": lead.appointments.filter(ends_at__gte=timezone.now())
            .select_related("assigned_to")
            .order_by("starts_at")[:5],
            "show_values": can(request.user, Area.SALE_PRICES),
            "stages": stages,
            "stage_choices": Stage.choices,
            "tone": STAGE_TONE[lead.stage],
            "follow_up": lead.follow_up_reason(),
            "estimates": _estimates_for(request.user, lead),
            "can_see_estimates": can(request.user, Area.ESTIMATES),
            "can_create_estimate": can(request.user, Area.ESTIMATES, Action.CREATE),
        },
    )


def _estimates_for(user, lead):
    from apps.estimates.models import Estimate

    estimates = Estimate.objects.visible_to(user).filter(lead=lead)
    return [{"obj": e, "totals": e.totals()} for e in estimates]


@require(Area.LEADS, Action.EDIT)
def lead_edit(request, pk):
    lead = get_lead_for(request.user, pk)
    form = EditLeadForm(request.POST or None, lead=lead)
    if request.method == "POST" and form.is_valid():
        changed = form.changed_labels()
        with transaction.atomic():
            form.save()
            if changed:
                Activity.objects.create(
                    lead=lead,
                    author=request.user,
                    kind=Activity.Kind.NOTE,
                    body="Updated " + ", ".join(label.lower() for label in changed) + ".",
                )
        messages.success(request, "Changes saved." if changed else "Nothing changed.")
        return redirect("crm:lead", pk=lead.pk)
    return render(
        request,
        "crm/lead_edit.html",
        {"lead": lead, "form": form, "show_values": can(request.user, Area.SALE_PRICES)},
    )


@require_POST
@require(Area.LEADS, Action.EDIT)
def lead_move(request, pk):
    lead = get_lead_for(request.user, pk)
    form = MoveStageForm(request.POST)
    if form.is_valid():
        stage = form.cleaned_data["stage"]
        if stage == Stage.LOST:
            lead.lost_reason = form.cleaned_data["lost_reason"]
        lead.move_to(stage, request.user, note=form.cleaned_data["lost_reason"])
        messages.success(request, f"Moved to {lead.get_stage_display()}.")
    else:
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
    return redirect("crm:lead", pk=lead.pk)


@require_POST
@require(Area.LEADS, Action.EDIT)
def activity_add(request, pk):
    lead = get_lead_for(request.user, pk)
    form = ActivityForm(request.POST)
    if form.is_valid():
        activity = form.save(commit=False)
        activity.lead = lead
        activity.author = request.user
        activity.save()
        messages.success(request, f"{activity.get_kind_display()} logged.")
    else:
        messages.error(request, "Write a few words about what happened.")
    return redirect("crm:lead", pk=lead.pk)
