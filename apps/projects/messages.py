"""Job messages: one conversation per job, with @mentions and unread counts.

Everyone who can open the job can read and write, except accounting (they see the
money, not the site chatter). Crews only see jobs they work on, so they only see
those conversations.
"""

from __future__ import annotations

import re

from django.contrib import messages as flash
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.decorators import require
from apps.accounts.models import Role, User
from apps.accounts.permissions import Area

from .access import task_people_for
from .models import Message, MessageRead, Project
from .views import back, get_project_for

MENTION = re.compile(r"(?<![\w@])@([A-Za-z][\w.-]{1,40})")
NO_CHAT_ROLES = {Role.ACCOUNTANT, Role.SALES_COORDINATOR}


def can_message(user) -> bool:
    return user.effective_role not in NO_CHAT_ROLES


def handle(user) -> str:
    return user.username


def people_on(project) -> list[User]:
    """Who can be @mentioned on this job."""
    people = User.objects.filter(is_active=True).filter(
        Q(pk__in=task_people_for(project).values("pk"))
        | Q(pk=project.project_manager_id)
        | Q(pk=project.designer_id)
        | Q(scope_lines__project=project)
        | Q(tasks__project=project)
        | Q(role=Role.CEO)
    )
    people = people.exclude(role__in=NO_CHAT_ROLES).distinct()
    return sorted(people, key=lambda u: (u.first_name or u.company or u.username).lower())


def find_mentions(body: str, people) -> list[User]:
    by_name = {}
    for person in people:
        keys = {person.username.lower(), (person.first_name or "").lower(),
                (person.company or "").replace(" ", "").lower()}  # fmt: skip
        for key in keys - {""}:
            by_name.setdefault(key, person)
    found = []
    for token in MENTION.findall(body):
        person = by_name.get(token.lower().rstrip(".-"))
        if person and person not in found:
            found.append(person)
    return found


def post_message(project, author, body: str) -> Message:
    message = Message.objects.create(project=project, author=author, body=body)
    mentioned = [p for p in find_mentions(body, people_on(project)) if p != author]
    if mentioned:
        message.mentions.set(mentioned)
    mark_read(author, project)
    return message


def mark_read(user, project) -> None:
    MessageRead.objects.update_or_create(
        project=project, user=user, defaults={"read_at": timezone.now()}
    )


def unread_by_project(user) -> dict[int, dict]:
    """{project_id: {"count": n, "mentions": m}} for jobs with unread messages."""
    if not can_message(user):
        return {}
    projects = Project.objects.visible_to(user)
    read = dict(
        MessageRead.objects.filter(user=user, project__in=projects).values_list(
            "project_id", "read_at"
        )
    )
    unread: dict[int, dict] = {}
    rows = (
        Message.objects.filter(project__in=projects)
        .exclude(author=user)
        .values_list("project_id", "created_at", "pk")
    )
    mentioned = set(
        Message.mentions.through.objects.filter(user=user).values_list("message_id", flat=True)
    )
    for project_id, created_at, pk in rows:
        seen = read.get(project_id)
        if seen is None or created_at > seen:
            entry = unread.setdefault(project_id, {"count": 0, "mentions": 0})
            entry["count"] += 1
            entry["mentions"] += pk in mentioned
    return unread


def unread_total(user) -> int:
    return sum(item["count"] for item in unread_by_project(user).values())


def thread_context(user, project) -> dict:
    """What the Messages tab needs. Opening it marks the thread as read."""
    read = MessageRead.objects.filter(user=user, project=project).first()
    last_read = read.read_at if read else None
    thread = list(
        project.messages.select_related("author").prefetch_related("mentions").order_by("-pk")[:200]
    )[::-1]
    first_new = next(
        (m.pk for m in thread if last_read and m.created_at > last_read and m.author_id != user.pk),
        None,
    )
    mark_read(user, project)
    return {
        "thread": thread,
        "first_new": first_new,
        "people": people_on(project),
        "last_id": thread[-1].pk if thread else 0,
    }


@require_POST
@require(Area.PROJECTS)
def message_add(request, pk):
    project = get_project_for(request.user, pk)
    if not can_message(request.user):
        raise PermissionDenied
    body = request.POST.get("body", "").strip()[:4000]
    if not body:
        flash.error(request, "Write something first.")
        return back(project, "messages")
    message = post_message(project, request.user, body)
    names = ", ".join(p.display_name for p in message.mentions.all())
    if names:
        flash.success(request, f"Sent. {names} will see it marked for them.")
    return back(project, "messages", "latest")


@require_GET
@require(Area.PROJECTS)
def message_feed(request, pk):
    """New messages since ?after=<id>, as HTML, for the page's 30-second refresh."""
    project = get_project_for(request.user, pk)
    if not can_message(request.user):
        raise PermissionDenied
    try:
        after = int(request.GET.get("after", "0"))
    except ValueError:
        after = 0
    new = list(
        project.messages.filter(pk__gt=after)
        .select_related("author")
        .prefetch_related("mentions")[:50]
    )
    if new:
        mark_read(request.user, project)
    return render(request, "projects/_messages.html", {"thread": new, "my_id": request.user.pk})
