from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    CEO = "ceo", "CEO / Owner"
    STORE_MANAGER = "store_manager", "Store manager"
    SALES_COORDINATOR = "sales_coordinator", "Sales coordinator"
    DESIGNER = "designer", "Designer"
    PROJECT_MANAGER = "project_manager", "Project manager"
    WAREHOUSE_MANAGER = "warehouse_manager", "Warehouse manager"
    ACCOUNTANT = "accountant", "Accountant"
    CREW = "crew", "Crew / Subcontractor"


class Store(models.Model):
    """A showroom or store location. Most data in the portal belongs to a store."""

    name = models.CharField(max_length=120, unique=True)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=2, default="MD")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def short_name(self) -> str:
        return self.name.replace(" showroom", "").replace(" store", "")


class User(AbstractUser):
    role = models.CharField(max_length=32, choices=Role.choices, default=Role.CREW)
    stores = models.ManyToManyField(
        Store,
        blank=True,
        related_name="people",
        help_text="Stores this person works in. CEO, warehouse and accounting see all stores.",
    )
    company = models.CharField(
        max_length=120, blank=True, help_text="For subcontractors: their company name."
    )
    phone = models.CharField(max_length=30, blank=True)
    must_change_password = models.BooleanField(
        default=False, help_text="Set when someone else chose the password (new or reset)."
    )
    is_demo = models.BooleanField(
        default=False,
        help_text="Public demo login for the showcase site. Recreated by the daily demo reset.",
    )

    class Meta:
        ordering = ["first_name", "last_name"]

    def __str__(self) -> str:
        return self.display_name

    @property
    def display_name(self) -> str:
        return self.get_full_name() or self.company or self.username

    @property
    def initials(self) -> str:
        source = self.get_full_name() or self.company or self.username
        parts = [p for p in source.replace("-", " ").split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @property
    def effective_role(self) -> str:
        """Superusers always act as CEO, whatever their stored role."""
        return Role.CEO if self.is_superuser else self.role

    @property
    def role_label(self) -> str:
        return Role(self.effective_role).label
