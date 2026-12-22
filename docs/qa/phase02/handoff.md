# Phase 02 Handoff — Roster Reliability

## Tickets covered

- R04.1 Draft generation against a versioned published snapshot, preserving published revision and manual overrides.
- R04.2 Draft vs published comparison: added, changed, retained, removed, vacant slots and workload differences.
- R04.3 Full-draft validation with blocker details and candidate elimination reasons.
- R04.4 Approval/publish workflow with atomic replacement, notifications, audit logs and idempotent retry.
- R04.5 Version history and snapshot detail endpoints.
- R04.6 Traceable rollback with full validation and new revision lineage.
- R04.7 Revision-row locking for concurrent publication protection.
- R09.1 Alembic baseline/Phase 02 migration, schema comparison, UTC timestamp plan, `/ready` probe and disposable recovery rehearsal.
- R09.2 CI workflow for SQLite/PostgreSQL pytest, frontend lint/typecheck/build and browser smoke test.

## Changed behavior

- `POST /api/roster/generate` now creates a draft and leaves published duties/revision untouched. New explicit draft endpoints manage review, validation, editing, publication, history and rollback.
- Admin roster UI includes a draft review and publication panel with comparison counts, blocker/candidate details, workload deltas, vacant-slot assignment, draft assignment removal, validation, publish confirmation, version history and rollback confirmation.
- Non-admin roles continue to receive only published assignments and receive `403` on draft/version management routes.
- Startup applies Alembic migrations instead of `create_all`; `/health` is liveness and `/ready` checks database readiness.

## Checks run

- SQLite: `DATABASE_URL=sqlite:// python -m pytest -q` — 26 passed, 4 skipped.
- PostgreSQL 16 disposable container: `DATABASE_URL=postgresql+psycopg://... python -m pytest -q` — 30 passed, including concurrent publication and migration upgrade/downgrade tests.
- Frontend: `npm run lint`, `npm run typecheck`, `npm run build`.
- Browser smoke: Playwright Chromium/Chrome against a seeded disposable PostgreSQL backend and production preview — 1 passed (login, `/roster?month=...&year=...` deep-link refresh, draft generation dialog and result).
- Recovery rehearsal: `pg_dump`/`pg_restore` on disposable PostgreSQL verified data and Alembic revision.

## Remaining limitations

- Publication locking is per month revision row; cross-month bulk publication is not exposed.
- Draft editing UI exposes vacant-slot assignment and removal (remove then assign to resolve filled-slot conflicts); move/replace/swap are supported by the draft API but not all have dedicated controls in the panel yet.
- Browser smoke test requires Playwright Chromium and a seeded backend; it runs in CI and locally when `E2E_ADMIN_EMAIL`/`E2E_ADMIN_PASSWORD` are set.
- The legacy direct `RosterScheduler.generate_monthly_roster()` remains for legacy scripts/tests; new workflows should use `RosterPublicationService` draft/publish endpoints.
- R09 performance follow-ups (route splitting and throttled-phone JS/time-to-first-schedule measurements) were not part of this R09.1–R09.2 migrations/CI pass.
