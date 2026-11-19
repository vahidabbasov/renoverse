import pytest

from apps.accounts.models import Role, Store, User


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
