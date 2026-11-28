from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.crm.models import Customer, Lead, Property, Source, Stage
from apps.estimates.models import Estimate, EstimateLine, EstimateRoom, Kind, PriceItem, Trade, Unit
from apps.projects.models import Photo, Project, PunchItem, Task, Update
from apps.projects.models import Stage as ProjectStage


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


# ---------- Creating projects ----------


@pytest.mark.django_db
def test_signing_creates_the_project_with_scope_from_the_estimate(
    client, signed_estimate, make_user
):
    client.force_login(make_user(Role.STORE_MANAGER))
    response = client.post(reverse("estimates:sign", args=[signed_estimate.pk]),
                           {"signed_name": "Ellen Carter"})  # fmt: skip
    project = Project.objects.get()
    assert response["Location"] == reverse("projects:detail", args=[project.pk])
    assert project.scope_lines.count() == 3
    assert project.contract_value == signed_estimate.totals().total
    assert project.stage == ProjectStage.PRE_CON


@pytest.mark.django_db
def test_create_from_estimate_is_not_duplicated(client, project, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("projects:from_estimate", args=[project.estimate.pk]))
    assert Project.objects.count() == 1


# ---------- Who sees what ----------


@pytest.mark.django_db
def test_visibility_by_role(project, make_user):
    pm = make_user(Role.PROJECT_MANAGER)
    other_pm = make_user(Role.PROJECT_MANAGER, username="other")
    crew = make_user(Role.CREW)
    project.project_manager = pm
    project.save()
    assert list(Project.objects.visible_to(pm)) == [project]
    assert not Project.objects.visible_to(other_pm).exists()
    assert not Project.objects.visible_to(crew).exists()
    project.scope_lines.filter(trade=Trade.ELECTRICAL).update(assigned_to=crew)
    assert list(Project.objects.visible_to(crew)) == [project]
    assert not Project.objects.visible_to(make_user(Role.SALES_COORDINATOR)).exists()


@pytest.mark.django_db
def test_crew_never_sees_the_contract_value(client, project, make_user):
    crew = make_user(Role.CREW)
    project.scope_lines.update(assigned_to=crew)
    client.force_login(crew)
    page = client.get(reverse("projects:detail", args=[project.pk])).content
    assert b"Contract" not in page


@pytest.mark.django_db
def test_project_outside_scope_is_404(client, project, make_user):
    client.force_login(make_user(Role.PROJECT_MANAGER))
    assert client.get(reverse("projects:detail", args=[project.pk])).status_code == 404


# ---------- Scope ----------


@pytest.mark.django_db
def test_assigned_crew_checks_off_their_lines_but_not_others(client, project, make_user):
    crew = make_user(Role.CREW)
    project.scope_lines.filter(trade=Trade.ELECTRICAL).update(assigned_to=crew)
    mine = project.scope_lines.filter(trade=Trade.ELECTRICAL).first()
    not_mine = project.scope_lines.get(trade=Trade.DEMO)
    client.force_login(crew)
    client.post(reverse("projects:scope_toggle", args=[project.pk, mine.pk]), {"done": "1"})
    mine.refresh_from_db()
    assert mine.done and mine.done_by == crew
    response = client.post(reverse("projects:scope_toggle", args=[project.pk, not_mine.pk]),
                           {"done": "1"})  # fmt: skip
    assert response.status_code == 403
    assert project.progress() == 33


@pytest.mark.django_db
def test_manager_assigns_a_whole_trade_to_a_crew(client, project, make_user):
    crew = make_user(Role.CREW)
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("projects:scope_assign", args=[project.pk]),
                {"trade": Trade.ELECTRICAL, "crew": crew.pk})  # fmt: skip
    assert project.scope_lines.filter(assigned_to=crew).count() == 2


# ---------- Schedule and health ----------


@pytest.mark.django_db
def test_add_task_and_rejects_end_before_start(client, project, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    today = timezone.localdate()
    client.post(reverse("projects:task_add", args=[project.pk]), {
        "title": "Rough-in inspection", "kind": Task.Kind.INSPECTION,
        "starts_on": today.isoformat(), "ends_on": (today - timedelta(days=2)).isoformat(),
    })  # fmt: skip
    assert not project.tasks.exists()
    client.post(reverse("projects:task_add", args=[project.pk]),
                {"title": "Rough-in inspection", "starts_on": today.isoformat()})  # fmt: skip
    task = project.tasks.get()
    assert task.ends_on == today


@pytest.mark.django_db
def test_health_follows_overdue_tasks(project):
    today = timezone.localdate()
    assert project.health(today) == ("On track", "ok")
    Task.objects.create(project=project, title="Late", starts_on=today - timedelta(days=3),
                        ends_on=today - timedelta(days=1))  # fmt: skip
    assert project.health(today) == ("At risk", "warn")
    Task.objects.create(project=project, title="Late 2", starts_on=today - timedelta(days=3),
                        ends_on=today - timedelta(days=2))  # fmt: skip
    assert project.health(today) == ("Behind", "danger")


@pytest.mark.django_db
def test_assignee_can_update_their_task_status(client, project, make_user):
    crew = make_user(Role.CREW)
    today = timezone.localdate()
    task = Task.objects.create(project=project, title="Lights", starts_on=today, ends_on=today,
                               assigned_to=crew)  # fmt: skip
    client.force_login(crew)
    client.post(reverse("projects:task_status", args=[project.pk, task.pk]), {"status": "done"})
    task.refresh_from_db()
    assert task.status == Task.Status.DONE


# ---------- Stage, log, photos, punch ----------


@pytest.mark.django_db
def test_stage_change_is_logged(client, project, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("projects:update", args=[project.pk]), {"stage": ProjectStage.DEMO})
    project.refresh_from_db()
    assert project.stage == ProjectStage.DEMO
    assert project.updates.filter(kind=Update.Kind.STAGE, body__contains="Demo").exists()


@pytest.mark.django_db
def test_crew_writes_daily_log_and_uploads_photos(client, project, make_user, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    crew = make_user(Role.CREW)
    project.scope_lines.update(assigned_to=crew)
    client.force_login(crew)
    client.post(reverse("projects:log_add", args=[project.pk]), {"body": "Ran the GFCI line."})
    assert project.updates.filter(author=crew, kind=Update.Kind.LOG).exists()
    photo = SimpleUploadedFile("wiring.jpg", b"\xff\xd8\xff fake jpeg", content_type="image/jpeg")
    client.post(reverse("projects:photo_add", args=[project.pk]),
                {"images": [photo], "folder": "during", "caption": "Wiring"})  # fmt: skip
    saved = Photo.objects.get()
    assert saved.uploaded_by == crew and saved.folder == "during"


@pytest.mark.django_db
def test_non_photo_files_are_rejected(client, project, make_user, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    client.force_login(make_user(Role.STORE_MANAGER))
    bad = SimpleUploadedFile("invoice.exe", b"MZ", content_type="application/octet-stream")
    client.post(reverse("projects:photo_add", args=[project.pk]), {"images": [bad]})
    assert not Photo.objects.exists()


@pytest.mark.django_db
def test_people_not_on_the_job_cannot_write_to_it(client, project, make_user):
    client.force_login(make_user(Role.ACCOUNTANT))
    assert client.get(reverse("projects:detail", args=[project.pk])).status_code == 200
    assert client.post(reverse("projects:log_add", args=[project.pk]),
                       {"body": "x"}).status_code == 403  # fmt: skip


@pytest.mark.django_db
def test_punch_list(client, project, make_user):
    client.force_login(make_user(Role.STORE_MANAGER))
    client.post(reverse("projects:punch_add", args=[project.pk]), {"description": "Touch up paint"})
    item = PunchItem.objects.get()
    assert project.open_punch_count() == 1
    client.post(reverse("projects:punch_toggle", args=[project.pk, item.pk]), {"done": "1"})
    assert project.open_punch_count() == 0


@pytest.mark.django_db
def test_my_day_shows_pm_jobs_and_overdue_focus(client, project, make_user):
    pm = make_user(Role.PROJECT_MANAGER)
    project.project_manager = pm
    project.save()
    today = timezone.localdate()
    Task.objects.create(project=project, title="Order quartz", starts_on=today - timedelta(days=2),
                        ends_on=today - timedelta(days=1), assigned_to=pm)  # fmt: skip
    client.force_login(pm)
    page = client.get(reverse("core:home"))
    assert page.context["jobs"][0]["project"] == project
    assert "Order quartz" in page.context["focus"]["title"]
    assert page.context["panel_items"][0]["ring"]


@pytest.mark.django_db
@pytest.mark.parametrize("tab", ["summary", "scope", "schedule", "photos", "log", "punch"])
def test_every_tab_opens_for_managers_and_crew(client, project, make_user, tab):
    crew = make_user(Role.CREW)
    make_user(Role.WAREHOUSE_MANAGER)
    project.scope_lines.update(assigned_to=crew)
    for person in (make_user(Role.STORE_MANAGER, username="sm2"), crew):
        client.force_login(person)
        url = reverse("projects:detail", args=[project.pk]) + f"?tab={tab}"
        assert client.get(url).status_code == 200, (person.role, tab)


@pytest.mark.django_db
def test_crew_sees_only_their_own_scope_lines(client, project, make_user):
    crew = make_user(Role.CREW)
    project.scope_lines.filter(trade=Trade.ELECTRICAL).update(assigned_to=crew)
    client.force_login(crew)
    page = client.get(reverse("projects:detail", args=[project.pk]) + "?tab=scope")
    assert page.context["lines_total"] == 2
    assert [t["key"] for t in page.context["trades"]] == [Trade.ELECTRICAL]
