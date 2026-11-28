"""Rules for who can manage whom on the Team page.

- The CEO manages everyone and every role.
- A store manager manages people who work only in their own store(s), and can give
  them only the "below manager" roles. They can't create other managers, the CEO,
  warehouse or accounting.
- Nobody changes their own role or deactivates themselves (no locking yourself out).
"""

from __future__ import annotations

from .models import Role, Store, User
from .permissions import Action, Area, Scope, can, scope_for

STORE_MANAGER_CAN_ASSIGN = [
    Role.SALES_COORDINATOR,
    Role.DESIGNER,
    Role.PROJECT_MANAGER,
    Role.CREW,
]


def manageable_stores(user):
    scope = scope_for(user, Area.USERS)
    if scope == Scope.ALL:
        return Store.objects.filter(is_active=True)
    if scope == Scope.STORE:
        return user.stores.filter(is_active=True)
    return Store.objects.none()


def assignable_roles(user) -> list[tuple[str, str]]:
    if scope_for(user, Area.USERS) == Scope.ALL:
        return list(Role.choices)
    if can(user, Area.USERS, Action.EDIT):
        return [(r.value, r.label) for r in STORE_MANAGER_CAN_ASSIGN]
    return []


def visible_people(user):
    scope = scope_for(user, Area.USERS)
    people = User.objects.prefetch_related("stores")
    if user.is_demo:  # demo logins only ever see the other demo logins
        people = people.filter(is_demo=True)
    if scope == Scope.ALL:
        return people
    if scope == Scope.STORE:
        return people.filter(stores__in=user.stores.all()).distinct()
    return people.none()


def can_manage(actor, person) -> bool:
    """May `actor` edit `person`'s details, role, stores and status?"""
    if actor.is_demo or not can(actor, Area.USERS, Action.EDIT):
        return False
    if scope_for(actor, Area.USERS) == Scope.ALL:
        return True
    if person.effective_role not in STORE_MANAGER_CAN_ASSIGN:
        return False
    their_stores = set(person.stores.values_list("pk", flat=True))
    my_stores = set(actor.stores.values_list("pk", flat=True))
    return bool(their_stores) and their_stores <= my_stores
