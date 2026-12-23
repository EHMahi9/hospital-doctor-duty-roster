# Phase 09 implementation checkpoint

**Current state:** Modules M0–M7 are implemented. The production environment example now enables the anonymous read-only endpoint at the owner’s request. No live deployment was available to switch or verify, and no clinic sessions or patient data have been created. The code-level default remains disabled.

## Resume instructions

1. Read `AGENTS.md`, `docs/qa/phase09/patient-schedule-plan.md`, then this file.
2. Check `git status` and inspect the code before editing. Preserve all unrelated user changes.
3. Continue the first module marked `IN PROGRESS` or `NEXT` below.
4. At the end of each module, update its status, changed files, exact commands/results, unresolved decisions, and the next concrete action here.
5. Do not enable public data or invent hospital policy. Hospital owner approval remains required for public fields, timezone, source of truth, translations, contact workflow, publishing roles and closure process.

## Workstream modules

| Module | Scope | Status |
|---|---|---|
| M0 | Policy/source-of-truth decision register and release gates | DONE (decisions remain open) |
| M1 | Clinic-session schema, audit/version foundation, Alembic migration and database tests | DONE |
| M2 | Admin draft CRUD, validation, preview, revision conflicts and publish/cancel API | DONE |
| M3 | Public read-only API with strict projection, bounded filters and cache controls | DONE (production example enabled, live deployment unverified) |
| M4 | Public patient schedule page, responsive and accessible states | DONE |
| M5 | Admin session UI and navigation integration | DONE |
| M6 | Security, privacy, performance and operational review | DONE (launch gates remain) |
| M7 | Full PostgreSQL/browser regression, handoff and release readiness | DONE (local verification only) |

## M0 decision register

The recommendation is a public read-only directory of explicitly published outpatient clinic sessions, separate from staff duty assignments. The following need an authorized hospital decision before public release.

- Approved public fields, display names and source of truth
- Official timezone, languages and translations
- Session overlap rules and date/range semantics
- Roles allowed to create, publish, edit and cancel
- Public contact or booking destinations
- Cancellation wording and stale-data/maintenance behavior
- Audit and retention period, availability target and owner escalation
- Privacy/security review and launch approval

## M1 checkpoint

The schema must represent only independently managed clinic sessions and must not create sessions from the staff roster. Public reads stay absent/disabled in this module. Use synthetic fixtures only. Preserve revision checks and append-only auditability for later modules.

### Completion record

- Status: M1 complete. Public reads are still not implemented or enabled.
- Changed files: `backend/app/models/clinic_session.py`, `backend/app/models/__init__.py`, `backend/alembic/versions/0004_clinic_sessions.py`, `backend/tests/test_phase09_clinic_session_schema.py`, `backend/tests/test_phase02_migrations.py`, `docs/POSTGRES_SCHEMA.sql`.
- Schema: separate clinic-session records, department and optional doctor links, timezone-aware boundaries, status/time/revision constraints, optimistic revision field, publication/cancellation actor timestamps, and related change-event records.
- SQLite verification: full backend suite `43 passed, 6 skipped`; compileall passed; focused migration/schema suite `5 passed, 1 skipped` before PostgreSQL run.
- PostgreSQL verification: isolated PostgreSQL 16 container, focused schema/migration suite `6 passed`. This verified upgrade to head, downgrade to base, and PostgreSQL fixture behavior. Disposable container was stopped and removed.
- Diff check: `git diff --check` passed.
- Remaining risks: no hospital source-of-truth or public policy approval; no public endpoint or UI; M1 has not been deployed. Policy decisions listed under M0 are still required before public exposure. Existing project suite emitted dependency deprecation warnings.
- Next action at the M1 checkpoint: implement M2 admin-only draft CRUD and audit/revision services. Keep all sessions draft by default, require role authorization in API, use expected revision on writes, and do not add anonymous read access. Add tests for role denial, validation, audit events and stale revision conflicts. Verify M2 with SQLite and PostgreSQL before moving to M3.


## M2 completion record

- Status: M2 complete. Admin API is authenticated for `admin` and `super_admin` roles, creates drafts only, supports bounded list/detail/preview/update/publish/cancel/history, requires expected revisions on state-changing requests, and records a session event plus general audit event.
- Changed files: `backend/app/schemas/clinic_session.py`, `backend/app/services/clinic_session_service.py`, `backend/app/api/routes/clinic_sessions.py`, `backend/app/api/router.py`, `backend/app/models/clinic_session.py`, `backend/alembic/versions/0004_clinic_sessions.py`, `backend/tests/test_phase09_clinic_session_admin.py`, `backend/tests/test_phase02_migrations.py`, `docs/POSTGRES_SCHEMA.sql`, `docs/API.md`.
- Behavior: published edits require a reason; publish/cancel require explicit confirmation; cancellation requires a public notice; changes use revision compare-and-swap and return a structured `409` on stale revisions. Doctor/dept mismatch and inactive linked records are rejected. No staff roster state is consulted.
- SQLite check after M2/M3: full suite passed, 47 passed and 6 skipped. Python compileall passed.
- PostgreSQL 16 check: isolated disposable container, clinic schema/admin/public/migration suite passed, 10 passed. Container was stopped after verification.

## M3 completion record

- Status: API implemented, public feature gate defaults to disabled. It is not enabled in any environment by this change.
- Changed files: `backend/app/core/config.py`, `backend/app/schemas/public_clinic_session.py`, `backend/app/api/routes/public_clinic_sessions.py`, `backend/app/api/router.py`, `backend/tests/test_phase09_public_clinic_sessions.py`, `.env.example`, `backend/.env.example`, `docs/API.md`.
- Public response is read-only and projects only admin-authored title, schedule times, timezone, location, public note and status. It excludes session IDs, doctor/department IDs, names, account/audit fields and private staff data. Search is limited to public title/location/note. Published sessions and cancellation notices for previously published sessions are separate lists. Bounds are maximum 31-day range, 100 items per page and bounded query text.
- Release gate: keep `ENABLE_PUBLIC_CLINIC_SCHEDULE=false` until the hospital approves the displayed fields, language, official timezone, source-of-truth and maintenance/cancellation policy. Doctor and department names are intentionally omitted pending approval. The app-wide `Cache-Control: no-store` remains in effect. Edge rate limiting and production monitoring are still required before public launch.
- Checks: clinic-specific SQLite suite passed; disposable PostgreSQL 16 suite passed as above; full backend suite passed `47 passed, 6 skipped`; compileall passed.
- Next action: M4 public patient UI at `/clinic-schedule`, anonymous/read-only, with search/date range, separate cancellation notice state, accessible responsive cards, and a clear disabled/unavailable state. Do not turn on the feature flag or fabricate live sessions. Run frontend lint/typecheck/build and browser checks at desktop/mobile widths.


## M4 completion record

- Status: M4 complete. Added anonymous `/clinic-schedule` route and a login-page entry point. The page supports service/location search, a bounded date range, published session cards, separate cancellation notices, loading/empty/unavailable states, retry and pagination.
- Changed files: `frontend/src/App.tsx`, `frontend/src/features/auth/LoginPage.tsx`, `frontend/src/api/endpoints.ts`, `frontend/src/types/api.ts`, `frontend/src/features/clinicSchedule/ClinicSchedulePage.tsx`, `frontend/src/features/clinicSchedule/clinicSchedule.css`, `frontend/e2e/clinic-schedule.spec.ts`.
- Accessibility/responsiveness: labeled controls, keyboard focus states, semantic headings/status, mobile single-column layout, tested 390px and 1440px widths, reduced-motion support, no page-level horizontal overflow.
- Synthetic Chrome verification: `PLAYWRIGHT_EXECUTABLE_PATH=/usr/bin/google-chrome-stable npx playwright test e2e/clinic-schedule.spec.ts` passed, 2 tests. Screenshots were generated locally at `frontend/test-results/phase09-clinic-schedule-desktop.png` and `frontend/test-results/phase09-clinic-schedule-mobile.png`. Tests verify mock session and cancellation content plus disabled API handling. They do not use live hospital data.
- Frontend checks: `npm run lint`, `npm run typecheck`, and `npm run build` passed. Build reports the existing Browserslist database age notice.
- Current feature flag remains false by default. No actual public sessions, real names or contact details are included. The page currently offers English only pending language policy approval.
- Next action: implement M5 authenticated admin UI for draft create/edit, preview, publish/cancel confirmations and event history. Keep API revision tokens visible in conflict recovery. Do not enable anonymous API in deployment.


## M5 completion record

- Status: M5 complete. Added an admin workspace page and navigation for session management. Admins can create drafts, edit draft/published sessions, preview the patient-safe fields, publish with confirmation, cancel with a required patient-facing notice, and review revision history.
- Changed files: `frontend/src/App.tsx`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/api/endpoints.ts`, `frontend/src/types/api.ts`, `frontend/src/features/clinicSessionsAdmin/ClinicSessionsPage.tsx`, `frontend/src/features/clinicSessionsAdmin/clinicSessionsAdmin.css`, `frontend/src/premium.css`, `frontend/e2e/admin-clinic-sessions.spec.ts`.
- The admin form has no default hospital timezone. It requires an explicit IANA timezone and converts entered wall times before sending them. Published-session edits require a reason. Stale revision responses close the editing flow and reload current data.
- Chrome E2E: public and admin clinic schedule tests passed together, `3 passed`. Admin flow covered draft creation, Asia/Dhaka time conversion, preview and publication. Mobile overflow was found in the shared toolbar and fixed by collapsing the assistant label at narrow widths. Mobile admin width check now passes at 390px.
- Final frontend checks after the responsive adjustment and E2E update passed: lint, typecheck and production build.
- Next action: M6 security/privacy/operations review. Review public field approval and cancellation behavior, check rate limiting and abuse protection at the deployment edge, confirm migration/restore instructions, and ensure the public feature flag remains off. Then run combined backend, frontend, PostgreSQL and browser checks for M7.


## M6 security, privacy and operations review

- Public route remains read-only and returns only a distinct response schema built from explicitly public session fields. It does not serialize ORM models or join private doctor/account data.
- The feature flag is false in code defaults, root/backend examples and the production environment example. A public schedule cannot be activated through frontend configuration.
- Public inputs are bounded, ranges are limited to 31 days, pages to 100 sessions, offsets to 10,000 and search strings to 80 characters. Search only covers title, location and public notes. The main application sets `Cache-Control: no-store`.
- The authenticated admin API enforces roles on every route. State changes require compare-and-swap revisions. The application has no event update/delete route. Admin event responses expose private change reasons only behind admin authorization.
- Cancellation notices are shown only for cancelled sessions that were previously published. Cancelling an unpublished draft does not create a public notice.
- Added an Nginx per-direct-peer limit for the public read route at 60 requests per minute with a burst of 20. `nginx -t` passed in the Nginx unprivileged container with a synthetic backend host mapping. Deployments behind another proxy must tune trust and shared-NAT behavior at their actual edge.
- Remaining policy and operational gates include official public fields and names, timezone, language, service/session source of truth, overlap policy, schedule owner, escalation, retention, cancellation wording, privacy approval and launch authorization. The current UI is English-only. No live session data was entered. No deployment occurred.
- Rate limiting is only configured in the included frontend Nginx. Direct public backend exposure must remain blocked. Monitoring, backup ownership and provider-native recovery are not verified by this local implementation.

## M7 independent audit and regression verification

- Independent review found and fixed separate pagination for cancellation notices, where the patient page previously could not load cancellation-only overflow without requesting or duplicating the session page. Cancellation search now uses the same bounded public criteria as sessions.
- Independent review found and fixed an Nginx trailing-slash path variant that did not match the exact-path rate-limit location. The rate-limit location now accepts the canonical path with or without a trailing slash.
- Added a PostgreSQL-only concurrent clinic-session update regression. It verifies one successful compare-and-swap, one stale-revision conflict, a single revision bump, and single event/audit records.
- SQLite full backend suite: `47 passed, 7 skipped`.
- PostgreSQL 16 full backend suite: `54 passed` using a disposable local container, removed after verification.
- Frontend: `npm run lint`, `npm run typecheck` and `npm run build` passed. Build reports the existing stale Browserslist database notice.
- Chrome: patient and admin E2E suite passed, `4 passed`, including mobile/desktop overflow, disabled-service state, admin draft/preview/publish, and independent cancellation pagination. Synthetic screenshots remain at `frontend/test-results/phase09-clinic-schedule-desktop.png` and `frontend/test-results/phase09-clinic-schedule-mobile.png`.
- Nginx config syntax check and `git diff --check` passed.
- The production environment example is now set to `ENABLE_PUBLIC_CLINIC_SCHEDULE=true` per the owner’s instruction. A running deployment was unavailable in this workspace, so no hosted environment was changed. The local application database was unreachable. Do not publish real clinic times until hospital policy decisions are signed off and an operational owner approves the source and displayed fields.

## Enablement and security follow-up

- Production environment template: `ENABLE_PUBLIC_CLINIC_SCHEDULE=true`. The in-code default remains false, and `false` remains the documented emergency hide-all switch. The isolated portfolio demo was not changed because its per-visitor database dependency is authenticated and has no shared public schedule source.
- Anonymous route smoke against a temporary SQLite database with the flag enabled: public request returned `200` with empty session and cancellation lists and `Cache-Control: no-store`. Anonymous admin schedule request returned `401`.
- Frontend production dependency audit: `npm audit --offline` reported zero known vulnerabilities after updating compatible Axios and React Router dependencies and removing unused Zod.
- Backend dependencies updated to current compatible FastAPI/Starlette, python-multipart, python-dotenv and pytest releases. JWT handling now uses PyJWT instead of python-jose, removing the ECDSA dependency. `pip-audit -r backend/requirements.txt` reports one remaining Pillow advisory, CVE-2026-137940. It affects Pillow ImageMath integer division/modulo on crafted TIFF inputs and has no fixed PyPI release at review time. This application does not accept image uploads or import Pillow/ImageMath. The risk remains documented until Pillow publishes a fix.
- After dependency changes: SQLite full suite `47 passed, 7 skipped`; frontend lint, typecheck, build and Chrome clinic/admin E2E `4 passed`. PostgreSQL 16 full suite after dependency updates: `54 passed` using `pg_virtualenv`.
- No live application or production database was available. This change enables the release configuration but does not make a hosted schedule visible until the deployment receives the setting and an administrator publishes approved clinic sessions.
