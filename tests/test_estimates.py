from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.crm.models import Customer, Lead, Property, Source, Stage
from apps.estimates.models import Estimate, EstimateLine, EstimateRoom, Kind, PriceItem, Trade, Unit


@pytest.fixture
def lead(db, store):
    customer = Customer.objects.create(
        first_name="Ellen", last_name="Carter", phone="410-555-0111", store=store,
        source=Source.REFERRAL,
    )  # fmt: skip
    home = Property.objects.create(customer=customer, street="1 Main", city="Columbia",
                                   zip_code="21044")  # fmt: skip
    return Lead.objects.create(customer=customer, home=home, store=store,
                               stage=Stage.DESIGNING, project_types=["kitchen"])  # fmt: skip


@pytest.fixture
def items(db):
    labor = PriceItem.objects.create(kind=Kind.LABOR, trade=Trade.DEMO, name="Demo",
                                     unit=Unit.JOB, unit_cost=1000, unit_price=2000)  # fmt: skip
    material = PriceItem.objects.create(kind=Kind.MATERIAL, trade=Trade.COUNTERTOPS,
                                        name="Quartz", unit=Unit.SQFT, unit_cost=50,
                                        unit_price=100)  # fmt: skip
    return labor, material


def build_estimate(lead, items, creator, discount="0"):
    labor, material = items
    estimate = Estimate.objects.create(lead=lead, title="Kitchen", created_by=creator,
                                       discount_percent=Decimal(discount))  # fmt: skip
    room = EstimateRoom.objects.create(estimate=estimate, name="Kitchen")
    EstimateLine.from_price_item(room, labor, Decimal("1")).save()
    EstimateLine.from_price_item(room, material, Decimal("30")).save()
    return estimate


# ---------- Money math ----------


@pytest.mark.django_db
def test_totals_tax_materials_only_and_compute_margin(lead, items, make_user):
    estimate = build_estimate(lead, items, make_user(Role.DESIGNER))
    t = estimate.totals()
    assert t.labor == Decimal("2000.00")
    assert t.materials == Decimal("3000.00")
    assert t.subtotal == Decimal("5000.00")
    assert t.tax == Decimal("180.00")  # 6% of $3,000 materials
    assert t.total == Decimal("5180.00")
    assert t.cost == Decimal("2500.00")
    assert t.profit == Decimal("2500.00")
    assert t.multiplier == Decimal("2.00")
    assert t.margin_percent == Decimal("50.0")


@pytest.mark.django_db
def test_discount_reduces_price_and_taxable_materials(lead, items, make_user):
    estimate = build_estimate(lead, items, make_user(Role.STORE_MANAGER), discount="10")
    t = estimate.totals()
    assert t.discount == Decimal("500.00")
    assert t.tax == Decimal("162.00")  # 6% of $2,700 discounted materials
    assert t.total == Decimal("4662.00")
    assert t.profit == Decimal("2000.00")


@pytest.mark.django_db
def test_empty_estimate_has_no_margin(lead, make_user):
    estimate = Estimate.objects.create(lead=lead, title="Empty", created_by=make_user(Role.CEO))
    t = estimate.totals()
    assert t.total == Decimal("0.00") and t.multiplier is None and t.margin_percent is None


@pytest.mark.django_db
def test_estimate_numbers_count_up(lead, make_user):
    first = Estimate.objects.create(lead=lead, title="A", created_by=make_user(Role.CEO))
    second = Estimate.objects.create(lead=lead, title="B", created_by=first.created_by)
    assert second.number == first.number + 1 and first.display_number.startswith("E-")


# ---------- Discount approval ----------


@pytest.mark.django_db
def test_designer_discount_above_limit_needs_manager_approval(client, lead, items, make_user):
    designer = make_user(Role.DESIGNER)
    lead.designer = designer
    lead.save()
    estimate = build_estimate(lead, items, designer)

    client.force_login(designer)
    client.post(reverse("estimates:discount_set", args=[estimate.pk]), {"discount_percent": "8"})
    estimate.refresh_from_db()
    assert estimate.needs_discount_approval
    assert estimate.can_be_sent() == (False, "The discount needs a manager's approval first.")
    # The designer can't approve their own discount.
    assert client.post(reverse("estimates:discount_approve", args=[estimate.pk])).status_code == 403

    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("estimates:discount_approve", args=[estimate.pk]))
    estimate.refresh_from_db()
    assert not estimate.needs_discount_approval
    assert estimate.can_be_sent()[0]


@pytest.mark.django_db
def test_discount_within_limit_needs_no_approval(client, lead, items, make_user):
    designer = make_user(Role.DESIGNER)
    lead.designer = designer
    lead.save()
    estimate = build_estimate(lead, items, designer)
    client.force_login(designer)
    client.post(reverse("estimates:discount_set", args=[estimate.pk]), {"discount_percent": "5"})
    estimate.refresh_from_db()
    assert estimate.discount_percent == Decimal("5") and not estimate.needs_discount_approval


@pytest.mark.django_db
def test_store_manager_cannot_approve_above_their_own_limit(client, lead, items, make_user):
    estimate = build_estimate(lead, items, make_user(Role.DESIGNER), discount="20")
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("estimates:discount_approve", args=[estimate.pk]))
    estimate.refresh_from_db()
    assert estimate.needs_discount_approval


# ---------- Building ----------


@pytest.mark.django_db
def test_new_estimate_starts_with_rooms_from_the_lead(client, lead, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    response = client.post(reverse("estimates:new", args=[lead.pk]))
    estimate = Estimate.objects.get()
    assert response["Location"] == reverse("estimates:detail", args=[estimate.pk])
    assert list(estimate.rooms.values_list("name", flat=True)) == ["Kitchen"]


@pytest.mark.django_db
def test_add_update_and_remove_lines(client, lead, items, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    estimate = build_estimate(lead, items, make_user(Role.CEO))
    room = estimate.rooms.get()
    client.post(reverse("estimates:line_add", args=[estimate.pk, room.pk]),
                {"price_item": items[0].pk, "quantity": "2"})  # fmt: skip
    assert room.lines.count() == 3
    line = room.lines.last()
    client.post(reverse("estimates:line_update", args=[estimate.pk, line.pk]), {"quantity": "3"})
    line.refresh_from_db()
    assert line.quantity == Decimal("3")
    client.post(reverse("estimates:line_delete", args=[estimate.pk, line.pk]))
    assert room.lines.count() == 2


@pytest.mark.django_db
def test_custom_line_cost_is_ignored_for_roles_without_cost_access(client, lead, make_user):
    designer = make_user(Role.DESIGNER)
    lead.designer = designer
    lead.save()
    estimate = Estimate.objects.create(lead=lead, title="K", created_by=designer)
    room = EstimateRoom.objects.create(estimate=estimate, name="Kitchen")
    client.force_login(designer)
    client.post(reverse("estimates:line_add", args=[estimate.pk, room.pk]), {
        "description": "Custom niche", "kind": Kind.LABOR, "trade": Trade.TILE,
        "unit": Unit.EACH, "quantity": "1", "unit_price": "450", "unit_cost": "999",
    })  # fmt: skip
    line = room.lines.get()
    assert line.unit_price == Decimal("450") and line.unit_cost == Decimal("0")


@pytest.mark.django_db
def test_sent_estimates_cannot_be_edited(client, lead, items, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    estimate = build_estimate(lead, items, make_user(Role.CEO))
    estimate.status = Estimate.Status.SENT
    estimate.save()
    room = estimate.rooms.get()
    response = client.post(reverse("estimates:line_add", args=[estimate.pk, room.pk]),
                           {"price_item": items[0].pk, "quantity": "1"})  # fmt: skip
    assert response.status_code == 404


# ---------- Sending and signing ----------


@pytest.mark.django_db
def test_send_moves_lead_to_proposal_and_sign_wins_it(client, lead, items, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    estimate = build_estimate(lead, items, make_user(Role.CEO))

    client.post(reverse("estimates:send", args=[estimate.pk]))
    estimate.refresh_from_db()
    lead.refresh_from_db()
    assert estimate.status == Estimate.Status.SENT and lead.stage == Stage.PROPOSAL

    client.post(reverse("estimates:sign", args=[estimate.pk]), {"signed_name": "Ellen Carter"})
    estimate.refresh_from_db()
    lead.refresh_from_db()
    assert estimate.status == Estimate.Status.SIGNED and estimate.signed_name == "Ellen Carter"
    assert lead.stage == Stage.WON
    assert lead.estimated_value == Decimal("5180.00")


@pytest.mark.django_db
def test_empty_estimate_cannot_be_sent(client, lead, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    estimate = Estimate.objects.create(lead=lead, title="Empty", created_by=make_user(Role.CEO))
    client.post(reverse("estimates:send", args=[estimate.pk]))
    estimate.refresh_from_db()
    assert estimate.status == Estimate.Status.DRAFT


# ---------- Who sees what ----------


@pytest.mark.django_db
def test_costs_shown_to_managers_but_never_to_designers_or_customers(
    client, lead, items, make_user
):
    designer = make_user(Role.DESIGNER)
    lead.designer = designer
    lead.save()
    estimate = build_estimate(lead, items, designer)
    detail = reverse("estimates:detail", args=[estimate.pk])

    client.force_login(make_user(Role.STORE_MANAGER))
    assert b"Gross profit" in client.get(detail).content

    client.force_login(designer)
    page = client.get(detail)
    assert page.status_code == 200 and b"Gross profit" not in page.content
    printed = client.get(reverse("estimates:print", args=[estimate.pk])).content
    assert b"$5,180" in printed and b"Gross profit" not in printed and b"cost" not in printed


@pytest.mark.django_db
def test_sales_coordinator_cannot_open_estimates(client, lead, items, make_user):
    estimate = build_estimate(lead, items, make_user(Role.CEO))
    client.force_login(make_user(Role.SALES_COORDINATOR))
    assert client.get(reverse("estimates:detail", args=[estimate.pk])).status_code == 403


@pytest.mark.django_db
def test_designer_cannot_open_another_designers_estimate(client, lead, items, make_user):
    estimate = build_estimate(lead, items, make_user(Role.DESIGNER, username="other"))
    client.force_login(make_user(Role.DESIGNER))
    assert client.get(reverse("estimates:detail", args=[estimate.pk])).status_code == 404


@pytest.mark.django_db
def test_price_list_hides_costs_from_designers(client, items, make_user):
    client.force_login(make_user(Role.DESIGNER))
    page = client.get(reverse("estimates:price_list")).content
    assert b"$2,000" in page and b"cost $1,000" not in page
    client.force_login(make_user(Role.ACCOUNTANT))
    assert b"cost $1,000" in client.get(reverse("estimates:price_list")).content


# ---------- Price editor ----------


def price_data(item, **overrides):
    data = {
        "kind": item.kind, "trade": item.trade, "name": item.name, "description": "",
        "unit": item.unit, "unit_cost": item.unit_cost, "unit_price": item.unit_price,
        "is_active": "on", "reason": "Supplier raised prices",
    }  # fmt: skip
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_ceo_price_edit_applies_right_away_and_is_recorded(client, items, make_user):
    labor, _ = items
    client.force_login(make_user(Role.CEO))
    client.post(
        reverse("estimates:price_item_edit", args=[labor.pk]), price_data(labor, unit_price="2200")
    )
    labor.refresh_from_db()
    assert labor.unit_price == Decimal("2200")
    change = labor.changes.get()
    assert change.status == "approved" and change.old_price == Decimal("2000.00")


@pytest.mark.django_db
def test_store_manager_suggestion_waits_for_ceo(client, items, make_user):
    labor, _ = items
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(
        reverse("estimates:price_item_edit", args=[labor.pk]), price_data(labor, unit_price="2500")
    )
    labor.refresh_from_db()
    assert labor.unit_price == Decimal("2000.00")
    change = labor.changes.get()
    assert change.status == "pending"
    # The manager can't approve their own suggestion.
    review = reverse("estimates:price_change_review", args=[change.pk])
    assert client.post(review, {"decision": "approve"}).status_code == 403

    client.force_login(make_user(Role.CEO))
    client.post(review, {"decision": "approve", "note": "OK"})
    labor.refresh_from_db()
    assert labor.unit_price == Decimal("2500.00")


@pytest.mark.django_db
def test_rejected_suggestion_changes_nothing(client, items, make_user):
    labor, _ = items
    client.force_login(make_user(Role.WAREHOUSE_MANAGER))
    client.post(
        reverse("estimates:price_item_edit", args=[labor.pk]), price_data(labor, unit_cost="1500")
    )
    change = labor.changes.get()
    client.force_login(make_user(Role.CEO))
    client.post(reverse("estimates:price_change_review", args=[change.pk]), {"decision": "reject"})
    labor.refresh_from_db()
    change.refresh_from_db()
    assert labor.unit_cost == Decimal("1000.00") and change.status == "rejected"


@pytest.mark.django_db
def test_suggesting_a_new_item_creates_it_only_after_approval(client, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("estimates:price_item_new"), {
        "kind": Kind.MATERIAL, "trade": Trade.TILE, "name": "Zellige tile", "unit": Unit.SQFT,
        "unit_cost": "18", "unit_price": "34", "is_active": "on", "reason": "Customers ask for it",
    })  # fmt: skip
    assert not PriceItem.objects.filter(name="Zellige tile").exists()
    from apps.estimates.models import PriceChange

    change = PriceChange.objects.get(name="Zellige tile")
    client.force_login(make_user(Role.CEO))
    client.post(reverse("estimates:price_change_review", args=[change.pk]), {"decision": "approve"})
    assert PriceItem.objects.get(name="Zellige tile").unit_price == Decimal("34.00")


@pytest.mark.django_db
def test_designer_cannot_change_prices(client, items, make_user):
    client.force_login(make_user(Role.DESIGNER))
    labor, _ = items
    response = client.post(reverse("estimates:price_item_edit", args=[labor.pk]), price_data(labor))
    assert response.status_code == 403


@pytest.mark.django_db
def test_editing_prices_does_not_change_existing_estimates(client, lead, items, make_user):
    estimate = build_estimate(lead, items, make_user(Role.CEO, username="dana"))
    before = estimate.totals().total
    labor, _ = items
    client.force_login(make_user(Role.CEO))
    client.post(
        reverse("estimates:price_item_edit", args=[labor.pk]), price_data(labor, unit_price="9999")
    )
    assert estimate.totals().total == before
