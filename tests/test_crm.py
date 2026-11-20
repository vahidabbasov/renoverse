from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, Store
from apps.crm.models import Activity, Customer, Lead, Property, Source, Stage


@pytest.fixture
def other_store(db):
    return Store.objects.create(name="Towson showroom", city="Towson")


@pytest.fixture
def make_lead(db, store):
    counter = {"n": 0}

    def _make(
        store=store, designer=None, stage=Stage.NEW, value=20000, created_by=None,
        project_types=("kitchen",), **extra,
    ):  # fmt: skip
        counter["n"] += 1
        n = counter["n"]
        customer = Customer.objects.create(
            first_name=f"Cust{n}",
            last_name="Test",
            phone=f"410-555-{1000 + n}",
            store=store,
            source=Source.GOOGLE,
        )
        home = Property.objects.create(customer=customer, street=f"{n} Main St", city="Columbia",
                                       zip_code="21044")  # fmt: skip
        return Lead.objects.create(
            customer=customer,
            home=home,
            store=store,
            designer=designer,
            stage=stage,
            project_types=list(project_types),
            estimated_value=value,
            created_by=created_by,
            **extra,
        )

    return _make


def new_lead_data(**overrides):
    data = {
        "first_name": "Jordan",
        "last_name": "Lee",
        "phone": "(410) 555-7788",
        "email": "jordan@example.com",
        "source": Source.WEBSITE,
        "street": "12 Oak Ln",
        "city": "Columbia",
        "state": "md",
        "zip_code": "21044",
        "project_types": ["kitchen", "bath"],
        "estimated_value": "35000",
        "next_step": "Call back",
    }
    data.update(overrides)
    return data


# ---------- Scope ----------


@pytest.mark.django_db
def test_lead_visibility_follows_role_scope(make_user, make_lead, store, other_store):
    designer = make_user(Role.DESIGNER)
    other_designer = make_user(Role.DESIGNER, username="other")
    manager = make_user(Role.STORE_MANAGER)
    ceo = make_user(Role.CEO)
    mine = make_lead(designer=designer)
    theirs = make_lead(designer=other_designer)
    towson = make_lead(store=other_store)

    assert set(Lead.objects.visible_to(designer)) == {mine}
    assert set(Lead.objects.visible_to(manager)) == {mine, theirs}
    assert set(Lead.objects.visible_to(ceo)) == {mine, theirs, towson}
    assert not Lead.objects.visible_to(make_user(Role.WAREHOUSE_MANAGER)).exists()


@pytest.mark.django_db
def test_lead_outside_scope_is_404_not_403(client, make_user, make_lead):
    designer = make_user(Role.DESIGNER)
    lead = make_lead(designer=make_user(Role.DESIGNER, username="other"))
    client.force_login(designer)
    assert client.get(reverse("crm:lead", args=[lead.pk])).status_code == 404


# ---------- Board ----------


@pytest.mark.django_db
def test_board_shows_values_only_to_roles_that_see_prices(client, make_user, make_lead):
    make_lead(stage=Stage.PROPOSAL, value=48600)
    client.force_login(make_user(Role.STORE_MANAGER))
    assert b"$48.6K" in client.get(reverse("crm:board")).content
    client.force_login(make_user(Role.SALES_COORDINATOR))
    response = client.get(reverse("crm:board"))
    assert response.status_code == 200
    assert b"$48.6K" not in response.content
    assert b"Pipeline value" not in response.content


@pytest.mark.django_db
def test_board_filters_by_type_and_follow_up(client, make_user, make_lead):
    manager = make_user(Role.STORE_MANAGER)
    kitchen = make_lead()
    bath = make_lead(project_types=["bath"], last_contact_at=timezone.now())
    client.force_login(manager)
    cards = lambda r: [c for col in r.context["columns"] for c in col["cards"]]  # noqa: E731
    assert cards(client.get(reverse("crm:board"), {"type": "bath"})) == [bath]
    assert kitchen in cards(client.get(reverse("crm:board"), {"follow": "1"}))
    assert bath not in cards(client.get(reverse("crm:board"), {"follow": "1"}))


@pytest.mark.django_db
def test_board_forbidden_for_roles_without_leads(client, make_user):
    client.force_login(make_user(Role.CREW))
    assert client.get(reverse("crm:board")).status_code == 403


# ---------- Creating leads ----------


@pytest.mark.django_db
def test_create_lead_requires_key_fields(client, make_user):
    client.force_login(make_user(Role.SALES_COORDINATOR))
    response = client.post(reverse("crm:lead_new"), new_lead_data(source="", project_types=[]))
    assert response.status_code == 200
    form = response.context["form"]
    assert "source" in form.errors and "project_types" in form.errors
    assert not Lead.objects.exists()


@pytest.mark.django_db
def test_referral_needs_a_name_and_phone_needs_ten_digits(client, make_user):
    client.force_login(make_user(Role.SALES_COORDINATOR))
    response = client.post(
        reverse("crm:lead_new"), new_lead_data(source=Source.REFERRAL, phone="555-12")
    )
    errors = response.context["form"].errors
    assert "referred_by" in errors and "phone" in errors


@pytest.mark.django_db
def test_create_lead_saves_customer_home_lead_and_activity(client, make_user, store):
    coordinator = make_user(Role.SALES_COORDINATOR)
    client.force_login(coordinator)
    response = client.post(reverse("crm:lead_new"), new_lead_data(store=store.pk))
    lead = Lead.objects.get()
    assert response.status_code == 302
    assert response["Location"] == reverse("crm:lead", args=[lead.pk])
    assert lead.customer.phone_digits == "4105557788"
    assert lead.home.state == "MD"
    assert lead.project_types == ["kitchen", "bath"]
    assert lead.created_by == coordinator
    assert lead.activities.count() == 1


@pytest.mark.django_db
def test_duplicate_phone_asks_before_creating(client, make_user, make_lead, store):
    existing = make_lead()
    client.force_login(make_user(Role.STORE_MANAGER))
    data = new_lead_data(store=store.pk, phone=existing.customer.phone)

    first = client.post(reverse("crm:lead_new"), data)
    assert first.status_code == 200
    assert existing.customer in first.context["form"].duplicates
    assert Lead.objects.count() == 1

    second = client.post(
        reverse("crm:lead_new"), {**data, "duplicate_choice": existing.customer.pk}
    )
    assert second.status_code == 302
    assert Customer.objects.count() == 1
    assert existing.customer.leads.count() == 2

    third = client.post(reverse("crm:lead_new"), {**data, "duplicate_choice": "new"})
    assert third.status_code == 302
    assert Customer.objects.count() == 2


@pytest.mark.django_db
def test_project_manager_cannot_create_leads(client, make_user):
    client.force_login(make_user(Role.PROJECT_MANAGER))
    assert client.get(reverse("crm:lead_new")).status_code == 403


# ---------- Stages and activity ----------


@pytest.mark.django_db
def test_moving_stage_logs_activity(client, make_user, make_lead):
    manager = make_user(Role.STORE_MANAGER)
    lead = make_lead()
    client.force_login(manager)
    client.post(reverse("crm:lead_move", args=[lead.pk]), {"stage": Stage.SHOWROOM})
    lead.refresh_from_db()
    assert lead.stage == Stage.SHOWROOM
    assert lead.activities.filter(kind=Activity.Kind.STAGE).exists()


@pytest.mark.django_db
def test_lost_needs_a_reason(client, make_user, make_lead):
    client.force_login(make_user(Role.STORE_MANAGER))
    lead = make_lead()
    client.post(reverse("crm:lead_move", args=[lead.pk]), {"stage": Stage.LOST})
    lead.refresh_from_db()
    assert lead.stage == Stage.NEW
    client.post(
        reverse("crm:lead_move", args=[lead.pk]), {"stage": Stage.LOST, "lost_reason": "Budget"}
    )
    lead.refresh_from_db()
    assert lead.stage == Stage.LOST and lead.lost_reason == "Budget"


@pytest.mark.django_db
def test_logging_a_call_updates_last_contact(client, make_user, make_lead):
    client.force_login(make_user(Role.STORE_MANAGER))
    lead = make_lead()
    assert lead.follow_up_reason() == "Not contacted yet"
    client.post(reverse("crm:activity_add", args=[lead.pk]), {"kind": "call", "body": "Booked."})
    lead.refresh_from_db()
    assert lead.last_contact_at is not None
    assert lead.follow_up_reason() == ""


@pytest.mark.django_db
def test_follow_up_reasons(make_lead):
    today = timezone.localdate()
    lead = make_lead(last_contact_at=timezone.now() - timedelta(days=6))
    assert lead.follow_up_reason(today) == "No contact 6 days"
    lead.next_step_date = today - timedelta(days=2)
    assert lead.follow_up_reason(today) == "Next step overdue 2 days"
    lead.stage = Stage.WON
    assert lead.follow_up_reason(today) == ""


@pytest.mark.django_db
def test_sidebar_shows_hot_leads_for_store_manager(client, make_user, make_lead):
    make_lead(stage=Stage.PROPOSAL, value=90000)
    client.force_login(make_user(Role.STORE_MANAGER))
    items = client.get(reverse("core:home")).context["panel_items"]
    assert items and items[0]["badge"] == "$90K"


@pytest.mark.django_db
def test_menu_links_leads_to_the_real_board(client, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    menu = client.get(reverse("core:home")).context["nav_items"]
    leads = next(item for item in menu if item.label == "Leads")
    assert leads.url == reverse("crm:board")
    assert client.get(leads.url).templates[0].name == "crm/board.html"


# ---------- Editing customer details ----------


def edit_data(lead, **overrides):
    data = {
        "first_name": lead.customer.first_name,
        "last_name": lead.customer.last_name,
        "phone": lead.customer.phone,
        "email": lead.customer.email,
        "source": lead.customer.source,
        "referred_by": lead.customer.referred_by,
        "street": lead.home.street,
        "city": lead.home.city,
        "state": lead.home.state,
        "zip_code": lead.home.zip_code,
        "project_types": lead.project_types,
        "estimated_value": lead.estimated_value,
        "next_step": lead.next_step,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_editing_updates_customer_address_and_logs_what_changed(client, make_user, make_lead):
    lead = make_lead()
    client.force_login(make_user(Role.STORE_MANAGER))
    response = client.post(
        reverse("crm:lead_edit", args=[lead.pk]),
        edit_data(lead, phone="(443) 555-9999", street="9 New Rd", state="md"),
    )
    assert response.status_code == 302
    lead.refresh_from_db()
    assert lead.customer.phone_digits == "4435559999"
    assert lead.home.street == "9 New Rd" and lead.home.state == "MD"
    note = lead.activities.first().body
    assert "phone" in note and "street address" in note


@pytest.mark.django_db
def test_editing_rejects_a_phone_used_by_another_customer(client, make_user, make_lead):
    lead, other = make_lead(), make_lead()
    client.force_login(make_user(Role.STORE_MANAGER))
    response = client.post(
        reverse("crm:lead_edit", args=[lead.pk]), edit_data(lead, phone=other.customer.phone)
    )
    assert response.status_code == 200
    assert "phone" in response.context["form"].errors


@pytest.mark.django_db
def test_roles_without_edit_cannot_change_customer_details(client, make_user, make_lead):
    lead = make_lead()
    client.force_login(make_user(Role.ACCOUNTANT))
    assert client.post(reverse("crm:lead_edit", args=[lead.pk]), edit_data(lead)).status_code == 403


# ---------- Admin look ----------


@pytest.mark.django_db
def test_admin_uses_renoverse_branding(client, make_user):
    client.force_login(make_user(Role.CEO, is_staff=True, is_superuser=True))
    page = client.get("/admin/").content
    assert b"css/admin.css" in page and b"Back to the portal" in page
