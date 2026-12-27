# Role × Feature Authorization Matrix

Roles: `SA` (super_admin), `A` (admin), `D` (doctor), `S` (staff), `anon` (unauthenticated).

Legend: permitted roles are listed per feature; `auth` means any authenticated user; `-` means denied.

| # | Feature | Endpoint(s) | SA | A | D | S | anon |
|---|---|---|---|---|---|---|---|
| 1 | Auth | `POST /auth/login` | - | - | - | - | yes |
| 2 | Auth | `POST /auth/register` | - | - | - | - | - (disabled) |
| 3 | Auth | `POST /auth/accept-invitation` | - | - | - | - | yes |
| 4 | Auth | `GET /auth/me` | auth | auth | auth | auth | - |
| 5 | Auth | `POST /auth/invitations` | yes | yes | - | - | - |
| 6 | Auth | `GET /auth/invitations` | yes | yes | - | - | - |
| 7 | Auth | `POST /auth/users` | yes | yes | - | - | - (SA-only for admin roles) |
| 8 | Doctors | `GET /doctors/departments` | auth | auth | auth | auth | - |
| 9 | Doctors | `POST /doctors/departments` | yes | yes | - | - | - |
| 10 | Doctors | `GET /doctors` | auth | auth | auth | auth | - |
| 11 | Doctors | `POST /doctors` | yes | yes | - | - | - |
| 12 | Doctors | `GET /doctors/{id}` | auth | auth | auth | auth | - |
| 13 | Doctors | `PATCH /doctors/{id}` | yes | yes | - | - | - |
| 14 | Doctors | `DELETE /doctors/{id}` | yes | yes | - | - | - |
| 15 | Leaves | `GET /leaves` | auth | auth | auth | auth (staff sees none) | - |
| 16 | Leaves | `POST /leaves` | auth | auth | D | S (denied) | - |
| 17 | Leaves | `PATCH /leaves/{id}/decision` | yes | yes | - | - | - |
| 18 | Leaves | `PATCH /leaves/{id}/cancel` | - | - | D | - | - |
| 19 | Leaves | `GET /leaves/{id}/coverage` | yes | yes | - | - | - |
| 20 | Leaves | `GET /leaves/conflicts` | yes | yes | - | - | - |
| 21 | Notifications | `GET /notifications` | auth | auth | auth | auth | - |
| 22 | Notifications | `PATCH /notifications/{id}/read` | auth | auth | auth | auth (own only) | - |
| 23 | Notifications | `POST /notifications/shift-reminders` | yes | yes | - | - | - |
| 24 | Roster | `GET /roster` (month duties) | auth | auth | D (own only) | auth | - |
| 25 | Roster | `GET /roster/revision` | auth | auth | auth | auth | - |
| 26 | Roster | `GET /roster/generation-impact` | yes | yes | - | - | - |
| 27 | Roster | `POST /roster/generate` | yes | yes | - | - | - |
| 28 | Roster | `GET /roster/drafts` | yes | yes | - | - | - |
| 29 | Roster | `POST /roster/drafts/generate` | yes | yes | - | - | - |
| 30 | Roster | `GET /roster/drafts/{id}`, `/comparison` | yes | yes | - | - | - |
| 31 | Roster | `POST /roster/drafts/{id}/validate`, `/edits`, `/publish` | yes | yes | - | - | - |
| 32 | Roster | `GET /roster/versions`, `/versions/{id}` | yes | yes | - | - | - |
| 33 | Roster | `POST /roster/versions/{id}/rollback` | yes | yes | - | - | - |
| 34 | Roster | `POST /roster/edits/preview`, `POST /roster/edits`, `POST /roster/manual-override` | yes | yes | - | - | - |
| 35 | Roster | `GET /roster/replacements` | yes | yes | - | - | - |
| 36 | Roster | `GET /roster/whatsapp-digest` | yes | yes | - | - | - |
| 37 | Roster | `GET /roster/conflicts` | yes | yes | - | - | - |
| 38 | Roster | `GET /roster/summary` | yes | yes | - | - | - |
| 39 | Roster | `GET /roster/export.xlsx`, `/export.pdf` | yes | yes | - | - | - |
| 40 | Workforce | `GET /workforce/schedule` | - | - | D | - | - |
| 41 | Workforce | `GET /workforce/options` | - | - | D | - | - |
| 42 | Workforce | `GET /workforce/swaps` | participants (D,A,SA) | participants | participants | - | - |
| 43 | Workforce | `POST /workforce/swaps` | - | - | D | - | - |
| 44 | Workforce | `PATCH /workforce/swaps/{id}` | participants | participants | participants | - | - |
| 45 | Clinic Sessions (admin) | `/clinic-sessions/admin*` (all) | yes | yes | - | - | - |
| 46 | Clinic Sessions (public) | `GET /public/clinic-sessions` | anon | anon | anon | anon | yes |
| 47 | Analytics | `GET /analytics/overview`, `GET /analytics/balance-ledger` | yes | yes | - | - | - |
| 48 | Audit | `GET /audit` | yes | - | - | - | - |
| 49 | Assistant | `POST /assistant/ask` | auth | auth | auth | auth | - |
| 50 | Health | `/health`, `/ready` | - | - | - | - | yes |

## Observations / Potential Issues

1. **Staff visibility on roster**: `GET /roster` does not restrict staff to an operational subset; staff can see all published duty rows (names without contact info). Verify this matches the intended staff boundary.
2. **Staff notifications**: `GET /notifications` with default `mine=True` shows all notifications to staff; verify intended behavior.
3. **Doctor roster view**: doctors only see their own duties on `GET /roster`; staff see all (see 1).
4. No missing route-level role guards were found in the static scan: every management endpoint has an explicit `require_roles`/`get_current_user` dependency, and public clinic schedule is intentionally anonymous.

All other cross-role and per-feature behaviors are covered by the backend regression suites (Phase 01, 02, 09), which pass on SQLite and PostgreSQL.

## Notes

- `POST /auth/invitations` and `POST /auth/users`: `SA` may create any role; `A` may create only non-privileged roles (staff/doctor). Attempts to create an admin role as `A` return `403`.
- `GET /roster`: doctors see only their own published duties; staff and admins see all published duties in the selected month (staff rows omit contact details).
- `GET /leaves`: staff receive an empty list; doctors see only their own leaves.
- `GET /notifications`: the default `mine=True` returns all notifications to staff; pass `mine=false` to restrict to the caller's notifications.
