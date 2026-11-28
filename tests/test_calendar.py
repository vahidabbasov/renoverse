from datetime import datetime, time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.crm.models import Stage
from apps.projects.models import Task
from apps.schedule.calendar import entries_for, week_start
from apps.schedule.models import Appointment


def at(day, hour):
    return datetime.combine(day, time(hour), tzinfo=timezone.get_current_timezone())


@pytest.fixture
def today():
    return timezone.localdate()


@pytest.fixture
def people(make_user):
    return {
        "designer": make_user(Role.DESIGNER, username="des"),
        "coord": make_user(Role.SALES_COORDINATOR, username="coord"),
        "pm": make_user(Role.PROJECT_MANAGER, username="pm"),
        "crew": make_user(Role.CREW, username="crew"),
        "other_crew": make_user(Role.CREW, username="crew2"),
        "accountant": make_user(Role.ACCOUNTANT, username="acct"),
        "ceo": make_user(Role.CEO, username="boss"),
    }


@pytest.mark.django_db
def test_week_view_shows_tasks_appointments_and_follow_ups(client, project, people, today):
    project.project_manager = people["pm"]
    project.save()
    Task.objects.create(project=project, title="Tile install", starts_on=today,
                        ends_on=today + timedelta(days=2), assigned_to=people["crew"])  # fmt: skip
    lead = project.lead
    lead.next_step, lead.next_step_date, lead.stage = "Call about tile", today, Stage.PROPOSAL
    lead.save()
    Appointment.objects.create(kind="walkthrough", title="Walkthrough", store=project.store,
                               project=project, starts_at=at(today, 10), ends_at=at(today, 11),
                               assigned_to=people["pm"])  # fmt: skip
    client.force_login(people["ceo"])
    page = client.get(reverse("schedule:calendar")).content.decode()
    assert "Tile install" in page and "Day 1 of 3" in page
    assert "Walkthrough" in page and "10 AM–11 AM" in page
    assert "Call about tile" in page


@pytest.mark.django_db
def test_crew_sees_only_their_own_tasks(project, people, today):
    Task.objects.create(project=project, title="Mine", starts_on=today, ends_on=today,
                        assigned_to=people["crew"])  # fmt: skip
    Task.objects.create(project=project, title="Theirs", starts_on=today, ends_on=today,
                        assigned_to=people["other_crew"])  # fmt: skip
    titles = [e.title for e in entries_for(people["crew"], today, today)]
    assert titles == ["Mine"]


@pytest.mark.django_db
def test_sales_coordinator_sees_store_appointments_but_no_job_tasks(project, people, today):
    Task.objects.create(project=project, title="Demo day", starts_on=today, ends_on=today)
    Appointment.objects.create(kind="consultation", title="Consult", store=project.store,
                               starts_at=at(today, 9), ends_at=at(today, 10))  # fmt: skip
    titles = [e.title for e in entries_for(people["coord"], today, today)]
    assert titles == ["Consult"]


@pytest.mark.django_db
def test_accountant_has_no_calendar(client, people):
    client.force_login(people["accountant"])
    assert client.get(reverse("schedule:calendar")).status_code == 403


@pytest.mark.django_db
def test_month_view_and_navigation(client, people, today):
    client.force_login(people["ceo"])
    page = client.get(reverse("schedule:calendar") + "?view=month").content.decode()
    assert f"{today:%B %Y}" in page and "cal-month" in page
    assert client.get(reverse("schedule:calendar") + "?date=not-a-date").status_code == 200


@pytest.mark.django_db
def test_booking_a_consultation_moves_the_lead_forward(client, project, people, today):
    lead = project.lead
    lead.stage = Stage.CONTACTED
    lead.save()
    project.delete()
    client.force_login(people["coord"])
    form = client.get(reverse("schedule:new") + f"?lead={lead.pk}").content.decode()
    assert lead.home.street in form  # address filled in
    day = today + timedelta(days=2)
    response = client.post(reverse("schedule:new"), {
        "lead": lead.pk, "kind": "consultation", "day": day.isoformat(), "start": "10:00",
        "duration": "90", "assigned_to": people["designer"].pk, "store": lead.store_id,
        "location": "1 Main",
    })  # fmt: skip
    assert response.status_code == 302
    appointment = Appointment.objects.get()
    assert appointment.title == f"In-home consultation · {lead.customer.name}"
    assert appointment.ends_at - appointment.starts_at == timedelta(minutes=90)
    lead.refresh_from_db()
    assert lead.stage == Stage.CONSULTATION and lead.next_step_date == day
    # The designer now sees it on their own calendar.
    assert [e.title for e in entries_for(people["designer"], day, day, mine_only=True)] == [
        appointment.title
    ]


@pytest.mark.django_db
def test_crew_cannot_book(client, people):
    client.force_login(people["crew"])
    assert client.get(reverse("schedule:new")).status_code == 403


@pytest.mark.django_db
def test_only_the_right_people_can_change_or_cancel(client, store, people, make_user, today):
    appointment = Appointment.objects.create(
        kind="meeting", title="Team meeting", store=store, starts_at=at(today, 8),
        ends_at=at(today, 9), created_by=people["coord"],
    )  # fmt: skip
    url = reverse("schedule:edit", args=[appointment.pk])
    data = {"kind": "meeting", "title": "Moved", "day": today.isoformat(), "start": "09:00",
            "duration": "60", "store": store.pk}  # fmt: skip
    client.force_login(people["designer"])  # own scope, not involved: can't even see it
    assert client.get(url).status_code == 404
    client.force_login(people["coord"])
    assert client.post(url, data).status_code == 302
    appointment.refresh_from_db()
    assert appointment.title == "Moved"
    client.post(reverse("schedule:cancel", args=[appointment.pk]))
    assert not Appointment.objects.exists()


@pytest.mark.django_db
def test_home_shows_today_on_the_calendar(client, store, people, today):
    Appointment.objects.create(kind="consultation", title="Morning consult", store=store,
                               starts_at=at(today, 9), ends_at=at(today, 10),
                               assigned_to=people["designer"])  # fmt: skip
    client.force_login(people["designer"])
    page = client.get(reverse("core:home")).content.decode()
    assert "Today on the calendar" in page and "Morning consult" in page


@pytest.mark.django_db
def test_menu_links_to_the_calendar(client, people):
    client.force_login(people["pm"])
    assert reverse("schedule:calendar") in client.get(reverse("core:home")).content.decode()


def test_week_starts_on_monday():
    from datetime import date

    assert week_start(date(2026, 11, 28)) == date(2026, 11, 23)  # Saturday -> Monday


@pytest.mark.django_db
def test_follow_up_is_hidden_when_it_is_already_booked(project, people, today):
    lead = project.lead
    project.delete()
    lead.stage, lead.next_step, lead.next_step_date = Stage.CONSULTATION, "Consult", today
    lead.save()
    Appointment.objects.create(
        kind="consultation", title="Consult booked", store=lead.store, lead=lead,
        starts_at=at(today, 9), ends_at=at(today, 10),
    )  # fmt: skip
    titles = [e.title for e in entries_for(people["ceo"], today, today)]
    assert titles == ["Consult booked"]
