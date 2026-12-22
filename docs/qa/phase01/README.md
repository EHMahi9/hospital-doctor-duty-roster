# Phase 01 follow-up verification

Use alongside [the original audit](../../ENGINEERING_AUDIT.md). Tested a disposable working-tree copy with synthetic seed data. No source or deployment changes. The R01 first-write race and R06 test portability findings below are resolved in Phase 01.1.

## Phase 01.1 verification

Independent PostgreSQL 16 rerun of `python -m pytest -q -k 'concurrent_first_edits or r06' --disable-warnings` using the checked-in fixtures in a disposable copy. **5 passed, 17 deselected, 10 warnings.** Both concurrency cases returned one success and one structured stale-revision conflict. The tests verified one assignment, one revision increment, one audit entry and read-only preview. All three R06 tests passed, including rejection of an invalid doctor reference. The implementation handoff reports 22 passing PostgreSQL tests for the full suite.

Next up is R04 draft and publication history with R09 migration coverage. Test stale draft publication and concurrent generation explicitly. The focused rerun did not cover those scenarios.

## Historical findings before Phase 01.1

The checked-in tests select SQLite explicitly. In a disposable copy, test engine creation was redirected to PostgreSQL with a fresh schema and search path per fixture. Test bodies were unchanged. Result was 18 passed, 1 failed, 40 warnings. Add a permanent PostgreSQL fixture to CI so DATABASE_URL selects the engine intentionally.

**R06 test portability.** The zero-duty and removed-duty checks passed before test_r06_summary_ledger_zero_duty_and_stale_cleanup tried to insert a ledger for doctor 9999. PostgreSQL correctly rejected the missing foreign key before cleanup. Keep foreign keys enabled. Split the invalid insert into a constraint test expecting IntegrityError and rollback. Test legacy orphan cleanup separately only if a legacy schema permits orphans.

**R01 concurrent writes.** Separate service probe outside pytest. Create two independent sessions and two eligible doctors for 2 January 2027. Both assign different slots (Emergency Morning and Emergency Night) with expected revision 0. For an empty month synchronize the sessions immediately after each first revision SELECT FOR UPDATE and before either inserts. One succeeded and the other raised IntegrityError on uq_roster_revision_period. With an existing revision 0 row, one succeeded and the other raised StaleRosterRevision as intended. The route handles the latter. No HTTP status was measured in this service probe.

Review backend/app/services/roster_scheduler.py in _apply_actions and _bump_revision. Locking a missing row cannot serialize creation. Use a shared transaction helper to insert the period if absent with ON CONFLICT DO NOTHING, then lock and read the current revision before comparing. Acquire multiple periods in consistent order. Include generation in the locking design. Add a two-session PostgreSQL regression for both starting states. Require one successful write, one structured HTTP 409 with the updated revision, one revision increment and one committed edit audit. Confirm previews remain read-only.

## Chrome admin checks

Local login succeeded. December 2026 displayed 186 events, Next displayed January 2027 with zero events and Previous restored 186. URLs followed the period. Ctrl+G opened the December impact dialog with 186 existing assignments and 186 planned replacements. Cancellation sent no generation request. Page width matched both viewports. [Desktop screenshot](1440.png) and [mobile screenshot](390.png).

Still pending are browser edit confirmation, filtered regeneration, staff and doctor journeys, migration rehearsal and deployment checks. Screenshots document the current layout only.
