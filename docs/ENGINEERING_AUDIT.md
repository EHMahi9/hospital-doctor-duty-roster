# Hospital Duty Roster | Engineering and QA handoff

Baseline `0d0f57b` plus local working tree. This is an audit and proposed backlog. No fixes have been applied. Recheck line numbers against the revision you pick up.

**Recommendation** — Keep this as a single-hospital scheduling product. The strongest portfolio demonstration is a coordinator resolving a staffing gap, publishing a reviewed schedule and a doctor seeing the change on mobile. Hold operational rollout until the P0 cases are fixed and the hospital validates scheduling rules, access, recovery and publication.

## Evidence and scope

Reviewed the tracked FastAPI services, models, schemas, routes, startup and tests, React pages and client state, configuration, deployment assets and docs. Used a disposable copy without the local environment file. Ran a local API with PostgreSQL 16, generated 186 fictional December duties and signed in as a synthetic admin in Chrome. Separate service probes used SQLite. No production changes or external messages.

| Check | Baseline result |
|---|---|
| Backend, Python 3.12, pytest | 4 passed, 1,624 warnings. Most concern UTC defaults. Also review passlib and ReportLab deprecations. |
| Frontend, Node 20, npm ci and build | Passed. Main JS output 1,035.48 kB minified, 300.97 kB gzip. Chunk warning. |
| npm run lint | Failed. RosterPage.tsx line 187, navigator no-undef in clipboard path. |
| Chrome, admin roster | Login, data load, 1440, 768 and 390 px widths, month navigation. Calendar and form diverged. |
| Service probes | Confirmed lost duty, stale ledger, year-boundary night rule failure and missing inactive-doctor conflict. |

This is a code review plus targeted runtime tests. Doctor and staff journeys, other browsers, assistive technology, actual messaging, generated file contents, restore drills, load, simultaneous writes and deployed infrastructure remain unverified. No independent assessment of hospital policy or production adoption. Untracked demos and local secrets excluded.

Paths below use B for `backend/app` and F for `frontend/src`. P0 blocks real use. P1 completes the core workflow. P2 improves usability and differentiation. Reproduced results are identified explicitly. Other findings are from source inspection.

## P0 | Prevent incorrect schedules and unwanted disclosure

### R01 · Make edits explicit and atomic | API and roster UI

**Reproduced at service level.** On 2 Jan 2027 put B on Emergency Morning and C on Emergency Night. Force B onto Emergency Night. The service reports DOUBLE_DUTY and SLOT_ALREADY_FILLED yet saves one duty and removes both originals. Morning becomes vacant. The conflict scan can report an unfilled slot after the damage.

F/features/roster/RosterPage.tsx around 165 and 380 always sends force from the form and drop handler. B/api/routes/roster.py around 67 and B/services/roster_scheduler.py around 216–282 allow bypass and delete by target slot or doctor/day. A cross-day drag carries no source assignment ID, so it can leave the original intact. Current audit metadata cannot reconstruct the full edit.

1. Immediately remove automatic force and disable ambiguous dragging until a real move exists. Reject unsafe writes on the server even from old clients. Revert the calendar on rejection or network failure.
2. Separate assign, move, replace and swap. Include source ID, destination, expected roster revision and affected IDs. Treat a no-op as unchanged. Preview removed duties, resulting gaps and blockers.
3. Revalidate under a transaction with version checks for every affected month. Keep database uniqueness safeguards. Return a structured conflict response for stale or blocked edits. Commit assignments, revision and before/after audit together. Never silently waive a hard constraint. Require a scoped permission and recorded reason for any hospital-approved exception.
4. Pass when the reproduction leaves both originals intact on rejection, a valid move changes exactly its source and target, a swap preserves coverage, cancellation writes nothing and two editors cannot both win against one revision.

### R02 · Align period, filters and generation | Roster UI and API

**Reproduced in Chrome at 768 px.** December 2026 had 186 calendar events. Next showed January 2027 with 30 rendered events while the month/year controls remained December 2026. Those events are not evidence of January coverage. Generation and downloads still use the controls.

F/features/roster/RosterPage.tsx around 67–137, 175–185 and 362–381 keeps multiple dates. Filtered assignments drive the overwrite prompt, yet generation sends overwrite for the full month. A filter with zero matches can suppress confirmation. Counts and conflicts use global scope. The digest uses the manual edit date.

- Keep one selected period in the URL and synchronize calendar navigation, Today, selectors, drawer, digest, recommendations and export labels. Handle trailing calendar dates explicitly. Cancel stale requests or ignore responses with obsolete query keys.
- Ask the server for full-month impact regardless of filters. Always identify the affected period and scope before generation. Guard double submits and ignore shortcuts in editable controls and dialogs. Never allow Ctrl+G to commit a write directly.
- Pass Next, Previous, Today, December rollover, rapid switching under slow responses and reload. A zero-result filter must still show the true impact. Verify filenames, file contents and digest date against the visible period.

### R03 · Use one eligibility engine | Scheduler and leave API

**Reproduced.** With Wednesday off and a cap of 31, doctor A received consecutive Emergency Night duties on 31 Dec 2026 and 1 Jan 2027 without force. After A was deactivated the January scan returned only UNFILLED_SLOT codes.

B/services/roster_scheduler.py around 86, 219, 302, 366 and 502 loads month-limited context. B/api/routes/doctors.py around 146 deactivates without resolving future duties. B/api/routes/leaves.py around 81–126 allows forced approval over existing duties.

- Share one eligibility function across generation, suggestions, manual edits, conflict scan and publication. Read both adjacent dates for the existing night rule, extend the window for any longer approved rest rule. Count only in-period duties toward caps. Exclude the edited assignment from self-comparisons. Deduplicate conflict pairs.
- Show affected future duties before deactivation or leave approval. Preserve history. Require reassignment or an explicit unresolved coverage task that blocks publication. A disabled login must stay disabled even when coverage is unresolved.
- Enforce valid leave transitions and overlap rules transactionally. Concurrent applications and repeated approval must not create duplicate decisions or notifications.
- Pass both night types in both directions across months, leap day and New Year. Test weekly off, approved leave, inactive doctors, cap boundary, preserved manual assignments and conflicting pending requests.

### R04 · Separate generation from publication | Scheduler and persistence

B/services/roster_scheduler.py around 53–192 uses seeded greedy allocation for six daily positions. Overwrite can delete generated rows and commit an incomplete month. Newly detected gaps alone do not establish validity of retained manual rows. A greedy failure does not prove that no feasible solution exists.

- Generate a draft against a versioned snapshot. Display added, changed, retained and vacant slots, blocking reasons and workload differences. Preserve the current published revision during planning. Validate the entire result again before publishing. Keep the prior version available for reviewed rollback.
- Fail safely on an infeasible month, interrupted save, stale draft or inconsistent preserved row. Show which constraints eliminated candidates. Never relax rules automatically. Add a solver only if measured fixtures justify it.
- Existing uniqueness by doctor/day and date/type must be reconciled with draft storage. Prefer separate draft tables initially. Test migration with a populated copy, audit continuity and a restore before rollout.
- Pass when generation alone never changes published assignments, blocked drafts cannot publish, a retry cannot duplicate publication and rollback creates a traceable revision.

### R05 · Establish staff identity and data boundaries | Backend first

Source review of B/core/config.py, db/init_db.py, main.py, api/routes/auth.py, schemas/doctor.py, api/routes/doctors.py and roster.py, services/export_service.py and F/store/authStore.ts.

- Remove literal privileged credentials, shared initial passwords and signing fallbacks. Require explicit production settings and rotate any deployed defaults. Separate demo seeds from startup. Restrict origins to approved deployments. Use expiring verified invitations and controlled doctor linking. Public registration currently enables staff access and email matching alone is insufficient to establish ownership.
- Enforce role and record scope at each route, including nested response fields, suggestions, conflict details, downloads and WhatsApp text. Broad authenticated reads can include contact details. Return minimal roster projections. Review persistent browser tokens, expiration, revocation and logout. If switching to cookies, include CSRF controls.
- Proposed matrix below requires owner approval. Keep a single organization per deployment until tenant isolation exists.

| Role | Proposed access |
|---|---|
| Doctor | Own published shifts and leave, approved team view if authorized |
| Staff | Assigned operational view only, no bulk contact export by default |
| Admin | Manage approved departments, resolve conflicts, review leave, publish and export within scope |
| Super admin | Configure roles, policy and organization, review audit history |

Pass with automated allowed and denied cases per role, checking response fields and generated documents as well as page access. Test disabled accounts, invitation expiry and duplicate email updates. Confirm clean production startup refuses missing secrets and never creates demonstration users.

## P1 | Complete the workflows

### R06 · Reconcile reporting

**Reproduced.** After R01, the January summary listed A and B with one duty each. C still had one in BalanceLedger despite having no January duties. See B/services/analytics_service.py around 23–176 and B/api/routes/analytics.py around 29–41.

- Rebuild the affected period including zero-duty doctors and retire stale rows. Keep historical records tied to the correct revision. Move ledger mutations out of GET handlers. Verify repeated reads cause no database writes.
- Share versioned weights with the scheduler. Include eligible zero-duty doctors in workload comparisons. Distinguish overlapping night counts from mutually exclusive service totals.
- Remove or relabel missed duties and overtime until contractual targets, shift lengths and calculation policy exist. A maximum is a ceiling. The current excess count multiplied by eight cannot establish actual hours.
- Pass when roster, summary, ledger and exports reconcile after edit, deletion, regeneration and rollback. Include a month with no duties and a doctor who joined mid-month.

### R07 · Make the doctor experience useful

F/App.tsx restricts the leave page to admins while B/api/routes/leaves.py supports doctor self-service. Add My Schedule as the doctor landing page with next duty, week agenda, pending requests and a link to request leave. Separate the personal request component from admin review. Show request status, affected dates and decision history. Keep reasons private. Test submit, overlap, cancellation, rejection and approval from two separate role sessions.

After R01–R05, introduce a swap request with recipient consent, coordinator approval and final eligibility checks. Expire requests when a referenced shift changes. Defer open bidding and automated approvals.

### R08 · Clarify delivery and export behavior

B/services/notification_service.py queues pending records. No verified delivery worker was found. B/api/routes/notifications.py needs recipient and duplicate checks. Clipboard copy is a manual handoff.

- Label the action “Copy daily roster” and show a dated preview with minimal fields. Provide selectable text when clipboard access fails. Fix navigator lint via browser-aware ESLint configuration or a supported browser global reference.
- Keep delivery status hidden until a worker supports recipient preferences, idempotency per recipient/event/revision, retry limits, failure history and accurate states. Use a fake transport in tests.
- Verify PDF, spreadsheet and print against a 31-day fixture with long Bangla and English names, page breaks, missing slots and filtered views. Include period, scope, publication state and revision. Check that personal fields are excluded.

### R09 · Make releases repeatable

Alembic configuration exists without tracked revision history. Startup schema creation does not upgrade an existing deployment. Establish an audited baseline, compare the models to docs/POSTGRES_SCHEMA.sql, test empty and populated upgrades, and rehearse recovery on a disposable PostgreSQL instance. Separate liveness from database readiness. Verify API base URL, proxy behavior, allowed origins and deep-link refresh in staging.

Add CI for pytest on SQLite and PostgreSQL, lint, type checking, production build and browser smoke tests. No frontend test command was evident. Use UTC-aware defaults consistently with a migration plan for existing values. Split heavy analytics and roster routes, record before/after JS and time to first useful schedule on a throttled phone. Avoid suppressing warnings to meet a budget.

## UI and motion specification

### R10 · Roster first

Chrome showed a coherent navy and teal shell. At 1440 px the month grid contains six saturated strips per day, often clipping the doctor's name after the shift label. At 390 px the navigation clips horizontally and five stacked metrics consume the first screen. The document itself fit the viewport. Preserve the color palette and improve information density.

| Surface | Proposed change | Acceptance |
|---|---|---|
| Desktop roster | One month toolbar, status and revision, one primary action based on draft state. Put PDF, Excel, print and copy in Share / Export. | One date source. Visible scope and no destructive single-click action. |
| Month grid | Show coverage such as “5 of 6”, short labeled service markers and a distinct missing-slot icon. Open full day details in a side panel. Offer a week table with shifts as rows for comparing names. | Full names reachable by click, touch and keyboard. No hover-only details. |
| Mobile | Default to agenda with date strip, next duty, compact coverage summary and bottom sheet for details. Keep secondary metrics collapsed. Use role-specific navigation with More. | At 390 × 844 the first shift or empty state is visible before scrolling. No drag dependency. |
| Dashboard | Lead with uncovered shifts, pending leave and last publication. Each count opens the corresponding filtered list. | Counts reconcile with the selected scope. Show zero and unavailable differently. |
| Doctors and leave | Search by name or department, recognize inactive status, show affected duties alongside decisions. | Form errors retain input, focus moves to the first error, pending actions cannot double-submit. |
| Analytics | Label units, filters and time range. Provide accessible data tables and explain weight calculations. | Keyboard navigation and printed totals match the report. |
| Login and demo | Replace broad ERP branding with the actual roster product name. Move public signup to invitation acceptance. Use a separate synthetic demo with role switching only there. | Demo cannot reach production data. No real personal information in portfolio media. |

Motion defaults are proposals. Use 120–160 ms for button and focus feedback, 180–220 ms for drawers and 200 ms for a saved-row highlight. During preview, mark origin and destination with text and outlines. On failure restore the previous position, keep an inline reason and announce it. Show success only after server confirmation. Keep the calendar stable during refresh with a visible loading state. Avoid animated counters, pulsing emergency colors, parallax, confetti and continuous background motion.

Honor prefers-reduced-motion by removing movement and retaining state labels. Restore focus on dialog close, support Escape, offer explicit Move and Swap buttons and announce save/conflict state through a live region. Verify contrast, 200% zoom, keyboard-only operation and touch targets around 44 px. Test 360, 390, 768, 1024 and 1440 px plus real mobile Safari before release.

## P2 | Roster Assistant

**Yes, a Harvest-style assistant fits.** Reuse the compact conversation pattern, language continuity, follow-up handling and linked result cards. Keep it separate from commerce prompts and customer data. Begin with a contextual “Ask about this roster” button near Help. On mobile use a full-height sheet that never covers approval actions.

1. **Start without a model.** Offer “When is my next shift?”, “Which shifts are uncovered?” and “Why is this assignment blocked?” backed by authorized schedule queries. Return date, shift, permitted identity, revision, freshness and a link to the relevant view. For a doctor, resolve “my” from the session. For admins, distinguish draft and published data.
2. **Add optional English and Bangla conversation.** A server adapter may use Gemini for intent selection and wording after organizational approval. Keep keys server-side. Send minimal approved structured facts only. Keep personnel identifiers, contact details, leave reasons, patient information and raw notes out of provider prompts. Resolve permitted display names locally. Disable external processing by default.
3. **Constrain outputs.** Allow only predefined read operations with validated parameters. Recheck permissions on every turn. Use the same eligibility service for candidate lists. Render dates, counts and links directly from records. Ask for clarification on ambiguous periods. When data is absent or stale, say so and offer refresh. No autonomous assignments, approvals, publication, messaging or medical advice.
4. **Keep branding accurate.** Use “Roster Assistant” throughout. Show a subtle “Powered by Google Gemini” only for model-assisted responses. Label local fallback as schedule lookup. Use plain text or sanitized Markdown. Preserve the requested language until changed.
5. **Acceptance suite.** Verify own next shift, no upcoming shift, prohibited colleague data, ambiguous “next Friday”, timezone rollover, Bangla follow-up, changed revision, provider timeout, malformed output and instructions embedded in free-text notes. Confirm no unauthorized fields leave the service, no writes occur, and every result links to a permitted record. Rate-limit requests and log operational metadata without raw conversations.

Example using fictional data after a corrected scan

> Coordinator — Why is 2 January incomplete?
>
> Roster Assistant — Emergency Morning has no assigned doctor. Five of six positions are filled in the January draft. [Review 2 January] [Show eligible doctors]

The example assumes five filled positions. It is not the probe result.

## Execution plan for humans and agents

| Order | Work owner | Dependency and evidence to return |
|---|---|---|
| 1 | QA | Convert the R01, R02, R03 and R06 reproductions into failing regression tests. Save anonymized before/after outputs. |
| 2 | Scheduling API | R01 and R03. Agree on conflict codes, source IDs, transaction boundaries and version response before UI integration. |
| 2 | Identity and platform | R05 and R09. Own migrations and coordinate schema edits with the scheduling owner. |
| 2 | Frontend | R02 and immediate R01 force removal. One owner for RosterPage.tsx to avoid overlapping edits. |
| 3 | Publication and reporting | R04 then R06. Verify restored historical revision, exports and totals. |
| 4 | Product UI and QA | R07, R08 and R10. Capture role journeys, responsive screens and keyboard results. |
| 5 | Assistant | Only after access rules, period state and eligibility agree. Ship deterministic cards before enabling a provider. |

### Reproduction checklist

Use an isolated checkout, a disposable database and synthetic credentials. Install backend requirements in a virtual environment. Backend baseline command from backend is `DATABASE_URL=sqlite:// python -m pytest -q`. Frontend commands from frontend are `npm ci`, `npm run lint` and `npm run build`. For browser tests use a separate PostgreSQL database, set DATABASE_URL, SECRET_KEY, synthetic bootstrap accounts and the exact local frontend origin, then run `python scripts/seed.py` only on that disposable database. Start `python -m uvicorn app.main:app --port 8191` and point VITE_API_BASE_URL at `http://127.0.0.1:8191/api`. Treat seed output as sensitive.

For the service fixture create one admin, one department and three active doctors A, B and C, each Wednesday off, monthly maximum 31, no leave. Use RosterScheduler.manual_override for A's December and January nights, then B and C's January duties as described above. Inspect DutyAssignment after the forced edit. Compare calculate_monthly_summary with BalanceLedger, deactivate A and call detect_conflicts for January. Run independently against PostgreSQL before closing the tickets. Browser fixture is separate.

### Decisions to obtain from the hospital

- Confirm which services and departments need coverage, headcount per slot, doctor eligibility, permitted exceptions and who publishes. The current six positions are fixed across the hospital.
- Define local timezone, actual shift start/end, overnight ownership, minimum rest, weekly limits, holidays, allowances and workload targets. Confirm whether a single duty per calendar day is always required.
- Agree who sees team schedules, contact details, leave information and exports. Define retention, notification channels, backup ownership and whether external AI processing is permitted.

### Handoff and release gate

Each change should name its ticket, affected roles, files, migration impact, reproduction before and after, test commands and results, screenshots for UI work, rollback steps and unresolved risks. Update API and architecture docs with contract changes. Keep unrelated formatting churn out of reviews.

Before a live pilot, require passing P0 regression tests on PostgreSQL, approved scheduling and access rules, reviewed export samples, a tested recovery path and a coordinator walkthrough against a known month. Validate changes side by side with the hospital's approved schedule. For a portfolio walkthrough use only fictional data. Demonstrate a blocked edit, reviewed replacement, publication and the doctor's mobile view. Describe unshipped capabilities as planned.
