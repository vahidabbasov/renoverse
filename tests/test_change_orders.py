from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.estimates.models import Kind, PriceItem, Trade, Unit
from apps.projects.models import ChangeOrder, ChangeOrderLine, Update


@pytest.fixture
def team(project, make_user):
    pm = make_user(Role.PROJECT_MANAGER, username="pm")
    project.project_manager = pm
    project.target_end_date = timezone.localdate() + timedelta(days=30)
    project.save()
    return {
        "pm": pm,
        "manager": make_user(Role.STORE_MANAGER, username="boss"),
        "crew": make_user(Role.CREW, username="crew"),
        "warehouse": make_user(Role.WAREHOUSE_MANAGER, username="wh"),
        "accountant": make_user(Role.ACCOUNTANT, username="acct"),
    }


def url(name, project, order=None, **extra):
    args = [project.pk] + ([order.pk] if order else []) + list(extra.values())
    return reverse(f"projects:{name}", args=args)


def add_custom(client, project, order, **fields):
    data = {"description": "Extra outlet", "kind": Kind.LABOR, "trade": Trade.ELECTRICAL,
            "unit": Unit.EACH, "quantity": "2", "unit_price": "150", "unit_cost": "60"}  # fmt: skip
    data.update(fields)
    return client.post(url("change_line_add", project, order), data)


@pytest.mark.django_db
def test_full_flow_pm_drafts_manager_approves_customer_signs(client, project, team):
    pm, manager = team["pm"], team["manager"]
    end_before = project.target_end_date
    client.force_login(pm)
    response = client.post(
        url("change_new", project), {"title": "Pot filler", "reason": "customer"}
    )
    order = ChangeOrder.objects.get()
    assert response["Location"] == url("change_detail", project, order)
    assert order.display_number == "CO-1" and order.created_by == pm

    # Can't ask for approval while empty.
    client.post(url("change_action", project, order), {"action": "submit"})
    order.refresh_from_db()
    assert order.status == ChangeOrder.Status.DRAFT

    item = PriceItem.objects.create(kind=Kind.MATERIAL, trade=Trade.PLUMBING, name="Pot filler",
                                    unit=Unit.EACH, unit_cost=200, unit_price=400)  # fmt: skip
    client.post(url("change_line_add", project, order), {"price_item": item.pk, "quantity": "1"})
    add_custom(client, project, order)
    client.post(url("change_edit", project, order),
                {"title": "Pot filler", "reason": "customer", "schedule_days": "3"})  # fmt: skip
    client.post(url("change_action", project, order), {"action": "submit"})
    order.refresh_from_db()
    assert order.status == ChangeOrder.Status.PENDING

    # A PM can't approve their own price.
    assert (
        client.post(url("change_action", project, order), {"action": "approve"}).status_code == 403
    )

    client.force_login(manager)
    page = client.get(url("detail", project)).content.decode()
    assert "CO-1 “Pot filler” is waiting for approval" in page
    client.post(url("change_action", project, order), {"action": "approve"})
    order.refresh_from_db()
    assert order.status == ChangeOrder.Status.SENT and order.approved_by == manager

    # The PM is with the customer and records the signature.
    client.force_login(pm)
    scope_before = project.scope_lines.count()
    client.post(url("change_sign", project, order), {"signed_name": "Ellen Carter"})
    order.refresh_from_db()
    project.refresh_from_db()
    total = order.totals().total
    assert order.status == ChangeOrder.Status.SIGNED and order.signed_name == "Ellen Carter"
    assert total == Decimal("724.00")  # 400 + 6% tax on materials + 2 x 150 labor
    assert project.current_contract_value() == project.contract_value + total
    assert project.scope_lines.count() == scope_before + 2
    assert project.target_end_date == end_before + timedelta(days=3)
    assert project.updates.filter(kind=Update.Kind.CHANGE, body__contains="signed by").exists()

    # Signed orders are locked.
    assert add_custom(client, project, order).status_code == 404


@pytest.mark.django_db
def test_manager_can_approve_own_draft_in_one_step(client, project, team):
    client.force_login(team["manager"])
    client.post(url("change_new", project), {"title": "Extra outlet", "reason": "customer"})
    order = ChangeOrder.objects.get()
    add_custom(client, project, order)
    client.post(url("change_action", project, order), {"action": "approve"})
    order.refresh_from_db()
    assert order.status == ChangeOrder.Status.SENT


@pytest.mark.django_db
def test_credit_lowers_the_contract_without_adding_work(client, project, team):
    client.force_login(team["manager"])
    client.post(url("change_new", project), {"title": "Keep old door", "reason": "credit"})
    order = ChangeOrder.objects.get()
    add_custom(client, project, order, description="Door removed", unit_price="250",
               quantity="1", credit="1")  # fmt: skip
    assert order.lines.get().unit_price == Decimal("-250")
    client.post(url("change_action", project, order), {"action": "approve"})
    scope_before = project.scope_lines.count()
    client.post(url("change_sign", project, order), {"signed_name": "Ellen Carter"})
    project.refresh_from_db()
    assert project.current_contract_value() == project.contract_value - Decimal("250")
    assert project.scope_lines.count() == scope_before


@pytest.mark.django_db
def test_people_without_change_order_access_cannot_see_them(client, project, team):
    order = ChangeOrder.objects.create(project=project, title="Secret", created_by=team["pm"])
    for who in ["crew", "warehouse"]:
        user = team[who]
        project.scope_lines.update(assigned_to=user)  # put them on the job
        client.force_login(user)
        page = client.get(url("detail", project))
        assert page.status_code == 200 and b"?tab=changes" not in page.content, who
        assert client.get(url("change_detail", project, order)).status_code == 403, who
        assert (
            client.post(
                url("change_new", project), {"title": "x", "reason": "customer"}
            ).status_code
            == 403
        )


@pytest.mark.django_db
def test_accountant_sees_but_cannot_change(client, project, team):
    order = ChangeOrder.objects.create(project=project, title="Pot filler", created_by=team["pm"])
    client.force_login(team["accountant"])
    assert client.get(url("change_detail", project, order)).status_code == 200
    assert add_custom(client, project, order).status_code == 403
    assert (
        client.post(url("change_action", project, order), {"action": "approve"}).status_code == 403
    )


@pytest.mark.django_db
def test_pm_cannot_edit_someone_elses_draft(client, project, team, make_user):
    other = make_user(Role.PROJECT_MANAGER, username="other-pm")
    order = ChangeOrder.objects.create(project=project, title="Theirs", created_by=other)
    client.force_login(team["pm"])
    assert add_custom(client, project, order).status_code == 403


@pytest.mark.django_db
def test_customer_copy_hides_costs_and_shows_new_contract(client, project, team):
    order = ChangeOrder.objects.create(project=project, title="Pot filler", created_by=team["pm"])
    ChangeOrderLine.objects.create(change_order=order, kind=Kind.LABOR, trade=Trade.PLUMBING,
                                   description="Run water line", unit=Unit.HOUR,
                                   quantity=4, unit_cost=55, unit_price=100)  # fmt: skip
    client.force_login(team["manager"])
    page = client.get(url("change_print", project, order)).content.decode()
    assert "Change order CO-1" in page and "Run water line" in page
    assert "$220" not in page  # the cost never shows
    assert "New contract total" in page


@pytest.mark.django_db
def test_change_order_numbers_count_per_project(project, team):
    first = ChangeOrder.objects.create(project=project, title="A", created_by=team["pm"])
    second = ChangeOrder.objects.create(project=project, title="B", created_by=team["pm"])
    assert (first.display_number, second.display_number) == ("CO-1", "CO-2")
