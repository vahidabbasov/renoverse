"""Projects: what happens after the customer signs.

A project is created from a signed estimate. The estimate's lines become the scope of
work, which crews check off on site. Tasks make up the schedule; photos, a daily log
and a punch list record the job as it happens.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.permissions import Area, Scope, scope_for
from apps.crm.models import Lead
from apps.estimates.models import Estimate, Trade, Unit

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}
MAX_PHOTO_BYTES = 15 * 1024 * 1024


class Stage(models.TextChoices):
    PRE_CON = "pre_con", "Pre-con"
    PERMITS = "permits", "Permits"
    DEMO = "demo", "Demo"
    ROUGH_IN = "rough_in", "Rough-in"
    INSPECTION = "inspection", "Inspection"
    CLOSE_UP = "close_up", "Close-up"
    FINISHES = "finishes", "Finishes"
    PUNCH_LIST = "punch_list", "Punch list"
    WALKTHROUGH = "walkthrough", "Final walkthrough"
    COMPLETE = "complete", "Complete"


STAGE_ORDER = list(Stage)


class ProjectQuerySet(models.QuerySet):
    def visible_to(self, user):
        scope = scope_for(user, Area.PROJECTS)
        if scope is None:
            return self.none()
        if scope == Scope.ALL:
            return self
        if scope == Scope.STORE:
            return self.filter(store__in=user.stores.all())
        return self.filter(
            Q(project_manager=user) | Q(designer=user)
            | Q(scope_lines__assigned_to=user) | Q(tasks__assigned_to=user)
        ).distinct()  # fmt: skip

    def active(self):
        return self.exclude(stage=Stage.COMPLETE)


class Project(models.Model):
    lead = models.OneToOneField(Lead, on_delete=models.PROTECT, related_name="project")
    estimate = models.ForeignKey(Estimate, on_delete=models.PROTECT, related_name="projects")
    store = models.ForeignKey("accounts.Store", on_delete=models.PROTECT, related_name="projects")
    name = models.CharField(max_length=120)
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.PRE_CON)
    project_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="managed_projects",
    )  # fmt: skip
    designer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="designed_projects",
    )  # fmt: skip
    contract_value = models.DecimalField(max_digits=12, decimal_places=2)
    start_date = models.DateField(null=True, blank=True)
    target_end_date = models.DateField(null=True, blank=True)
    access_notes = models.CharField(
        max_length=300, blank=True, help_text="Gate codes, parking, pets — shown to crews."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    stage_changed_at = models.DateTimeField(default=timezone.now)

    objects = ProjectQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.name

    @property
    def customer(self):
        return self.lead.customer

    @property
    def home(self):
        return self.lead.home

    @property
    def stage_index(self) -> int:
        return STAGE_ORDER.index(Stage(self.stage))

    @property
    def is_complete(self) -> bool:
        return self.stage == Stage.COMPLETE

    def progress(self) -> int:
        """Percent of scope lines done — what the crews have actually finished."""
        lines = self.scope_lines.all()
        total = len(lines)
        return round(100 * sum(1 for line in lines if line.done) / total) if total else 0

    def open_punch_count(self) -> int:
        return self.punch_items.filter(done=False).count()

    def overdue_tasks(self, today=None):
        today = today or timezone.localdate()
        return self.tasks.exclude(status=Task.Status.DONE).filter(ends_on__lt=today)

    def health(self, today=None) -> tuple[str, str]:
        """('On track' | 'At risk' | 'Behind', tone) from overdue tasks and dates."""
        today = today or timezone.localdate()
        if self.is_complete:
            return "Complete", "ok"
        overdue = self.overdue_tasks(today).count()
        if self.target_end_date and self.target_end_date < today:
            return "Behind", "danger"
        if overdue >= 2:
            return "Behind", "danger"
        if overdue == 1:
            return "At risk", "warn"
        return "On track", "ok"

    def move_to(self, stage: str, user) -> Update | None:
        if stage == self.stage:
            return None
        old = self.get_stage_display()
        self.stage = stage
        self.stage_changed_at = timezone.now()
        self.save(update_fields=["stage", "stage_changed_at"])
        return Update.objects.create(
            project=self, author=user, kind=Update.Kind.STAGE,
            body=f"Moved from {old} to {self.get_stage_display()}.",
        )  # fmt: skip

    @classmethod
    @transaction.atomic
    def create_from_estimate(cls, estimate: Estimate, user) -> Project:
        lead = estimate.lead
        project = cls.objects.create(
            lead=lead,
            estimate=estimate,
            store=lead.store,
            name=f"{lead.customer.name} — {lead.project_types_display}",
            designer=lead.designer,
            contract_value=estimate.totals().total,
        )
        position = 0
        for room in estimate.rooms.prefetch_related("lines"):
            for line in room.lines.all():
                ScopeLine.objects.create(
                    project=project, room=room.name, trade=line.trade,
                    description=line.description, quantity=line.quantity, unit=line.unit,
                    position=position,
                )  # fmt: skip
                position += 1
        Update.objects.create(
            project=project, author=user, kind=Update.Kind.STAGE,
            body=f"Project created from signed estimate {estimate.display_number}.",
        )  # fmt: skip
        return project


class ScopeLine(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="scope_lines")
    room = models.CharField(max_length=80)
    trade = models.CharField(max_length=20, choices=Trade.choices)
    description = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="scope_lines",
    )  # fmt: skip
    done = models.BooleanField(default=False)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )  # fmt: skip
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["trade", "position"]

    def __str__(self) -> str:
        return self.description

    def set_done(self, done: bool, user):
        self.done = done
        self.done_at = timezone.now() if done else None
        self.done_by = user if done else None
        self.save(update_fields=["done", "done_at", "done_by"])


class Task(models.Model):
    class Kind(models.TextChoices):
        WORK = "work", "Work"
        INSPECTION = "inspection", "Inspection"
        MEETING = "meeting", "Meeting"
        DELIVERY = "delivery", "Delivery"

    class Status(models.TextChoices):
        TODO = "todo", "To do"
        DOING = "doing", "In progress"
        DONE = "done", "Done"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=160)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.WORK)
    trade = models.CharField(max_length=20, choices=Trade.choices, blank=True)
    starts_on = models.DateField()
    ends_on = models.DateField()
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="tasks",
    )  # fmt: skip
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.TODO)

    class Meta:
        ordering = ["starts_on", "pk"]

    def __str__(self) -> str:
        return self.title

    def clean(self):
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "The end date can't be before the start date."})

    def is_overdue(self, today=None) -> bool:
        today = today or timezone.localdate()
        return self.status != self.Status.DONE and self.ends_on < today


def photo_path(instance, filename):
    ext = Path(filename).suffix.lower()
    stamp = timezone.now().strftime("%Y%m%d-%H%M%S-%f")
    return f"projects/{instance.project_id}/{instance.folder}/{stamp}{ext}"


def validate_photo(file):
    if Path(file.name).suffix.lower() not in PHOTO_EXTENSIONS:
        raise ValidationError("Upload a photo (JPG, PNG, WEBP or HEIC).")
    if file.size > MAX_PHOTO_BYTES:
        raise ValidationError("That photo is over 15 MB. Try a smaller one.")


class Photo(models.Model):
    class Folder(models.TextChoices):
        BEFORE = "before", "Before"
        DURING = "during", "During"
        AFTER = "after", "After"
        INSPECTION = "inspection", "Inspection"
        DOCUMENTS = "documents", "Permits and documents"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="photos")
    folder = models.CharField(max_length=12, choices=Folder.choices, default=Folder.DURING)
    image = models.FileField(upload_to=photo_path, validators=[validate_photo])
    caption = models.CharField(max_length=160, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return self.caption or Path(self.image.name).name


class PunchItem(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="punch_items")
    description = models.CharField(max_length=200)
    done = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["done", "created_at"]

    def __str__(self) -> str:
        return self.description


class Update(models.Model):
    """The project's daily log and history in one timeline."""

    class Kind(models.TextChoices):
        LOG = "log", "Daily log"
        STAGE = "stage", "Stage"
        NOTE = "note", "Note"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.LOG)
    body = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} · {self.project}"
