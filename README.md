# DutyRoster · Hospital scheduling

[Portfolio walkthrough](docs/qa/phase06/handoff.md) · [Launch film (42s MP4)](https://www.ebnulhasanmahi.me/assets/media/dutyroster-demo.mp4) · [Deployment and rollback](docs/DEPLOYMENT.md)

Run `sh deploy/start-demo.sh` with Docker Compose and OpenSSL, then open [the local portfolio](http://127.0.0.1:8086). Each 30-minute workspace starts with 18 fictional doctors. Try the coordinator, doctor and staff views without entering credentials.

![DutyRoster role chooser](docs/qa/phase06/portfolio.png)

## Stack

- Frontend: React, Vite, TypeScript, TailwindCSS, Zustand, Axios, shadcn-style UI, Recharts, FullCalendar
- Backend: Python FastAPI, SQLAlchemy, PostgreSQL, JWT, bcrypt
- Deployment: Docker Compose with PostgreSQL, FastAPI, and Nginx-served frontend

## Project Structure

```text
backend/
  app/
    api/routes/        REST endpoints
    core/              settings and security
    db/                SQLAlchemy session and bootstrap
    models/            normalized ORM models
    schemas/           Pydantic API contracts
    services/          scheduling, analytics, notifications, exports
  scripts/seed.py      sample Bangladesh hospital data and roster
  tests/               11 pytest suites (regressions, migrations, assistant, B2B, clinic sessions, release)
frontend/
  src/
    api/               Axios client with cold-start detection and API functions
    components/        layout and shadcn-style UI
    features/          dashboard, doctors, leaves, roster, analytics, workforce swaps, bilingual assistant, clinic schedule
    store/             Zustand auth & server status stores
  tests/               Playwright E2E specs (smoke, approval, assistant, workforce, portfolio, responsive, clinic schedule)
docs/
  API.md
  ARCHITECTURE.md
  POSTGRES_SCHEMA.sql
```

## Development with Docker

1. Copy environment variables:

```bash
cp .env.example .env
```

2. Start the stack:

```bash
docker compose up --build
```

3. Seed sample data:

```bash
docker compose exec backend python scripts/seed.py
```

4. Open:

- Frontend: http://localhost:8080
- Backend docs: http://localhost:8000/api/docs

## Optional split deployment

- Frontend: Vercel
- Backend API: Render
- Database: Neon PostgreSQL

For Vercel, set the project root to `frontend/` and add this environment variable:

```bash
VITE_API_BASE_URL=https://your-render-backend.onrender.com/api
```

Use the production example file in `frontend/.env.production.example` as the template.
Startup applies Alembic migrations (`alembic upgrade head`) and creates default departments only. Public self-registration is disabled by default (`ALLOW_PUBLIC_REGISTRATION=false`).
For production set `ENVIRONMENT=production` and run `python -m scripts.bootstrap_admin` from the backend directory after migration. Reserve sample seed scripts for isolated development databases.
Staff and doctors join through single-use, expiring invitation links created by an admin or super admin. Doctor invitations link to an existing doctor profile; admins can only invite staff/doctor roles, while super admins can also invite admins.
For Render, set `BACKEND_CORS_ORIGINS` to the exact HTTPS frontend origin. Leave `BACKEND_CORS_ORIGIN_REGEX` empty.

Render backend setup:

- Existing Docker web service:
  - Branch: `main`
  - Root Directory: `backend`
  - Dockerfile Path: `Dockerfile`
  - Docker Build Context Directory: `.`
  - Docker Command: leave blank
  - Pre-Deploy Command: leave blank
- If you see `lstat /opt/render/project/src/backend/backend`, Render is pointing at the backend folder twice. With `Root Directory` already set to `backend`, do not put `backend/` again in the Dockerfile path or build context.
- Alternative Docker setup: leave `Root Directory` blank, set Dockerfile Path to `backend/Dockerfile`, and set Docker Build Context Directory to `backend`.

Seeded logins:

- Seeding requires explicit `DEFAULT_ADMIN_EMAIL` and `DEFAULT_ADMIN_PASSWORD` environment values; no demo passwords are built into the code.
- Seeded doctors are created as profiles without portal accounts. Create a doctor invitation to link a login.
- Do not use shared default passwords for seeded or invited accounts.

Account access:

- Public sign-up is disabled. Staff and doctors accept a single-use invitation link at `/accept-invitation` (or `/register?token=...`).
- Staff have a read-only roster view with minimal contact fields.
- Doctors see only their own published shifts and leave records.
- Super admin/admin accounts can manage doctors, leaves, roster generation, explicit edits, analytics, and conflict review. Only super admins can review audit history and invite admin accounts.

If the Vercel login page shows a network error, the frontend is usually missing the Render API URL or the backend CORS settings are not deployed yet. Set `VITE_API_BASE_URL` in Vercel, add the exact HTTPS frontend origin to `BACKEND_CORS_ORIGINS` on Render (leaving `BACKEND_CORS_ORIGIN_REGEX` empty — production startup rejects regex wildcards), and redeploy both services.

Split deployments serve security headers (including CSP, HSTS, `X-Frame-Options: DENY`, and `X-Content-Type-Options: nosniff`) from `frontend/vercel.json`, while the FastAPI backend applies per-IP sliding-window rate limits on `/api/auth/login` and `/api/auth/accept-invitation` (10 requests/minute each) in addition to Nginx limits on Docker deployments.

## Local Development

Backend:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Use PostgreSQL locally or run only the database:

```bash
docker compose up postgres
```

The backend accepts Neon-style `postgresql://...` URLs and converts them to the installed Psycopg v3 SQLAlchemy driver automatically.

## Roster Draft and Publication Workflow

The Phase 02 publication workflow separates planning from publication:

1. Generate a draft (`POST /api/roster/drafts/generate`) against the current published revision and snapshot. Draft rows are stored in separate tables and never modify published duties.
2. Review added, changed, retained, removed and vacant slots, workload differences, and blocking reasons with candidate elimination details.
3. Resolve draft conflicts with explicit draft edits and validate the full draft.
4. Publish atomically after revalidation under the month revision lock. Publication creates a `RosterVersion` snapshot, queues notifications, refreshes the ledger and is idempotent on retry.
5. Roll back to a prior reviewed version; rollback revalidates the snapshot and records a new traceable revision.

Doctors and staff continue to see only published assignments. Legacy `/api/roster/generate` calls now create a draft and do not publish immediately.

## Roster Engine

The scheduler is implemented in `backend/app/services/roster_scheduler.py`. It uses constraint filtering plus weighted fairness priority scoring.

Hard constraints:

- No double duty on the same day
- Approved leave dates are blocked
- Weekly off day is blocked
- Consecutive night shifts are blocked
- Doctor monthly duty maximum is enforced
- Existing manual overrides can be preserved

Fairness inputs:

- Least loaded doctors are prioritized
- Duty type repetition is penalized
- Night load is penalized
- Preferred shift gets a lower score
- Weighted workload keeps emergency/night shifts balanced

## Useful Commands

```bash
# syntax check backend
python -m compileall backend/app backend/scripts

# apply database migrations
cd backend
alembic upgrade head

# run backend tests after installing requirements (SQLite)
DATABASE_URL=sqlite:// pytest

# run the full suite against PostgreSQL (isolated schema per test, includes concurrency and migration regressions)
DATABASE_URL=postgresql+psycopg://roster:roster@localhost:5432/roster_test pytest

# build and check frontend
cd frontend
npm ci
npm run lint
npm run typecheck
npm run build

# browser smoke test (requires a seeded backend and installed Playwright browser)
E2E_ADMIN_EMAIL=admin@smoke.example.com E2E_ADMIN_PASSWORD='SyntheticAdminPass123!' npm run test:e2e
```

## Health and Readiness

- `GET /health` is a liveness probe and does not touch the database.
- `GET /ready` is a readiness probe and returns `503` when the database is unavailable.

## Database Migrations

Alembic revision history lives in `backend/alembic/versions/`:

- `0001_phase01_baseline` establishes the Phase 01 baseline schema and enum types.
- `0002_phase02_publication` adds separate draft tables and version snapshots.

See `docs/MIGRATIONS.md` for the schema comparison, UTC timestamp plan, upgrade checks and recovery rehearsal. CI runs pytest on SQLite and PostgreSQL, frontend lint/typecheck/build, and a Playwright browser smoke test (`.github/workflows/ci.yml`).

## API Documentation

FastAPI generates interactive OpenAPI docs at `/api/docs`. A curated endpoint map is also available in `docs/API.md`.
