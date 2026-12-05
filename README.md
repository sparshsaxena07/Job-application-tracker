# Job & Internship Application Tracker

A full-stack Django and Django REST Framework (DRF) backend project for tracking job and internship applications, status transitions, follow-up reminders, analytics, and bulk CSV workflows.

---

## 1. Project Overview

Job and internship seekers often track dozens of applications across spreadsheets, emails, and notes, making it difficult to monitor status pipelines, remember follow-ups, or analyze conversion rates. **Application Tracker** centralizes this workflow behind a clean web dashboard and a token- and session-authenticated REST API with strict per-user data isolation.

## 2. Problem Being Solved

- **Fragmented tracking**: Replaces ad-hoc spreadsheets with structured application records, searchable history, and CSV import/export.
- **Lost status timeline**: Automatically records every status transition (`Applied`, `Interview`, `Rejected`, `Offer`) in an atomic audit log without duplicating unchanged states.
- **Missed follow-ups**: Surfaces upcoming and overdue follow-up dates directly on the dashboard and via a dedicated API endpoint.
- **Multi-user security**: Enforces user ownership across all HTML views, REST endpoints, and CSV exports.

---

## 3. Core Features

- **Authentication**: User signup, login, logout (HTML session auth), plus API registration and DRF Token Authentication.
- **Application Management (HTML + REST API)**: Create, view, search, filter, sort, edit, and delete applications scoped strictly to the authenticated user.
- **Atomic Status History (`ApplicationStatusHistory`)**: Automatically records initial creation and status transitions inside database transactions (`@transaction.atomic` + `select_for_update`), preventing duplicate entries when status is unchanged.
- **Follow-up Management**: Store `follow_up_date` and `follow_up_notes`, highlight overdue follow-ups, and query upcoming/overdue follow-ups via `/api/applications/follow-ups/`.
- **Dashboard Analytics**: ORM-aggregated status counts, interview rate, offer rate, and upcoming/overdue follow-up counts.
- **CSV Import & Export**:
  - Export user-owned applications (with optional active filters) to CSV.
  - Bulk import CSV files with header validation, row-level validation, partial-success reporting, and per-row error summaries.

---

## 4. Technology Stack

- **Backend**: Python 3.11+, Django 5.2, Django REST Framework
- **Database**: PostgreSQL (`psycopg2-binary`, `dj-database-url`) in production; SQLite fallback in local development when PostgreSQL env vars are not set
- **Static Files & Server**: WhiteNoise, Gunicorn
- **Frontend**: Django Templates, Bootstrap 5, custom CSS (`static/css/dashboard.css`)

---

## 5. Project Architecture

```text
tracker/
├── accounts/                  # HTML signup, login, logout views & auth tests
├── applications/
│   ├── models.py              # Application & ApplicationStatusHistory models + indexes
│   ├── validators.py          # Shared field and date validation rules
│   ├── services.py            # Transactional business logic, ORM aggregation, CSV import/export
│   ├── forms.py               # ModelForm and CSVUpload form with server-side validation
│   ├── views.py               # Login-required Django template views
│   ├── serializers.py         # DRF serializers & registration serializer
│   ├── permissions.py         # Object-level IsOwner permission
│   ├── pagination.py          # StandardResultsSetPagination (page_size=10, max=100)
│   ├── api_views.py           # DRF ViewSet, custom actions, and registration endpoint
│   ├── api_urls.py            # /api/ URL routing
│   ├── urls.py                # HTML view routing
│   └── tests.py               # HTML, transaction, service, and DRF API tests
├── templates/                 # Base layout, auth pages, dashboard, detail, CSV import
├── static/css/dashboard.css   # Custom dashboard styling
├── tracker/
│   ├── settings/
│   │   ├── common.py          # Shared settings, DRF config, WhiteNoise, Postgres helper
│   │   ├── dev.py             # Development settings (PostgreSQL or local SQLite fallback)
│   │   └── prod.py            # Production settings (strict env validation, HTTPS headers)
│   ├── urls.py                # Root URLconf
│   ├── wsgi.py / asgi.py      # WSGI / ASGI entrypoints
├── .env.example               # Environment variable template
├── Procfile                   # Gunicorn web process definition
└── requirements.txt           # Project dependencies
```

---

## 6. Database Schema and Relationships

### `Application`
- `user`: `ForeignKey(User, on_delete=CASCADE, related_name='applications')`
- `company_name`: `CharField(max_length=255)`
- `role`: `CharField(max_length=255)`
- `location`: `CharField(max_length=255, blank=True)`
- `application_date`: `DateField` (validated not in the future)
- `status`: `CharField(max_length=1)` — `A` (`Applied`), `I` (`Interview`), `R` (`Rejected`), `O` (`Offer`)
- `notes`: `TextField(blank=True)`
- `follow_up_date`: `DateField(null=True, blank=True)` (validated `>= application_date`)
- `follow_up_notes`: `TextField(blank=True)`
- `created_at` / `updated_at`: `DateTimeField`

**Indexes on `Application`**:
- `app_user_created_idx (user, -created_at)`: Speeds up default user-scoped dashboard and API list pagination.
- `app_user_status_idx (user, status)`: Speeds up status filtering (`?status=`) and dashboard `GROUP BY status` aggregation.
- `app_user_followup_idx (user, follow_up_date)`: Speeds up upcoming and overdue follow-up queries per user.
- `app_user_appdate_idx (user, -application_date)`: Supports API ordering by `application_date` per user.
- `app_user_updated_idx (user, -updated_at)`: Supports API ordering by `updated_at` per user.

### `ApplicationStatusHistory`
- `application`: `ForeignKey(Application, on_delete=CASCADE, related_name='status_history')`
- `previous_status`: `CharField(max_length=1, null=True, blank=True)` (`null` for initial creation)
- `new_status`: `CharField(max_length=1)`
- `changed_at`: `DateTimeField(auto_now_add=True)`
- **Index**: `hist_app_changed_idx (application, -changed_at)` for fast reverse-chronological history lookups.

---

## 7. API Documentation

Base prefix: `/api/`

### Authentication
All `/api/applications/` endpoints require either **Session Authentication** or **Token Authentication** (`Authorization: Token <your-token>`).

| Endpoint | Method | Auth | Description |
| :--- | :--- | :--- | :--- |
| `/api/auth/register/` | `POST` | Public | Register a new user and receive an auth token |
| `/api/auth/token/` | `POST` | Public | Obtain an auth token with `username` and `password` |
| `/api/applications/` | `GET` | Required | List authenticated user's applications (paginated) |
| `/api/applications/` | `POST` | Required | Create a new application + initial status history |
| `/api/applications/{id}/` | `GET` | Owner | Retrieve application details with nested `status_history` |
| `/api/applications/{id}/` | `PUT`, `PATCH` | Owner | Update an application (records history if status changed) |
| `/api/applications/{id}/` | `DELETE` | Owner | Delete an application |
| `/api/applications/{id}/status/` | `PATCH`, `POST` | Owner | Atomically update status (no duplicate history if unchanged) |
| `/api/applications/{id}/history/` | `GET` | Owner | Paginated status transition history for the application |
| `/api/applications/stats/` | `GET` | Required | Aggregated counts, interview/offer rates, and follow-up counts |
| `/api/applications/follow-ups/` | `GET` | Required | Follow-up list (`?scope=upcoming` default, `overdue`, or `all`) |
| `/api/applications/import/` | `POST` | Required | Bulk import applications from multipart `file` (`.csv`) |
| `/api/applications/export/` | `GET` | Required | Download authenticated user's applications as CSV |

#### Query Parameters on `GET /api/applications/`
- `status`: `A`, `I`, `R`, or `O`
- `search`: Case-insensitive partial match on `company_name` or `role`
- `ordering`: `application_date`, `-application_date`, `updated_at`, `-updated_at`, `created_at`, `-created_at`, `follow_up_date`, `-follow_up_date`
- `page` & `page_size` (default `10`, max `100`)

#### Example Requests

**Register & obtain a token:**
```bash
curl -X POST http://127.0.0.1:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username": "jane", "email": "jane@example.com", "password": "StrongPassword123!"}'
```

**Create an application:**
```bash
curl -X POST http://127.0.0.1:8000/api/applications/ \
  -H "Authorization: Token YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "company_name": "Stripe",
    "role": "Backend Intern",
    "location": "Remote",
    "application_date": "2026-12-01",
    "status": "A",
    "follow_up_date": "2026-12-10",
    "follow_up_notes": "Follow up with recruiter"
  }'
```

**Update status atomically:**
```bash
curl -X PATCH http://127.0.0.1:8000/api/applications/1/status/ \
  -H "Authorization: Token YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"status": "I"}'
```

**Upload CSV for bulk import:**
```bash
curl -X POST http://127.0.0.1:8000/api/applications/import/ \
  -H "Authorization: Token YOUR_TOKEN" \
  -F "file=@applications.csv"
```

---

## 8. Installation Instructions

```bash
git clone https://github.com/z-ABYa/tracker/
cd tracker
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell)**: `.venv\Scripts\Activate.ps1`
- **macOS / Linux**: `source .venv/bin/activate`

Install dependencies:
```bash
pip install -r requirements.txt
```

## 9. Environment Variable Setup

Copy `.env.example` to `.env` and fill in your values:
```bash
cp .env.example .env
```

Key variables:
- `DJANGO_SETTINGS_MODULE`: `tracker.settings.dev` (local) or `tracker.settings.prod` (production)
- `SECRET_KEY`: Strong random secret key (required in production)
- `DEBUG`: `True` in development (`False` enforced in `prod.py`)
- `ALLOWED_HOSTS`: Comma-separated hostnames (required in production)
- `DATABASE_URL` (or `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`)

## 10. Database Setup & Migration Instructions

### Option A: PostgreSQL via Docker (Recommended for Local Testing)
Start a PostgreSQL 16 container matching the default values in `.env.example`:
```bash
docker run -d --name tracker-postgres \
  -e POSTGRES_USER=tracker_user \
  -e POSTGRES_PASSWORD=tracker_password \
  -e POSTGRES_DB=tracker \
  -p 5432:5432 \
  postgres:16-alpine
```
Ensure `.env` has `POSTGRES_DB=tracker`, `POSTGRES_USER=tracker_user`, `POSTGRES_PASSWORD=tracker_password`, `POSTGRES_HOST=localhost`, and `POSTGRES_PORT=5432` (or `DATABASE_URL`).

Useful container commands:
- Stop: `docker stop tracker-postgres`
- Start again: `docker start tracker-postgres`
- Open `psql`: `docker exec -it tracker-postgres psql -U tracker_user -d tracker`

### Option B: Local PostgreSQL or SQLite Fallback
- If using a local PostgreSQL installation, create a database and a user with `CREATEDB` privilege (needed by Django's test runner) and set the credentials in `.env`.
- If neither `DATABASE_URL` nor `POSTGRES_DB` is set, `tracker.settings.dev` automatically falls back to a local SQLite database (`db.sqlite3`).

Apply migrations:
```bash
python manage.py migrate
```

## 11. Running the Application Locally

```bash
python manage.py runserver
```
Open `http://127.0.0.1:8000/` in your browser.

## 12. Running Automated Tests

```bash
python manage.py test -v 2
```
With PostgreSQL configured in `.env`, Django creates a temporary `test_tracker` database, runs all 28 tests across `accounts` and `applications`, and tears it down automatically. Without PostgreSQL env vars set, the suite runs against an in-memory SQLite database.

## 13. Deployment Instructions

1. Provision a PostgreSQL database and set production environment variables (`DJANGO_SETTINGS_MODULE=tracker.settings.prod`, `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`).
2. Install dependencies and run migrations & static collection:
   ```bash
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py collectstatic --noinput
   ```
3. Run the application with Gunicorn (also defined in `Procfile`):
   ```bash
   gunicorn tracker.wsgi:application --bind 0.0.0.0:${PORT:-8000}
   ```
   Static assets are served cleanly via WhiteNoise, and HTTPS/cookie security headers (`SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`) are enabled by default in `tracker.settings.prod`.
