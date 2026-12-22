# Phase 08 · Local staging rehearsal

## Scope

This phase was run locally with an isolated PostgreSQL 16 service and a production-mode Compose build. It did not contact the hospital, an external staging host, or a managed database. No remote deploy occurred because the workspace has no staging endpoint or provider credentials. The GitHub `Preview` and `Production` environment names do not identify a configured host or secret values.

## Rehearsal

- Rendered production Compose with a temporary ignored environment and a separate disposable PostgreSQL container.
- Built the API and frontend images and waited for migration-aware readiness.
- Chrome checked health/readiness, protected deep links, login/bootstrap, response security headers, disabled OpenAPI/docs, and unavailable demo endpoint.
- Created the initial synthetic super admin. A repeat bootstrap was rejected.
- Created a PostgreSQL custom-format backup, restored to an empty database, and compared Alembic revision, user and audit counts.
- Used the host-mounted readonly Nginx failure to switch to the unprivileged image and port 8080. Rebuilt and repeated readiness and Chrome checks successfully.
- Removed the temporary `deploy/production.env` and QA override after verification.

## Release gates still open

Hosted DNS/TLS, provider settings and credentials, managed backups/PITR, cloud restore timing, monitoring/alerts, trusted-proxy limits, hospital approval and physical-device accessibility remain outside this local run. Do not promote the app or describe hosted staging as operational until a provider/host is explicitly provisioned and those checks are recorded.
