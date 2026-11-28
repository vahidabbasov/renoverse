from calendar import monthrange
from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import require
from apps.accounts.permissions import Area, Scope, scope_for
from apps.crm.models import Lead
from apps.crm.models import Stage as LeadStage

from . import access
from .calendar import LEGEND, entries_for, week_start
from .forms import AppointmentForm
from .models import Appointment


def parse_day(value, fallback: date) -> date:
    try:
        return date.fromisoformat(value) if value else fallback
    except ValueError:
        return fallback


@require(Area.SCHEDULE)
def calendar(request):
    user = request.user
    today = timezone.localdate()
    view = "month" if request.GET.get("view") == "month" else "week"
    focus = parse_day(request.GET.get("date"), today)
    mine = request.GET.get("mine") == "1"
    stores = list(access.stores_for(user)) if scope_for(user, Area.SCHEDULE) == Scope.ALL else []
    store = next((s for s in stores if str(s.pk) == request.GET.get("store")), None)

    if view == "week":
        start = week_start(focus)
        end = start + timedelta(days=6)
        prev_day, next_day = start - timedelta(days=7), start + timedelta(days=7)
        title = (f"{start:%b %-d} – {end:%-d, %Y}" if start.month == end.month
                 else f"{start:%b %-d} – {end:%b %-d, %Y}")  # fmt: skip
    else:
        first = focus.replace(day=1)
        last = first.replace(day=monthrange(first.year, first.month)[1])
        start = week_start(first)
        end = week_start(last) + timedelta(days=6)
        prev_day = (first - timedelta(days=1)).replace(day=1)
        next_day = last + timedelta(days=1)
        title = f"{first:%B %Y}"

    entries = entries_for(user, start, end, mine_only=mine, store=store)
    by_day = {}
    for entry in entries:
        by_day.setdefault(entry.day, []).append(entry)
    days = []
    day = start
    while day <= end:
        items = by_day.get(day, [])
        days.append({
            "date": day, "entries": items, "is_today": day == today,
            "is_past": day < today,
            "in_month": view == "week" or day.month == focus.month,
            "shown": items if view == "week" else items[:3],
            "more": 0 if view == "week" else max(0, len(items) - 3),
        })  # fmt: skip
        day += timedelta(days=1)

    def link(**changes):
        params = {"view": view, "date": focus.isoformat()}
        if mine:
            params["mine"] = "1"
        if store:
            params["store"] = store.pk
        params.update(changes)
        return "?" + "&".join(f"{k}={v}" for k, v in params.items() if v not in ("", None))

    return render(
        request,
        "schedule/calendar.html",
        {
            "view": view,
            "title": title,
            "days": days,
            "weeks": [days[i : i + 7] for i in range(0, len(days), 7)],
            "count": len(entries),
            "today": today,
            "mine": mine,
            "stores": stores,
            "store": store,
            "legend": LEGEND,
            "can_book": access.can_book(user),
            "prev_link": link(date=prev_day.isoformat()),
            "next_link": link(date=next_day.isoformat()),
            "today_link": link(date=today.isoformat()),
            "week_link": link(view="week"),
            "month_link": link(view="month"),
            "mine_link": link(mine="" if mine else "1"),
            "focus": focus,
        },
    )


def _lead_or_project(request, data):
    from apps.projects.models import Project

    lead = project = None
    if data.get("lead"):
        lead = get_object_or_404(Lead.objects.visible_to(request.user), pk=data.get("lead"))
    elif data.get("project"):
        project = get_object_or_404(
            Project.objects.visible_to(request.user), pk=data.get("project")
        )
    return lead, project


def _save(form, appointment):
    data = form.cleaned_data
    for field in ("kind", "title", "assigned_to", "store", "location", "notes",
                  "starts_at", "ends_at"):  # fmt: skip
        setattr(appointment, field, data[field])
    appointment.save()
    return appointment


def _advance_lead(appointment, user):
    """Booking a consultation or showroom visit moves an early lead forward."""
    lead = appointment.lead
    if lead is None:
        return
    when = timezone.localtime(appointment.starts_at)
    target = {
        Appointment.Kind.CONSULTATION: LeadStage.CONSULTATION,
        Appointment.Kind.SHOWROOM: LeadStage.SHOWROOM,
    }.get(appointment.kind)
    order = list(LeadStage)
    if target and order.index(LeadStage(lead.stage)) < order.index(target):
        lead.move_to(
            target,
            user,
            note=f"{appointment.get_kind_display()} booked for {when:%a %b %-d, %-I:%M %p}",
        )
    lead.next_step = appointment.get_kind_display()
    lead.next_step_date = when.date()
    lead.save(update_fields=["next_step", "next_step_date", "updated_at"])


@require(Area.SCHEDULE)
def appointment_new(request):
    user = request.user
    if not access.can_book(user):
        raise PermissionDenied
    source = request.POST if request.method == "POST" else request.GET
    lead, project = _lead_or_project(request, source)
    if request.method == "POST":
        form = AppointmentForm(request.POST, user=user, lead=lead, project=project)
        if form.is_valid():
            appointment = _save(form, Appointment(lead=lead, project=project, created_by=user))
            _advance_lead(appointment, user)
            when = timezone.localtime(appointment.starts_at)
            messages.success(request, f"Booked for {when:%A, %b %-d at %-I:%M %p}.")
            return redirect(f"{redirect('schedule:calendar').url}?date={when.date().isoformat()}")
    else:
        day = parse_day(request.GET.get("date"), timezone.localdate())
        home = (lead and lead.home) or (project and project.home)
        initial = {
            "day": day, "start": "10:00", "duration": 60,
            "kind": Appointment.Kind.WALKTHROUGH if project else Appointment.Kind.CONSULTATION,
            "assigned_to": (lead and lead.designer_id) or (project and project.project_manager_id),
            "location": f"{home.street}, {home.city}" if home else "",
        }  # fmt: skip
        if not lead and not project and user.stores.exists():
            initial["store"] = user.stores.first().pk
        form = AppointmentForm(initial=initial, user=user, lead=lead, project=project)
    return render(request, "schedule/appointment_form.html",
                  {"form": form, "lead": lead, "project": project, "is_new": True})  # fmt: skip


@require(Area.SCHEDULE)
def appointment_edit(request, pk):
    user = request.user
    appointment = get_object_or_404(
        Appointment.objects.visible_to(user).select_related("lead__customer", "project"), pk=pk
    )
    can_change = access.can_change(user, appointment)
    lead, project = appointment.lead, appointment.project
    if request.method == "POST":
        if not can_change:
            raise PermissionDenied
        form = AppointmentForm(request.POST, user=user, lead=lead, project=project)
        if form.is_valid():
            _save(form, appointment)
            messages.success(request, "Saved.")
            when = timezone.localtime(appointment.starts_at)
            return redirect(f"{redirect('schedule:calendar').url}?date={when.date().isoformat()}")
    else:
        form = AppointmentForm(initial=AppointmentForm.initial_for(appointment), user=user,
                               lead=lead, project=project)  # fmt: skip
    if not can_change:
        for field in form.fields.values():
            field.disabled = True
    return render(request, "schedule/appointment_form.html", {
        "form": form, "appointment": appointment, "lead": lead, "project": project,
        "is_new": False, "can_change": can_change,
    })  # fmt: skip


@require_POST
@require(Area.SCHEDULE)
def appointment_cancel(request, pk):
    appointment = get_object_or_404(Appointment.objects.visible_to(request.user), pk=pk)
    if not access.can_change(request.user, appointment):
        raise PermissionDenied
    day = timezone.localtime(appointment.starts_at).date()
    appointment.delete()
    messages.success(request, "Appointment cancelled.")
    return redirect(f"{redirect('schedule:calendar').url}?date={day.isoformat()}")
