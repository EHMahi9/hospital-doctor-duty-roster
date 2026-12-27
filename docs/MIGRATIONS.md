# Database Migrations and Recovery

## Baseline and revision history

Alembic history is tracked in `backend/alembic/versions/`:

| Revision | Purpose |
| --- | --- |
| `0001_phase01_baseline` | Phase 01 baseline: departments, users, doctors, invitations, leave requests, roster runs, roster revisions, duty assignments, balance ledgers, audit logs and notifications, including PostgreSQL enum types. |
| `0002_phase02_publication` | Adds `roster_drafts`, `roster_versions` and `roster_draft_assignments`, with draft-level uniqueness separate from published `duty_assignments` uniqueness. |
| `0003_workforce` | Adds swap requests, notification read timestamps and the cancelled leave status. |
| `0004_clinic_sessions` | Adds independent clinic sessions and append-only change events. Public reads are enabled by default and can be hidden immediately with `ENABLE_PUBLIC_CLINIC_SCHEDULE=false`. |

Startup (`app.main` lifespan) and `backend/scripts/seed.py` apply `alembic upgrade head`. Existing deployments are upgraded in place instead of relying on `create_all`. `create_database_schema()` remains only for isolated tests and shadow-demo generation.

## Model and `docs/POSTGRES_SCHEMA.sql` comparison

The original manual schema file was missing `invitations`, `roster_revisions`, the Phase 02 draft/version tables, and used naive `TIMESTAMP` columns without timezone. The current `docs/POSTGRES_SCHEMA.sql` now lists every ORM model table and is checked by `backend/tests/test_phase02_migrations.py`.

Key alignment decisions:

- All model timestamps use `DateTime(timezone=True)`; migrations create `TIMESTAMPTZ` columns with `CURRENT_TIMESTAMP` server defaults.
- JSON payload columns use `sa.JSON()` in both models and the reference schema (PostgreSQL stores them as `JSON`; SQLite stores JSON text).
- PostgreSQL enum types are created once in the baseline migration and reused by later tables via `create_type=False`.
- Draft uniqueness constraints are scoped by `draft_id`, so drafts can coexist with published assignments without violating published uniqueness.
- `roster_drafts.published_version_id` is a circular reference to `roster_versions`; the Phase 02 migration adds that foreign key after both tables exist using batch-compatible DDL.

## UTC-aware timestamp plan for existing values

New databases use `TIMESTAMPTZ` everywhere. For a legacy deployment that was created from the older manual `TIMESTAMP` schema, treat existing naive values as UTC and convert during a maintenance window:

```sql
ALTER TABLE departments ALTER COLUMN created_at TYPE TIMESTAMPTZ USING created_at AT TIME ZONE 'UTC';
-- Repeat for users, doctors, invitations, leave_requests, roster_runs,
-- roster_revisions, duty_assignments, balance_ledgers, audit_logs and notifications.
```

Application code writes UTC-aware values via `app.db.base.utcnow()`. Set the database/session timezone to UTC (`ALTER DATABASE ... SET timezone TO 'UTC'`) so server defaults and reports stay consistent.

## Upgrade verification

`backend/tests/test_phase02_migrations.py` verifies:

- Empty database: `alembic upgrade head` creates the full schema and records `0004_clinic_sessions`; downgrade to base works; re-upgrade works.
- SQLite upgrade/downgrade cycle.
- Reference schema table list matches SQLAlchemy metadata.
- PostgreSQL empty upgrade with `TIMESTAMPTZ` verification.
- PostgreSQL populated upgrade: upgrade to `0001_phase01_baseline`, insert synthetic department/user/doctor/duty rows, upgrade to head, verify rows survived, downgrade Phase 02 and re-upgrade.
- Run against a disposable PostgreSQL database only.

## Recovery rehearsal

Rehearsed on the disposable PostgreSQL 16 test container:

```bash
docker exec roster-pg-test pg_dump -U roster -d roster_mig -Fc -f /tmp/roster_mig.dump
docker exec roster-pg-test psql -U roster -d roster_test -c 'CREATE DATABASE roster_recovered;'
docker exec roster-pg-test pg_restore -U roster -d roster_recovered /tmp/roster_mig.dump
docker exec roster-pg-test psql -U roster -d roster_recovered \
  -c "SELECT count(*) FROM duty_assignments; SELECT version_num FROM alembic_version;"
```

Result: restored database retained the seeded doctor and duty rows and reported Alembic revision `0002_phase02_publication`. The temporary recovery database was dropped after verification. Production recovery should additionally verify `/ready`, run a read-only roster/version query, and confirm publication retry idempotency before reopening writes.

## Legacy Render bootstrap

The first production deployment predates Alembic and was created by `Base.metadata.create_all()`. For PostgreSQL databases that contain the `departments` table but no `alembic_version` table, `run_migrations()` bootstraps them safely:

1. Apply any model-created tables that are missing (including Phase 02 draft/version tables, Phase 03 workforce tables and Phase 04 clinic session tables).
2. Add the `notifications.read_at` column that was introduced after that legacy deployment.
3. Stamp the database at the current Alembic head.

Existing data is preserved; no rows are dropped or rewritten. A database that already has an `alembic_version` table is upgraded through the normal Alembic chain.

Verified on a disposable PostgreSQL 16 instance: a legacy Phase 01 schema (Alembic version table removed) was bootstrapped with `read_at`, `roster_drafts`, `roster_versions`, `roster_draft_assignments`, `swap_requests`, `clinic_sessions` and `clinic_session_events`, and stamped `0004_clinic_sessions`.

## CI

`.github/workflows/ci.yml` runs:

- Backend pytest on SQLite.
- Backend pytest on PostgreSQL 16 (includes isolated-schema concurrency and migration tests).
- Frontend `npm ci`, lint, typecheck and production build.
- Browser smoke test on a seeded disposable PostgreSQL database using Playwright Chromium (login, deep-link refresh, draft generation UI).

## Phase 03 recovery

Take a verified backup before migrating. Downgrading below 0003 drops swap records and read timestamps and converts cancelled leave records to rejected so older clients can deserialize them. PostgreSQL retains the unused enum label. Restore the pre-change backup for exact historical recovery. Test in staging before operational rollout.
