# Hospital Duty Roster

## Project context

This repository contains a hospital staff duty-roster application with a Python/FastAPI backend and a React/TypeScript frontend. The internal roster governs staff coverage. Any patient-facing clinic schedule is a separate public product concept and must not be inferred from staff duty assignments.

## Read before making changes

- Start with [the engineering and QA handoff](docs/ENGINEERING_AUDIT.md) for architecture, existing behavior and release checks.
- For the proposed patient-facing clinic schedule, read [the Phase 09 patient schedule plan](docs/qa/phase09/patient-schedule-plan.md) before implementation. It is a proposal and implementation guide, not evidence that the feature already exists.
- Inspect current code, migrations, tests and git status before selecting work. Preserve unrelated local changes.

## Engineering rules

- Keep internal duty assignments and public clinic sessions as separate concepts and data flows. Never automatically expose a staff roster, duty, leave, or internal note to patients.
- Treat the patient schedule plan's unanswered hospital-policy questions as release blockers for the corresponding public behavior. Do not fabricate hospital contacts, approved clinician names, appointment workflows, translations, locations, or availability.
- Public endpoints must return only explicitly approved, published fields. Apply bounded query ranges and pagination, validate inputs, and avoid exposing private identifiers, contact details, absence reasons, audit data or account information.
- Use timezone-aware dates. Confirm the hospital's timezone and overlap policy rather than silently assuming them in production behavior.
- Preserve existing authentication, role boundaries, audit behavior, revision checks and migration conventions. Make schedule changes traceable and require authorized human review before publication.
- Use fictional fixtures and isolated databases for development, demos and tests. Never include credentials or real personnel/patient data in logs, screenshots, prompts, commits or fixtures.
- Do not read, print, copy or commit secrets from `.env` or other credential stores. Use documented environment variable names and `.env.example` only.
- Keep changes focused. Do not deploy, modify live rosters, publish patient-facing data, or contact external services as part of implementation unless the user explicitly requests that action.

## Verification expectations

- Run relevant backend tests, frontend lint/typecheck/build, and migration checks for changed code. Prefer PostgreSQL verification when the change affects database locking, constraints or migrations. Report checks that could not be run and why.
- For public-facing UI, verify anonymous access, role separation, mobile and desktop layouts, keyboard accessibility, empty/error/cancelled states and deep-link refresh.
- Add regression tests for authorization, data projection, date/time boundaries, stale revisions, cancellation and audit behavior as applicable.
- Before completion, review the diff and report files changed, behavior delivered, commands and results, unresolved policy decisions, and remaining limitations.

## Patient schedule implementation scope

The recommended first release is a public, read-only directory of explicitly published outpatient clinic sessions. Online booking, patient accounts, medical records, queue estimates, reminders, and public leave details are outside MVP and need separate product/privacy/security review. A public schedule must be disabled by default until an authorized hospital owner approves the data source, visible fields, publishing responsibility, contact workflow, language, timezone, cancellation notice and privacy review.
