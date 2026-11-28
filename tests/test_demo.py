from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.crm.models import Customer, Lead
from apps.estimates.models import Estimate
from apps.projects.models import Project

PASSWORD = "public-demo"


@pytest.fixture
def demo_on(settings):
    settings.DEMO_MODE = True
    settings.DEMO_PASSWORD = PASSWORD
    return settings


@pytest.mark.django_db
def test_demo_reset_does_nothing_when_off(settings):
    settings.DEMO_MODE = False
    call_command("demo_reset")
    assert not User.objects.exists()


@pytest.mark.django_db
def test_demo_reset_builds_logins_and_sample_data(demo_on, make_user):
    owner = make_user(Role.CEO, username="owner", is_superuser=True, is_staff=True)
    call_command("demo_reset")
    demo = User.objects.filter(is_demo=True)
    assert demo.count() == 9
    assert not demo.filter(is_staff=True).exists() and not demo.filter(is_superuser=True).exists()
    assert not demo.filter(must_change_password=True).exists()
    assert User.objects.get(username="dana").check_password(PASSWORD)
    assert Lead.objects.exists() and Estimate.objects.exists() and Project.objects.exists()
    owner.refresh_from_db()
    assert owner.is_superuser and not owner.is_demo  # the real owner is never touched


@pytest.mark.django_db
def test_demo_reset_wipes_changes_and_is_repeatable(demo_on):
    call_command("demo_reset")
    leads = Lead.objects.count()
    Customer.objects.filter(first_name="Ellen").update(first_name="Changed by a visitor")
    call_command("demo_reset")
    assert Lead.objects.count() == leads
    assert not Customer.objects.filter(first_name="Changed by a visitor").exists()


@pytest.mark.django_db
def test_if_stale_only_rebuilds_old_data(demo_on):
    call_command("demo_reset")
    first_id = User.objects.get(username="dana").pk
    call_command("demo_reset", if_stale=True)
    assert User.objects.get(username="dana").pk == first_id
    User.objects.filter(is_demo=True).update(date_joined=timezone.now() - timedelta(days=2))
    call_command("demo_reset", if_stale=True)
    assert User.objects.get(username="dana").pk != first_id


@pytest.mark.django_db
def test_demo_reset_never_takes_over_a_real_account(demo_on, make_user):
    real = make_user(Role.CEO, username="dana")
    call_command("demo_reset")
    real.refresh_from_db()
    assert not real.is_demo and real.check_password("test-pass-123")


@pytest.mark.django_db
def test_sign_in_page_lists_demo_logins(client, demo_on):
    call_command("demo_reset")
    page = client.get(reverse("accounts:login")).content.decode()
    assert "Trying the demo?" in page and PASSWORD in page
    assert 'data-username="sam"' in page and 'data-username="brightline"' in page


@pytest.mark.django_db
def test_sign_in_page_hides_demo_when_off(client, settings):
    settings.DEMO_MODE = False
    assert b"Trying the demo?" not in client.get(reverse("accounts:login")).content


@pytest.mark.django_db
def test_demo_login_signs_in_and_is_locked_down(client, demo_on, make_user):
    owner = make_user(Role.CEO, username="owner", is_superuser=True, is_staff=True)
    call_command("demo_reset")
    response = client.post(reverse("accounts:login"), {"username": "dana", "password": PASSWORD})
    assert response.status_code == 302
    assert client.get(reverse("core:home")).status_code == 200
    # No admin area, no password change, no team changes, can't see the real owner.
    assert client.get("/admin/").status_code == 302
    assert client.get(reverse("accounts:password_change")).status_code == 302
    team = client.get(reverse("accounts:team")).content.decode()
    assert "owner" not in team
    assert client.get(reverse("accounts:person_edit", args=[owner.pk])).status_code == 404
    sam = User.objects.get(username="sam")
    client.post(reverse("accounts:person_reset_password", args=[sam.pk]), {"password": "x"})
    client.post(reverse("accounts:person_toggle_active", args=[sam.pk]))
    sam.refresh_from_db()
    assert sam.is_active and sam.check_password(PASSWORD)
    client.post(reverse("accounts:person_new"), {"username": "intruder"})
    assert not User.objects.filter(username="intruder").exists()


@pytest.mark.django_db
def test_every_demo_role_can_open_its_pages(client, demo_on):
    call_command("demo_reset")
    for username in ["dana", "nora", "maya", "jamie", "sam", "jordan", "priya", "brightline"]:
        client.force_login(User.objects.get(username=username))
        assert client.get(reverse("core:home")).status_code == 200, username
        for project in Project.objects.all():
            for tab in ["summary", "scope", "schedule", "photos", "log", "punch"]:
                url = reverse("projects:detail", args=[project.pk]) + f"?tab={tab}"
                assert client.get(url).status_code in {200, 403, 404}, (username, tab)


@pytest.mark.django_db
def test_if_stale_rebuilds_when_sample_data_is_missing(demo_on):
    from apps.projects.models import ChangeOrder

    call_command("demo_reset")
    first_id = User.objects.get(username="dana").pk
    ChangeOrder.objects.all().delete()
    call_command("demo_reset", if_stale=True)
    assert User.objects.get(username="dana").pk != first_id
    assert ChangeOrder.objects.count() == 3
