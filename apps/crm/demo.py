"""Demo customers and leads for development, so the board looks real on every machine."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import Store, User

from .models import Activity, Customer, Lead, Property, Source, Stage

# first, last, phone, source, store, designer username, stage, types, value,
# next step, next step in N days (None = no date), days since last contact (None = never)
DEMO_LEADS = [
    ("Hannah", "Wells", "410-555-0101", Source.GOOGLE, "Columbia showroom", None,
     Stage.NEW, ["kitchen"], 32000, "Call back to book consultation", 0, None),
    ("Marcus", "Bell", "410-555-0102", Source.HOUZZ, "Columbia showroom", None,
     Stage.NEW, ["bath"], 18000, "", None, None),
    ("Rosa", "Ruiz", "443-555-0103", Source.REFERRAL, "Columbia showroom", "jamie",
     Stage.CONTACTED, ["basement", "bath"], 46000, "Book in-home consultation", 1, 2),
    ("Priya", "Shah", "301-555-0104", Source.WEBSITE, "Columbia showroom", "jamie",
     Stage.CONSULTATION, ["kitchen", "laundry"], 54000, "In-home consultation 10:00", 2, 1),
    ("Tom", "Grant", "410-555-0105", Source.YARD_SIGN, "Columbia showroom", "nora",
     Stage.CONSULTATION, ["bath"], 27000, "In-home consultation 2:00", 3, 3),
    ("Daniel", "Moore", "443-555-0106", Source.REFERRAL, "Columbia showroom", "nora",
     Stage.SHOWROOM, ["addition"], 61000, "Showroom visit Saturday", 4, 1),
    ("Grace", "Kim", "410-555-0107", Source.SOCIAL, "Columbia showroom", "jamie",
     Stage.SHOWROOM, ["bath"], 24000, "Pick tile and vanity", -2, 6),
    ("Leo", "Fischer", "301-555-0108", Source.GOOGLE, "Columbia showroom", "jamie",
     Stage.DESIGNING, ["kitchen"], 38000, "3D design due", 6, 2),
    ("Amara", "Osei", "443-555-0109", Source.ANGI, "Columbia showroom", "nora",
     Stage.DESIGNING, ["bath"], 21000, "Revise layout", 2, 4),
    ("Wei", "Chen", "410-555-0110", Source.REPEAT, "Columbia showroom", "nora",
     Stage.PROPOSAL, ["kitchen"], 29000, "Follow up on proposal", 0, 5),
    ("Ellen", "Carter", "410-555-0111", Source.REFERRAL, "Columbia showroom", "nora",
     Stage.WON, ["kitchen", "bath"], 48600, "", None, 1),
    ("Victor", "Ade", "443-555-0112", Source.WALK_IN, "Towson showroom", "omar",
     Stage.CONSULTATION, ["whole_home"], 142000, "Measure whole first floor", 1, 1),
    ("Nina", "Park", "410-555-0113", Source.GOOGLE, "Towson showroom", "omar",
     Stage.PROPOSAL, ["basement"], 52000, "Proposal review call", -1, 7),
    ("Sara", "Lopez", "301-555-0114", Source.HOUZZ, "Columbia showroom", "jamie",
     Stage.LOST, ["bath"], 15000, "", None, 20),
]  # fmt: skip

STREETS = ["Larkspur Ct", "Oakland Mills Rd", "Harpers Farm Rd", "Cedar Ln", "Old Annapolis Rd"]
CITIES = {"Columbia showroom": "Columbia", "Towson showroom": "Towson"}


def create_demo_leads(stdout=None) -> int:
    if Customer.objects.filter(phone="410-555-0101").exists():
        if stdout:
            stdout.write("Demo leads already exist — skipped.")
        return 0
    now = timezone.now()
    today = timezone.localdate()
    stores = {s.name: s for s in Store.objects.all()}
    users = {u.username: u for u in User.objects.all()}
    creator = users.get("maya")
    for index, row in enumerate(DEMO_LEADS):
        (first, last, phone, source, store_name, designer, stage, types, value,
         next_step, next_in, contact_ago) = row  # fmt: skip
        store = stores[store_name]
        customer = Customer.objects.create(
            first_name=first,
            last_name=last,
            phone=phone,
            email=f"{first.lower()}.{last.lower()}@example.com",
            store=store,
            source=source,
            referred_by="Ellen Carter" if source == Source.REFERRAL and first != "Ellen" else "",
            created_by=creator,
        )
        home = Property.objects.create(
            customer=customer,
            street=f"{100 + index * 37} {STREETS[index % len(STREETS)]}",
            city=CITIES[store_name],
            zip_code="21044" if store_name.startswith("Columbia") else "21204",
        )
        lead = Lead.objects.create(
            customer=customer,
            home=home,
            store=store,
            designer=users.get(designer) if designer else None,
            stage=stage,
            project_types=types,
            estimated_value=Decimal(value),
            next_step=next_step,
            next_step_date=today + timedelta(days=next_in) if next_in is not None else None,
            lost_reason="Went with a cheaper contractor" if stage == Stage.LOST else "",
            created_by=creator,
            stage_changed_at=now - timedelta(days=(contact_ago or 0) + 1),
        )
        Activity.objects.create(
            lead=lead,
            author=creator,
            kind=Activity.Kind.NOTE,
            body=f"Lead created from {customer.get_source_display().lower()}.",
            created_at=now - timedelta(days=(contact_ago or 0) + 3),
        )
        if contact_ago is not None:
            Activity.objects.create(
                lead=lead,
                author=lead.designer or creator,
                kind=Activity.Kind.CALL,
                body="Talked through scope and budget.",
                created_at=now - timedelta(days=contact_ago, hours=2),
            )
    if stdout:
        stdout.write(f"Created {len(DEMO_LEADS)} demo leads.")
    return len(DEMO_LEADS)
