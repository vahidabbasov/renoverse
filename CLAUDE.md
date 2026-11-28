# Renoverse — project notes

Internal portal for **Renoverse**, a whole-home renovation company (kitchens, baths,
basements, additions). The owner is not a developer: explain things in plain English,
give short copyable commands, and ask before anything that costs money or can't be undone.
Never type or handle real passwords or API keys — tell the owner which line to fill in.

## What's built

| Phase | What | Where |
| --- | --- | --- |
| 0 | Sign-in, 8 roles, permission matrix, floating dark design | `apps/accounts`, `apps/core`, `static/css/renoverse.css` |
| 1 | Leads and customers: pipeline board, lead page, duplicate check | `apps/crm` |
| 2 | Price list (CEO approves changes), room-by-room estimates, discounts, signing; Team page | `apps/estimates`, `apps/accounts` |
| 3 | Projects from signed estimates: scope check-off, schedule, photos, daily log, punch list | `apps/projects` |
| 3d | Job messages: one thread per job with @mentions, unread badges (menu, job cards, My day) and a 30-second refresh; accounting and sales excluded | `apps/projects/messages.py` |
| 3c | Calendar: week/month views of job tasks, appointments (consultations, showroom visits, measure-ups, walkthroughs) and lead follow-ups, by role; book from a lead or job; today's list on My day | `apps/schedule` |
| 3b | Change orders: PM/designer drafts → manager approves → customer signs → scope, contract and finish date update; printable customer copy | `apps/projects/changes.py` |

Next in the plan (`docs/PLAN.md`): Phase 4
(warehouse orders), Phase 5 (money), Phase 6 (reports).

**Rules that matter**
- Permissions live in one place: `apps/accounts/permissions.py` (action × scope × area).
  Menus only show what a role can open. Records outside someone's scope return 404.
- Money math lives in `calculate_totals()` (`apps/estimates/models.py`) only; estimates
  and change orders both call it. Tax is 6% (Maryland) on materials only.
- Only the CEO deletes; others archive or deactivate.
- Design tokens are CSS variables at the top of `renoverse.css`; no build step (no Node).

## Run it on a computer

```bash
cd ~/Documents/renoverse
python3 -m venv .venv            # first time only
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env             # first time only; set DJANGO_DEBUG=true and SEED_PASSWORD
python manage.py migrate
python manage.py seed            # demo stores, one person per role, demo leads/estimates/project
python manage.py runserver
```

Open http://localhost:8000 → "Sign in as a demo role (dev only)".
Checks before pushing: `ruff check . && ruff format --check . && pytest`.

## Hosting (Render, free plan)

- **Code:** private GitHub repo `vahidabbasov/renoverse`, branch `main`. Render redeploys
  automatically on every push to `main` (`render.yaml` Blueprint).
- **Web server:** gunicorn on `$PORT`; WhiteNoise serves static files; `/healthz` is the
  health check (also pings the database). HTTPS comes from Render's front door
  (`SECURE_PROXY_SSL_HEADER`); real visitor IPs from `X-Forwarded-For`.
- **Database:** Neon free Postgres via `DATABASE_URL` (Render's disk is wiped on every
  restart, so nothing may be stored on it). Locally: SQLite `db.sqlite3`.
- **On each start:** `migrate` → `bootstrap` (creates the first store and CEO from
  `ADMIN_*` / `FIRST_STORE_*` env vars only if none exist; CEO must change password) → gunicorn.
- **Photos:** need Backblaze B2 (S3-compatible) env vars `AWS_*`. Until filled in, the
  photo tab shows "coming soon" online (`PHOTO_UPLOADS_ENABLED`).
- **Email:** the portal sends no email yet. Render's free plan blocks SMTP; use an HTTP
  email API (Resend or Brevo free tier) when password-reset or notifications are added.
- **Showcase mode (on now):** `DEMO_MODE=true` + `DEMO_PASSWORD` in `render.yaml`. The
  sign-in page lists one public demo login per role (`apps/accounts/demo.py`); demo users
  (`is_demo`) get no admin area, can't change passwords or manage the Team page, and only
  see other demo users. On each start `demo_reset --if-stale` wipes ALL customers, leads,
  estimates, price list and projects and rebuilds the sample data when older than 24 hours.
  Real accounts and stores are kept. Turn DEMO_MODE off before real customers go in.
- **Free plan limits:** sleeps after 15 minutes idle (first visit ~1 minute); fine for
  trying it out, upgrade to Starter when staff rely on it daily.
- **Live address:** https://renoverse.onrender.com (Render service `renoverse`, Neon
  database created through Vercel's Neon integration, region iad1 / US East).
- Setup steps: see `docs/DEPLOY.md`.
