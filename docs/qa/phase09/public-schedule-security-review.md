# Patient schedule security review

**Scope:** public clinic schedule route, admin boundary, deployment flag and dependency audit. Review performed on 2026-12-23.

## Findings addressed

- Public-list pagination now has separate offsets for sessions and cancellation notices. Bounded date range, page size, offset and search length remain enforced.
- The public response is a dedicated projection and excludes internal IDs, staff/account details, private notes, audit fields and unpublished drafts. Cancellation notices require a previously published session.
- A temporary SQLite application smoke test with the public flag enabled returned `200` with empty lists and `Cache-Control: no-store`. An anonymous admin-list request returned `401`.
- Nginx rate limiting covers `/api/public/clinic-sessions` both with and without a trailing slash. The edge limit is 60 requests per minute with a burst of 20 per direct peer. Deployments behind a proxy must confirm that the immediate peer represents the intended client quota.
- Frontend renders schedule strings as React text. No schedule field is inserted with `dangerouslySetInnerHTML`.
- The application and environment examples enable the public listing as requested. Set `ENABLE_PUBLIC_CLINIC_SCHEDULE=false` to hide it.

## Dependency review

- `npm audit --offline` found zero advisories across production and development dependencies after compatible lockfile updates and removing unused Zod.
- Backend requirements were updated. JWT encode/decode now uses PyJWT, which removes python-jose and its ECDSA dependency. FastAPI/Starlette, python-multipart, python-dotenv and pytest were also updated.
- `pip-audit -r backend/requirements.txt` reports one remaining advisory, Pillow CVE-2026-137940. It concerns ImageMath integer division/modulo on crafted TIFF data. The project does not accept image uploads or call Pillow ImageMath. No fixed PyPI release was available at review time. Recheck before production promotion.

## Verification

- SQLite backend: 47 passed, 7 skipped.
- Chrome clinic/admin browser tests: 4 passed.
- Frontend lint, typecheck and production build passed.
- PostgreSQL 16 full suite after dependency updates: 54 passed using `pg_virtualenv`.
- No hosted deployment or production database was accessible in the workspace. Configuration was changed in the production template only. A hosted environment still needs the setting applied, and an authorized admin needs to publish approved sessions.

## CI follow-up

- GitHub Actions exposed two browser regressions that the narrower local clinic test command did not cover. The admin mobile toolbar could overflow to 425px at a 390px viewport, and the roster draft selector was omitted when exactly one draft existed.
- The toolbar now constrains mobile flex children, and the draft selector remains available for one or more drafts. Local lint, typecheck, build and the active Playwright tests pass after these fixes.

## Remaining exposure conditions

The anonymous endpoint returns only explicitly published content, so publishing is the data exposure boundary. Keep admin credentials protected and ensure only the authorized publishing role can publish. Confirm actual host TLS, proxy trust, rate limiting, monitoring and hospital approval before adding real clinic data.
