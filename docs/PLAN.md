# Renoverse portal — plan

The internal portal is where Renoverse runs the business: every lead, customer, project,
order, crew day and payment in one place, across all stores. Office staff use it on a laptop;
project managers, warehouse staff and crews use it on their phones.

## Goals

1. **One source of truth.** No spreadsheets, sticky notes or lost text threads.
2. **Problems come to you.** Late orders, unpaid milestones and overdue tasks show up on
   your home screen. You don't have to dig through tabs to find them.
3. **Numbers you can trust.** Every metric is calculated one way, everywhere, with tests.
4. **Each person sees their job.** Roles decide what you can see and do, and the menu
   only shows what you're allowed to open.
5. **A pleasure to use.** Modern, calm, fast, and as good on a phone as on a laptop.

## Design direction

The look follows the Renoverse brand (forest, brass, linen; Fraunces headings, Inter for
everything else). It should feel like a modern product (Linear, Notion, Airbnb host tools),
not an old back-office system.

**Principles**
- **"My day" home for every role.** A designer sees today's consultations and designs
  due; a PM sees their active jobs, blockers and today's crew; a warehouse manager sees
  orders to place and deliveries due.
- **One clear primary action per screen.** Secondary actions live in a menu.
- **Cards and boards before tables.** Tables are there when you need them, with tooltips
  for anything truncated.
- **Phone-first for field roles.** Card layouts, big tap targets, camera upload,
  works with one hand on a job site.
- **Search everything with ⌘K / Ctrl+K:** customers, projects, orders, people, pages.
- **View first, edit on purpose.** Pages open in read mode, with Undo instead of scary
  confirm dialogs, and destructive actions tucked away.
- **Required fields and friendly validation.** No untitled events or unknown lead sources.
- **Consistent page structure:** same header, breadcrumbs, tabs and empty states everywhere.
- **Fast:** pages load in under a second; no blank screens.
- **Accessible:** readable contrast, keyboard friendly, labels for screen readers, dark mode.

**Key screens to design first**
1. Role-based home ("My day")
2. Lead pipeline board
3. Project page (summary, schedule, scope, materials, money, photos, messages)
4. Phone view for PMs and crews (today's jobs, check off scope, add photos)
5. Warehouse orders and deliveries board

## Roles and permissions

### Roles

| Role | Who | In one line |
| --- | --- | --- |
| **CEO / Owner** | Company owner | Everything, in every store, including settings and users |
| **Store manager** | Runs one showroom/store | Everything in their store: team, leads, projects, store reports |
| **Sales coordinator** | Front desk / call center | Takes new leads, books consultations and showroom visits |
| **Designer** | Sales designer | Their leads: consultations, designs, estimates, material selections |
| **Project manager** | Runs jobs on site | Their projects: schedule, subs, orders, change orders, photos |
| **Warehouse manager** | Purchasing and logistics | Purchase orders, receiving, stock, deliveries to job sites |
| **Accountant** | Finance | Payments, invoices, expenses, sub payouts, job costing |
| **Crew / Subcontractor** | Installers (phone) | Only their assigned jobs: scope checklist, photos, notes |
| **Customer** *(later)* | Homeowner | Their project progress, approvals, documents and payments |

The CEO can also create **custom roles** later (e.g. "Senior designer") by ticking
permissions, without code changes.

### How permissions work

Every permission has three parts:

1. **Action:** view, create, edit, delete, approve, export.
2. **Scope:** *own / assigned*, *my store(s)*, or *all stores*.
3. **Sensitive fields:** cost and margin, sale price, customer contact details. Each
   can be shown or hidden per role.

Plus **approvals** for risky changes: change orders, discounts above a limit and price-list
edits go to the right person (store manager or CEO) instead of happening silently.
Every change is recorded in a history log (who, what, when).

### Permission matrix (starting point)

`F` full · `S` own store only · `A` assigned/own only · `V` view only · `R` request (needs approval) · `–` no access

| Area | CEO | Store mgr | Sales coord. | Designer | PM | Warehouse | Accountant | Crew |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Leads and customers | F | S | S (create, book) | A | V (own projects) | – | V | – |
| Consultations and showroom visits | F | S | S | A | – | – | – | – |
| Estimates and designs | F | S | – | A | V | – | V | – |
| Sale prices | F | S | – | A | V | – | F | – |
| Costs and margin | F | S | – | – | A | V (materials) | F | – |
| Projects | F | S | – | V (own) | A | V (delivery info) | V | A (scope only) |
| Schedule and tasks | F | S | V | A | A | A (deliveries) | – | A |
| Change orders | F (approve) | S (approve) | – | R | R | – | V | – |
| Materials and purchase orders | F | S | – | R | R | F | V | – |
| Inventory | F | V | – | V | V | F | V | – |
| Subcontractors and crews | F | S | – | – | A (assign) | – | V (payouts) | – |
| Customer payments and invoices | F | S | – | V (own) | V | – | F | – |
| Expenses and sub payouts | F | S | – | – | R | R | F | – |
| Price list (labor and materials) | F | R | – | V | V | R (materials) | V | – |
| Service and warranty calls | F | S | S (create) | – | A | – | – | A |
| Reports and dashboards | F | S | – | A (own) | A (own) | A (warehouse) | F | – |
| Users, roles and settings | F | S (their staff) | – | – | – | – | – | – |
| Delete records | F | – (archive only) | – | – | – | – | – | – |

## Tech stack

| Part | Choice | Why |
| --- | --- | --- |
| Language | Python 3.12+ | Runs the same on Mac and Windows |
| Framework | Django (latest 6.x) | Logins, permissions, admin and database built in |
| Interactivity | HTMX + Alpine.js | Modern, snappy pages without a heavy JavaScript app |
| Styling | Tailwind CSS with Renoverse design tokens | Consistent, modern look; easy dark mode |
| Permissions | Django groups + a small scope layer (own / store / all) | Matches the matrix above |
| Database | SQLite to start, PostgreSQL when hosted | Zero setup now |
| Files and photos | Local in dev, S3-compatible storage when hosted | Job photos and documents |
| PDFs | WeasyPrint | Branded estimates, change orders, invoices |
| Tooling | uv, Ruff, pytest, GitHub Actions | Simple and reliable on both machines |
| Hosting *(later)* | Render, Railway or Fly.io | Push to GitHub → site updates |

A seed command (`python manage.py seed`) creates demo stores, staff for every role,
customers and projects, so both computers have the same realistic data. You can also
log in as any role to test what they see.

## Features, in build order

### Phase 0 — Foundation
- Django project, dev/production settings, `.env` for secrets
- Stores, users, roles and the permission engine (with tests for the matrix)
- Design system: colors, type, buttons, forms, cards, tables, empty states, dark mode
- App shell: sidebar, header, ⌘K search, notifications, phone navigation
- Role-based "My day" home (first version)
- Seed data and "log in as role" for testing
- Tests and lint on every push

### Phase 1 — Leads and customers
- Lead pipeline board: New → Contacted → Consultation booked → Showroom visit →
  Designing → Proposal sent → Won / Lost
- Customers, properties, and several projects per customer
- Required lead source, store and address; duplicate detection
- Booking consultations and showroom visits on the calendar
- Follow-up reminders and stale-lead nudges

### Phase 2 — Designs and estimates
- Estimates built room by room from the price list (labor by trade, materials, countertops)
- Units on every line (each, sq ft, linear ft, hour)
- Named material selections (never a generic "material")
- Discounts with approval limits; branded PDF; customer e-signature
- Signed estimate becomes the project's scope and budget

### Phase 3 — Projects
- Project page: summary at the top, then schedule, scope, materials, money, files, messages
- Stages: Pre-con → Permits → Demo → Rough-in → Inspection → Close-up → Finishes →
  Punch list → Final walkthrough → Complete
- Scope lines assigned to crews/subs and checked off on site
- Work schedule by trade, inspections, daily log, punch list
- Fixed photo folders (before / during / after, renderings, permits) with required items
- Messages with @mentions; turn any message into a task
- Change orders that update scope and budget after approval and customer signature

### Phase 4 — Warehouse and materials
- Purchase orders by vendor, created from the project's materials
- Statuses: To order → Ordered → Shipped → Received → Delivered to site
- Expected delivery dates, with alerts when an order is late or a job starts before
  materials arrive
- Receiving, stock levels, returns and leftovers

### Phase 5 — Money
- Milestone payment schedule with due dates and automatic overdue reminders
- Invoices and receipts; card and check payments recorded
- Expenses and subcontractor payouts per project
- Job costing: estimated vs actual, with the multiplier only shown once costs are complete

### Phase 6 — Reports and service
- Dashboards per role: pipeline value, close rate by lead source and store, production
  value by status, collections, profit by project type, PM and designer performance
- Service and warranty calls linked to the original project, with priority and age

### Later
- Customer portal (progress, photos, approvals, payments)
- Integrations: QuickBooks, Google Calendar, email and SMS
- Installable phone app (PWA)
- AI helpers: summarize a project, draft follow-ups, flag risks

## Core data model

```
Store ──< User (role)
Customer ──< Property ──< Project ──< Stage / Task
   │                        ├──< ScopeLine >── Crew / Subcontractor
   └──< Lead ──> Estimate ──┤
                  └──< EstimateLine (room, trade, unit, qty, cost, price)
                            ├──< ChangeOrder
                            ├──< PurchaseOrder ──< OrderLine (status, dates, cost)
                            ├──< Photo / Document
                            ├──< PaymentMilestone (due date) ──< Payment
                            └──< Expense / SubPayout
```

## Open questions

1. How many stores/showrooms, and roughly how many people in each role?
2. Do you keep stock in a warehouse, or order materials per job?
3. Are installers employees, subcontractors, or both?
4. Who approves change orders and discounts, and up to what amount?
5. Is this for a real company now, or a demo for the moment?
