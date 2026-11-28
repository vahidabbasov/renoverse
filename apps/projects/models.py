"""Projects: what happens after the customer signs.

A project is created from a signed estimate. The estimate's lines become the scope of
work, which crews check off on site. Tasks make up the schedule; photos, a daily log
and a punch list record the job as it happens.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.permissions import Area, Scope, scope_for
from apps.crm.models import Lead
from apps.estimates.models import (
    DEFAULT_TAX_RATE,
    ZERO,
    Estimate,
    Kind,
    PriceItem,
    Totals,
    Trade,
    Unit,
    calculate_totals,
    money,
)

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

    def signed_changes_total(self):
        """What signed change orders added to (or took off) the contract."""
        signed = self.change_orders.filter(status=ChangeOrder.Status.SIGNED)
        return money(sum((order.totals().total for order in signed), ZERO))

    def current_contract_value(self):
        return money(self.contract_value + self.signed_changes_total())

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
        CHANGE = "change", "Change order"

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


class ChangeOrder(models.Model):
    """Work added to (or removed from) a signed job, priced and signed by the customer.

    Flow: a PM or designer drafts it and asks for approval; a store manager or the CEO
    approves it, which makes it ready for the customer; once the customer signs, the
    lines join the scope of work, the contract grows and the finish date moves.
    Managers can approve their own drafts in one step.
    """

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Waiting for approval"
        SENT = "sent", "Waiting for customer"
        SIGNED = "signed", "Signed"
        DECLINED = "declined", "Declined"

    class Reason(models.TextChoices):
        CUSTOMER = "customer", "Customer request"
        HIDDEN = "hidden", "Hidden condition found on site"
        DESIGN = "design", "Design change"
        CODE = "code", "Code or inspector requirement"
        CREDIT = "credit", "Credit or removed work"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="change_orders")
    number = models.PositiveIntegerField(editable=False)
    title = models.CharField(max_length=120)
    reason = models.CharField(max_length=10, choices=Reason.choices, default=Reason.CUSTOMER)
    notes = models.TextField(blank=True, help_text="Shown to the customer.")
    schedule_days = models.IntegerField(
        default=0, help_text="Working days this adds to the schedule (negative to shorten)."
    )
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=DEFAULT_TAX_RATE)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )  # fmt: skip
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_name = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["project", "number"], name="unique_co_number")
        ]

    def __str__(self) -> str:
        return f"{self.display_number} · {self.title}"

    def save(self, *args, **kwargs):
        if not self.number:
            last = self.project.change_orders.aggregate(n=models.Max("number"))["n"] or 0
            self.number = last + 1
        super().save(*args, **kwargs)

    @property
    def display_number(self) -> str:
        return f"CO-{self.number}"

    @property
    def is_editable(self) -> bool:
        return self.status == self.Status.DRAFT

    @property
    def is_open(self) -> bool:
        return self.status in {self.Status.DRAFT, self.Status.PENDING, self.Status.SENT}

    def totals(self) -> Totals:
        return calculate_totals(self.lines.all(), ZERO, self.tax_rate)

    def blocker(self) -> str:
        """Why this draft can't move on yet ("" when it can)."""
        if not self.lines.exists():
            return "Add at least one line first."
        return ""

    def _log(self, user, body: str):
        Update.objects.create(project=self.project, author=user, kind=Update.Kind.CHANGE, body=body)

    def submit(self, user):
        self.status = self.Status.PENDING
        self.save(update_fields=["status"])
        self._log(user, f"{self.display_number} “{self.title}” sent for approval.")

    def approve(self, user):
        self.status = self.Status.SENT
        self.approved_by = user
        self.approved_at = timezone.now()
        self.save(update_fields=["status", "approved_by", "approved_at"])
        self._log(user, f"{self.display_number} approved and ready for the customer to sign.")

    def send_back(self, user, note: str = ""):
        self.status = self.Status.DRAFT
        self.approved_by = None
        self.approved_at = None
        self.save(update_fields=["status", "approved_by", "approved_at"])
        extra = f" Note: {note}" if note else ""
        self._log(user, f"{self.display_number} sent back for changes.{extra}")

    def decline(self, user):
        self.status = self.Status.DECLINED
        self.save(update_fields=["status"])
        self._log(user, f"{self.display_number} declined by the customer.")

    @transaction.atomic
    def mark_signed(self, user, name: str):
        self.status = self.Status.SIGNED
        self.signed_at = timezone.now()
        self.signed_name = name
        self.save(update_fields=["status", "signed_at", "signed_name"])
        project = self.project
        position = (project.scope_lines.aggregate(p=models.Max("position"))["p"] or 0) + 1
        for line in self.lines.all():
            if line.total <= 0:
                continue  # credits change the price, not the work list
            ScopeLine.objects.create(
                project=project, room=f"{self.display_number}: {self.title}"[:80],
                trade=line.trade, description=line.description, quantity=line.quantity,
                unit=line.unit, position=position,
            )  # fmt: skip
            position += 1
        if self.schedule_days and project.target_end_date:
            project.target_end_date += timedelta(days=self.schedule_days)
            project.save(update_fields=["target_end_date"])
        total = self.totals().total
        sign = "+" if total >= 0 else "−"
        self._log(
            user,
            f"{self.display_number} signed by {name}: {sign}${abs(total):,.2f}"
            + (f", {self.schedule_days:+d} days" if self.schedule_days else "")
            + ".",
        )


class ChangeOrderLine(models.Model):
    change_order = models.ForeignKey(ChangeOrder, on_delete=models.CASCADE, related_name="lines")
    price_item = models.ForeignKey(PriceItem, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    trade = models.CharField(max_length=20, choices=Trade.choices)
    description = models.CharField(max_length=200)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    unit_price = models.DecimalField(
        max_digits=10, decimal_places=2, help_text="Negative for a credit."
    )
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self) -> str:
        return self.description

    @property
    def total(self):
        return money(self.quantity * self.unit_price)

    @property
    def cost_total(self):
        return money(self.quantity * self.unit_cost)

    @classmethod
    def from_price_item(cls, change_order, item: PriceItem, quantity) -> ChangeOrderLine:
        return cls(
            change_order=change_order, price_item=item, kind=item.kind, trade=item.trade,
            description=item.name, unit=item.unit, quantity=quantity,
            unit_cost=item.unit_cost, unit_price=item.unit_price,
        )  # fmt: skip


class Message(models.Model):
    """The job's conversation: PM, designer, crews and managers in one thread."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    body = models.TextField(max_length=4000)
    mentions = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="mentioned_in"
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self) -> str:
        return f"{self.author} on {self.project}: {self.body[:40]}"


class MessageRead(models.Model):
    """When someone last opened a job's messages, for unread counts."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    read_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["project", "user"], name="one_read_marker_per_person")
        ]

    def __str__(self) -> str:
        return f"{self.user} read {self.project} at {self.read_at:%Y-%m-%d %H:%M}"
