from decimal import Decimal, InvalidOperation
from itertools import groupby

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Max
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import require
from apps.accounts.permissions import Action, Area, can
from apps.crm.models import Lead, ProjectType

from .forms import PriceChangeForm
from .models import (
    Estimate,
    EstimateLine,
    EstimateRoom,
    Kind,
    PriceChange,
    PriceItem,
    Trade,
    Unit,
    discount_limit,
)


def parse_decimal(value, *, minimum=Decimal("0")) -> Decimal | None:
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        return None
    return number if number >= minimum else None


def get_estimate_for(user, pk) -> Estimate:
    return get_object_or_404(
        Estimate.objects.visible_to(user).select_related("lead__customer", "lead__home"), pk=pk
    )


def editable_estimate(request, pk) -> Estimate:
    estimate = get_estimate_for(request.user, pk)
    if not estimate.is_editable:
        raise Http404("Only drafts can be changed.")
    return estimate


def back(estimate, anchor=""):
    url = redirect("estimates:detail", pk=estimate.pk).url
    return redirect(f"{url}#{anchor}" if anchor else url)


def grouped_price_items():
    items = PriceItem.objects.filter(is_active=True).order_by("trade", "name")
    labels = dict(Trade.choices)
    return [(labels[trade], list(group)) for trade, group in groupby(items, key=lambda i: i.trade)]


@require_POST
@require(Area.ESTIMATES, Action.CREATE)
def estimate_new(request, lead_pk):
    lead = get_object_or_404(Lead.objects.visible_to(request.user), pk=lead_pk)
    labels = dict(ProjectType.choices)
    family = lead.customer.last_name or lead.customer.first_name
    estimate = Estimate.objects.create(
        lead=lead,
        title=f"{family} — {lead.project_types_display}",
        created_by=request.user,
    )
    for position, project_type in enumerate(lead.project_types or ["other"]):
        EstimateRoom.objects.create(
            estimate=estimate, name=labels.get(project_type, "Room"), position=position
        )
    messages.success(request, f"Estimate {estimate.display_number} started.")
    return redirect("estimates:detail", pk=estimate.pk)


@require(Area.ESTIMATES)
def estimate_detail(request, pk):
    estimate = get_estimate_for(request.user, pk)
    user = request.user
    rooms = estimate.rooms.prefetch_related("lines")
    can_send, send_blocker = estimate.can_be_sent()
    return render(
        request,
        "estimates/detail.html",
        {
            "estimate": estimate,
            "rooms": rooms,
            "totals": estimate.totals(),
            "can_edit": estimate.is_editable and can(user, Area.ESTIMATES, Action.EDIT),
            "can_change_status": can(user, Area.ESTIMATES, Action.EDIT),
            "show_costs": can(user, Area.COSTS),
            "price_groups": grouped_price_items() if estimate.is_editable else [],
            "kinds": Kind.choices,
            "trades": Trade.choices,
            "units": Unit.choices,
            "can_send": can_send,
            "send_blocker": send_blocker,
            "my_limit": discount_limit(user),
            "project": getattr(estimate.lead, "project", None),
            "can_create_project": can(user, Area.PROJECTS, Action.CREATE),
            "can_approve_discount": (
                estimate.needs_discount_approval
                and can(user, Area.ESTIMATES, Action.APPROVE)
                and discount_limit(user) >= estimate.discount_percent
            ),
        },
    )


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def room_add(request, pk):
    estimate = editable_estimate(request, pk)
    name = request.POST.get("name", "").strip()[:80]
    if not name:
        messages.error(request, "Give the room a name, like “Primary bath”.")
        return back(estimate)
    last = estimate.rooms.aggregate(p=Max("position"))["p"] or 0
    room = EstimateRoom.objects.create(estimate=estimate, name=name, position=last + 1)
    return back(estimate, f"room-{room.pk}")


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def room_delete(request, pk, room_pk):
    estimate = editable_estimate(request, pk)
    room = get_object_or_404(estimate.rooms, pk=room_pk)
    room.delete()
    messages.success(request, f"Removed {room.name}.")
    return back(estimate)


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def line_add(request, pk, room_pk):
    estimate = editable_estimate(request, pk)
    room = get_object_or_404(estimate.rooms, pk=room_pk)
    quantity = parse_decimal(request.POST.get("quantity"), minimum=Decimal("0.01"))
    if quantity is None:
        messages.error(request, "Enter a quantity above zero.")
        return back(estimate, f"room-{room.pk}")
    position = (room.lines.aggregate(p=Max("position"))["p"] or 0) + 1

    item_id = request.POST.get("price_item")
    if item_id:
        item = get_object_or_404(PriceItem, pk=item_id, is_active=True)
        line = EstimateLine.from_price_item(room, item, quantity)
    else:
        description = request.POST.get("description", "").strip()[:200]
        price = parse_decimal(request.POST.get("unit_price"))
        cost = parse_decimal(request.POST.get("unit_cost") or "0")
        kind = request.POST.get("kind")
        trade = request.POST.get("trade")
        unit = request.POST.get("unit")
        valid_choices = kind in Kind.values and trade in Trade.values and unit in Unit.values
        if not (description and price is not None and cost is not None and valid_choices):
            messages.error(request, "Fill in the description, price, type, trade and unit.")
            return back(estimate, f"room-{room.pk}")
        if not can(request.user, Area.COSTS):
            cost = Decimal("0")
        line = EstimateLine(
            room=room, kind=kind, trade=trade, description=description, unit=unit,
            quantity=quantity, unit_cost=cost, unit_price=price,
        )  # fmt: skip
    line.position = position
    line.save()
    return back(estimate, f"room-{room.pk}")


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def line_update(request, pk, line_pk):
    estimate = editable_estimate(request, pk)
    line = get_object_or_404(EstimateLine, pk=line_pk, room__estimate=estimate)
    quantity = parse_decimal(request.POST.get("quantity"), minimum=Decimal("0.01"))
    if quantity is None:
        messages.error(request, "Enter a quantity above zero.")
    else:
        line.quantity = quantity
        line.save(update_fields=["quantity"])
    return back(estimate, f"room-{line.room_id}")


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def line_delete(request, pk, line_pk):
    estimate = editable_estimate(request, pk)
    line = get_object_or_404(EstimateLine, pk=line_pk, room__estimate=estimate)
    room_id = line.room_id
    line.delete()
    return back(estimate, f"room-{room_id}")


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def discount_set(request, pk):
    estimate = editable_estimate(request, pk)
    percent = parse_decimal(request.POST.get("discount_percent") or "0")
    if percent is None or percent > 100:
        messages.error(request, "Enter a discount between 0 and 100 percent.")
        return back(estimate, "totals")
    estimate.discount_percent = percent
    estimate.discount_note = request.POST.get("discount_note", "").strip()[:200]
    creator_limit = discount_limit(estimate.created_by) if estimate.created_by else Decimal(0)
    # Someone allowed to give this discount approves it just by setting it.
    if creator_limit < percent <= discount_limit(request.user):
        estimate.discount_approved_by = request.user
    else:
        estimate.discount_approved_by = None
    estimate.save()
    if estimate.needs_discount_approval:
        messages.success(request, f"{percent}% discount saved. It needs a manager's approval.")
    else:
        messages.success(request, "Discount saved.")
    return back(estimate, "totals")


@require_POST
@require(Area.ESTIMATES, Action.APPROVE)
def discount_approve(request, pk):
    estimate = editable_estimate(request, pk)
    if not estimate.needs_discount_approval:
        return back(estimate, "totals")
    if discount_limit(request.user) < estimate.discount_percent:
        messages.error(request, "This discount is above what you can approve. Ask the CEO.")
        return back(estimate, "totals")
    estimate.discount_approved_by = request.user
    estimate.save(update_fields=["discount_approved_by", "updated_at"])
    messages.success(request, "Discount approved.")
    return back(estimate, "totals")


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def estimate_send(request, pk):
    estimate = get_estimate_for(request.user, pk)
    ok, reason = estimate.can_be_sent()
    if not ok:
        messages.error(request, reason)
        return back(estimate)
    estimate.mark_sent(request.user)
    messages.success(
        request, f"{estimate.display_number} marked as sent. The lead moved to Proposal."
    )
    return back(estimate)


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def estimate_sign(request, pk):
    estimate = get_estimate_for(request.user, pk)
    name = request.POST.get("signed_name", "").strip()[:120]
    if estimate.status != Estimate.Status.SENT:
        messages.error(request, "Only an estimate that was sent can be signed.")
    elif not name:
        messages.error(request, "Type the name of the person who signed.")
    else:
        estimate.mark_signed(request.user, name)
        from apps.projects.models import Project

        if not Project.objects.filter(lead=estimate.lead).exists():
            project = Project.create_from_estimate(estimate, request.user)
            messages.success(
                request, f"Signed by {name}. The lead is Won and the project is ready."
            )
            return redirect("projects:detail", pk=project.pk)
        messages.success(request, f"Signed by {name}. The lead is now Won.")
    return back(estimate)


@require_POST
@require(Area.ESTIMATES, Action.EDIT)
def estimate_status(request, pk):
    """Decline a sent estimate, or reopen it as a draft to make changes."""
    estimate = get_estimate_for(request.user, pk)
    action = request.POST.get("action")
    if action == "decline" and estimate.status == Estimate.Status.SENT:
        estimate.status = Estimate.Status.DECLINED
        estimate.save(update_fields=["status", "updated_at"])
        messages.success(request, "Marked as declined.")
    elif action == "reopen" and estimate.status in {
        Estimate.Status.SENT, Estimate.Status.DECLINED
    }:  # fmt: skip
        estimate.status = Estimate.Status.DRAFT
        estimate.save(update_fields=["status", "updated_at"])
        messages.success(request, "Back to draft. Send it again when it's ready.")
    return back(estimate)


@require(Area.ESTIMATES)
def estimate_print(request, pk):
    """The customer's copy: no costs or margins, light and printable."""
    estimate = get_estimate_for(request.user, pk)
    return render(
        request,
        "estimates/print.html",
        {
            "estimate": estimate,
            "rooms": estimate.rooms.prefetch_related("lines"),
            "totals": estimate.totals(),
        },  # fmt: skip
    )


@require(Area.PRICE_LIST)
def price_list(request):
    user = request.user
    query = request.GET.get("q", "").strip()
    can_edit = can(user, Area.PRICE_LIST, Action.EDIT)
    can_request = can(user, Area.PRICE_LIST, Action.REQUEST)
    show_archived = request.GET.get("archived") == "1" and (can_edit or can_request)
    items = PriceItem.objects.all() if show_archived else PriceItem.objects.filter(is_active=True)
    if query:
        items = items.filter(name__icontains=query)
    labels = dict(Trade.choices)
    groups = [(labels[t], list(g)) for t, g in groupby(items.order_by("trade", "name"),
                                                       key=lambda i: i.trade)]  # fmt: skip
    can_approve = can(user, Area.PRICE_LIST, Action.APPROVE)
    if can_approve:
        changes = PriceChange.objects.filter(status=PriceChange.Status.PENDING)
    elif can_request:
        changes = PriceChange.objects.filter(requested_by=user)[:8]
    else:
        changes = PriceChange.objects.none()
    return render(
        request,
        "estimates/price_list.html",
        {
            "groups": groups,
            "query": query,
            "show_archived": show_archived,
            "show_costs": can(user, Area.COSTS),
            "show_prices": can(user, Area.SALE_PRICES),
            "can_edit": can_edit,
            "can_request": can_request,
            "can_approve": can_approve,
            "changes": changes.select_related("item", "requested_by", "reviewed_by"),
        },
    )


def _price_form_view(request, item=None):
    user = request.user
    can_edit = can(user, Area.PRICE_LIST, Action.EDIT)
    if not (can_edit or can(user, Area.PRICE_LIST, Action.REQUEST)):
        raise PermissionDenied
    show_costs = can(user, Area.COSTS)
    form = PriceChangeForm(request.POST or None, item=item, show_costs=show_costs)
    if request.method == "POST" and form.is_valid():
        change = form.save(commit=False)
        change.item = item
        change.requested_by = user
        if item is not None:
            change.old_cost, change.old_price = item.unit_cost, item.unit_price
        change.save()
        if can_edit:
            change.approve(user, note="Changed directly by the CEO")
            messages.success(request, f"“{change.name}” saved. New estimates use it right away.")
        else:
            messages.success(request, "Sent to the CEO for approval. You'll see the answer here.")
        return redirect("estimates:price_list")
    return render(
        request,
        "estimates/price_form.html",
        {
            "form": form,
            "item": item,
            "can_edit": can_edit,
            "show_costs": show_costs,
            "history": item.changes.select_related("requested_by", "reviewed_by")[:10]
            if item
            else [],
        },
    )


@require(Area.PRICE_LIST)
def price_item_new(request):
    return _price_form_view(request)


@require(Area.PRICE_LIST)
def price_item_edit(request, pk):
    return _price_form_view(request, get_object_or_404(PriceItem, pk=pk))


@require_POST
@require(Area.PRICE_LIST, Action.APPROVE)
def price_change_review(request, pk):
    change = get_object_or_404(PriceChange, pk=pk, status=PriceChange.Status.PENDING)
    note = request.POST.get("note", "").strip()[:300]
    if request.POST.get("decision") == "approve":
        change.approve(request.user, note)
        messages.success(request, f"Approved: {change.name}.")
    else:
        change.reject(request.user, note)
        messages.success(request, f"Rejected: {change.name}.")
    return redirect("estimates:price_list")
