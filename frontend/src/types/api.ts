export type UserRole = "super_admin" | "admin" | "doctor" | "staff";
export type PreferredShift = "morning" | "evening" | "night" | "flexible";
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
export type LeaveType = "casual" | "sick" | "earned" | "training" | "other";
export type DutyType =
  | "Emergency Morning"
  | "Emergency Evening"
  | "Emergency Night"
  | "Indoor Morning"
  | "Indoor Night"
  | "Outdoor";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in_minutes: number;
  user: User;
}

export interface InvitationPayload {
  email: string;
  role: UserRole;
  doctor_id?: number;
  expires_hours?: number;
}

export interface InvitationResponse {
  id: number;
  email: string;
  role: UserRole;
  doctor_id: number | null;
  expires_at: string;
  used_at: string | null;
  created_at: string;
  invite_token: string | null;
}

export interface AcceptInvitationPayload {
  token: string;
  password: string;
  full_name?: string;
}

export interface Department {
  id: number;
  name: string;
  code: string;
  is_active: boolean;
}

export interface Doctor {
  id: number;
  name: string;
  email: string;
  phone: string;
  department_id: number;
  department: Department;
  designation: string;
  max_monthly_duty: number;
  preferred_shift: PreferredShift;
  weekly_off_day: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface DoctorCreatePayload extends Partial<Doctor> {
  initial_password?: string;
  create_user_account?: boolean;
}

export interface LeaveRequest {
  id: number;
  doctor_id: number;
  leave_date: string;
  leave_type: LeaveType;
  reason: string;
  status: LeaveStatus;
  reviewed_by_id?: number | null;
  reviewed_at?: string | null;
  created_at: string;
  doctor: Doctor;
}

export interface RosterDoctor {
  id: number;
  name: string;
  email: string | null;
  phone: string | null;
  designation: string;
  is_active: boolean;
  department: Department;
}

export interface DutyAssignment {
  id: number;
  doctor_id: number;
  duty_date: string;
  duty_type: DutyType;
  shift: "morning" | "evening" | "night" | "outdoor";
  is_manual_override: boolean;
  source: string;
  notes?: string | null;
  created_at: string;
  doctor: RosterDoctor;
}

export interface RosterCandidateReason {
  doctor_id: number;
  doctor_name: string;
  reasons: Array<{ code: string; message: string }>;
}

export interface RosterConflict {
  code: string;
  severity: "low" | "medium" | "high";
  message: string;
  duty_date?: string | null;
  duty_type?: DutyType | null;
  doctor_id?: number | null;
  doctor_name?: string | null;
  assignment_id?: number | null;
  expected_revision?: number | null;
  current_revision?: number | null;
  blocking_reasons?: RosterCandidateReason[];
  candidate_reasons?: RosterCandidateReason[];
}

export type RosterEditOperation = "assign" | "move" | "replace" | "swap";

export interface RosterEditPayload {
  operation: RosterEditOperation;
  month: number;
  year: number;
  expected_revision: number;
  expected_revisions?: Record<string, number> | null;
  doctor_id?: number | null;
  duty_date?: string | null;
  duty_type?: DutyType | null;
  source_assignment_id?: number | null;
  target_assignment_id?: number | null;
  notes?: string | null;
  reason?: string | null;
}

export interface RosterEditPreview {
  operation: string;
  allowed: boolean;
  changed: boolean;
  conflicts: RosterConflict[];
  removed_duties: Array<Record<string, unknown>>;
  added_duties: Array<Record<string, unknown>>;
  changed_duties: Array<Record<string, unknown>>;
  resulting_gaps: Array<Record<string, unknown>>;
  affected_months: Array<Record<string, unknown>>;
  current_revisions: Record<string, number>;
  message: string;
}

export interface RosterEditResponse {
  operation: string;
  changed: boolean;
  revisions: Record<string, number>;
  assignments: DutyAssignment[];
  preview: RosterEditPreview;
}

export interface RosterRevision {
  month: number;
  year: number;
  revision: number;
  updated_at: string | null;
}

export interface RosterGenerationImpact {
  month: number;
  year: number;
  total_assignments: number;
  manual_overrides: number;
  auto_assignments: number;
  would_remove: number;
  preserved_manual: number;
  total_slots: number;
  vacant_slots: number;
}

export interface DashboardOverview {
  total_doctors: number;
  total_duties: number;
  emergency_duty_count: number;
  indoor_duty_count: number;
  outdoor_duty_count: number;
  upcoming_leaves: number;
  workload_analytics: Array<Record<string, number | string | null>>;
  duty_mix: Array<{ name: string; value: number }>;
  leave_status: Array<{ status: LeaveStatus; count: number }>;
}

export interface MonthlySummary {
  month: number;
  year: number;
  total_duties: number;
  emergency_duties: number;
  indoor_duties: number;
  outdoor_duties: number;
  night_duties: number;
  overtime_hours: number;
  by_doctor: Array<Record<string, number | string | null>>;
}

export interface BalanceLedger {
  doctor_id: number;
  doctor_name: string;
  month: number;
  year: number;
  emergency_count: number;
  indoor_count: number;
  outdoor_count: number;
  night_count: number;
  total_duties: number;
  extra_duties: number;
  missed_duties: number;
  overtime_hours: number;
  fairness_score: number;
  workload_score: number;
}

export interface ReplacementCandidate {
  doctor_id: number;
  doctor_name: string;
  department: string;
  designation: string;
  monthly_duties: number;
  max_monthly_duty: number;
  night_duties: number;
  preferred_shift: PreferredShift;
  suitability_score: number;
}

export interface WhatsAppDigestResponse {
  target_date: string;
  clinic_name: string;
  lang: "bn" | "en";
  assignment_count: number;
  message: string;
}

export interface RosterDraft {
  id: number;
  month: number;
  year: number;
  status: "draft" | "validated" | "blocked" | "published" | string;
  draft_revision: number;
  base_revision: number;
  base_snapshot_hash: string | null;
  seed: number | null;
  created_by_id: number | null;
  created_at: string;
  updated_at: string;
  validated_by_id: number | null;
  validated_at: string | null;
  published_by_id: number | null;
  published_at: string | null;
  published_version_id: number | null;
  summary_json: Record<string, unknown> | null;
  validation_json: Record<string, unknown> | null;
  current_revision: number | null;
  is_stale: boolean | null;
}

export interface RosterDraftAssignment {
  id: number;
  doctor_id: number;
  duty_date: string;
  duty_type: DutyType;
  shift: "morning" | "evening" | "night" | "outdoor";
  is_manual_override: boolean;
  source: string;
  notes?: string | null;
  created_at: string;
  doctor: RosterDoctor;
}

export interface RosterDraftComparison {
  draft_id: number;
  month: number;
  year: number;
  status: string;
  draft_revision: number;
  base_revision: number;
  current_revision: number;
  is_stale: boolean;
  counts: {
    added: number;
    changed: number;
    retained: number;
    removed: number;
    vacant: number;
    total_slots: number;
  };
  added: Array<Record<string, unknown>>;
  changed: Array<Record<string, unknown>>;
  retained: Array<Record<string, unknown>>;
  removed: Array<Record<string, unknown>>;
  vacant: Array<Record<string, unknown>>;
  workload_differences: Array<Record<string, unknown>>;
  blocking_reasons: RosterConflict[];
  validation: { valid: boolean; conflicts: RosterConflict[] };
}

export interface RosterDraftDetail {
  draft: RosterDraft;
  assignments: RosterDraftAssignment[];
  comparison: RosterDraftComparison;
}

export type RosterDraftEditOperation = "assign" | "move" | "replace" | "swap" | "remove";

export interface RosterDraftEditPayload {
  operation: RosterDraftEditOperation;
  expected_draft_revision?: number | null;
  doctor_id?: number | null;
  duty_date?: string | null;
  duty_type?: DutyType | null;
  source_draft_assignment_id?: number | null;
  target_draft_assignment_id?: number | null;
  notes?: string | null;
}

export interface RosterDraftEditResponse {
  allowed: boolean;
  changed: boolean;
  conflicts: RosterConflict[];
  message: string;
  draft: RosterDraft;
  comparison: RosterDraftComparison;
  assignments: RosterDraftAssignment[];
}

export interface RosterVersion {
  id: number;
  month: number;
  year: number;
  revision: number;
  kind: string;
  draft_id: number | null;
  published_by_id: number | null;
  published_by_name: string | null;
  published_at: string;
  reason: string | null;
  rollback_of_version_id: number | null;
  source_version_id: number | null;
  assignment_count: number;
  summary_json: Record<string, unknown> | null;
  is_current: boolean;
}

export interface RosterPublicationResponse {
  draft: RosterDraft;
  version: RosterVersion;
  comparison: RosterDraftComparison;
  idempotent_replay: boolean;
}

export interface RosterRollbackResponse {
  version: RosterVersion;
  restored_from: RosterVersion;
  notifications_queued: number;
}

export interface PublicClinicSession {
  title: string;
  starts_at: string;
  ends_at: string;
  timezone: string;
  location: string;
  status: "published";
  public_note: string | null;
}

export interface PublicClinicCancellation {
  title: string;
  starts_at: string;
  timezone: string;
  location: string;
  status: "cancelled";
  public_notice: string;
}

export interface PublicClinicSchedule {
  schema_version: string;
  generated_at: string;
  last_updated: string;
  next_offset: number | null;
  cancellations_next_offset: number | null;
  sessions: PublicClinicSession[];
  cancellations: PublicClinicCancellation[];
}


export type ClinicSessionStatus = "draft" | "published" | "cancelled" | "completed";

export interface ClinicSessionAdmin {
  id: number;
  department_id: number;
  doctor_id: number | null;
  display_title: string;
  starts_at: string;
  ends_at: string;
  timezone: string;
  location_name: string;
  status: ClinicSessionStatus;
  public_note: string | null;
  revision: number;
  created_by_id: number | null;
  updated_by_id: number | null;
  published_by_id: number | null;
  published_at: string | null;
  cancelled_by_id: number | null;
  cancelled_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ClinicSessionPayload {
  department_id: number;
  doctor_id: number | null;
  display_title: string;
  starts_at: string;
  ends_at: string;
  timezone: string;
  location_name: string;
  public_note: string | null;
}

export interface ClinicSessionEvent {
  id: number;
  action: string;
  actor_id: number | null;
  revision: number;
  change_reason: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
}
