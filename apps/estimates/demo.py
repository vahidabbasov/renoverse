"""Demo price list and estimates for development."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import User
from apps.crm.models import Customer

from .models import Estimate, EstimateLine, EstimateRoom, Kind, PriceItem, Trade, Unit

L, M = Kind.LABOR, Kind.MATERIAL

# kind, trade, name, unit, cost, price
PRICE_LIST = [
    (L, Trade.DEMO, "Kitchen demolition and haul-away", Unit.JOB, 1400, 2400),
    (L, Trade.DEMO, "Bathroom demolition and haul-away", Unit.JOB, 900, 1600),
    (L, Trade.DEMO, "Dust protection and floor covering", Unit.JOB, 180, 350),
    (L, Trade.FRAMING, "Build knee wall (framing and drywall)", Unit.LINFT, 45, 85),
    (L, Trade.FRAMING, "Remove non-bearing wall", Unit.LINFT, 60, 120),
    (L, Trade.PLUMBING, "Relocate sink and dishwasher lines", Unit.EACH, 450, 850),
    (L, Trade.PLUMBING, "Refrigerator water line", Unit.EACH, 120, 240),
    (L, Trade.PLUMBING, "Install shower valve and trim", Unit.EACH, 380, 720),
    (L, Trade.PLUMBING, "Install toilet", Unit.EACH, 140, 280),
    (L, Trade.ELECTRICAL, "LED recessed light with switch", Unit.EACH, 95, 185),
    (L, Trade.ELECTRICAL, "Dedicated 120V GFCI circuit (up to 25 ft)", Unit.EACH, 260, 495),
    (L, Trade.ELECTRICAL, "Under-cabinet lighting", Unit.LINFT, 22, 45),
    (L, Trade.HVAC, "Range hood vent through exterior wall", Unit.EACH, 320, 620),
    (L, Trade.HVAC, "Bathroom exhaust fan, vented outside", Unit.EACH, 240, 460),
    (L, Trade.DRYWALL, "Drywall patch and finish", Unit.SQFT, 3, 6),
    (L, Trade.DRYWALL, "Paint walls and ceiling", Unit.SQFT, 1.4, 2.8),
    (L, Trade.CABINETS, "Install base or wall cabinet", Unit.EACH, 75, 145),
    (L, Trade.CABINETS, "Install pantry or tall cabinet", Unit.EACH, 140, 265),
    (M, Trade.CABINETS, "Shaker cabinet, painted white", Unit.LINFT, 180, 340),
    (M, Trade.CABINETS, "Cabinet hardware, brushed brass pull", Unit.EACH, 6, 14),
    (M, Trade.COUNTERTOPS, "Quartz countertop, level 2, installed", Unit.SQFT, 52, 95),
    (L, Trade.COUNTERTOPS, "Sink cut-out and polished edge", Unit.EACH, 140, 260),
    (M, Trade.TILE, "Porcelain backsplash tile", Unit.SQFT, 6, 13),
    (L, Trade.TILE, "Backsplash installation", Unit.SQFT, 11, 22),
    (M, Trade.TILE, "Porcelain floor tile", Unit.SQFT, 5, 11),
    (L, Trade.TILE, "Floor tile installation", Unit.SQFT, 9, 18),
    (L, Trade.TILE, "Shower walls and pan, tiled", Unit.SQFT, 22, 42),
    (M, Trade.FLOORING, "Luxury vinyl plank", Unit.SQFT, 3.2, 6.5),
    (L, Trade.FLOORING, "Luxury vinyl plank installation", Unit.SQFT, 2.5, 4.75),
    (M, Trade.FIXTURES, "Pull-down kitchen faucet", Unit.EACH, 210, 380),
    (M, Trade.FIXTURES, "Undermount stainless sink", Unit.EACH, 240, 420),
    (M, Trade.FIXTURES, "36-inch vanity with top", Unit.EACH, 680, 1180),
    (M, Trade.FIXTURES, "Frameless glass shower door", Unit.EACH, 950, 1650),
    (L, Trade.PERMITS, "Building permit and inspections", Unit.JOB, 450, 650),
    (L, Trade.PERMITS, "Electrical permit", Unit.JOB, 150, 225),
    (L, Trade.MANAGEMENT, "Project management", Unit.JOB, 0, 1200),
]

# customer first name, status, discount, rooms -> [(item name, qty)]
DEMO_ESTIMATES = [
    ("Leo", Estimate.Status.DRAFT, Decimal("0"), {
        "Kitchen": [
            ("Kitchen demolition and haul-away", 1), ("Shaker cabinet, painted white", 22),
            ("Install base or wall cabinet", 14), ("Quartz countertop, level 2, installed", 42),
            ("Sink cut-out and polished edge", 1), ("LED recessed light with switch", 6),
            ("Pull-down kitchen faucet", 1), ("Project management", 1),
        ],
    }),
    ("Wei", Estimate.Status.SENT, Decimal("8"), {
        "Kitchen": [
            ("Kitchen demolition and haul-away", 1), ("Shaker cabinet, painted white", 18),
            ("Install base or wall cabinet", 12), ("Quartz countertop, level 2, installed", 35),
            ("Porcelain backsplash tile", 30), ("Backsplash installation", 30),
            ("Building permit and inspections", 1), ("Project management", 1),
        ],
    }),
    ("Ellen", Estimate.Status.SIGNED, Decimal("0"), {
        "Kitchen": [
            ("Kitchen demolition and haul-away", 1), ("Shaker cabinet, painted white", 20),
            ("Install base or wall cabinet", 14), ("Quartz countertop, level 2, installed", 35),
            ("Relocate sink and dishwasher lines", 1), ("Range hood vent through exterior wall", 1),
            ("LED recessed light with switch", 7), ("Project management", 1),
        ],
        "Hall bath": [
            ("Bathroom demolition and haul-away", 1), ("36-inch vanity with top", 1),
            ("Porcelain floor tile", 45), ("Floor tile installation", 45),
            ("Install toilet", 1), ("Bathroom exhaust fan, vented outside", 1),
        ],
    }),
]  # fmt: skip


def create_demo_price_list(stdout=None) -> int:
    created = 0
    for kind, trade, name, unit, cost, price in PRICE_LIST:
        _, was_created = PriceItem.objects.update_or_create(
            name=name,
            defaults={"kind": kind, "trade": trade, "unit": unit,
                      "unit_cost": Decimal(str(cost)), "unit_price": Decimal(str(price))},
        )  # fmt: skip
        created += was_created
    if stdout:
        stdout.write(f"Price list: {len(PRICE_LIST)} items ({created} new).")
    return created


def create_demo_estimates(stdout=None) -> int:
    if Estimate.objects.exists():
        if stdout:
            stdout.write("Demo estimates already exist — skipped.")
        return 0
    items = {i.name: i for i in PriceItem.objects.all()}
    count = 0
    for first_name, status, discount, rooms in DEMO_ESTIMATES:
        customer = Customer.objects.filter(first_name=first_name).first()
        lead = customer and customer.leads.first()
        if lead is None:
            continue
        author = lead.designer or User.objects.filter(username="nora").first()
        estimate = Estimate.objects.create(
            lead=lead,
            title=f"{customer.last_name} — {lead.project_types_display}",
            created_by=author,
            discount_percent=discount,
            discount_note="Repeat customer" if discount else "",
            discount_approved_by=User.objects.filter(username="nora").first() if discount else None,
            notes="Price valid for 30 days. Permits and disposal included.",
        )
        for position, (room_name, lines) in enumerate(rooms.items()):
            room = EstimateRoom.objects.create(estimate=estimate, name=room_name, position=position)
            for line_position, (item_name, qty) in enumerate(lines):
                line = EstimateLine.from_price_item(room, items[item_name], Decimal(qty))
                line.position = line_position
                line.save()
        if status in {Estimate.Status.SENT, Estimate.Status.SIGNED}:
            estimate.status = Estimate.Status.SENT
            estimate.sent_at = timezone.now() - timedelta(days=3)
            estimate.save()
        if status == Estimate.Status.SIGNED:
            estimate.mark_signed(author, customer.name)
        count += 1
    if stdout:
        stdout.write(f"Created {count} demo estimates.")
    return count
