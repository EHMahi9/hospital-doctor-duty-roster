# Phase 04 · R10 · Responsive DutyRoster interface

[Chrome screenshot gallery](gallery.md)

The frontend now uses a light workspace by default with a persistent dark option, a navy navigation rail, teal actions, local Plus Jakarta Sans and a hospital illustration. DutyRoster is the display name. The API, permissions, database schema and clinical rules are unchanged in this phase.

## What to review

- Sign in and invitation acceptance share one identity. The sidebar can collapse on desktop. The navigation drawer and doctor tab bar handle small screens.
- The dashboard shows monthly counts, daily duties, duty distribution and workload. Doctors see their upcoming assignment, leave and swap actions.
- Month cells show coverage. Select a date for full duty details, switch to a seven-day list, or use the mobile agenda. The export menu groups sharing actions. Draft review and monthly summaries reflow on narrow screens.
- Directory forms, leave, analytics, exchanges and notifications use the shared theme. Dialogs support Escape and restore focus. Motion includes page entry, summary cards, the distribution ring, drawers and selection feedback. Reduced motion disables transitions and keyframes.
- Heavy routes load separately. The largest production JS chunk was approximately 398 kB before compression.

## Reproduction

Use isolated PostgreSQL 16 databases and fictional accounts only. Build the frontend against the local API and serve the production build at the configured allowed origin. Run npm run lint, npm run typecheck and npm run build in frontend. For Playwright set E2E_BASE_URL, PLAYWRIGHT_EXECUTABLE_PATH and E2E_DISPOSABLE_DB=1.

1. Seed the administrator fixture with a populated current month. Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD. Run `npm run test:e2e -- approval.spec.ts responsive.spec.ts smoke.spec.ts --workers=1`. The approval scenario publishes a fictional month.
2. Switch the API to a separate fresh database seeded with the test_phase03.seed_workforce fixture. Set E2E_WORKFORCE_PASSWORD to its test password. Run `npm run test:e2e -- workforce.spec.ts --workers=1`. Recreate the fixture before repeating the exchange.
3. Check widths 320, 360, 390, 768, 1024, 1100, 1280 and 1440 CSS pixels. Verify the document width, focus after Escape, keyboard navigation, menu actions and readable full duty names. The gallery shows representative states, including 390 × 844 and 1440 × 1000.

## Observed results

- Lint, TypeScript and production build passed. Vite warned about dated Browserslist data.
- Google Chrome 159 on Linux passed all four Playwright scenarios with PostgreSQL 16. These covered login and refresh, draft generation and stale confirmation, responsive navigation and keyboard dialogs, and the four-account swap, coverage, notifications and staff access workflow.
- All 112 initial layout checks and 16 follow-up checks with populated swaps and notifications matched viewport width. Selected headings, buttons and containers also passed the overflow scan. This measures layout, not every possible clipping or contrast issue.
- Fixed focus restoration after Escape, excessive scheduler spacing and the narrow monthly summary heading during testing. The gallery contains 37 PNGs.
- Mobile checks used Chrome viewport emulation. No physical devices, Safari, Firefox, live data, hosted CI or deployment were involved. This was not an exhaustive accessibility or print audit. The weekly view uses grouped days and mobile uses inline details. A public demo role switcher is outside this pass.
