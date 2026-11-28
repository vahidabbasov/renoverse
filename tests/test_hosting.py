import pytest
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse

from apps.accounts.models import Role, Store, User


@pytest.mark.django_db
def test_healthz_answers_without_signing_in(client):
    response = client.get("/healthz")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=True, SECURE_REDIRECT_EXEMPT=[r"^healthz$"])
def test_https_redirect_skips_the_health_check(client):
    assert client.get("/healthz").status_code == 200
    assert client.get(reverse("accounts:login")).status_code == 301


@pytest.mark.django_db
def test_real_visitor_address_comes_from_render(client):
    from apps.core.middleware import RealVisitorAddressMiddleware

    seen = {}

    def view(request):
        seen["ip"] = request.META["REMOTE_ADDR"]

    from django.test import RequestFactory

    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="203.0.113.7, 10.0.0.1")
    RealVisitorAddressMiddleware(view)(request)
    assert seen["ip"] == "203.0.113.7"


@pytest.mark.django_db
def test_bootstrap_creates_store_and_ceo_once(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "owner")
    monkeypatch.setenv("ADMIN_EMAIL", "owner@example.test")
    monkeypatch.setenv("ADMIN_PASSWORD", "Birch-Valley-3312")
    monkeypatch.setenv("FIRST_STORE_NAME", "Columbia showroom")
    call_command("bootstrap")
    call_command("bootstrap")  # safe to run on every restart
    owner = User.objects.get(username="owner")
    assert owner.role == Role.CEO and owner.is_superuser and owner.must_change_password
    assert User.objects.count() == 1
    assert list(Store.objects.values_list("name", flat=True)) == ["Columbia showroom"]


@pytest.mark.django_db
def test_bootstrap_without_details_creates_no_account(monkeypatch):
    monkeypatch.delenv("ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    call_command("bootstrap")
    assert not User.objects.exists() and Store.objects.count() == 1


@pytest.mark.django_db
def test_photo_uploads_show_coming_soon_without_storage(client, make_user, settings):
    settings.PHOTO_UPLOADS_ENABLED = False
    store = Store.objects.create(name="S", city="C")
    manager = make_user(Role.CEO)
    from apps.crm.models import Customer, Lead, Property, Source
    from apps.estimates.models import Estimate
    from apps.projects.models import Project

    customer = Customer.objects.create(first_name="A", phone="410-555-0100", store=store,
                                       source=Source.GOOGLE)  # fmt: skip
    home = Property.objects.create(customer=customer, street="1 Main", city="C", zip_code="1")
    lead = Lead.objects.create(customer=customer, home=home, store=store, project_types=["bath"])
    estimate = Estimate.objects.create(lead=lead, title="Bath", created_by=manager,
                                       status=Estimate.Status.SIGNED)  # fmt: skip
    project = Project.create_from_estimate(estimate, manager)
    client.force_login(manager)
    page = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=photos")
    assert b"Photo uploads are coming soon" in page.content
    response = client.post(reverse("projects:photo_add", args=[project.pk]), {"folder": "during"})
    assert response.status_code == 302
    assert not project.photos.exists()
