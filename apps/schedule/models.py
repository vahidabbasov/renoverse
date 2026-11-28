"""Appointments: the bookings that aren't job tasks.

Consultations, showroom visits and measure-ups with customers (usually tied to a lead),
plus walkthroughs and meetings on a job. Job tasks (work, inspections, deliveries) live
on the project; the calendar shows both side by side.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts.permissions import Area, Scope, scope_for


class AppointmentQuerySet(models.QuerySet):
    def visible_to(self, user):
        scope = scope_for(user, Area.SCHEDULE)
        if scope is None:
            return self.none()
        if scope == Scope.ALL:
            return self
        mine = (
            Q(assigned_to=user)
            | Q(created_by=user)
            | Q(lead__designer=user)
            | Q(project__project_manager=user)
        )
        if scope == Scope.STORE:
            return self.filter(Q(store__in=user.stores.all()) | mine).distinct()
        return self.filter(mine)


class Appointment(models.Model):
    class Kind(models.TextChoices):
        CONSULTATION = "consultation", "In-home consultation"
        SHOWROOM = "showroom", "Showroom visit"
        MEASURE = "measure", "Measure-up"
        WALKTHROUGH = "walkthrough", "Walkthrough"
        MEETING = "meeting", "Meeting"
        OTHER = "other", "Other"

    kind = models.CharField(max_length=14, choices=Kind.choices, default=Kind.CONSULTATION)
    title = models.CharField(max_length=160)
    store = models.ForeignKey("accounts.Store", on_delete=models.PROTECT, related_name="+")
    lead = models.ForeignKey(
        "crm.Lead", null=True, blank=True, on_delete=models.CASCADE, related_name="appointments"
    )
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, on_delete=models.CASCADE,
        related_name="appointments",
    )  # fmt: skip
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="appointments",
    )  # fmt: skip
    location = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppointmentQuerySet.as_manager()

    class Meta:
        ordering = ["starts_at"]

    def __str__(self) -> str:
        return f"{self.title} · {timezone.localtime(self.starts_at):%b %-d %-I:%M %p}"

    def clean(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "It has to end after it starts."})

    @property
    def customer(self):
        if self.lead_id:
            return self.lead.customer
        if self.project_id:
            return self.project.customer
        return None
