import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.projects.messages import unread_by_project, unread_total
from apps.projects.models import Message


@pytest.fixture
def crew_job(project, make_user):
    pm = make_user(Role.PROJECT_MANAGER, username="sam")
    pm.first_name = "Sam"
    pm.save()
    crew = make_user(Role.CREW, username="brightline", company="Brightline Electric")
    crew.first_name = ""
    crew.save()
    project.project_manager = pm
    project.save()
    project.scope_lines.update(assigned_to=crew)
    return {"project": project, "pm": pm, "crew": crew}


def tab(project):
    return reverse("projects:detail", args=[project.pk]) + "?tab=messages"


@pytest.mark.django_db
def test_post_with_mention_then_unread_then_read(client, crew_job):
    project, pm, crew = crew_job["project"], crew_job["pm"], crew_job["crew"]
    client.force_login(pm)
    client.post(reverse("projects:message_add", args=[project.pk]),
                {"body": "@brightline can you start the GFCI line? @nobody @sam"})  # fmt: skip
    message = Message.objects.get()
    assert list(message.mentions.all()) == [crew]  # unknown and self mentions ignored
    assert unread_total(pm) == 0  # your own messages are never unread

    client.force_login(crew)
    assert unread_by_project(crew) == {project.pk: {"count": 1, "mentions": 1}}
    home = client.get(reverse("core:home")).content.decode()
    assert "New messages" in home and "You're tagged" in home and 'class="nav__badge"' in home
    page = client.get(tab(project)).content.decode()
    assert "can you start the GFCI line?" in page and 'class="mention"' in page
    assert unread_total(crew) == 0


@pytest.mark.django_db
def test_mention_by_first_name_or_company(crew_job):
    from apps.projects.messages import find_mentions, people_on

    people = people_on(crew_job["project"])
    found = find_mentions("Thanks @Sam, and @BrightlineElectric too.", people)
    assert found == [crew_job["pm"], crew_job["crew"]]


@pytest.mark.django_db
def test_messages_are_escaped(client, crew_job):
    project = crew_job["project"]
    client.force_login(crew_job["pm"])
    client.post(reverse("projects:message_add", args=[project.pk]),
                {"body": "<script>alert(1)</script>"})  # fmt: skip
    page = client.get(tab(project)).content.decode()
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


@pytest.mark.django_db
def test_accounting_and_outside_crews_cannot_read(client, crew_job, make_user):
    project = crew_job["project"]
    Message.objects.create(project=project, author=crew_job["pm"], body="Hello team")
    client.force_login(make_user(Role.ACCOUNTANT, username="acct"))
    page = client.get(tab(project)).content.decode()
    assert "Hello team" not in page and "?tab=messages" not in page
    post = client.post(reverse("projects:message_add", args=[project.pk]), {"body": "hi"})
    assert post.status_code == 403
    client.force_login(make_user(Role.CREW, username="other-crew"))
    assert client.get(tab(project)).status_code == 404


@pytest.mark.django_db
def test_feed_returns_only_newer_messages(client, crew_job):
    project = crew_job["project"]
    first = Message.objects.create(project=project, author=crew_job["pm"], body="First one")
    Message.objects.create(project=project, author=crew_job["pm"], body="Second one")
    client.force_login(crew_job["crew"])
    feed = client.get(reverse("projects:message_feed", args=[project.pk]) + f"?after={first.pk}")
    html = feed.content.decode()
    assert "Second one" in html and "First one" not in html
    assert unread_total(crew_job["crew"]) == 0


@pytest.mark.django_db
def test_empty_message_is_refused(client, crew_job):
    client.force_login(crew_job["pm"])
    client.post(reverse("projects:message_add", args=[crew_job["project"].pk]), {"body": "  "})
    assert not Message.objects.exists()


@pytest.mark.django_db
def test_project_list_shows_unread(client, crew_job):
    Message.objects.create(project=crew_job["project"], author=crew_job["pm"], body="New!")
    client.force_login(crew_job["crew"])
    assert "1 new" in client.get(reverse("projects:list")).content.decode()
