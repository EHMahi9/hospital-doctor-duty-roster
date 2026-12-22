# Phase 02 independent QA review

**Phase 02.1 closed for the three reported issues.** Ready for Phase 03 development. Earlier failure reports below are historical.

## Final verification after fixes

Changes were made in the hospital-roaster working tree. Compared modified application and test files byte-for-byte with the isolated test copy. All fixtures were synthetic.

- R04 publication now requires expected_draft_revision. The service compares it with the refreshed locked draft before replay or publication. Omission returns 422. Stale confirmation returns 409 STALE_DRAFT_REVISION. The regression checks unchanged assignments, month revision, audit, notification and version counts. Deploy the API and client together.
- Draft selection now starts from the returned generation ID. The panel binds confirmation to that ID and both revisions. Two Chrome sessions on February 2027 selected newly generated draft 2, removed and restored a duty, rejected approval of revision 1 and published only after a new confirmation at revision 3. PostgreSQL confirmed draft 1 remained a draft.
- R09.1 escapes percent characters at the Alembic ConfigParser boundary. The original PostgreSQL socket URL migration case passed for empty and populated databases. The SQLite migration test now also uses a percent-containing path.

PostgreSQL 16 pytest passed 30 tests with 77 warnings. SQLite passed 26 with 4 skips and 67 warnings. Frontend lint, typecheck and production build passed with the existing bundle size warning. Both Playwright tests passed on installed Google Chrome against the production preview. The new approval test publishes synthetic data and runs only with E2E_DISPOSABLE_DB=1. CI enables it on the isolated PostgreSQL service with one browser worker. Hosted CI and deployment were not run.

## Original review

 Tested an isolated working-tree copy against disposable PostgreSQL 16 using fictional fixtures. No changes to the application or checked-in tests.

## R04 · High priority · Approval can publish unseen edits

The confirmation panel names a specific draft revision. DraftPublicationPanel.tsx sends only expected_revision (the published month) and the note when approving. RosterDraftPublishRequest and RosterPublicationService.publish_draft check the published revision and validate the latest draft. The draft lock serializes writes but cannot establish what the reviewer saw.

Reproduced via a temporary variation of test_r04_history_rollback_and_draft_edit using one admin session to simulate interleaved tabs.

1. Publish February 2027 at month revision 1. Generate a second draft with seed 22 and record its draft revision 1. Retain the confirmation payload for that view.
2. Remove a duty and assign an eligible replacement. Draft revision advances to 3 while the published revision remains 1.
3. Submit the original confirmation with expected_revision 1. The API returned HTTP 200. The current contract cannot distinguish this from a fresh approval.

Require expected_draft_revision in the publish schema, client and callers. Capture the reviewed draft ID and both revisions when confirmation opens. Invalidate confirmation on draft or period changes. After locking and refreshing, reject mismatches with a structured 409 and return the current draft revision. Refresh the comparison and require fresh approval. Preserve idempotent replay for a matching successful request.

Regression gate — the stale approval must leave assignments, month revision, version count, publication audits and notifications unchanged. A fresh approval should succeed exactly once. Exercise two browser tabs plus a retry. Keep the existing competing-publication test.

## R09.1 · Percent-encoded database URLs

The original Phase 02 test files produced seven passes and one failure. All five publication tests passed. The PostgreSQL migration test failed before upgrade because SQLAlchemy encoded a Unix socket path with percent escapes and Alembic ConfigParser rejected the URL at backend/alembic/env.py line 11. The same unmodified test passed using PGHOST and PGPORT outside the URL.

Escape percent signs only at the set_main_option boundary, for example with settings.sqlalchemy_database_url.replace("%", "%%"). Preserve the original URL for direct database use. Add a test using a percent-encoded socket path or an equivalent synthetic encoded URL. Avoid printing connection strings on failures.

A disposable copy with that one-line change passed all three migration tests using the original socket URL. The repository still needs the fix.

## Coverage limits

Source review confirmed remove and vacant-slot assignment controls in the draft panel. Dedicated move, replace and swap controls remain deferred. No browser, CI, recovery rehearsal or full prior-phase suite was rerun during this review.

## Historical Phase 02.1 recheck before fixes

The main working tree at 0d0f57b includes uncommitted Phase 02 work. The publication service, roster route and schema, Alembic env.py and both Phase 02 test files matched the previous QA snapshot byte for byte.

- PostgreSQL 16 and Chrome, two sessions on the only February 2027 draft. Session A opened confirmation at revision 1. Session B removed and restored one assignment, reaching revision 3. A confirmed. The request contained only expected_revision and approval_note. HTTP 200 and a database read confirmed draft 3 was published at revision 3.
- Separate API regression with a different replacement doctor explicitly sent expected_draft_revision 1 after revision 3. HTTP 200 instead of 409.
- The original PostgreSQL empty/populated migration test failed on a percent-encoded socket path with invalid interpolation syntax.
- Additional UI observation in a month with an existing draft. Generating a second draft retained the prior selection, so Publish targeted the older draft. Select the generated ID explicitly and show ID and revision in confirmation.

Check the implementation branch or working directory before repeating. These were targeted tests on disposable copies with fictional data.
