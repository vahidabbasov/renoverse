"""Who can book and change appointments."""

from apps.accounts.models import Role, User
from apps.accounts.permissions import Action, Area, Scope, can, scope_for

#: Roles that meet customers or run jobs, and so can be booked for an appointment.
BOOKABLE_ROLES = [
    Role.CEO,
    Role.STORE_MANAGER,
    Role.SALES_COORDINATOR,
    Role.DESIGNER,
    Role.PROJECT_MANAGER,
]


def can_book(user) -> bool:
    if user.effective_role == Role.CREW:
        return False
    return can(user, Area.CONSULTATIONS, Action.CREATE) or can(user, Area.SCHEDULE, Action.CREATE)


def can_change(user, appointment) -> bool:
    if not can_book(user):
        return False
    if appointment.created_by_id == user.pk or appointment.assigned_to_id == user.pk:
        return True
    scope = scope_for(user, Area.SCHEDULE)
    if scope == Scope.ALL:
        return True
    return scope == Scope.STORE and user.stores.filter(pk=appointment.store_id).exists()


def bookable_people(store=None):
    people = User.objects.filter(is_active=True, role__in=BOOKABLE_ROLES)
    if store is not None:
        from django.db.models import Q

        people = people.filter(Q(stores=store) | Q(role=Role.CEO))
    return people.distinct().order_by("first_name", "last_name")


def stores_for(user):
    from apps.accounts.models import Store

    if scope_for(user, Area.SCHEDULE) == Scope.ALL or not user.stores.exists():
        return Store.objects.filter(is_active=True)
    return user.stores.filter(is_active=True)
