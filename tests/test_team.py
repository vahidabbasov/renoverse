import pytest
from django.urls import reverse

from apps.accounts.models import Role, Store, User

GOOD_PASSWORD = "Cedar-Ridge-4417"


def person_data(**overrides):
    data = {
        "first_name": "Alex",
        "last_name": "Kim",
        "username": "alex",
        "email": "alex@example.com",
        "phone": "410-555-0199",
        "role": Role.DESIGNER,
        "password": GOOD_PASSWORD,
    }
    data.update(overrides)
    return data


@pytest.fixture
def towson(db):
    return Store.objects.create(name="Towson showroom", city="Towson")


@pytest.mark.django_db
def test_store_manager_sees_only_their_store(client, make_user, towson):
    manager = make_user(Role.STORE_MANAGER)
    mine = make_user(Role.DESIGNER, username="mine")
    theirs = make_user(Role.DESIGNER, username="theirs")
    theirs.stores.set([towson])
    client.force_login(manager)
    people = [row["person"] for row in client.get(reverse("accounts:team")).context["rows"]]
    assert mine in people and theirs not in people


@pytest.mark.django_db
def test_designer_cannot_open_team(client, make_user):
    client.force_login(make_user(Role.DESIGNER))
    assert client.get(reverse("accounts:team")).status_code == 403


@pytest.mark.django_db
def test_ceo_adds_a_person_who_must_choose_a_password(client, make_user, store):
    client.force_login(make_user(Role.CEO))
    response = client.post(reverse("accounts:person_new"), person_data(stores=[store.pk]))
    assert response.status_code == 302
    alex = User.objects.get(username="alex")
    assert alex.must_change_password and alex.check_password(GOOD_PASSWORD)
    assert list(alex.stores.all()) == [store]

    client.force_login(alex)
    assert client.get(reverse("core:home"))["Location"] == reverse("accounts:password_change")
    client.post(
        reverse("accounts:password_change"),
        {"old_password": GOOD_PASSWORD, "new_password1": "Maple-Harbor-9921",
         "new_password2": "Maple-Harbor-9921"},
    )  # fmt: skip
    alex.refresh_from_db()
    assert not alex.must_change_password
    assert client.get(reverse("core:home")).status_code == 200


@pytest.mark.django_db
def test_weak_temporary_password_is_rejected(client, make_user, store):
    client.force_login(make_user(Role.CEO))
    response = client.post(reverse("accounts:person_new"),
                           person_data(password="123", stores=[store.pk]))  # fmt: skip
    assert response.status_code == 200 and "password" in response.context["form"].errors


@pytest.mark.django_db
def test_store_manager_cannot_create_managers_or_the_ceo(client, make_user, store):
    client.force_login(make_user(Role.STORE_MANAGER))
    for role in (Role.CEO, Role.STORE_MANAGER, Role.ACCOUNTANT, Role.WAREHOUSE_MANAGER):
        response = client.post(
            reverse("accounts:person_new"),
            person_data(role=role, username=f"x{role}", stores=[store.pk]),
        )
        assert response.status_code == 200 and "role" in response.context["form"].errors
    assert not User.objects.filter(username__startswith="x").exists()


@pytest.mark.django_db
def test_store_manager_can_only_add_people_to_their_own_store(client, make_user, towson):
    client.force_login(make_user(Role.STORE_MANAGER))
    response = client.post(reverse("accounts:person_new"), person_data(stores=[towson.pk]))
    assert "stores" in response.context["form"].errors


@pytest.mark.django_db
def test_store_people_need_a_store(client, make_user):
    client.force_login(make_user(Role.CEO))
    response = client.post(reverse("accounts:person_new"), person_data())
    assert "stores" in response.context["form"].errors


@pytest.mark.django_db
def test_store_manager_cannot_manage_people_above_them(client, make_user):
    manager = make_user(Role.STORE_MANAGER)
    other_manager = make_user(Role.STORE_MANAGER, username="other")
    client.force_login(manager)
    assert client.get(reverse("accounts:person_edit", args=[other_manager.pk])).status_code == 403
    toggle = reverse("accounts:person_toggle_active", args=[other_manager.pk])
    assert client.post(toggle).status_code == 403


@pytest.mark.django_db
def test_deactivate_and_reactivate(client, make_user):
    designer = make_user(Role.DESIGNER)
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("accounts:person_toggle_active", args=[designer.pk]))
    designer.refresh_from_db()
    assert not designer.is_active
    client.post(reverse("accounts:person_toggle_active", args=[designer.pk]))
    designer.refresh_from_db()
    assert designer.is_active


@pytest.mark.django_db
def test_nobody_can_deactivate_themselves_or_change_their_own_role(client, make_user, store):
    ceo = make_user(Role.CEO)
    client.force_login(ceo)
    assert client.post(reverse("accounts:person_toggle_active", args=[ceo.pk])).status_code == 403
    client.post(
        reverse("accounts:person_edit", args=[ceo.pk]),
        {"first_name": "Dana", "username": ceo.username, "role": Role.CREW},
    )
    ceo.refresh_from_db()
    assert ceo.role == Role.CEO and ceo.is_active


@pytest.mark.django_db
def test_reset_password_forces_a_new_one(client, make_user):
    designer = make_user(Role.DESIGNER)
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("accounts:person_reset_password", args=[designer.pk]),
                {"password": GOOD_PASSWORD})  # fmt: skip
    designer.refresh_from_db()
    assert designer.must_change_password and designer.check_password(GOOD_PASSWORD)
