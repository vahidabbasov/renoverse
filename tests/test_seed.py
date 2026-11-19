import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings

from apps.accounts.models import Role, Store, User


@pytest.mark.django_db
def test_seed_refuses_when_debug_is_off(monkeypatch):
    monkeypatch.setenv("SEED_PASSWORD", "demo-pass-123")
    with pytest.raises(CommandError):
        call_command("seed")


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_seed_requires_a_password(monkeypatch):
    monkeypatch.delenv("SEED_PASSWORD", raising=False)
    with pytest.raises(CommandError):
        call_command("seed")


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_seed_creates_one_person_per_role_and_is_repeatable(monkeypatch):
    monkeypatch.setenv("SEED_PASSWORD", "demo-pass-123")
    call_command("seed")
    call_command("seed")  # running twice must not duplicate anything
    assert Store.objects.count() == 2
    assert set(User.objects.values_list("role", flat=True)) == set(Role.values)
    assert User.objects.filter(username="sam").count() == 1
    assert User.objects.get(username="sam").check_password("demo-pass-123")
    assert User.objects.get(username="dana").is_superuser
