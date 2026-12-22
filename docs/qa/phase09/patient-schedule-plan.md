# Phase 09 · Patient-facing clinic schedule

**Status:** Proposed implementation plan. No patient feature or patient data has been added.

## 1. Product goal

Help a patient answer three questions before travelling to a clinic.

1. Which department or doctor offers the service I need?
2. When is the next publicly announced outpatient clinic session?
3. Has that session changed, and where should I go or call?

The first release is a public, read-only clinic-hours directory. It does not infer appointment availability from the internal duty rota. An Emergency, Indoor or Night assignment does not mean the doctor is accepting outpatient visits.

## 2. Experience and scope

Create a distinct public route at `/clinic-schedule` with a mobile-first page that is reachable without login. Keep internal staff navigation and doctor self-service unchanged.

### Patient MVP

- Browse active departments and public clinic sessions.
- Search by approved doctor display name, specialty, department and location.
- Filter by department, weekday and session status.
- Show local date, session start/end, timezone, location, public status and last-updated time.
- Show the next seven days by default. Allow a date range no longer than 31 days.
- Show an explicit empty, closed, cancelled or temporarily unavailable state. Never guess a replacement session.
- Offer a phone contact link only when the hospital has approved a public number.
- Link to an existing appointment or contact channel only after the hospital confirms the destination and workflow.
- Provide a clear notice that schedules can change and advise patients to confirm before travel.
- Make Bangla the primary language if the hospital confirms that preference. Provide a complete English/Bangla toggle with translated statuses, labels and accessibility text.

### Later release candidates

- Online appointment request and confirmation.
- Patient accounts, medical history, prescriptions and visit records.
- Queue estimates or “currently seeing patients” indicators.
- SMS or WhatsApp reminders.
- Public individual doctor leave details.

These require separate product, privacy and security review. They are not MVP scope.

## 3. Separation from staff scheduling

Maintain two distinct concepts.

- **Duty assignment** is internal coverage and shift governance.
- **Clinic session** is an approved public promise that a service is available to patients at a stated place and time.

Do not publish an internal assignment automatically. A coordinator or designated publishing role must explicitly create or publish the patient-facing session. Cancelled sessions must be hidden from the active listing and represented by an approved public notice without exposing why a clinician is absent.

An optional future connection can let a coordinator create a proposed clinic-session change from a roster change. It must require review and confirmation. A roster swap, leave request, draft, publication rollback or doctor deactivation must never silently change patient-facing clinic hours.

## 4. Proposed data model

Create a new `clinic_sessions` table through an Alembic migration. Confirm fields and retention with the hospital before implementation.

| Field | Purpose |
|---|---|
| id | Stable internal identifier |
| department_id | Required department relationship |
| doctor_id | Optional clinician relationship when the session is doctor-specific |
| display_title | Approved public service/session title |
| starts_at, ends_at | Timezone-aware session boundaries |
| timezone | IANA timezone, initially expected to be Asia/Dhaka after confirmation |
| location_name | Approved clinic, building or room label |
| status | draft, published, cancelled or completed |
| public_note | Short reviewed information for patients, length-limited |
| published_at, published_by_id | Traceable release metadata |
| cancelled_at, cancelled_by_id | Traceable cancellation metadata |
| created_at, updated_at | Audit and freshness |
| revision | Optimistic concurrency token for edits |

Use database constraints to require end after start, allowed state transitions and valid parent relationships. Define whether overlapping sessions are permitted per doctor, room and department. Avoid storing patient identity or health information in this table.

Retain history in an audit/version table or immutable audit events. Define a retention period. Do not delete published history needed for audit unless retention policy authorizes it.

## 5. Public data contract

Add a dedicated public read endpoint such as `GET /api/public/clinic-sessions`.

Allow bounded, validated parameters for date range, department, approved doctor search, language and pagination. Return only published future/current sessions and explicitly public fields. Set a maximum page size. Include `timezone`, `last_updated` and an API schema/version marker.

Example shape.

```json
{
  "timezone": "Asia/Dhaka",
  "last_updated": "2026-12-22T08:00:00Z",
  "sessions": [
    {
      "id": 42,
      "department": "Cardiology",
      "doctor_name": "Dr. Example",
      "title": "Outpatient clinic",
      "starts_at": "2027-01-04T09:00:00+06:00",
      "ends_at": "2027-01-04T13:00:00+06:00",
      "location": "Outpatient Building, Room 3",
      "status": "published",
      "public_note": null
    }
  ]
}
```

Never return doctor phone/email from the general staff directory, private notes, leave reason/status, account identity, audit metadata, draft sessions or unpublished changes. Use a specific public response schema instead of serializing ORM objects. Return an empty list if no published sessions exist. Validate dates against the hospital’s approved timezone and reject excessive ranges.

The endpoint should remain read-only, rate-limited at the trusted edge, cacheable only for a short approved interval and purge/invalidate cache on publish/cancel. Consider ETag support. Do not expose a unique roster revision if it could reveal internal activity.

## 6. Roles and permissions

| Role | Read public schedule | Create/edit draft session | Publish/cancel | View private staff rota |
|---|---:|---:|---:|---:|
| Anonymous patient | Yes, public fields only | No | No | No |
| Doctor | Yes | No in MVP | No | Existing own schedule only |
| Staff | Yes | Only if explicitly authorized later | No by default | Existing role scope |
| Admin | Yes | Yes | Yes, if hospital approves | Existing admin scope |
| Super admin | Yes | Yes | Yes | Existing elevated scope |

Authorization must be enforced by the API on every write. UI-only hiding is insufficient. Create separate request/response schemas for public and administrative routes.

## 7. Admin workflow

Add a dedicated “Clinic sessions” admin area, separate from roster generation/publication.

1. Coordinator creates a draft session from a department, optional doctor, approved hours and location.
2. The form validates timezone, duration, overlap policy and public text.
3. Coordinator previews exactly what anonymous users will see.
4. Authorized user publishes with expected revision and receives a confirmation.
5. Edits to published data require a reason and create an audit event/version.
6. Cancellation requires confirmation and a reviewed public notice. Internal reasons stay private.
7. A history view shows who changed the session and when. Rollback creates a new version.

Do not add one-click bulk publication in the first iteration. Provide a confirmation for destructive, public-facing changes.

## 8. Frontend and accessibility

Use the existing DutyRoster design system, but add a public page layout that does not require the authenticated AppShell. Provide a prominent “Clinic schedule” entry from the portfolio/public landing only if the site is intentionally patient-accessible.

Acceptance for UX.

- Useful at 320, 360, 390, 768, 1024 and 1440 CSS pixels with no page-level horizontal scrolling.
- Search/filter controls have labels, keyboard support and visible focus.
- Session cards use semantic dates and announce cancellations/statuses to assistive technology.
- Text meets WCAG 2.2 AA contrast. Status is not communicated by color alone.
- Reduced-motion setting is respected. No auto-advancing carousel or flashing status.
- Screen-reader date/time output includes timezone context.
- Provide print-friendly session details without internal application navigation.

## 9. Security, privacy and abuse controls

- Publish a data inventory and approve every patient-visible field with the hospital.
- Keep the public endpoint out of staff/private serializers.
- Apply conservative request limits and reject oversized search/date input.
- Escape and length-limit public notes. Do not render arbitrary Markdown/HTML.
- Use CSP and the existing secure response headers. Set the cache policy intentionally.
- Add audit events for create, edit, publish, cancel and rollback. Do not put sensitive notes into logs.
- Avoid tracking patient searches by identity. Set analytics to aggregate only if approved.
- Confirm anti-enumeration and doctor-display-name policy. Do not publish personal phone numbers without explicit consent and approval.
- Conduct a threat/privacy review before public exposure. Monitor abnormal traffic, but avoid logging patient queries verbatim.

## 10. Observability and operations

Add metrics for public requests, latency, cache hit rate, 4xx/5xx and publication/cancellation counts without personal search content. Establish alerts and owner escalation. Add a maintenance state that communicates unavailability without displaying stale sessions as current. Document a rapid “hide all public sessions” operational action with authorization and audit.

Before launch, agree on uptime expectation, data owner, after-hours schedule-update ownership and how emergency closures are communicated. A schedule that is technically available but stale can cause patient harm and lost travel time.

## 11. Implementation tickets and order

### P09-0 · Confirm policy and source of truth

Hospital owner confirms public fields, timezone, departments, clinic hours, staff roles, overlap rules, closure process, languages, contact/booking links, retention and schedule owner. **Blocker:** do not publish an empty or fabricated real-hospital schedule.

### P09-1 · Schema and migration

Add clinic-session state model, migration, constraints, revision handling and audit trail. Test upgrade from the latest production schema and recovery to a fresh restored database.

### P09-2 · Admin session management

Add draft CRUD, validation, conflict/overlap checks, preview, publish, cancel, revision conflicts, audit and history. Add strict role tests and concurrency coverage.

### P09-3 · Safe public API

Add bounded public listing/search endpoint, explicit projection, cache/ETag behavior, cancellation semantics, rate-limit policy and generated API documentation. Test that private fields never appear.

### P09-4 · Patient web experience

Add responsive bilingual public route, search/filter, date range, session details, status notices, last-updated state and accessibility behavior.

### P09-5 · Security, accessibility and performance review

Run role matrix, privacy projection tests, abuse/rate-limit tests, keyboard and screen-reader checks, contrast review, mobile Chrome/Firefox/Safari checks and load tests. Validate cache invalidation immediately after changes.

### P09-6 · Staging data and clinic acceptance

Populate only hospital-approved sample public sessions in a separate staging environment. Coordinator verifies the public display against the approved source. Record sign-off, restore proof, monitoring and rollback. Promote only after those checks pass.

## 12. Test plan

### Backend

- Anonymous reads return only published, in-range sessions.
- Draft, cancelled and future-unpublished sessions are excluded.
- Cross-tenant and role checks remain effective if tenant support is later added.
- Public response omits IDs/fields that expose private schedules, phone/email, leave, notes, audit and accounts.
- Date boundaries, leap day, timezone/DST rules, midnight and end-before-start are covered.
- Overlap policy and concurrent updates are deterministic and revision-safe.
- Publish/cancel audit entries are single and traceable. Repeated decisions are idempotent or rejected safely.
- Cache invalidates on publish/cancel. Public requests are bounded and rate-limited.
- Migration up/down or forward-recovery and backup restore are tested on PostgreSQL 16.

### Browser

- Anonymous patient can reach and search public sessions without a token.
- Login and invitation flows remain unchanged.
- Patient page never shows admin actions or staff-only data.
- Admin creates, previews, publishes, edits, cancels and reviews history.
- Another session making a stale edit receives a clear conflict and cannot overwrite newer data.
- Test desktop/mobile widths, keyboard-only path, reduced motion, language switch, offline/error state and deep-link refresh.

## 13. Release gates and rollback

Do not enable public access until a designated hospital owner approves the policy, initial dataset, translations, contact details and cancellation process. Staging must demonstrate correct schedule accuracy, backup restore and monitoring. Keep a feature flag that disables all public sessions without deleting the records. Roll back by disabling the public listing, then revert application code only if the migration is backward-compatible. Preserve published history and audit records.

## 14. Decisions required before implementation

1. Is the goal outpatient clinic hours, doctor presence, appointment availability, or all three? Recommended first scope is outpatient clinic hours.
2. What approved source owns sessions and how often is it updated?
3. Which doctor names, departments, rooms and contacts may be public?
4. Who authors, publishes and cancels? Who is on call to correct stale information?
5. Does the patient need to book, or only view and call?
6. Which languages and exact local timezone are required?
7. What cancellation notice and fallback contact are approved?
8. What public cache duration and availability target are acceptable?
9. What data retention and audit period does the hospital require?
10. What written patient/privacy review and hospital sign-off are required?
