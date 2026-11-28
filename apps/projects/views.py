from datetime import date, timedelta
from itertools import groupby

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import require
from apps.accounts.models import Role
from apps.accounts.permissions import Action, Area, can
from apps.estimates.models import Estimate, Trade
from apps.schedule import access as schedule_access

from . import access
from .models import (
    ChangeOrder,
    Photo,
    Project,
    PunchItem,
    ScopeLine,
    Stage,
    Task,
    Update,
    validate_photo,
)

TABS = [
    ("summary", "Summary"),
    ("messages", "Messages"),
    ("scope", "Scope"),
    ("schedule", "Schedule"),
    ("changes", "Changes"),
    ("photos", "Photos"),
    ("log", "Daily log"),
    ("punch", "Punch list"),
]


def visible_projects(user):
    return Project.objects.visible_to(user).select_related(
        "lead__customer", "lead__home", "project_manager", "designer", "store"
    )


def get_project_for(user, pk) -> Project:
    return get_object_or_404(visible_projects(user), pk=pk)


def back(project, tab="summary", anchor=""):
    url = redirect("projects:detail", pk=project.pk).url + f"?tab={tab}"
    return redirect(f"{url}#{anchor}" if anchor else url)


def parse_date(value) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


# ---------- Lists ----------


@require(Area.PROJECTS)
def project_list(request):
    user = request.user
    show = request.GET.get("show", "active")
    projects = visible_projects(user).prefetch_related("scope_lines", "tasks")
    projects = projects.filter(stage=Stage.COMPLETE) if show == "done" else projects.active()
    if request.GET.get("mine") == "1":
        projects = projects.filter(project_manager=user)
    today = timezone.localdate()
    from .messages import unread_by_project

    unread = unread_by_project(user)
    cards = []
    for project in projects:
        label, tone = project.health(today)
        next_task = next(
            (t for t in project.tasks.all() if t.status != Task.Status.DONE and t.ends_on >= today),
            None,
        )
        cards.append(
            {"project": project, "progress": project.progress(), "health": label,
             "tone": tone, "next_task": next_task,
             "unread": unread.get(project.pk, {}).get("count", 0)}
        )  # fmt: skip
    return render(
        request,
        "projects/list.html",
        {
            "cards": cards,
            "show": show,
            "mine": request.GET.get("mine") == "1",
            "show_values": can(user, Area.SALE_PRICES),
            "is_pm": user.effective_role == Role.PROJECT_MANAGER,
        },
    )


@require_POST
@require(Area.PROJECTS, Action.CREATE)
def create_from_estimate(request, estimate_pk):
    estimate = get_object_or_404(
        Estimate.objects.visible_to(request.user), pk=estimate_pk, status=Estimate.Status.SIGNED
    )
    existing = Project.objects.filter(lead=estimate.lead).first()
    if existing:
        return redirect("projects:detail", pk=existing.pk)
    project = Project.create_from_estimate(estimate, request.user)
    messages.success(request, "Project created. Assign a project manager and set the dates.")
    return redirect("projects:detail", pk=project.pk)


# ---------- Project page ----------


@require(Area.PROJECTS)
def project_detail(request, pk):
    user = request.user
    project = get_project_for(user, pk)
    see_changes = access.can_view_changes(user)
    from .messages import can_message, thread_context, unread_by_project

    chat = can_message(user)
    hidden = {"changes"} if not see_changes else set()
    if not chat:
        hidden.add("messages")
    tabs = [t for t in TABS if t[0] not in hidden]
    tab = request.GET.get("tab", "summary")
    if tab not in dict(tabs):
        tab = "summary"
    change_orders = list(project.change_orders.prefetch_related("lines")) if see_changes else []
    today = timezone.localdate()
    lines = list(project.scope_lines.select_related("assigned_to", "done_by"))
    if user.effective_role == Role.CREW:
        # Crews see only their own work, so the phone screen stays short.
        lines = [line for line in lines if line.assigned_to_id == user.pk]
    trade_labels = dict(Trade.choices)
    trades = []
    for trade, group in groupby(
        sorted(lines, key=lambda line: line.trade), key=lambda li: li.trade
    ):
        group = list(group)
        done = sum(1 for line in group if line.done)
        crews = sorted({line.assigned_to.display_name for line in group if line.assigned_to})
        trades.append({
            "key": trade, "label": trade_labels.get(trade, trade), "lines": group,
            "done": done, "total": len(group), "pct": round(100 * done / len(group)),
            "crews": crews,
        })  # fmt: skip
    tasks = list(project.tasks.select_related("assigned_to"))
    week_end = today + timedelta(days=7)
    health, tone = project.health(today)
    can_manage = access.can_manage(user, project)
    attention = []
    for task in tasks:
        if task.is_overdue(today):
            attention.append(f"“{task.title}” was due {task.ends_on:%b %-d}")
    unassigned = sum(1 for line in lines if not line.assigned_to and not line.done)
    if unassigned and can_manage:
        attention.append(
            f"{unassigned} scope line{'s' if unassigned != 1 else ''} not assigned to a crew"
        )
    if not project.project_manager_id:
        attention.append("No project manager assigned yet")
    if access.can_approve_change(user):
        for order in change_orders:
            if order.status == order.Status.PENDING:
                attention.append(f"{order.display_number} “{order.title}” is waiting for approval")
    photos = project.photos.select_related("uploaded_by")
    folder_counts = {f: 0 for f, _ in Photo.Folder.choices}
    for photo in photos:
        folder_counts[photo.folder] += 1
    unread = unread_by_project(user).get(project.pk, {}) if chat else {}
    return render(
        request,
        "projects/detail.html",
        {
            "project": project,
            "tab": tab,
            "tabs": tabs,
            "unread_messages": unread.get("count", 0) if tab != "messages" else 0,
            **(thread_context(user, project) if tab == "messages" else {}),
            "change_orders": [(order, order.totals()) for order in change_orders],
            "open_changes": sum(1 for order in change_orders if order.is_open),
            "changes_total": project.signed_changes_total() if see_changes else None,
            "can_request_change": access.can_request_change(user),
            "change_reasons": ChangeOrder.Reason.choices,
            "stages": [
                {
                    "value": s.value,
                    "label": s.label,
                    "done": i < project.stage_index,
                    "current": i == project.stage_index,
                }
                for i, s in enumerate(Stage)
            ],  # fmt: skip
            "stage_choices": Stage.choices,
            "health": health,
            "tone": tone,
            "progress": project.progress(),
            "trades": trades,
            "lines_total": len(lines),
            "lines_done": sum(1 for line in lines if line.done),
            "tasks": tasks,
            "week_tasks": [
                t for t in tasks if t.starts_on <= week_end and t.status != Task.Status.DONE
            ],
            "attention": attention,
            "photos": photos,
            "folders": [(f, label, folder_counts[f]) for f, label in Photo.Folder.choices],
            "updates": project.updates.select_related("author")[:40],
            "punch": project.punch_items.all(),
            "today": today,
            "can_manage": can_manage,
            "can_contribute": access.can_contribute(user, project),
            "photo_uploads_enabled": settings.PHOTO_UPLOADS_ENABLED,
            "my_id": user.pk,
            "show_values": can(user, Area.SALE_PRICES),
            "crews": access.crews_for(project) if can_manage else [],
            "pms": access.project_managers_for(project) if can_manage else [],
            "task_people": access.task_people_for(project) if can_manage else [],
            "trade_choices": Trade.choices,
            "can_book": schedule_access.can_book(user),
            "appointments": project.appointments.filter(ends_at__gte=timezone.now())
            .select_related("assigned_to")
            .order_by("starts_at")[:5],
            "task_kinds": Task.Kind.choices,
            "folder_choices": Photo.Folder.choices,
        },
    )


@require_POST
@require(Area.PROJECTS, Action.EDIT)
def project_update(request, pk):
    project = get_project_for(request.user, pk)
    stage = request.POST.get("stage")
    if stage in Stage.values and stage != project.stage:
        project.move_to(stage, request.user)
        messages.success(request, f"Moved to {project.get_stage_display()}.")
    if "project_manager" in request.POST:
        pm_id = request.POST.get("project_manager")
        project.project_manager = (
            access.project_managers_for(project).filter(pk=pm_id).first() if pm_id else None
        )
        project.start_date = parse_date(request.POST.get("start_date"))
        project.target_end_date = parse_date(request.POST.get("target_end_date"))
        project.access_notes = request.POST.get("access_notes", "").strip()[:300]
        if (
            project.start_date
            and project.target_end_date
            and project.target_end_date < project.start_date
        ):
            messages.error(request, "The finish date can't be before the start date.")
            return back(project)
        project.save()
        messages.success(request, "Project details saved.")
    return back(project)


# ---------- Scope ----------


@require_POST
@require(Area.PROJECTS)
def scope_toggle(request, pk, line_pk):
    project = get_project_for(request.user, pk)
    line = get_object_or_404(ScopeLine, pk=line_pk, project=project)
    if not access.can_check_line(request.user, line):
        raise PermissionDenied
    line.set_done(request.POST.get("done") == "1", request.user)
    return back(project, request.POST.get("tab", "scope"), f"trade-{line.trade}")


@require_POST
@require(Area.PROJECTS, Action.EDIT)
def scope_assign(request, pk):
    project = get_project_for(request.user, pk)
    trade = request.POST.get("trade")
    crew_id = request.POST.get("crew")
    crew = access.crews_for(project).filter(pk=crew_id).first() if crew_id else None
    count = project.scope_lines.filter(trade=trade).update(assigned_to=crew)
    who = crew.display_name if crew else "nobody"
    messages.success(request, f"{count} line{'s' if count != 1 else ''} assigned to {who}.")
    return back(project, "scope", f"trade-{trade}")


# ---------- Schedule ----------


@require_POST
@require(Area.PROJECTS, Action.EDIT)
def task_add(request, pk):
    project = get_project_for(request.user, pk)
    person_id = request.POST.get("assigned_to")
    task = Task(
        project=project,
        title=request.POST.get("title", "").strip()[:160],
        kind=request.POST.get("kind")
        if request.POST.get("kind") in Task.Kind.values
        else Task.Kind.WORK,
        trade=request.POST.get("trade") if request.POST.get("trade") in Trade.values else "",
        starts_on=parse_date(request.POST.get("starts_on")),
        ends_on=parse_date(request.POST.get("ends_on"))
        or parse_date(request.POST.get("starts_on")),
        assigned_to=access.task_people_for(project).filter(pk=person_id).first()
        if person_id
        else None,
    )
    if not task.title or not task.starts_on:
        messages.error(request, "Give the task a name and a start date.")
        return back(project, "schedule")
    try:
        task.full_clean()
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return back(project, "schedule")
    task.save()
    messages.success(request, f"Added “{task.title}”.")
    return back(project, "schedule")


@require_POST
@require(Area.PROJECTS)
def task_status(request, pk, task_pk):
    project = get_project_for(request.user, pk)
    task = get_object_or_404(Task, pk=task_pk, project=project)
    if not (access.can_manage(request.user, project) or task.assigned_to_id == request.user.pk):
        raise PermissionDenied
    status = request.POST.get("status")
    if status in Task.Status.values:
        task.status = status
        task.save(update_fields=["status"])
    return back(project, request.POST.get("tab", "schedule"))


# ---------- Log, photos, punch list ----------


@require_POST
@require(Area.PROJECTS)
def log_add(request, pk):
    project = get_project_for(request.user, pk)
    if not access.can_contribute(request.user, project):
        raise PermissionDenied
    body = request.POST.get("body", "").strip()
    if not body:
        messages.error(request, "Write what got done today, any problems, and what's next.")
    else:
        Update.objects.create(project=project, author=request.user, kind=Update.Kind.LOG, body=body)
        messages.success(request, "Daily log saved.")
    return back(project, "log")


@require_POST
@require(Area.PROJECTS)
def photo_add(request, pk):
    project = get_project_for(request.user, pk)
    if not access.can_contribute(request.user, project):
        raise PermissionDenied
    if not settings.PHOTO_UPLOADS_ENABLED:
        messages.error(request, "Photo uploads are coming soon, once online storage is connected.")
        return back(project, "photos")
    folder = request.POST.get("folder")
    if folder not in Photo.Folder.values:
        folder = Photo.Folder.DURING
    files = request.FILES.getlist("images")
    if not files:
        messages.error(request, "Choose at least one photo.")
        return back(project, "photos")
    saved, problems = 0, []
    for upload in files[:20]:
        try:
            validate_photo(upload)
        except ValidationError as error:
            problems.append(f"{upload.name}: {' '.join(error.messages)}")
            continue
        Photo.objects.create(
            project=project, folder=folder, image=upload, uploaded_by=request.user,
            caption=request.POST.get("caption", "").strip()[:160],
        )  # fmt: skip
        saved += 1
    if saved:
        messages.success(request, f"{saved} photo{'s' if saved != 1 else ''} added.")
    for problem in problems:
        messages.error(request, problem)
    return back(project, "photos")


@require_POST
@require(Area.PROJECTS, Action.EDIT)
def punch_add(request, pk):
    project = get_project_for(request.user, pk)
    description = request.POST.get("description", "").strip()[:200]
    if description:
        PunchItem.objects.create(project=project, description=description, created_by=request.user)
    return back(project, "punch")


@require_POST
@require(Area.PROJECTS)
def punch_toggle(request, pk, item_pk):
    project = get_project_for(request.user, pk)
    if not access.can_contribute(request.user, project):
        raise PermissionDenied
    item = get_object_or_404(PunchItem, pk=item_pk, project=project)
    item.done = request.POST.get("done") == "1"
    item.done_at = timezone.now() if item.done else None
    item.save(update_fields=["done", "done_at"])
    return back(project, "punch")
