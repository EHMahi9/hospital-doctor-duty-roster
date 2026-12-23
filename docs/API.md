# API Documentation

Base URL: `/api`

Authentication uses a Bearer JWT:

```http
Authorization: Bearer <access_token>
```

## Authentication

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| POST | `/auth/login` | Public | Login and receive JWT (disabled accounts are rejected) |
| POST | `/auth/register` | Disabled (403) | Public self-registration is disabled; use invitations |
| POST | `/auth/accept-invitation` | Public with token | Accept a single-use, expiring invitation and set password |
| GET | `/auth/invitations` | Super Admin, Admin | List invitations within the caller's allowed role scope |
| POST | `/auth/invitations` | Super Admin, Admin | Create an invitation; admins may invite staff/doctor, super admins may also invite admin |
| GET | `/auth/me` | Authenticated | Current user profile |
| POST | `/auth/users` | Super Admin, Admin | Create user account; admin cannot create admin/super_admin |

Invitation tokens are returned once on creation, stored hashed, expire, and can be used once. Doctor invitations include `doctor_id` and link the new login to that existing doctor profile. Expired tokens return `410`, reused/unknown tokens return `404`.

## Doctors

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/doctors` | Super Admin, Admin | Search/filter doctors |
| POST | `/doctors` | Super Admin, Admin | Add doctor; `initial_password` is required only when `create_user_account=true` |
| GET | `/doctors/{doctor_id}` | Super Admin, Admin; own profile for Doctor | Doctor details |
| PATCH | `/doctors/{doctor_id}` | Super Admin, Admin | Edit doctor; deactivation may return `409 FUTURE_DUTIES_EXIST` |
| DELETE | `/doctors/{doctor_id}` | Super Admin, Admin | Deactivate doctor; deactivation may return `409 FUTURE_DUTIES_EXIST` |
| GET | `/doctors/departments` | Authenticated | Department list |
| POST | `/doctors/departments` | Super Admin, Admin | Create department |

Deactivating a doctor with future duties returns:

```json
{
  "detail": {
    "code": "FUTURE_DUTIES_EXIST",
    "message": "Dr. Name has 2 future duties. Reassign them or confirm deactivation to leave them unresolved.",
    "affected_duties": [
      { "assignment_id": 12, "duty_date": "2027-01-05", "duty_type": "Emergency Morning", "shift": "morning" }
    ]
  }
}
```

Retry with `?confirm_deactivation=true` to deactivate and leave the duties unresolved. Linked login accounts are disabled and stay disabled.

## Leaves

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/leaves` | Super Admin, Admin; own records for Doctor | List leaves by doctor/status/date |
| POST | `/leaves` | Super Admin, Admin, Doctor | Apply leave |
| PATCH | `/leaves/{leave_id}/decision` | Super Admin, Admin | Approve/reject a pending leave |
| GET | `/leaves/conflicts` | Super Admin, Admin | Approved leave vs roster conflicts |

Only `pending` leaves can be decided. Repeating a decision returns `409 ALREADY_DECIDED` without creating a duplicate notification. Approving a leave that overlaps an assigned duty returns `409 DUTY_CONFLICT` with `affected_duties`.

## Roster

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/roster` | Authenticated | Monthly roster (minimal projection for non-admin; doctors see own duties) |
| GET | `/roster/revision` | Authenticated | Current revision for a month (`month`, `year`) |
| GET | `/roster/generation-impact` | Super Admin, Admin | Full-month generation impact regardless of UI filters |
| POST | `/roster/generate` | Super Admin, Admin | Generate a draft (kept for client compatibility; does not publish) |
| GET | `/roster/drafts` | Super Admin, Admin | List drafts for a month |
| POST | `/roster/drafts/generate` | Super Admin, Admin | Generate a draft against the current published snapshot without changing published duties |
| GET | `/roster/drafts/{draft_id}` | Super Admin, Admin | Draft details, assignments and published comparison |
| GET | `/roster/drafts/{draft_id}/comparison` | Super Admin, Admin | Added, changed, retained, removed and vacant slots, blockers and workload differences |
| POST | `/roster/drafts/{draft_id}/validate` | Super Admin, Admin | Validate the entire draft against current rules and published revision |
| POST | `/roster/drafts/{draft_id}/edits` | Super Admin, Admin | Resolve draft conflicts with `assign`, `move`, `replace`, `swap` or `remove` |
| POST | `/roster/drafts/{draft_id}/publish` | Super Admin, Admin | Revalidate and atomically publish a draft, creating a traceable version (idempotent retry) |
| GET | `/roster/versions` | Super Admin, Admin | Version history for a month |
| GET | `/roster/versions/{version_id}` | Super Admin, Admin | Version metadata and snapshot |
| POST | `/roster/versions/{version_id}/rollback` | Super Admin, Admin | Restore a historical snapshot as a new traceable revision |
| POST | `/roster/edits/preview` | Super Admin, Admin | Preview an explicit `assign`, `move`, `replace`, or `swap` |
| POST | `/roster/edits` | Super Admin, Admin | Apply an explicit edit atomically with revision checks |
| POST | `/roster/manual-override` | Super Admin, Admin | Safe assign only; `force=true` is rejected with `409 FORCE_DISABLED` |
| GET | `/roster/replacements` | Super Admin, Admin | Eligible replacement candidates using the shared eligibility engine |
| GET | `/roster/conflicts` | Super Admin, Admin | Detect roster conflicts (full month) |
| GET | `/roster/summary` | Super Admin, Admin | Monthly summary statistics (full month) |
| GET | `/roster/export.xlsx` | Super Admin, Admin | Excel export |
| GET | `/roster/export.pdf` | Super Admin, Admin | PDF export |
| GET | `/roster/whatsapp-digest` | Super Admin, Admin | Daily digest text without doctor phone numbers |

### Explicit edits

All edit requests include `operation`, `month`, `year`, and `expected_revision`. Cross-month edits can pass `expected_revisions` keyed as `"YYYY-MM"`; missing keys fall back to `expected_revision`. Edits are revalidated under a transaction and a stale revision returns `409` with structured `conflicts` and `current_revisions`. Blocked edits return `409` with `conflicts` and never delete existing duties.

Preview returns `allowed`, `changed`, `conflicts`, `removed_duties`, `added_duties`, `changed_duties`, `resulting_gaps`, `affected_months`, and `current_revisions`. Preview and cancellation write nothing. A no-op is reported as `changed: false` and does not bump the revision.

Assign example:

```json
{
  "operation": "assign",
  "month": 1,
  "year": 2027,
  "expected_revision": 3,
  "doctor_id": 4,
  "duty_date": "2027-01-12",
  "duty_type": "Emergency Morning",
  "notes": "Synthetic coverage adjustment"
}
```

Move example:

```json
{
  "operation": "move",
  "month": 1,
  "year": 2027,
  "expected_revision": 3,
  "source_assignment_id": 21,
  "duty_date": "2027-01-13",
  "duty_type": "Emergency Morning"
}
```

Replace example:

```json
{
  "operation": "replace",
  "month": 1,
  "year": 2027,
  "expected_revision": 3,
  "source_assignment_id": 21,
  "doctor_id": 7
}
```

Swap example:

```json
{
  "operation": "swap",
  "month": 1,
  "year": 2027,
  "expected_revision": 3,
  "source_assignment_id": 21,
  "target_assignment_id": 22,
  "reason": "Synthetic coverage swap"
}
```

Conflict codes include `STALE_REVISION`, `SLOT_ALREADY_FILLED`, `DOUBLE_DUTY`, `CONSECUTIVE_NIGHT`, `WEEKLY_OFF`, `ON_LEAVE`, `OVERLOADED`, `DOCTOR_INACTIVE`, `FORCE_DISABLED`, and `INVALID_REQUEST`. Consecutive nights are checked across month boundaries in both directions.

### Generation impact

`GET /roster/generation-impact?month=1&year=2027` returns:

```json
{
  "month": 1,
  "year": 2027,
  "total_assignments": 186,
  "manual_overrides": 4,
  "auto_assignments": 182,
  "would_remove": 182,
  "preserved_manual": 4,
  "total_slots": 186,
  "vacant_slots": 0
}
```

### Draft, publication and rollback workflow

1. `POST /roster/drafts/generate` captures the current published revision and snapshot hash, preserves manual overrides when requested, and stores generated assignments in separate draft tables. Published duties, revision, analytics and exports are unchanged.
2. `GET /roster/drafts/{draft_id}/comparison` reports `added`, `changed`, `retained`, `removed`, `vacant`, `workload_differences` and `blocking_reasons`. Unfilled slots include candidate elimination reasons such as `WEEKLY_OFF`, `ON_LEAVE`, `DOUBLE_DUTY`, `OVERLOADED`, `DOCTOR_INACTIVE` and `CONSECUTIVE_NIGHT`.
3. Resolve blockers with `POST /roster/drafts/{draft_id}/edits` using `expected_draft_revision`, or generate a fresh draft if `is_stale` is true.
4. `POST /roster/drafts/{draft_id}/validate` revalidates the entire draft. `POST /roster/drafts/{draft_id}/publish` validates again under the revision lock, replaces only the published month rows atomically, refreshes the ledger, queues notifications and records a `RosterVersion` snapshot. Send `expected_draft_revision` (required, from the reviewed draft) and `expected_revision` (published month). A missing draft revision returns 422. A mismatch returns 409 `STALE_DRAFT_REVISION` with the latest `draft_revision`. Reload the comparison and obtain a new confirmation. A matching retry on an already published draft returns `idempotent_replay: true` without duplicating versions, notifications or revision bumps.
5. `POST /roster/versions/{version_id}/rollback` validates the historical snapshot against current rules, restores it atomically and records a new revision with `kind: "rollback"` and lineage links.

Stale drafts return `409 STALE_DRAFT` with `current_revision` and structured conflicts. Blocked drafts return `409 DRAFT_VALIDATION_FAILED` with conflict details. Concurrent publication attempts against the same month are serialized by the revision row lock; one succeeds and stale competitors fail safely.

### Example Generate Request

```json
{
  "month": 6,
  "year": 2026,
  "overwrite": true,
  "preserve_manual_overrides": true,
  "seed": 202606
}
```

The legacy `/roster/generate` request shape remains accepted and now creates a reviewable draft instead of publishing immediately.

## Analytics

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/analytics/overview` | Super Admin, Admin | Dashboard cards and charts |
| GET | `/analytics/balance-ledger` | Super Admin, Admin | Fairness/workload ledger computed read-only from current summary |

`GET /analytics/balance-ledger` does not write to the database. Ledger rebuilds happen inside roster mutations and include zero-duty doctors while retiring stale rows. `missed_duties` and `overtime_hours` are reported as `0` / `0.0` until contractual targets exist.

## Notifications and Audit

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/notifications` | Authenticated | User notifications |
| POST | `/notifications/shift-reminders` | Super Admin, Admin | Queue duty reminders |
| GET | `/audit` | Super Admin | Audit log search |

## Phase 03 workforce

Dates use the hospital calendar in Asia/Dhaka. All endpoints require a signed-in user. The API prefix is /api.

| Method and URL | Access and behavior |
|---|---|
| GET /workforce/schedule?start=YYYY-MM-DD | Doctor only. Seven dates starting at start or today. The upcoming duty is independent of the displayed week. Only published duties belonging to the linked doctor are returned. |
| GET /workforce/options?source_id=1&day=YYYY-MM-DD | Doctor only. Lists eligible target duties on the preferred day for the caller's offered assignment. |
| POST /workforce/swaps | Doctor only. Send source_id and target_id. Success creates a pending exchange without changing either duty. |
| GET /workforce/swaps | Doctors see exchanges they participate in. Coordinators see the queue. Expired status is computed for open exchanges. |
| PATCH /workforce/swaps/{id} | Send action. Recipient may accept or decline, requester may cancel pending or accepted, admin or super admin may approve or reject accepted exchanges. Only approval edits the roster. |
| PATCH /leaves/{id}/cancel | Doctor may withdraw a pending personal leave request. |
| GET /leaves/{id}/coverage | Coordinator can inspect a pending leave date and the scheduler's ranked candidates. |
| PATCH /leaves/{id}/decision | For combined approval and coverage, submit approved status, replacement_id, assignment_id and expected_revision together. A changed roster or newly ineligible candidate blocks the transaction. |
| GET /notifications | Personal inbox by default. Optional unread, offset and limit filters. |
| PATCH /notifications/{id}/read | Owner only. Stores the first read timestamp without changing delivery status. |

## Roster Assistant

`POST /api/assistant/ask` is authenticated and read-only. Supply a date in the hospital timezone and a short question. A request for a specific vacancy can include the canonical duty type.

```json
{"day":"2027-01-02","message":"Who can cover?","shift":"Emergency Morning","language":"en","draft":false}
```

The response includes the normalized intent, language, effective date, server check time, answer and scoped items. When available it includes a roster link, published revision, draft identity and revision, and candidate workload counts. A gap lookup returns up to six vacancies. Increment offset by six while more is true. A stale draft yields no recommendations. A clarification can have a null intent.

Doctors are limited to personal duties. Staff can read published schedules and vacancies. Draft and eligibility requests require an administrator. Denied requests return 403, invalid input returns 422 and throttled requests return 429. There is no mutation through the assistant endpoint. For an eligible published vacancy the interface previews a normal roster edit and sends it only after explicit confirmation with the original expected revision. See the [Phase 05 handoff](qa/phase05/handoff.md).

## Clinic sessions

Clinic sessions are stored independently from staff duty assignments. The authenticated admin API creates drafts by default. Draft publication does not modify or derive from the internal roster.

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| GET | `/clinic-sessions/admin` | Super Admin, Admin | List sessions with bounded pagination and optional status filter |
| POST | `/clinic-sessions/admin` | Super Admin, Admin | Create a draft clinic session |
| GET | `/clinic-sessions/admin/{session_id}` | Super Admin, Admin | Read session details |
| POST | `/clinic-sessions/admin/{session_id}/preview` | Super Admin, Admin | Preview the patient-safe field projection |
| PATCH | `/clinic-sessions/admin/{session_id}` | Super Admin, Admin | Update with `expected_revision`; published-session edits require a reason |
| POST | `/clinic-sessions/admin/{session_id}/publish` | Super Admin, Admin | Publish with `expected_revision` and explicit `confirm: true` |
| POST | `/clinic-sessions/admin/{session_id}/cancel` | Super Admin, Admin | Cancel with `expected_revision`, confirmation and a public notice |
| GET | `/clinic-sessions/admin/{session_id}/events` | Super Admin, Admin | Read session change history |
| GET | `/public/clinic-sessions` | Anonymous, when enabled | Bounded, read-only published sessions and notices for previously published cancellations |

Anonymous access is enabled by the production environment example at the project owner’s request. Set `ENABLE_PUBLIC_CLINIC_SCHEDULE=false` to hide all sessions. Only explicitly published sessions are listed. Do not publish real clinic hours until the hospital approves public fields, source of truth, publishing responsibility, timezone, patient notice and operational ownership. Public responses omit internal IDs, user IDs, audit fields and private staff details. Public search is limited to session title, location and explicitly public notes. Date ranges are capped at 31 days and each active-session and cancellation-notice page is capped at 100 entries. The two lists have independent offsets.

The current public response does not include doctor or department names because their patient-facing disclosure policy has not been confirmed. Cancellation notices are returned separately from active published sessions. The application currently applies its global `Cache-Control: no-store` policy.
