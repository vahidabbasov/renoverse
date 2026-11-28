from decimal import Decimal

import pytest

from apps.accounts.models import Role, Store, User
from apps.crm.models import Customer, Lead, Property, Source, Stage
from apps.estimates.models import Estimate, EstimateLine, EstimateRoom, Kind, PriceItem, Trade, Unit
from apps.projects.models import Project


@pytest.fixture
def store(db):
    return Store.objects.create(name="Columbia showroom", city="Columbia")


@pytest.fixture
def make_user(db, store):
    def _make(role: str, username: str | None = None, **extra) -> User:
        user = User.objects.create_user(
            username=username or role,
            password="test-pass-123",
            first_name=role.replace("_", " ").title(),
            role=role,
            **extra,
        )
        if role not in {Role.CEO, Role.WAREHOUSE_MANAGER, Role.ACCOUNTANT}:
            user.stores.add(store)
        return user

    return _make


@pytest.fixture
def signed_estimate(db, store, make_user):
    customer = Customer.objects.create(first_name="Ellen", last_name="Carter", phone="410-555-0111",
                                       store=store, source=Source.REFERRAL)  # fmt: skip
    home = Property.objects.create(customer=customer, street="1 Main", city="Columbia",
                                   zip_code="21044")  # fmt: skip
    lead = Lead.objects.create(customer=customer, home=home, store=store, stage=Stage.PROPOSAL,
                               project_types=["kitchen"])  # fmt: skip
    estimate = Estimate.objects.create(lead=lead, title="Kitchen", created_by=make_user(Role.CEO),
                                       status=Estimate.Status.SENT)  # fmt: skip
    room = EstimateRoom.objects.create(estimate=estimate, name="Kitchen")
    for trade, name in [(Trade.DEMO, "Demo"), (Trade.ELECTRICAL, "Lights"),
                        (Trade.ELECTRICAL, "GFCI line")]:  # fmt: skip
        item = PriceItem.objects.create(kind=Kind.LABOR, trade=trade, name=name, unit=Unit.EACH,
                                        unit_cost=100, unit_price=200)  # fmt: skip
        EstimateLine.from_price_item(room, item, Decimal("1")).save()
    return estimate


@pytest.fixture
def project(signed_estimate, make_user):
    return Project.create_from_estimate(
        signed_estimate, make_user(Role.STORE_MANAGER, username="nm")
    )
