"""Who can do what inside a project they can see."""

from django.db.models import Q

from apps.accounts.models import Role, User
from apps.accounts.permissions import Action, Area, can


def can_manage(user, project) -> bool:
    """Change stage, dates, team, schedule and punch list."""
    return can(user, Area.PROJECTS, Action.EDIT)


def is_on_team(user, project) -> bool:
    return (
        project.project_manager_id == user.pk
        or project.scope_lines.filter(assigned_to=user).exists()
        or project.tasks.filter(assigned_to=user).exists()
    )


def can_contribute(user, project) -> bool:
    """Write in the daily log and upload photos: the managers and anyone on the job."""
    return can_manage(user, project) or is_on_team(user, project)


def can_check_line(user, line) -> bool:
    return can_manage(user, line.project) or line.assigned_to_id == user.pk


# ---------- Change orders ----------


def can_view_changes(user) -> bool:
    return can(user, Area.CHANGE_ORDERS)


def can_request_change(user) -> bool:
    """Draft a change order and ask for approval (PMs, designers, managers)."""
    return can(user, Area.CHANGE_ORDERS, Action.REQUEST) or can(
        user, Area.CHANGE_ORDERS, Action.CREATE
    )


def can_approve_change(user) -> bool:
    return can(user, Area.CHANGE_ORDERS, Action.APPROVE)


def can_edit_change(user, order) -> bool:
    return order.is_editable and (
        can_approve_change(user) or (can_request_change(user) and order.created_by_id == user.pk)
    )


def can_record_signature(user, order) -> bool:
    """Whoever is with the customer (PM, designer or manager) records the signature."""
    return order.status == order.Status.SENT and (
        can_approve_change(user) or can_request_change(user)
    )


def crews_for(project):
    return User.objects.filter(is_active=True, role=Role.CREW, stores=project.store_id).distinct()


def project_managers_for(project):
    return User.objects.filter(
        is_active=True, role__in=[Role.PROJECT_MANAGER, Role.STORE_MANAGER], stores=project.store_id
    ).distinct()


def task_people_for(project):
    """Anyone who can do a task on this job: store staff (not sales or accounting) and the
    warehouse, who handles deliveries."""
    in_store = Q(stores=project.store_id) & ~Q(role__in=[Role.ACCOUNTANT, Role.SALES_COORDINATOR])
    return (
        User.objects.filter(is_active=True)
        .filter(in_store | Q(role=Role.WAREHOUSE_MANAGER))
        .distinct()
        .order_by("first_name", "company")
    )
