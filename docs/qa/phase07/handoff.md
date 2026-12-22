# Phase 07 · Staging readiness

Phase 07 prepares repeatable safety and recovery checks. It does not deploy the service or certify it for hospital use. No hospital endpoint, credential, roster, or personal information was accessed.

## Changes and release checks

- ENVIRONMENT is limited to development, test, production and the separately isolated demo. Production requires a strong signing key, an access-token lifetime between 1 and 720 minutes, exact HTTPS CORS origins, disabled public signup and an empty CORS regex.
- Production startup rejects SQLite, the demo database name, the sample database password and seed administrator credentials. Readiness checks that Alembic is at the application head.
- Added a first-admin bootstrap command with a PostgreSQL advisory transaction lock, empty-user-directory guard, password validation and audit event. All seeded account scripts now explicitly refuse production.
- Demo access requires a dedicated PostgreSQL database and non-superuser role. JWTs carry isolated workspace claims and cannot be used in production. Per-request schema selection is transaction-local. Expired sessions are rejected; expired schema deletion occurs when a later visitor allocates a workspace.
- Documented host TLS, proxy limits, rollback and managed backup rehearsal. Added deployable demo and production Compose configurations and a generated, ignored demo secret file.

## Verification

- Full PostgreSQL 16 and SQLite suites ran in temporary local databases.
- Frontend lint, typecheck and production build passed.
- A separate production-mode Docker build used a disposable PostgreSQL 16 database. Chrome checked readiness, login, protected routes, deep-link refresh, response headers, hidden API docs, absent demo route and first-admin provisioning. Repeat bootstrap was rejected.
- Docker Chrome exercised a fictional visitor, role switching, vacancy assignment, draft publication, restart and independent visitor data.
- A PostgreSQL custom-format backup was restored into a new database. Alembic version, user and audit rows matched the fixture.

## Open release gates

Before a hospital pilot, obtain owner approval for access, roster logic, alerts, retention, timezone, privacy and exports. Stage against the intended managed PostgreSQL provider and TLS domain, with provider-native backup and point-in-time recovery enabled. Exercise restore to a separate database, record recovery-point and recovery-time results, and rehearse rollback using versioned image digests. Verify outbound email separately if enabled. Review trusted proxy settings, HTTP-to-HTTPS redirect and HSTS at the actual edge.

The checked production Compose file intentionally keeps HTTP bound to loopback. Public TLS, managed-database behaviour, backup scheduling, restore objectives, image publishing, monitoring and a real-device accessibility pass remain unverified. Do not describe those items as deployed or approved. The current Nginx login throttle counts direct peers. If traffic is proxied, validate rate limiting at the trusted edge. Dependency deprecation notices remain. CI Docker and Chrome require a runner with Docker and Google Chrome.

