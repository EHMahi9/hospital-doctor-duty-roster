-- Reference PostgreSQL schema for Hospital Duty Roster.
-- Authoritative incremental history lives in backend/alembic/versions/.
-- All timestamps are stored as timezone-aware UTC values (TIMESTAMPTZ).

CREATE TYPE user_role AS ENUM ('super_admin', 'admin', 'doctor', 'staff');
CREATE TYPE preferred_shift AS ENUM ('morning', 'evening', 'night', 'flexible');
CREATE TYPE duty_type AS ENUM (
  'Emergency Morning',
  'Emergency Evening',
  'Emergency Night',
  'Indoor Morning',
  'Indoor Night',
  'Outdoor'
);
CREATE TYPE shift_type AS ENUM ('morning', 'evening', 'night', 'outdoor');
CREATE TYPE leave_status AS ENUM ('pending', 'approved', 'rejected', 'cancelled');
CREATE TYPE leave_type AS ENUM ('casual', 'sick', 'earned', 'training', 'other');
CREATE TYPE notification_status AS ENUM ('pending', 'sent', 'failed');
CREATE TYPE notification_channel AS ENUM ('email', 'system');

CREATE TABLE departments (
  id SERIAL PRIMARY KEY,
  name VARCHAR(120) NOT NULL UNIQUE,
  code VARCHAR(30) NOT NULL UNIQUE,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  email VARCHAR(255) NOT NULL UNIQUE,
  full_name VARCHAR(160) NOT NULL,
  hashed_password VARCHAR(255) NOT NULL,
  role user_role NOT NULL DEFAULT 'staff',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE doctors (
  id SERIAL PRIMARY KEY,
  user_id INTEGER UNIQUE REFERENCES users(id),
  name VARCHAR(160) NOT NULL,
  email VARCHAR(255) NOT NULL UNIQUE,
  phone VARCHAR(40) NOT NULL,
  department_id INTEGER NOT NULL REFERENCES departments(id),
  designation VARCHAR(120) NOT NULL,
  max_monthly_duty INTEGER NOT NULL DEFAULT 12,
  preferred_shift preferred_shift NOT NULL DEFAULT 'flexible',
  weekly_off_day VARCHAR(12) NOT NULL DEFAULT 'Friday',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE invitations (
  id SERIAL PRIMARY KEY,
  email VARCHAR(255) NOT NULL,
  role user_role NOT NULL,
  doctor_id INTEGER UNIQUE REFERENCES doctors(id),
  token_hash VARCHAR(64) NOT NULL UNIQUE,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,
  created_by_id INTEGER REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE leave_requests (
  id SERIAL PRIMARY KEY,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id),
  leave_date DATE NOT NULL,
  leave_type leave_type NOT NULL DEFAULT 'casual',
  reason TEXT NOT NULL,
  status leave_status NOT NULL DEFAULT 'pending',
  requested_by_id INTEGER REFERENCES users(id),
  reviewed_by_id INTEGER REFERENCES users(id),
  reviewed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE roster_runs (
  id SERIAL PRIMARY KEY,
  month INTEGER NOT NULL,
  year INTEGER NOT NULL,
  generated_by_id INTEGER REFERENCES users(id),
  status VARCHAR(40) NOT NULL DEFAULT 'completed',
  seed INTEGER,
  summary_json JSON,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE roster_revisions (
  id SERIAL PRIMARY KEY,
  month INTEGER NOT NULL,
  year INTEGER NOT NULL,
  revision INTEGER NOT NULL DEFAULT 0,
  updated_by_id INTEGER REFERENCES users(id),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_roster_revision_period UNIQUE (month, year)
);

CREATE TABLE duty_assignments (
  id SERIAL PRIMARY KEY,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id),
  duty_date DATE NOT NULL,
  duty_type duty_type NOT NULL,
  shift shift_type NOT NULL,
  roster_run_id INTEGER REFERENCES roster_runs(id),
  is_manual_override BOOLEAN NOT NULL DEFAULT FALSE,
  source VARCHAR(40) NOT NULL DEFAULT 'auto',
  notes VARCHAR(255),
  created_by_id INTEGER REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_doctor_one_duty_per_day UNIQUE (doctor_id, duty_date),
  CONSTRAINT uq_roster_slot_once UNIQUE (duty_date, duty_type)
);

CREATE TABLE balance_ledgers (
  id SERIAL PRIMARY KEY,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id),
  month INTEGER NOT NULL,
  year INTEGER NOT NULL,
  emergency_count INTEGER NOT NULL DEFAULT 0,
  indoor_count INTEGER NOT NULL DEFAULT 0,
  outdoor_count INTEGER NOT NULL DEFAULT 0,
  night_count INTEGER NOT NULL DEFAULT 0,
  total_duties INTEGER NOT NULL DEFAULT 0,
  extra_duties INTEGER NOT NULL DEFAULT 0,
  missed_duties INTEGER NOT NULL DEFAULT 0,
  overtime_hours DOUBLE PRECISION NOT NULL DEFAULT 0,
  fairness_score DOUBLE PRECISION NOT NULL DEFAULT 100,
  workload_score DOUBLE PRECISION NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_balance_doctor_month UNIQUE (doctor_id, month, year)
);

CREATE TABLE audit_logs (
  id SERIAL PRIMARY KEY,
  actor_id INTEGER REFERENCES users(id),
  action VARCHAR(80) NOT NULL,
  entity_type VARCHAR(80) NOT NULL,
  entity_id VARCHAR(80),
  metadata_json JSON,
  ip_address VARCHAR(80),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE swap_requests (
  id SERIAL PRIMARY KEY,
  requester_id INTEGER NOT NULL REFERENCES doctors(id),
  recipient_id INTEGER NOT NULL REFERENCES doctors(id),
  offered JSON NOT NULL,
  requested JSON NOT NULL,
  status VARCHAR(20) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX ix_swap_requests_requester_id ON swap_requests(requester_id);
CREATE INDEX ix_swap_requests_recipient_id ON swap_requests(recipient_id);

CREATE TABLE notifications (
  read_at TIMESTAMPTZ,
  id SERIAL PRIMARY KEY,
  user_id INTEGER REFERENCES users(id),
  title VARCHAR(160) NOT NULL,
  message TEXT NOT NULL,
  channel notification_channel NOT NULL DEFAULT 'system',
  status notification_status NOT NULL DEFAULT 'pending',
  scheduled_at TIMESTAMPTZ,
  sent_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE roster_drafts (
  id SERIAL PRIMARY KEY,
  month INTEGER NOT NULL,
  year INTEGER NOT NULL,
  status VARCHAR(40) NOT NULL DEFAULT 'draft',
  draft_revision INTEGER NOT NULL DEFAULT 1,
  base_revision INTEGER NOT NULL DEFAULT 0,
  base_snapshot_hash VARCHAR(64),
  seed INTEGER,
  created_by_id INTEGER REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  validated_by_id INTEGER REFERENCES users(id),
  validated_at TIMESTAMPTZ,
  published_by_id INTEGER REFERENCES users(id),
  published_at TIMESTAMPTZ,
  published_version_id INTEGER,
  summary_json JSON,
  validation_json JSON
);

CREATE TABLE roster_versions (
  id SERIAL PRIMARY KEY,
  month INTEGER NOT NULL,
  year INTEGER NOT NULL,
  revision INTEGER NOT NULL,
  kind VARCHAR(30) NOT NULL DEFAULT 'publication',
  draft_id INTEGER REFERENCES roster_drafts(id),
  published_by_id INTEGER REFERENCES users(id),
  published_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  reason VARCHAR(500),
  rollback_of_version_id INTEGER REFERENCES roster_versions(id),
  source_version_id INTEGER REFERENCES roster_versions(id),
  snapshot_json JSON NOT NULL,
  summary_json JSON,
  CONSTRAINT uq_roster_version_period_revision UNIQUE (month, year, revision)
);

ALTER TABLE roster_drafts
  ADD CONSTRAINT fk_roster_drafts_published_version_id
  FOREIGN KEY (published_version_id) REFERENCES roster_versions(id);

CREATE TABLE roster_draft_assignments (
  id SERIAL PRIMARY KEY,
  draft_id INTEGER NOT NULL REFERENCES roster_drafts(id) ON DELETE CASCADE,
  doctor_id INTEGER NOT NULL REFERENCES doctors(id),
  duty_date DATE NOT NULL,
  duty_type duty_type NOT NULL,
  shift shift_type NOT NULL,
  is_manual_override BOOLEAN NOT NULL DEFAULT FALSE,
  source VARCHAR(40) NOT NULL DEFAULT 'auto',
  notes VARCHAR(255),
  created_by_id INTEGER REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uq_draft_doctor_one_duty_per_day UNIQUE (draft_id, doctor_id, duty_date),
  CONSTRAINT uq_draft_roster_slot_once UNIQUE (draft_id, duty_date, duty_type)
);

CREATE INDEX ix_audit_logs_action ON audit_logs(action);
CREATE INDEX ix_audit_logs_actor_id ON audit_logs(actor_id);
CREATE INDEX ix_audit_logs_created_at ON audit_logs(created_at);
CREATE INDEX ix_audit_logs_entity_type ON audit_logs(entity_type);
CREATE INDEX ix_balance_ledgers_doctor_id ON balance_ledgers(doctor_id);
CREATE INDEX ix_balance_ledgers_month ON balance_ledgers(month);
CREATE INDEX ix_balance_ledgers_year ON balance_ledgers(year);
CREATE INDEX ix_departments_code ON departments(code);
CREATE INDEX ix_departments_name ON departments(name);
CREATE INDEX ix_doctors_department_id ON doctors(department_id);
CREATE INDEX ix_doctors_email ON doctors(email);
CREATE INDEX ix_doctors_name ON doctors(name);
CREATE INDEX ix_duty_assignments_doctor_id ON duty_assignments(doctor_id);
CREATE INDEX ix_duty_assignments_duty_date ON duty_assignments(duty_date);
CREATE INDEX ix_duty_assignments_duty_type ON duty_assignments(duty_type);
CREATE INDEX ix_duty_assignments_shift ON duty_assignments(shift);
CREATE INDEX ix_invitations_email ON invitations(email);
CREATE INDEX ix_invitations_token_hash ON invitations(token_hash);
CREATE INDEX ix_leave_requests_doctor_id ON leave_requests(doctor_id);
CREATE INDEX ix_leave_requests_leave_date ON leave_requests(leave_date);
CREATE INDEX ix_notifications_user_id ON notifications(user_id);
CREATE INDEX ix_roster_draft_assignments_doctor_id ON roster_draft_assignments(doctor_id);
CREATE INDEX ix_roster_draft_assignments_draft_id ON roster_draft_assignments(draft_id);
CREATE INDEX ix_roster_draft_assignments_duty_date ON roster_draft_assignments(duty_date);
CREATE INDEX ix_roster_draft_assignments_duty_type ON roster_draft_assignments(duty_type);
CREATE INDEX ix_roster_draft_assignments_shift ON roster_draft_assignments(shift);
CREATE INDEX ix_roster_drafts_month ON roster_drafts(month);
CREATE INDEX ix_roster_drafts_status ON roster_drafts(status);
CREATE INDEX ix_roster_drafts_year ON roster_drafts(year);
CREATE INDEX ix_roster_revisions_month ON roster_revisions(month);
CREATE INDEX ix_roster_revisions_year ON roster_revisions(year);
CREATE INDEX ix_roster_runs_month ON roster_runs(month);
CREATE INDEX ix_roster_runs_year ON roster_runs(year);
CREATE INDEX ix_roster_versions_month ON roster_versions(month);
CREATE INDEX ix_roster_versions_year ON roster_versions(year);
CREATE INDEX ix_users_email ON users(email);

CREATE TABLE clinic_sessions (
  id SERIAL PRIMARY KEY,
  department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
  doctor_id INTEGER REFERENCES doctors(id) ON DELETE RESTRICT,
  display_title VARCHAR(160) NOT NULL,
  starts_at TIMESTAMPTZ NOT NULL,
  ends_at TIMESTAMPTZ NOT NULL,
  timezone VARCHAR(64) NOT NULL,
  location_name VARCHAR(160) NOT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'draft',
  public_note VARCHAR(500),
  revision INTEGER NOT NULL DEFAULT 1,
  created_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  updated_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  published_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  published_at TIMESTAMPTZ,
  cancelled_by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  cancelled_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT ck_clinic_sessions_status CHECK (status IN ('draft', 'published', 'cancelled', 'completed')),
  CONSTRAINT ck_clinic_sessions_end_after_start CHECK (ends_at > starts_at),
  CONSTRAINT ck_clinic_sessions_revision_positive CHECK (revision > 0)
);

CREATE TABLE clinic_session_events (
  id SERIAL PRIMARY KEY,
  clinic_session_id INTEGER NOT NULL REFERENCES clinic_sessions(id) ON DELETE RESTRICT,
  actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  action VARCHAR(40) NOT NULL,
  change_reason VARCHAR(500),
  revision INTEGER NOT NULL,
  before_json JSON,
  after_json JSON,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX ix_clinic_sessions_department_id ON clinic_sessions(department_id);
CREATE INDEX ix_clinic_sessions_doctor_id ON clinic_sessions(doctor_id);
CREATE INDEX ix_clinic_sessions_id ON clinic_sessions(id);
CREATE INDEX ix_clinic_sessions_starts_at ON clinic_sessions(starts_at);
CREATE INDEX ix_clinic_sessions_status ON clinic_sessions(status);
CREATE INDEX ix_clinic_sessions_status_starts_at ON clinic_sessions(status, starts_at);
CREATE INDEX ix_clinic_session_events_id ON clinic_session_events(id);
CREATE INDEX ix_clinic_session_events_clinic_session_id ON clinic_session_events(clinic_session_id);
CREATE INDEX ix_clinic_session_events_session_created ON clinic_session_events(clinic_session_id, created_at);
