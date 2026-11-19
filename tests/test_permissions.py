import pytest
from django.contrib.auth.models import AnonymousUser

from apps.accounts.models import Role
from apps.accounts.permissions import (
    DEFAULT_SCOPE,
    MATRIX,
    Action,
    Area,
    Scope,
    can,
    rule_for,
    scope_for,
)


def test_every_role_has_a_matrix_entry_and_default_scope():
    for role in Role.values:
        assert role in MATRIX, role
        assert role in DEFAULT_SCOPE, role


@pytest.mark.django_db
def test_ceo_can_do_everything_everywhere(make_user):
    ceo = make_user(Role.CEO)
    for area in Area:
        for action in (Action.VIEW, Action.CREATE, Action.EDIT, Action.DELETE, Action.APPROVE):
            assert can(ceo, area, action), (area, action)
        assert scope_for(ceo, area) == Scope.ALL


@pytest.mark.django_db
def test_only_the_ceo_can_delete(make_user):
    for role in Role.values:
        if role == Role.CEO:
            continue
        user = make_user(role)
        for area in Area:
            assert not can(user, area, Action.DELETE), (role, area)


@pytest.mark.django_db
def test_superuser_acts_as_ceo_whatever_the_stored_role(make_user):
    user = make_user(Role.CREW, is_superuser=True)
    assert can(user, Area.USERS, Action.DELETE)


@pytest.mark.django_db
def test_store_manager_is_limited_to_their_store_and_approves(make_user):
    manager = make_user(Role.STORE_MANAGER)
    assert scope_for(manager, Area.LEADS) == Scope.STORE
    assert can(manager, Area.CHANGE_ORDERS, Action.APPROVE)
    # Price-list changes go to the CEO for approval.
    assert can(manager, Area.PRICE_LIST, Action.REQUEST)
    assert not can(manager, Area.PRICE_LIST, Action.EDIT)


@pytest.mark.django_db
def test_project_manager_works_their_own_jobs_but_cannot_edit_prices(make_user):
    pm = make_user(Role.PROJECT_MANAGER)
    assert can(pm, Area.PROJECTS, Action.EDIT)
    assert scope_for(pm, Area.PROJECTS) == Scope.OWN
    assert can(pm, Area.CHANGE_ORDERS, Action.REQUEST)
    assert not can(pm, Area.CHANGE_ORDERS, Action.APPROVE)
    assert not can(pm, Area.PRICE_LIST, Action.EDIT)
    assert not can(pm, Area.LEADS, Action.EDIT)


@pytest.mark.django_db
def test_designer_cannot_see_costs_or_margin(make_user):
    designer = make_user(Role.DESIGNER)
    assert can(designer, Area.SALE_PRICES)
    assert not can(designer, Area.COSTS)


@pytest.mark.django_db
def test_warehouse_sees_material_costs_but_not_sale_prices_or_payments(make_user):
    warehouse = make_user(Role.WAREHOUSE_MANAGER)
    assert can(warehouse, Area.MATERIALS, Action.APPROVE)
    assert can(warehouse, Area.COSTS)
    assert not can(warehouse, Area.SALE_PRICES)
    assert not can(warehouse, Area.PAYMENTS)
    assert not can(warehouse, Area.LEADS)


@pytest.mark.django_db
def test_sales_coordinator_books_but_sees_no_money(make_user):
    coordinator = make_user(Role.SALES_COORDINATOR)
    assert can(coordinator, Area.LEADS, Action.CREATE)
    assert can(coordinator, Area.CONSULTATIONS, Action.CREATE)
    for area in (Area.SALE_PRICES, Area.COSTS, Area.PAYMENTS, Area.ESTIMATES):
        assert not can(coordinator, area), area


@pytest.mark.django_db
def test_crew_only_sees_their_assigned_work(make_user):
    crew = make_user(Role.CREW)
    assert scope_for(crew, Area.PROJECTS) == Scope.OWN
    assert can(crew, Area.SCHEDULE, Action.EDIT)
    for area in (Area.LEADS, Area.SALE_PRICES, Area.COSTS, Area.PAYMENTS, Area.USERS):
        assert not can(crew, area), area


@pytest.mark.django_db
def test_accountant_owns_money_but_only_views_projects(make_user):
    accountant = make_user(Role.ACCOUNTANT)
    assert can(accountant, Area.PAYMENTS, Action.APPROVE)
    assert can(accountant, Area.EXPENSES, Action.EDIT)
    assert can(accountant, Area.PROJECTS)
    assert not can(accountant, Area.PROJECTS, Action.EDIT)


@pytest.mark.django_db
def test_inactive_and_anonymous_users_have_no_access(make_user):
    user = make_user(Role.CEO)
    user.is_active = False
    assert rule_for(user, Area.LEADS) is None
    assert not can(AnonymousUser(), Area.LEADS)
    assert not can(None, Area.LEADS)
