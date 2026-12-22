# Phase 03 · Doctor and coordinator workflows

## What's available

| Ticket | User journey | Main implementation |
|---|---|---|
| R07.1 | Doctors land on their personal dashboard. Next duty, pending leave, swap invites and unread notices use the current account. | HomeRoute, Workforce |
| R07.2 | Browse seven days at a time, return to today or start an exchange from a future duty. Approved leave appears on the agenda. | GET /workforce/schedule |
| R07.3 | Submit and cancel personal pending requests, view status history, review decisions from the coordinator queue. | LeavesPage, leaves.py |
| R07.4 | Offer a duty, accept or decline, cancel, then approve or reject. Only coordinator approval changes duties. | workforce.py, SwapRequest |
| R07.5 | Check coverage in the queue, compare eligible doctors and confirm a replacement alongside approval. | Coverage.tsx, scheduler suggestions |
| R07.6 | Personal inbox with unread filtering, paging and first-read receipts. | notifications.py, Workforce |
| R07.7 | Mobile role navigation and touch controls for the doctor workflow. | AppShell, Workforce |
| R07.8 | API roles, migration, consent, rejection, cancellation, stale coverage, changed eligibility, expiration and a real browser journey. | test_phase03.py, workforce.spec.ts |

## Operating assumptions

- Hospital dates use Asia/Dhaka. The agenda begins today and advances by seven days. The schema supplies shift names without start or end times. Today's duty stays visible the entire day.
- Leave is one calendar day per request. Doctors can withdraw pending requests. A coordinator can approve without coverage only when no assigned duty conflicts. Combined approval and assignment uses a single database transaction.
- Eligible exchange options use the scheduler's existing rules. Both participants need active linked accounts. A passed date or changed assignment makes a pending exchange appear expired. The stored original terms are retained. The server checks eligibility again at consent and final approval.
- Coordinator approval and combined coverage update the published roster through audited manual edits. They increment the affected revisions. Existing drafts can therefore become stale. These edits do not create a separate draft publication snapshot.
- Notifications are in-app. Read status is independent of external delivery. Use Refresh to retrieve changes from other sessions. The current product has no live push transport.
- See [API](../../API.md) and [migration and recovery notes](../../MIGRATIONS.md). Back up before applying 0003_workforce. Downgrade drops swap records and read receipts and maps cancelled leave to rejected.

## Reproduce the Chrome test

Use an empty disposable PostgreSQL database named roster_workforce_test with a synthetic signing key, test environment, and the frontend origin allowed. Set DATABASE_URL in the backend environment. Set E2E_DISPOSABLE_DB=1 and a fresh synthetic E2E_WORKFORCE_PASSWORD of at least twelve characters for both processes. Never use the fixture with real accounts.

1. From backend run `PYTHONPATH=. python tests/seed_workforce_browser.py`, then start the API with `python -m uvicorn app.main:app --port 8191`.
2. From frontend run `npm ci`, then `VITE_API_BASE_URL=http://127.0.0.1:8191/api npm run build`. Set PLAYWRIGHT_EXECUTABLE_PATH to the desired Chrome binary or install Playwright Chromium. Preview defaults to http://127.0.0.1:4173.
3. Run `npm run test:e2e -- workforce.spec.ts --workers=1 --retries=0 --trace off`. Use a fresh fixture for each run. The test mutates fictional data.
4. Check that both published slots remain filled, both request statuses are approved and only the intended inbox item was marked read.

The browser journey uses a requester at 390 px, a recipient at 360 px, a coordinator at 1440 px and a staff account at 390 px. The first doctor offers tomorrow's duty for the next day. The second consents and the coordinator approves. The first doctor requests leave on the new date. The coordinator confirms eligible coverage. The doctor reads the decision and sees leave on their agenda. Staff are redirected away from the swap queue.

[Mobile week](my-week.png) · [Recipient consent](exchange.png) · [Coordinator coverage](coverage.png)

## Verification

- PostgreSQL 16 passed the 33-test full run. A fourth Phase 03 test then added simultaneous approvals. All four Phase 03 tests passed together, giving 34 distinct passing PostgreSQL checks across the runs. The concurrent test observed one HTTP 200 and one 409, exactly two filled duties, one swap decision audit and one roster edit audit.
- Chrome passed all three scenarios in two independent seeded databases. The four-account workflow passed twice. The previous approval and login/deep-link tests passed against the Phase 03 production build. Database inspection confirmed the approved exchange, approved leave, two staffed duties and one read receipt.
- SQLite initially hit a Python 3.12 segmentation fault during garbage collection while a Phase 01 fixture hashed passwords. Split reruns passed, and the full retry in the other local Python environment passed 29 with 4 PostgreSQL-only skips. This run began before the new PostgreSQL-only concurrency case was added. The original crash was not isolated to a root cause.
- Frontend lint, typecheck, production build and Python compilation passed. The existing JS chunk warning and Python deprecation warnings remain.
- CI configuration and its new shell step parsed locally. Hosted CI, physical phones, external notification delivery, deployment and live roster operations were not tested.
