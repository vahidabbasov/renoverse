"""Price list and room-by-room estimates.

All money math lives in `Estimate.totals()` so every page, PDF and report shows the
same numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models
from django.db.models import Max, Q
from django.utils import timezone

from apps.accounts.models import Role
from apps.accounts.permissions import Area, Scope, scope_for
from apps.crm.models import Lead

CENT = Decimal("0.01")
ZERO = Decimal("0.00")

#: Maryland sales tax, charged on materials only.
DEFAULT_TAX_RATE = Decimal("6.00")

#: Largest discount (percent) each role can give without someone approving it.
DISCOUNT_LIMITS = {
    Role.DESIGNER: Decimal("5"),
    Role.STORE_MANAGER: Decimal("15"),
    Role.CEO: Decimal("100"),
}


def money(value) -> Decimal:
    return Decimal(value or 0).quantize(CENT, rounding=ROUND_HALF_UP)


def discount_limit(user) -> Decimal:
    return DISCOUNT_LIMITS.get(user.effective_role, Decimal("0"))


class Kind(models.TextChoices):
    LABOR = "labor", "Labor"
    MATERIAL = "material", "Material"


class Trade(models.TextChoices):
    DEMO = "demo", "Demolition and prep"
    FRAMING = "framing", "Framing and carpentry"
    PLUMBING = "plumbing", "Plumbing"
    ELECTRICAL = "electrical", "Electrical"
    HVAC = "hvac", "HVAC and venting"
    DRYWALL = "drywall", "Drywall and paint"
    CABINETS = "cabinets", "Cabinets"
    COUNTERTOPS = "countertops", "Countertops"
    TILE = "tile", "Tile"
    FLOORING = "flooring", "Flooring"
    FIXTURES = "fixtures", "Fixtures and hardware"
    PERMITS = "permits", "Permits and fees"
    MANAGEMENT = "management", "Project management"
    OTHER = "other", "Other"


class Unit(models.TextChoices):
    EACH = "each", "each"
    SQFT = "sqft", "sq ft"
    LINFT = "linft", "lin ft"
    HOUR = "hour", "hour"
    JOB = "job", "job"


class PriceItem(models.Model):
    kind = models.CharField(max_length=10, choices=Kind.choices)
    trade = models.CharField(max_length=20, choices=Trade.choices)
    name = models.CharField(max_length=160)
    description = models.CharField(max_length=300, blank=True)
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.EACH)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["trade", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_unit_display()})"


PRICE_FIELDS = ["kind", "trade", "name", "description", "unit", "unit_cost", "unit_price",
                "is_active"]  # fmt: skip


class PriceChange(models.Model):
    """A change to the price list: proposed by someone, approved or rejected by the CEO.

    The CEO's own edits are recorded here too (already approved), so every price has a
    history of who changed it, when and why.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    item = models.ForeignKey(
        PriceItem, null=True, blank=True, on_delete=models.CASCADE, related_name="changes",
        help_text="Empty when someone proposes a brand-new item.",
    )  # fmt: skip
    kind = models.CharField(max_length=10, choices=Kind.choices)
    trade = models.CharField(max_length=20, choices=Trade.choices)
    name = models.CharField(max_length=160)
    description = models.CharField(max_length=300, blank=True)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)
    old_cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    old_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )  # fmt: skip
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_status_display()})"

    @property
    def is_new_item(self) -> bool:
        return self.item_id is None

    def approve(self, reviewer, note: str = "") -> PriceItem:
        item = self.item or PriceItem()
        for field in PRICE_FIELDS:
            setattr(item, field, getattr(self, field))
        item.save()
        self.item = item
        self.status = self.Status.APPROVED
        self.reviewed_by = reviewer
        self.reviewed_at = timezone.now()
        self.review_note = note
        self.save()
        return item

    def reject(self, reviewer, note: str = ""):
        self.status = self.Status.REJECTED
        self.reviewed_by = reviewer
        self.reviewed_at = timezone.now()
        self.review_note = note
        self.save()


class EstimateQuerySet(models.QuerySet):
    def visible_to(self, user):
        scope = scope_for(user, Area.ESTIMATES)
        if scope is None:
            return self.none()
        if scope == Scope.ALL:
            return self
        if scope == Scope.STORE:
            return self.filter(lead__store__in=user.stores.all())
        return self.filter(Q(lead__designer=user) | Q(created_by=user))


@dataclass(frozen=True)
class Totals:
    labor: Decimal
    materials: Decimal
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    total: Decimal
    cost: Decimal
    profit: Decimal
    multiplier: Decimal | None
    margin_percent: Decimal | None


def calculate_totals(lines, discount_percent=ZERO, tax_rate=DEFAULT_TAX_RATE) -> Totals:
    """The only money math in the portal (estimates and change orders both use it).

    Lines need `kind`, `total` and `cost_total`. Tax applies to materials only, after
    their share of the discount. Credit lines (negative totals) reduce everything.
    """
    labor = materials = cost = ZERO
    for line in lines:
        if line.kind == Kind.MATERIAL:
            materials += line.total
        else:
            labor += line.total
        cost += line.cost_total
    subtotal = labor + materials
    rate = Decimal(discount_percent) / Decimal(100)
    discount = money(subtotal * rate)
    tax = money(materials * (1 - rate) * Decimal(tax_rate) / Decimal(100))
    total = money(subtotal - discount + tax)
    revenue = subtotal - discount
    profit = money(revenue - cost)
    multiplier = (revenue / cost).quantize(CENT) if cost > 0 and revenue > 0 else None
    margin = (profit / revenue * 100).quantize(Decimal("0.1")) if revenue > 0 else None
    return Totals(
        labor=money(labor), materials=money(materials), subtotal=money(subtotal),
        discount=discount, tax=tax, total=total, cost=money(cost), profit=profit,
        multiplier=multiplier, margin_percent=margin,
    )  # fmt: skip


class Estimate(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent to customer"
        SIGNED = "signed", "Signed"
        DECLINED = "declined", "Declined"

    lead = models.ForeignKey(Lead, on_delete=models.PROTECT, related_name="estimates")
    number = models.PositiveIntegerField(unique=True, editable=False)
    title = models.CharField(max_length=120)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    discount_note = models.CharField(max_length=200, blank=True)
    discount_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )  # fmt: skip
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=DEFAULT_TAX_RATE)
    notes = models.TextField(blank=True, help_text="Shown to the customer on the estimate.")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_name = models.CharField(max_length=120, blank=True)

    objects = EstimateQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.display_number} · {self.title}"

    def save(self, *args, **kwargs):
        if not self.number:
            last = Estimate.objects.aggregate(n=Max("number"))["n"] or 1000
            self.number = last + 1
        super().save(*args, **kwargs)

    @property
    def display_number(self) -> str:
        return f"E-{self.number}"

    @property
    def is_editable(self) -> bool:
        return self.status == self.Status.DRAFT

    def lines(self):
        return EstimateLine.objects.filter(room__estimate=self)

    def totals(self) -> Totals:
        return calculate_totals(self.lines(), self.discount_percent, self.tax_rate)

    @property
    def needs_discount_approval(self) -> bool:
        if self.discount_percent <= 0 or self.discount_approved_by_id:
            return False
        creator_limit = discount_limit(self.created_by) if self.created_by else Decimal("0")
        return self.discount_percent > creator_limit

    def can_be_sent(self) -> tuple[bool, str]:
        if self.status != self.Status.DRAFT:
            return False, "Only drafts can be sent."
        if not self.lines().exists():
            return False, "Add at least one line before sending."
        if self.needs_discount_approval:
            return False, "The discount needs a manager's approval first."
        return True, ""

    def mark_sent(self, user):
        self.status = self.Status.SENT
        self.sent_at = timezone.now()
        self.save()
        from apps.crm.models import Stage

        if self.lead.stage in {
            Stage.NEW, Stage.CONTACTED, Stage.CONSULTATION, Stage.SHOWROOM, Stage.DESIGNING
        }:  # fmt: skip
            self.lead.move_to(Stage.PROPOSAL, user, note=f"Estimate {self.display_number} sent")

    def mark_signed(self, user, name: str):
        from apps.crm.models import Stage

        self.status = self.Status.SIGNED
        self.signed_at = timezone.now()
        self.signed_name = name
        self.save()
        self.lead.estimated_value = self.totals().total
        self.lead.save(update_fields=["estimated_value", "updated_at"])
        self.lead.move_to(Stage.WON, user, note=f"Estimate {self.display_number} signed by {name}")


class EstimateRoom(models.Model):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="rooms")
    name = models.CharField(max_length=80)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self) -> str:
        return self.name

    @property
    def total(self) -> Decimal:
        return money(sum((line.total for line in self.lines.all()), ZERO))


class EstimateLine(models.Model):
    room = models.ForeignKey(EstimateRoom, on_delete=models.CASCADE, related_name="lines")
    price_item = models.ForeignKey(PriceItem, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    trade = models.CharField(max_length=20, choices=Trade.choices)
    description = models.CharField(max_length=200)
    unit = models.CharField(max_length=10, choices=Unit.choices)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self) -> str:
        return self.description

    @property
    def total(self) -> Decimal:
        return money(self.quantity * self.unit_price)

    @property
    def cost_total(self) -> Decimal:
        return money(self.quantity * self.unit_cost)

    @classmethod
    def from_price_item(cls, room, item: PriceItem, quantity) -> EstimateLine:
        return cls(
            room=room, price_item=item, kind=item.kind, trade=item.trade,
            description=item.name, unit=item.unit, quantity=quantity,
            unit_cost=item.unit_cost, unit_price=item.unit_price,
        )  # fmt: skip
