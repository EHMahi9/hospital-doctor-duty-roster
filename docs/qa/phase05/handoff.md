# Phase 05 · P2 Roster Assistant

Open **Ask** in the signed-in toolbar or the sparkle icon on small screens. Select a date and, for administrators, Published or Latest draft. Use the shortcut buttons or ask in English or Bangla. The language toggle changes the controls and subsequent responses. Closing the panel clears the conversation.

## Scope and data handling

- Doctors see only their own published schedule and next duty day, including today. A linked active profile is required. Staff can look up published shifts and vacancies. Only administrators and super administrators can see draft coverage, eligibility rankings or reasons for exclusion.
- The local classifier compares character trigrams with example questions using cosine similarity and handles common phrases explicitly. Supported topics are deliberately narrow. This is not a generative model. The server uses its own records for answers and never sends questions or staff information to an external provider. No AI credentials are needed.
- The read-only endpoint is POST /api/assistant/ask. It accepts message, ISO day, en/bn language, draft flag, optional shift and previous intent, and offset for six-item pages. It rejects extra fields. Dates use the Asia/Dhaka hospital day. Use YYYY-MM-DD for exact dates. An unspecified gap search covers the selected month, prioritizing upcoming vacancies.
- The server checks current roles from the database on every request. The application log contains role and intent only. Answers have no-store caching. The browser retains up to ten exchanges in component memory. The throttle allows 30 requests per authenticated user per minute per process. Use a shared limiter for multiple workers.
- Recommendations use the same eligibility rules as the scheduler. The three eligible doctors with the lowest ratio of assigned duties to monthly limit appear first. Ties use doctor ID. Exclusions are aggregated by rule. A doctor may count against multiple rules. This is a workload heuristic, not a clinical assessment of qualifications.
- The assistant never applies edits from text. Administrators can preview a current or future published vacancy, then cancel or explicitly confirm. The existing preview and edit endpoints recheck eligibility and revision. A successful edit returns to the date on the roster. Draft suggestions stay advisory. Stale draft bases suppress suggestions. Publishing, approvals and swaps remain in their normal workflows.
- A blocked edit with a date in the conflict details now returns a JSON-encoded 409 response. An identical already-applied assignment remains an idempotent no-op.

## Test setup

Run the backend suite with DATABASE_URL targeting isolated PostgreSQL 16. Run frontend lint, typecheck and production build. Serve the build and local API against a separate fresh workforce fixture from backend/tests/test_phase03.py. Use the same Playwright variables as the Phase 04 workforce run. Run `npm run test:e2e -- assistant.spec.ts --workers=1 --trace off` with PLAYWRIGHT_EXECUTABLE_PATH pointing to Chrome. This scenario commits a fictional assignment. Use fresh data before another run or before the workforce scenario.

## Limitations

Free-form wording beyond the supported topics can be misclassified. Verify the displayed day, revision and shift. The assistant offers aggregate rule explanations, not individualized leave details. There is no provider timeout or malformed model response path. Test screens use fictional accounts and desktop Chrome with viewport resizing. Physical devices, other browsers, hosted CI and production deployment are outside this verification.

## Verification results

- PostgreSQL 16 passed 40 tests including six assistant tests. The six were repeated after Python lint cleanup and passed again. The suite emitted dependency deprecation warnings.
- Production build, ESLint and TypeScript passed. Vite reported outdated Browserslist data. Ruff passed for the new Python files on the Linux test copy with ordinary 0644 permissions. The mounted source drive presents the files as executable.
- Chrome passed five scenarios across separate fixtures. These covered assistant permissions and confirmation, concurrent draft selection, responsive dialogs, draft generation and refresh, and the workforce exchange and coverage journey. The smoke assertion now checks the generated ID and visible badge instead of a hidden dropdown option.
- The assistant test checked the doctor's Bangla follow-up at 390 px, staff coverage at 320 px and administrator confirmation at 320, 360, 390, 768, 1024 and 1440 px. Preview and cancellation sent no edit. Confirmation sent one edit, increasing the fixture from two assignments to three at revision one.
- Screenshots show the [doctor](ada.png), [staff](clerk.png), [recommendations](recommend.png) and [confirmation](confirm.png) views.
