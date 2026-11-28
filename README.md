<p align="center">
  <img src="brand/logo/renoverse-signage.svg" alt="Renoverse — whole-home renovation" width="440">
</p>

# Renoverse

Internal portal for **Renoverse**, a whole-home renovation company — kitchens, baths,
basements, additions and whole homes. Built with Python and Django.

## What's here

| Folder | What it is |
| --- | --- |
| [`apps/accounts/`](apps/accounts/) | Stores, people, roles and the [permission matrix](apps/accounts/permissions.py) |
| [`apps/core/`](apps/core/) | App shell: floating sidebar, menu per role, My day, section pages |
| [`templates/`](templates/) | Page layouts |
| [`static/css/renoverse.css`](static/css/renoverse.css) | The design system: colors, type, tiles, buttons, badges, forms |
| [`tests/`](tests/) | Automated tests (run on every push by GitHub Actions) |
| [`docs/PLAN.md`](docs/PLAN.md) | Roles, permissions and the build plan |
| [`brand/`](brand/) | Logo files and the [brand guide](brand/BRAND.md) |

## First-time setup (Mac or Windows)

You need **Python 3.12 or newer** and **Git**.

```bash
git clone https://github.com/vahidabbasov/renoverse.git
cd renoverse
python3 -m venv .venv
```

Activate the virtual environment — Mac:

```bash
source .venv/bin/activate
```

Windows (PowerShell):

```bash
.venv\Scripts\Activate.ps1
```

Then, on either:

```bash
pip install -r requirements-dev.txt
cp .env.example .env
python manage.py migrate
python manage.py seed
python manage.py runserver
```

On Windows use `copy .env.example .env` instead of `cp`. Open <http://localhost:8000>.

`seed` creates two showrooms and one demo person for every role. While `DJANGO_DEBUG=true`,
the sign-in page has a **"Sign in as a demo role"** link so you can see the portal as each role
without typing passwords. Demo passwords are set by `SEED_PASSWORD` in your `.env`.

## Every day

```bash
git pull
source .venv/bin/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py runserver
```

Before you push:

```bash
ruff check . && ruff format --check .
pytest
```

Then:

```bash
git add -A
git commit -m "Describe what you changed"
git push
```

Never commit passwords or API keys. They go in `.env`, which git ignores.

## Online

Hosted on Render's free plan with a free Neon database. Every push to `main` redeploys.
Setup steps: [docs/DEPLOY.md](docs/DEPLOY.md). Project notes for future sessions: [CLAUDE.md](CLAUDE.md).

## Useful pages while developing

- `/accounts/login-as/` — switch between demo roles (DEBUG only)
- `/design/` — gallery of the design-system components (DEBUG only)
- `/admin/` — Django admin, for the CEO account
