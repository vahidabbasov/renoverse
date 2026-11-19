"""Role-based permissions for the Renoverse portal.

Every permission answers three questions (see docs/PLAN.md, "Roles and permissions"):

1. **Action** — what can this role do in an area: view, create, edit, delete, approve,
   export, or request (ask for something that someone else approves).
2. **Scope** — whose records: their own/assigned ones, their store's, or all stores.
3. **Sensitive fields** — handled by the `sale_prices` and `costs` areas, which pages
   check before showing those numbers.

The matrix below is the single source of truth. Pages, menus and tests all read it.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from .models import Role

if TYPE_CHECKING:
    from .models import User


class Area(StrEnum):
    LEADS = "leads"
    CONSULTATIONS = "consultations"
    ESTIMATES = "estimates"
    SALE_PRICES = "sale_prices"
    COSTS = "costs"
    PROJECTS = "projects"
    SCHEDULE = "schedule"
    CHANGE_ORDERS = "change_orders"
    MATERIALS = "materials"
    INVENTORY = "inventory"
    SUBCONTRACTORS = "subcontractors"
    PAYMENTS = "payments"
    EXPENSES = "expenses"
    PRICE_LIST = "price_list"
    SERVICE_CALLS = "service_calls"
    REPORTS = "reports"
    USERS = "users"


class Action(StrEnum):
    VIEW = "view"
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"
    APPROVE = "approve"
    EXPORT = "export"
    REQUEST = "request"


class Scope(StrEnum):
    OWN = "own"  # records assigned to or created by the user
    STORE = "store"  # records in the user's store(s)
    ALL = "all"  # every store


A = Action
FULL = frozenset({A.VIEW, A.CREATE, A.EDIT, A.DELETE, A.APPROVE, A.EXPORT})
MANAGE = FULL - {A.DELETE}  # managers archive instead of deleting
WORK = frozenset({A.VIEW, A.CREATE, A.EDIT})
VIEW = frozenset({A.VIEW})
REQUEST = frozenset({A.VIEW, A.REQUEST})
CREATE_ONLY = frozenset({A.VIEW, A.CREATE})


@dataclass(frozen=True)
class Rule:
    actions: frozenset[Action]
    scope: Scope


#: Which records each role normally sees.
DEFAULT_SCOPE: dict[str, Scope] = {
    Role.CEO: Scope.ALL,
    Role.STORE_MANAGER: Scope.STORE,
    Role.SALES_COORDINATOR: Scope.STORE,
    Role.DESIGNER: Scope.OWN,
    Role.PROJECT_MANAGER: Scope.OWN,
    Role.WAREHOUSE_MANAGER: Scope.ALL,
    Role.ACCOUNTANT: Scope.ALL,
    Role.CREW: Scope.OWN,
}

#: role -> area -> allowed actions. Areas left out mean "no access".
MATRIX: dict[str, dict[Area, frozenset[Action]]] = {
    Role.CEO: {area: FULL for area in Area},
    Role.STORE_MANAGER: {
        Area.LEADS: MANAGE,
        Area.CONSULTATIONS: MANAGE,
        Area.ESTIMATES: MANAGE,
        Area.SALE_PRICES: MANAGE,
        Area.COSTS: MANAGE,
        Area.PROJECTS: MANAGE,
        Area.SCHEDULE: MANAGE,
        Area.CHANGE_ORDERS: MANAGE,
        Area.MATERIALS: MANAGE,
        Area.INVENTORY: VIEW,
        Area.SUBCONTRACTORS: MANAGE,
        Area.PAYMENTS: MANAGE,
        Area.EXPENSES: MANAGE,
        Area.PRICE_LIST: REQUEST,
        Area.SERVICE_CALLS: MANAGE,
        Area.REPORTS: MANAGE,
        Area.USERS: MANAGE,
    },
    Role.SALES_COORDINATOR: {
        Area.LEADS: WORK,
        Area.CONSULTATIONS: WORK,
        Area.SCHEDULE: VIEW,
        Area.SERVICE_CALLS: CREATE_ONLY,
    },
    Role.DESIGNER: {
        Area.LEADS: WORK,
        Area.CONSULTATIONS: WORK,
        Area.ESTIMATES: WORK,
        Area.SALE_PRICES: VIEW,
        Area.PROJECTS: VIEW,
        Area.SCHEDULE: WORK,
        Area.CHANGE_ORDERS: REQUEST,
        Area.MATERIALS: REQUEST,
        Area.INVENTORY: VIEW,
        Area.PAYMENTS: VIEW,
        Area.PRICE_LIST: VIEW,
        Area.REPORTS: VIEW,
    },
    Role.PROJECT_MANAGER: {
        Area.LEADS: VIEW,
        Area.ESTIMATES: VIEW,
        Area.SALE_PRICES: VIEW,
        Area.COSTS: WORK,
        Area.PROJECTS: WORK,
        Area.SCHEDULE: WORK,
        Area.CHANGE_ORDERS: REQUEST,
        Area.MATERIALS: REQUEST,
        Area.INVENTORY: VIEW,
        Area.SUBCONTRACTORS: WORK,
        Area.PAYMENTS: VIEW,
        Area.EXPENSES: REQUEST,
        Area.PRICE_LIST: VIEW,
        Area.SERVICE_CALLS: WORK,
        Area.REPORTS: VIEW,
    },
    Role.WAREHOUSE_MANAGER: {
        Area.COSTS: VIEW,
        Area.PROJECTS: VIEW,
        Area.SCHEDULE: WORK,
        Area.MATERIALS: MANAGE,
        Area.INVENTORY: MANAGE,
        Area.EXPENSES: REQUEST,
        Area.PRICE_LIST: REQUEST,
        Area.REPORTS: VIEW,
    },
    Role.ACCOUNTANT: {
        Area.LEADS: VIEW,
        Area.ESTIMATES: VIEW,
        Area.SALE_PRICES: MANAGE,
        Area.COSTS: MANAGE,
        Area.PROJECTS: VIEW,
        Area.CHANGE_ORDERS: VIEW,
        Area.MATERIALS: VIEW,
        Area.INVENTORY: VIEW,
        Area.SUBCONTRACTORS: VIEW,
        Area.PAYMENTS: MANAGE,
        Area.EXPENSES: MANAGE,
        Area.PRICE_LIST: VIEW,
        Area.REPORTS: MANAGE,
    },
    Role.CREW: {
        Area.PROJECTS: VIEW,
        Area.SCHEDULE: WORK,
        Area.SERVICE_CALLS: WORK,
    },
}

#: Exceptions to DEFAULT_SCOPE for a specific role and area.
SCOPE_OVERRIDES: dict[tuple[str, Area], Scope] = {
    # Designers price their own work but see store-wide inventory and the price list.
    (Role.DESIGNER, Area.INVENTORY): Scope.ALL,
    (Role.DESIGNER, Area.PRICE_LIST): Scope.ALL,
    (Role.PROJECT_MANAGER, Area.INVENTORY): Scope.ALL,
    (Role.PROJECT_MANAGER, Area.PRICE_LIST): Scope.ALL,
    # Store managers see company-wide stock and request price-list changes for everyone.
    (Role.STORE_MANAGER, Area.INVENTORY): Scope.ALL,
    (Role.STORE_MANAGER, Area.PRICE_LIST): Scope.ALL,
}


def rule_for(user: User | None, area: Area | str) -> Rule | None:
    """The rule that applies to this user in this area, or None for no access."""
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    area = Area(area)
    role = user.effective_role
    actions = MATRIX.get(role, {}).get(area)
    if not actions:
        return None
    scope = SCOPE_OVERRIDES.get((role, area), DEFAULT_SCOPE[role])
    return Rule(actions=actions, scope=scope)


def can(user: User | None, area: Area | str, action: Action | str = Action.VIEW) -> bool:
    rule = rule_for(user, area)
    return rule is not None and Action(action) in rule.actions


def scope_for(user: User | None, area: Area | str) -> Scope | None:
    rule = rule_for(user, area)
    return rule.scope if rule else None
