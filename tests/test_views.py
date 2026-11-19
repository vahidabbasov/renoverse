import pytest
from django.test import override_settings
from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.permissions import can
from apps.core.navigation import MODULES


@pytest.mark.django_db
def test_home_requires_sign_in(client):
    response = client.get(reverse("core:home"))
    assert response.status_code == 302
    assert reverse("accounts:login") in response["Location"]


@pytest.mark.django_db
def test_login_page_renders(client):
    response = client.get(reverse("accounts:login"))
    assert response.status_code == 200
    assert b"Every room. One team." in response.content


@pytest.mark.django_db
def test_sign_in_with_good_and_bad_passwords(client, make_user):
    make_user(Role.DESIGNER, username="jamie")
    bad = client.post(reverse("accounts:login"), {"username": "jamie", "password": "nope"})
    assert bad.status_code == 200
    assert b"don&#x27;t match" in bad.content or b"don't match" in bad.content
    good = client.post(
        reverse("accounts:login"), {"username": "jamie", "password": "test-pass-123"}
    )
    assert good.status_code == 302
    assert good["Location"] == reverse("core:home")


@pytest.mark.django_db
def test_logout_is_post_only_and_signs_out(client, make_user):
    client.force_login(make_user(Role.CEO))
    response = client.post(reverse("accounts:logout"))
    assert response.status_code == 302
    assert client.get(reverse("core:home")).status_code == 302


@pytest.mark.django_db
@pytest.mark.parametrize("role", Role.values)
def test_home_and_menu_match_each_role(client, make_user, role):
    user = make_user(role)
    client.force_login(user)
    response = client.get(reverse("core:home"))
    assert response.status_code == 200
    assert user.role_label.encode() in response.content
    menu = {item.label for item in response.context["nav_items"]}
    for module in MODULES:
        assert (module.title in menu) == can(user, module.area), (role, module.slug)


@pytest.mark.django_db
def test_section_pages_respect_permissions(client, make_user):
    client.force_login(make_user(Role.WAREHOUSE_MANAGER))
    assert client.get(reverse("core:module", args=["orders"])).status_code == 200
    response = client.get(reverse("core:module", args=["leads"]))
    assert response.status_code == 403
    assert b"isn&#x27;t part of your role" in response.content or b"isn't part" in response.content


@pytest.mark.django_db
def test_unknown_section_is_404(client, make_user):
    client.force_login(make_user(Role.CEO))
    assert client.get(reverse("core:module", args=["nope"])).status_code == 404


@pytest.mark.django_db
def test_dev_tools_are_hidden_when_debug_is_off(client, make_user):
    target = make_user(Role.CEO)
    assert client.get(reverse("accounts:dev_login_as")).status_code == 404
    assert client.post(reverse("accounts:dev_login_as"), {"user_id": target.pk}).status_code == 404
    assert client.get(reverse("core:design")).status_code == 404


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_dev_login_as_signs_in_as_the_chosen_person(client, make_user):
    target = make_user(Role.PROJECT_MANAGER, username="sam")
    listing = client.get(reverse("accounts:dev_login_as"))
    assert listing.status_code == 200
    response = client.post(reverse("accounts:dev_login_as"), {"user_id": target.pk})
    assert response.status_code == 302
    home = client.get(reverse("core:home"))
    assert home.context["user"] == target
