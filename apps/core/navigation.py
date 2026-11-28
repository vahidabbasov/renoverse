"""The app shell: sidebar menu, per-role quick action and live panel.

The menu only lists sections the signed-in user is allowed to open (see
apps.accounts.permissions), so nobody ever lands on a "permission denied" page
from the menu.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.urls import reverse

from apps.accounts.models import Role
from apps.accounts.permissions import Area, can


@dataclass(frozen=True)
class Module:
    slug: str
    title: str
    icon: str
    area: Area
    phase: int
    summary: str
    #: Named URL of the real page once the section is built; None while it's a placeholder.
    url_name: str | None = None

    @property
    def live(self) -> bool:
        return self.url_name is not None

    @property
    def url(self) -> str:
        return reverse(self.url_name) if self.url_name else reverse("core:module", args=[self.slug])


#: Sections of the portal, in menu order. Each is a placeholder until its phase is built.
MODULES: list[Module] = [
    Module(
        "leads",
        "Leads",
        "users",
        Area.LEADS,
        1,
        "A pipeline board from first call to signed contract, with follow-up nudges.",
        url_name="crm:board",
    ),
    Module(
        "price-list",
        "Price list",
        "tag",
        Area.PRICE_LIST,
        2,
        "Labor and material prices by trade, used to build estimates.",
        url_name="estimates:price_list",
    ),
    Module(
        "projects",
        "Projects",
        "clipboard",
        Area.PROJECTS,
        3,
        "Every job in one place: schedule, scope, materials, money, photos and messages.",
        url_name="projects:list",
    ),
    Module(
        "calendar",
        "Calendar",
        "calendar",
        Area.SCHEDULE,
        3,
        "Consultations, site visits, crews and inspections across all jobs.",
        url_name="schedule:calendar",
    ),
    Module(
        "orders",
        "Orders",
        "box",
        Area.MATERIALS,
        4,
        "Purchase orders by vendor, deliveries, and alerts when materials are late.",
    ),
    Module(
        "inventory",
        "Inventory",
        "grid",
        Area.INVENTORY,
        4,
        "Stock levels, receiving, returns and leftovers in the warehouse.",
    ),
    Module(
        "money",
        "Money",
        "card",
        Area.PAYMENTS,
        5,
        "Milestone payments with due dates, invoices, expenses and job costing.",
    ),
    Module(
        "reports",
        "Reports",
        "chart",
        Area.REPORTS,
        6,
        "Pipeline, close rates, production value, collections and profit by job type.",
    ),
    Module(
        "team",
        "Team",
        "people",
        Area.USERS,
        0,
        "People, roles and stores.",
        url_name="accounts:team",
    ),  # fmt: skip
]

MODULES_BY_SLUG = {m.slug: m for m in MODULES}


@dataclass(frozen=True)
class RoleShell:
    quick_title: str
    quick_hint: str
    panel_title: str
    panel_empty: str


ROLE_SHELL: dict[str, RoleShell] = {
    Role.CEO: RoleShell(
        "New lead",
        "Phone, walk-in or web",
        "Hot leads",
        "The biggest leads close to signing will show here.",
    ),
    Role.STORE_MANAGER: RoleShell(
        "New lead",
        "Phone, walk-in or web",
        "Hot leads",
        "Leads most likely to close, and your monthly goal.",
    ),
    Role.SALES_COORDINATOR: RoleShell(
        "New lead",
        "Phone, walk-in or web",
        "Today's bookings",
        "Consultations and showroom visits booked today.",
    ),
    Role.DESIGNER: RoleShell(
        "New lead",
        "Referral or walk-in",
        "My leads",
        "Your consultations and designs that are due.",
    ),
    Role.PROJECT_MANAGER: RoleShell(
        "Add photos",
        "To your current job",
        "Live jobs",
        "Your active jobs with progress and health.",
    ),
    Role.WAREHOUSE_MANAGER: RoleShell(
        "Scan to receive",
        "Barcode or packing slip",
        "Trucks today",
        "Delivery routes and stock running low.",
    ),
    Role.ACCOUNTANT: RoleShell(
        "Record payment",
        "Check, card or transfer",
        "Money in",
        "Payments due this week and anything overdue.",
    ),
    Role.CREW: RoleShell(
        "Add photos", "Before, during or after", "My jobs", "The jobs you're assigned to this week."
    ),
}


@dataclass(frozen=True)
class NavItem:
    label: str
    url: str
    icon: str
    active: bool
    badge: int = 0


def nav_for(user, current_path: str) -> list[NavItem]:
    home_url = reverse("core:home")
    items = [NavItem("My day", home_url, "home", current_path == home_url)]
    for module in MODULES:
        if can(user, module.area):
            url = module.url
            badge = 0
            if module.slug == "projects":
                from apps.projects.messages import unread_total

                badge = unread_total(user)
            items.append(
                NavItem(module.title, url, module.icon, current_path.startswith(url), badge)
            )
    return items
