# DutyRoster deployment and recovery

## Portfolio environment

Use an isolated origin and a host with Docker Compose v2 or later, a POSIX shell and OpenSSL. From the project root run `sh deploy/start-demo.sh`. The first run generates an ignored deploy/demo.env. Protect it with filesystem permissions on the host. The default site is [localhost on port 8086](http://127.0.0.1:8086). Change the port by setting DEMO_PORT. Use `sh deploy/start-demo.sh ps` for status or `sh deploy/start-demo.sh down` to stop the stack. Stopping the demo database discards all fictional workspaces.

The demo uses its own images, database and signing key. Never point it at a clinic, provide SMTP credentials, mount real data, or deploy the demo frontend against the production API. PostgreSQL runs in memory with a 768 MiB data limit. The portfolio database role cannot create databases or roles. It can create schemas only inside this dedicated deployment. On a schema or seed change restart the disposable stack with down and up to avoid mixing workspace versions.

For public hosting, put a TLS reverse proxy on a dedicated domain in front of the loopback port. Restrict direct origin access. Configure trusted proxy handling and per-client rate limits at the edge. The included frontend Nginx config also rate-limits anonymous clinic schedule reads to 60 requests per minute per direct peer, with a burst of 20. Tune this only after testing the intended proxy and shared-NAT behaviour. The production environment example enables the anonymous, read-only clinic-session listing. Only sessions explicitly published through the authenticated admin workflow are returned. Do not publish real clinic hours until an authorized hospital owner approves the displayed fields, timezone, source data and update/cancellation ownership. Keep the flag false if those approvals are not in place. The included Nginx login and session limiter sees the immediate network peer, so clients behind one proxy may share a quota. Monitor active visitors, memory and rejected sessions. Capacity is capped at 40 simultaneous workspaces. Resource limits and rates need load testing before promotion.

## Production environment

1. Obtain hospital approval for scheduling rules, access, exports, notifications, retention and backup ownership. Use a separate managed PostgreSQL database with a dedicated application owner and protected connections. Ensure the owner can run Alembic DDL. Keep the database private.
2. Copy deploy/production.env.example to deploy/production.env in a protected checkout. Set DATABASE_URL to the owner connection string with URL-encoded credentials and the provider's verified TLS settings. Generate a unique SECRET_KEY with a secret manager or `openssl rand -hex 48`. Keep secrets outside version control and browser build settings. Do not set sample admin passwords. Use a separate origin and keys for staging.
3. Record the current image digests, commit, database revision and approved release. Back up before upgrading. Restore a copy in staging and rehearse the upgrade there. The API runs migrations on startup. Start only one migrating instance at a time and schedule downtime for incompatible changes.
4. From the repository root use the commands below. The default deployment uses a single API instance behind Nginx, an external database and loopback port 8087. The production frontend uses same-origin /api requests.

```sh
docker compose -f deploy/compose.production.yml config --quiet
docker compose -f deploy/compose.production.yml up --build -d --wait
curl -fsS http://127.0.0.1:8087/health
curl -fsS http://127.0.0.1:8087/ready
```

5. On a new installation only, run `docker compose -f deploy/compose.production.yml exec backend python -m scripts.bootstrap_admin`. The interactive command creates one audited super administrator. It refuses a populated directory. Use invitations for subsequent accounts.
6. Terminate HTTPS at the host proxy, redirect HTTP, enable HSTS after validating the domain and restrict forwarded headers to trusted infrastructure. Verify sign-in and a deep link. Check unauthenticated roster access returns 401, POST /api/demo/session returns 404, /api/docs returns 404, and the correct hospital and time zone appear in exports. Review browser and server logs without storing tokens or personnel data.
7. Monitor /health for process liveness and /ready for database and migration status. Alert on 5xx, high latency, failed backups and exhausted connections. Rotate tokens by rotating the signing key and restarting the API. If the backend container IP changes, recreate the web service to refresh Nginx upstream resolution.

## Backup and rollback

Use encrypted backups and the database provider's point-in-time recovery service. For a logical rehearsal, configure protected PostgreSQL service profiles for the source and a new, empty restore target. Keep recovery output outside the repository.

```sh
umask 077
pg_dump --dbname=service=roster_source --format=custom --file=roster.dump
pg_restore --dbname=service=roster_restore --exit-on-error --no-owner roster.dump
psql service=roster_restore -c 'SELECT version_num FROM alembic_version'
```

Verify roster revisions, users, assignments and audit totals against the backup snapshot. For an application rollback, stop writes and restore the previous compatible images and configuration. If migrations prevent that, restore into a new database, validate the recovered snapshot with the previous release, reconcile newer writes and obtain approval before switching connections. Keep the original database intact for investigation. Run readiness, authentication, permissions and sample roster checks before reopening access. Never run sample seeds for recovery.

