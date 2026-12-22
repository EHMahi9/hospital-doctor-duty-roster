# Architecture

## Backend

FastAPI exposes REST modules under `/api`. SQLAlchemy models are normalized around user accounts, doctor profiles, department assignment, leave requests, duty assignments, roster generation runs, balance ledger rows, notifications, and audit logs.

The backend separates concerns:

- `api/routes`: HTTP routing, permission checks, request/response handling
- `schemas`: Pydantic validation and response contracts
- `models`: database entities and relationships
- `services`: scheduling, analytics, exports, notifications, audit logging
- `core`: settings, CORS, JWT, bcrypt

## Frontend

The React app is an authenticated admin panel:

- Zustand persists the JWT session.
- Axios attaches the Bearer token and handles session expiry.
- FullCalendar powers leave and roster calendars.
- Recharts renders duty mix, workload, fairness, and balance charts.
- shadcn-style local components provide consistent accessible controls.

## Scheduling Flow

```mermaid
flowchart TD
  A["Admin requests draft generation"] --> B["Capture published revision and snapshot hash"]
  B --> C["Load active doctors, leaves and adjacent published duties"]
  C --> D["Preserve manual overrides in separate draft tables"]
  D --> E["For each date and duty slot"]
  E --> F["Filter hard constraint blockers and record candidate reasons"]
  F --> G["Score eligible doctors by fairness weights"]
  G --> H["Persist draft assignment and audit log"]
  H --> I["Compare draft with published roster and workload"]
  E --> J["Record vacant slot and blockers"]
  I --> K["Admin resolves draft conflicts and validates"]
  K --> L["Publish revalidates under revision lock"]
  L --> M["Atomically replace published month rows"]
  M --> N["Record RosterVersion snapshot, ledger, notifications, audit"]
  N --> O["Rollback validates historical snapshot and creates new traceable revision"]
```

Published `duty_assignments` remain the source of truth for doctors, staff, analytics and exports. Drafts live in `roster_drafts` and `roster_draft_assignments`; publication snapshots live in `roster_versions`. Database migrations are versioned through Alembic (`backend/alembic/versions/`) and applied at startup and via `alembic upgrade head`. `/health` is liveness only; `/ready` checks database connectivity.

## Security

- Passwords are hashed with bcrypt through Passlib.
- JWTs include user subject and role.
- Role dependencies protect privileged endpoints.
- SQLAlchemy parameterization protects database queries from injection.
- CORS origins are environment-driven.
- Audit logs record sensitive roster, user, doctor, and leave mutations.
