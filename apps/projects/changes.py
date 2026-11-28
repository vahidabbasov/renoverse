"""Change order pages: draft → approval → customer signature."""

from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Max
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.decorators import require
from apps.accounts.permissions import Area, can
from apps.estimates.models import Kind, PriceItem, Trade, Unit
from apps.estimates.views import grouped_price_items

from . import access
from .models import ChangeOrder, ChangeOrderLine
from .views import back, get_project_for


def parse_amount(value, *, minimum=None) -> Decimal | None:
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        return None
    if not number.is_finite() or (minimum is not None and number < minimum):
        return None
    return number


def get_change_for(user, pk, co_pk) -> ChangeOrder:
    project = get_project_for(user, pk)
    if not access.can_view_changes(user):
        raise PermissionDenied
    return get_object_or_404(project.change_orders.select_related("project"), pk=co_pk)


def editable_change(request, pk, co_pk) -> ChangeOrder:
    order = get_change_for(request.user, pk, co_pk)
    if not order.is_editable:
        raise Http404("Only drafts can be changed.")
    if not access.can_edit_change(request.user, order):
        raise PermissionDenied
    return order


def to_detail(order, anchor=""):
    url = redirect("projects:change_detail", pk=order.project_id, co_pk=order.pk).url
    return redirect(f"{url}#{anchor}" if anchor else url)


@require_POST
@require(Area.PROJECTS)
def change_new(request, pk):
    project = get_project_for(request.user, pk)
    if not access.can_request_change(request.user):
        raise PermissionDenied
    title = request.POST.get("title", "").strip()[:120]
    reason = request.POST.get("reason")
    if not title or reason not in ChangeOrder.Reason.values:
        messages.error(request, "Give the change order a short title and a reason.")
        return back(project, "changes")
    order = ChangeOrder.objects.create(
        project=project, title=title, reason=reason, created_by=request.user
    )
    messages.success(request, f"{order.display_number} started. Add what's changing below.")
    return to_detail(order)


@require(Area.PROJECTS)
def change_detail(request, pk, co_pk):
    user = request.user
    order = get_change_for(user, pk, co_pk)
    project = order.project
    can_edit = access.can_edit_change(user, order)
    return render(
        request,
        "projects/change_detail.html",
        {
            "order": order,
            "project": project,
            "lines": order.lines.all(),
            "totals": order.totals(),
            "can_edit": can_edit,
            "can_approve": access.can_approve_change(user),
            "can_submit": can_edit and access.can_request_change(user),
            "can_sign": access.can_record_signature(user, order),
            "blocker": order.blocker(),
            "show_costs": can(user, Area.COSTS),
            "price_groups": grouped_price_items() if can_edit else [],
            "kinds": Kind.choices,
            "trades": Trade.choices,
            "units": Unit.choices,
            "reasons": ChangeOrder.Reason.choices,
        },
    )


@require_POST
@require(Area.PROJECTS)
def change_edit(request, pk, co_pk):
    order = editable_change(request, pk, co_pk)
    title = request.POST.get("title", "").strip()[:120]
    reason = request.POST.get("reason")
    days = parse_amount(request.POST.get("schedule_days") or "0")
    if not title or reason not in ChangeOrder.Reason.values or days is None or days % 1:
        messages.error(request, "Check the title, reason and days (a whole number).")
        return to_detail(order, "details")
    order.title = title
    order.reason = reason
    order.schedule_days = max(-365, min(365, int(days)))
    order.notes = request.POST.get("notes", "").strip()[:2000]
    order.save(update_fields=["title", "reason", "schedule_days", "notes"])
    messages.success(request, "Saved.")
    return to_detail(order, "details")


@require_POST
@require(Area.PROJECTS)
def change_line_add(request, pk, co_pk):
    order = editable_change(request, pk, co_pk)
    quantity = parse_amount(request.POST.get("quantity"), minimum=Decimal("0.01"))
    if quantity is None:
        messages.error(request, "Enter a quantity above zero.")
        return to_detail(order, "lines")
    item_id = request.POST.get("price_item")
    if item_id:
        item = get_object_or_404(PriceItem, pk=item_id, is_active=True)
        line = ChangeOrderLine.from_price_item(order, item, quantity)
    else:
        description = request.POST.get("description", "").strip()[:200]
        price = parse_amount(request.POST.get("unit_price"))
        cost = parse_amount(request.POST.get("unit_cost") or "0", minimum=Decimal("0"))
        kind, trade, unit = (request.POST.get(k) for k in ("kind", "trade", "unit"))
        valid = kind in Kind.values and trade in Trade.values and unit in Unit.values
        if not (description and price is not None and cost is not None and valid):
            messages.error(request, "Fill in the description, price, type, trade and unit.")
            return to_detail(order, "lines")
        if request.POST.get("credit") == "1":
            price = -abs(price)
        if not can(request.user, Area.COSTS):
            cost = Decimal("0")
        line = ChangeOrderLine(
            change_order=order, kind=kind, trade=trade, description=description, unit=unit,
            quantity=quantity, unit_cost=cost, unit_price=price,
        )  # fmt: skip
    line.position = (order.lines.aggregate(p=Max("position"))["p"] or 0) + 1
    line.save()
    return to_detail(order, "lines")


@require_POST
@require(Area.PROJECTS)
def change_line_delete(request, pk, co_pk, line_pk):
    order = editable_change(request, pk, co_pk)
    get_object_or_404(order.lines, pk=line_pk).delete()
    return to_detail(order, "lines")


@require_POST
@require(Area.PROJECTS)
def change_action(request, pk, co_pk):
    user = request.user
    order = get_change_for(user, pk, co_pk)
    action = request.POST.get("action")
    Status = ChangeOrder.Status
    approver = access.can_approve_change(user)

    submitting = action == "submit" and order.status == Status.DRAFT
    approving = action == "approve" and order.status in {Status.DRAFT, Status.PENDING}
    if submitting and not access.can_edit_change(user, order):
        raise PermissionDenied
    if approving and not approver:
        raise PermissionDenied

    if (submitting or approving) and order.blocker():
        messages.error(request, order.blocker())
    elif submitting:
        order.submit(user)
        messages.success(request, "Sent to a manager for approval.")
    elif approving:
        order.approve(user)
        messages.success(request, "Approved. Print the customer copy and get it signed.")
    elif action == "send_back" and order.status in {Status.PENDING, Status.SENT} and approver:
        order.send_back(user, request.POST.get("note", "").strip()[:200])
        messages.success(request, "Sent back as a draft.")
    elif action == "decline" and access.can_record_signature(user, order):
        order.decline(user)
        messages.success(request, "Marked as declined. Nothing on the job changed.")
    elif action == "reopen" and order.status == Status.DECLINED and access.can_request_change(user):
        order.status = Status.DRAFT
        order.save(update_fields=["status"])
        messages.success(request, "Reopened as a draft.")
    else:
        raise PermissionDenied
    return to_detail(order)


@require_POST
@require(Area.PROJECTS)
def change_sign(request, pk, co_pk):
    order = get_change_for(request.user, pk, co_pk)
    if not access.can_record_signature(request.user, order):
        raise PermissionDenied
    name = request.POST.get("signed_name", "").strip()[:120]
    if not name:
        messages.error(request, "Type the name of the person who signed.")
        return to_detail(order)
    order.mark_signed(request.user, name)
    messages.success(
        request, "Signed. The new work is on the scope list and the contract is updated."
    )
    return to_detail(order)


@require(Area.PROJECTS)
def change_print(request, pk, co_pk):
    """The customer's copy: no costs or margins, light and printable."""
    order = get_change_for(request.user, pk, co_pk)
    project = order.project
    previous = project.signed_changes_total()
    if order.status == ChangeOrder.Status.SIGNED:
        previous -= order.totals().total
    return render(
        request,
        "projects/change_print.html",
        {
            "order": order,
            "project": project,
            "lines": order.lines.all(),
            "totals": order.totals(),
            "original": project.contract_value,
            "previous_changes": previous,
            "new_contract": project.contract_value + previous + order.totals().total,
        },
    )
