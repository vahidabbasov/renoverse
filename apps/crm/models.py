"""Customers, their properties, and leads moving through the sales pipeline."""

from __future__ import annotations

import re
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Store
from apps.accounts.permissions import Area, Scope, scope_for

#: An open lead with no contact for this many days needs a follow-up.
STALE_AFTER_DAYS = 5


class Source(models.TextChoices):
    REFERRAL = "referral", "Referral"
    REPEAT = "repeat", "Repeat customer"
    WEBSITE = "website", "Website"
    GOOGLE = "google", "Google"
    HOUZZ = "houzz", "Houzz"
    ANGI = "angi", "Angi"
    SOCIAL = "social", "Social media"
    WALK_IN = "walk_in", "Showroom walk-in"
    YARD_SIGN = "yard_sign", "Yard sign / van"
    OTHER = "other", "Other"


class ProjectType(models.TextChoices):
    KITCHEN = "kitchen", "Kitchen"
    BATH = "bath", "Bathroom"
    BASEMENT = "basement", "Basement"
    ADDITION = "addition", "Addition"
    WHOLE_HOME = "whole_home", "Whole home"
    FLOORING = "flooring", "Flooring"
    LAUNDRY = "laundry", "Laundry / mudroom"
    EXTERIOR = "exterior", "Exterior"
    OTHER = "other", "Other"


class Stage(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    CONSULTATION = "consultation", "Consultation booked"
    SHOWROOM = "showroom", "Showroom visit"
    DESIGNING = "designing", "Designing"
    PROPOSAL = "proposal", "Proposal sent"
    WON = "won", "Won"
    LOST = "lost", "Lost"


OPEN_STAGES = [s for s in Stage if s not in (Stage.WON, Stage.LOST)]
BOARD_STAGES = [*OPEN_STAGES, Stage.WON]


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    return digits[-10:] if len(digits) >= 10 else digits


class Customer(models.Model):
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=30)
    phone_digits = models.CharField(max_length=15, db_index=True, editable=False)
    email = models.EmailField(blank=True)
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="customers")
    source = models.CharField(max_length=20, choices=Source.choices)
    referred_by = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["first_name", "last_name"]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.phone_digits = normalize_phone(self.phone)
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class Property(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="properties")
    street = models.CharField(max_length=160)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2, default="MD")
    zip_code = models.CharField("ZIP", max_length=10)

    class Meta:
        verbose_name_plural = "properties"

    def __str__(self) -> str:
        return f"{self.street}, {self.city}"


class LeadQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Only the leads this user's role and scope allow them to see."""
        scope = scope_for(user, Area.LEADS)
        if scope is None:
            return self.none()
        if scope == Scope.ALL:
            return self
        if scope == Scope.STORE:
            return self.filter(store__in=user.stores.all())
        return self.filter(Q(designer=user) | Q(created_by=user))

    def open(self):
        return self.exclude(stage__in=[Stage.WON, Stage.LOST])

    def needing_follow_up(self, today=None):
        today = today or timezone.localdate()
        cutoff = timezone.now() - timedelta(days=STALE_AFTER_DAYS)
        return self.open().filter(
            Q(next_step_date__lt=today) | Q(last_contact_at__lt=cutoff) | Q(last_contact_at=None)
        )


class Lead(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="leads")
    home = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="leads")
    store = models.ForeignKey(Store, on_delete=models.PROTECT, related_name="leads")
    designer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="designed_leads",
    )
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.NEW)
    project_types = models.JSONField(default=list)
    estimated_value = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    next_step = models.CharField(max_length=160, blank=True)
    next_step_date = models.DateField(null=True, blank=True)
    lost_reason = models.CharField(max_length=200, blank=True)
    last_contact_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    stage_changed_at = models.DateTimeField(default=timezone.now)

    objects = LeadQuerySet.as_manager()

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.customer.name} — {self.project_types_display}"

    @property
    def project_types_display(self) -> str:
        labels = dict(ProjectType.choices)
        return ", ".join(labels.get(t, t) for t in self.project_types) or "Project"

    @property
    def project_type_labels(self) -> list[str]:
        labels = dict(ProjectType.choices)
        return [labels.get(t, t) for t in self.project_types]

    @property
    def is_open(self) -> bool:
        return self.stage not in (Stage.WON, Stage.LOST)

    def follow_up_reason(self, today=None) -> str:
        """Why this lead needs attention, in plain words, or '' if it doesn't."""
        if not self.is_open:
            return ""
        today = today or timezone.localdate()
        if self.next_step_date and self.next_step_date < today:
            days = (today - self.next_step_date).days
            return f"Next step overdue {days} day{'s' if days != 1 else ''}"
        if self.last_contact_at is None:
            return "Not contacted yet"
        days = (timezone.now() - self.last_contact_at).days
        if days >= STALE_AFTER_DAYS:
            return f"No contact {days} days"
        return ""

    def move_to(self, stage: str, user, note: str = "") -> Activity | None:
        if stage == self.stage:
            return None
        old = self.get_stage_display()
        self.stage = stage
        self.stage_changed_at = timezone.now()
        self.save()
        body = f"Moved from {old} to {self.get_stage_display()}"
        if note:
            body += f". {note}"
        return Activity.objects.create(lead=self, author=user, kind=Activity.Kind.STAGE, body=body)


class Activity(models.Model):
    class Kind(models.TextChoices):
        NOTE = "note", "Note"
        CALL = "call", "Call"
        EMAIL = "email", "Email"
        TEXT = "text", "Text message"
        VISIT = "visit", "Visit"
        STAGE = "stage", "Stage change"

    CONTACT_KINDS = {Kind.CALL, Kind.EMAIL, Kind.TEXT, Kind.VISIT}

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activities")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.NOTE)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "activities"

    def __str__(self) -> str:
        return f"{self.get_kind_display()} on {self.lead}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.kind in self.CONTACT_KINDS:
            Lead.objects.filter(pk=self.lead_id).update(last_contact_at=self.created_at)
