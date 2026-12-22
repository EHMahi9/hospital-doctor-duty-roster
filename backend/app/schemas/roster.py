from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import DutyType, ShiftType
from app.schemas.doctor import DepartmentRead


class RosterDoctorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str | None = None
    phone: str | None = None
    designation: str
    is_active: bool
    department: DepartmentRead


class DutyAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    duty_date: date
    duty_type: DutyType
    shift: ShiftType
    is_manual_override: bool
    source: str
    notes: str | None
    created_at: datetime
    doctor: RosterDoctorRead


class RosterGenerateRequest(BaseModel):
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2020, le=2100)
    overwrite: bool = False
    preserve_manual_overrides: bool = True
    seed: int | None = None


class RosterManualOverrideRequest(BaseModel):
    doctor_id: int
    duty_date: date
    duty_type: DutyType
    notes: str | None = Field(default=None, max_length=255)
    force: bool = False


class RosterEditRequest(BaseModel):
    operation: Literal["assign", "move", "replace", "swap"]
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2020, le=2100)
    expected_revision: int = Field(ge=0)
    expected_revisions: dict[str, int] | None = None
    doctor_id: int | None = None
    duty_date: date | None = None
    duty_type: DutyType | None = None
    source_assignment_id: int | None = None
    target_assignment_id: int | None = None
    notes: str | None = Field(default=None, max_length=255)
    reason: str | None = Field(default=None, max_length=500)


class ConflictRead(BaseModel):
    code: str
    severity: str
    message: str
    duty_date: date | None = None
    duty_type: DutyType | None = None
    doctor_id: int | None = None
    doctor_name: str | None = None
    assignment_id: int | None = None
    expected_revision: int | None = None
    current_revision: int | None = None
    blocking_reasons: list[dict[str, Any]] = Field(default_factory=list)
    candidate_reasons: list[dict[str, Any]] = Field(default_factory=list)


class RosterEditPreview(BaseModel):
    operation: str
    allowed: bool
    changed: bool
    conflicts: list[ConflictRead]
    removed_duties: list[dict[str, Any]]
    added_duties: list[dict[str, Any]]
    changed_duties: list[dict[str, Any]]
    resulting_gaps: list[dict[str, Any]]
    affected_months: list[dict[str, Any]]
    current_revisions: dict[str, int]
    message: str


class RosterEditResponse(BaseModel):
    operation: str
    changed: bool
    revisions: dict[str, int]
    assignments: list[DutyAssignmentRead]
    preview: RosterEditPreview


class RosterRevisionRead(BaseModel):
    month: int
    year: int
    revision: int
    updated_at: datetime | None = None


class RosterGenerationImpact(BaseModel):
    month: int
    year: int
    total_assignments: int
    manual_overrides: int
    auto_assignments: int
    would_remove: int
    preserved_manual: int
    total_slots: int
    vacant_slots: int


class RosterRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    month: int
    year: int
    status: str
    seed: int | None
    summary_json: dict[str, Any] | None
    created_at: datetime


class RosterDraftRead(BaseModel):
    id: int
    month: int
    year: int
    status: str
    draft_revision: int
    base_revision: int
    base_snapshot_hash: str | None = None
    seed: int | None = None
    created_by_id: int | None = None
    created_at: datetime
    updated_at: datetime
    validated_by_id: int | None = None
    validated_at: datetime | None = None
    published_by_id: int | None = None
    published_at: datetime | None = None
    published_version_id: int | None = None
    summary_json: dict[str, Any] | None = None
    validation_json: dict[str, Any] | None = None
    current_revision: int | None = None
    is_stale: bool | None = None


class RosterDraftAssignmentRead(BaseModel):
    id: int
    doctor_id: int
    duty_date: date
    duty_type: DutyType
    shift: ShiftType
    is_manual_override: bool
    source: str
    notes: str | None
    created_at: datetime
    doctor: RosterDoctorRead


class RosterDraftComparison(BaseModel):
    draft_id: int
    month: int
    year: int
    status: str
    draft_revision: int
    base_revision: int
    current_revision: int
    is_stale: bool
    counts: dict[str, int]
    added: list[dict[str, Any]]
    changed: list[dict[str, Any]]
    retained: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    vacant: list[dict[str, Any]]
    workload_differences: list[dict[str, Any]]
    blocking_reasons: list[ConflictRead]
    validation: dict[str, Any]


class RosterDraftDetail(BaseModel):
    draft: RosterDraftRead
    assignments: list[RosterDraftAssignmentRead]
    comparison: RosterDraftComparison


class RosterDraftGenerateRequest(BaseModel):
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=2020, le=2100)
    preserve_manual_overrides: bool = True
    seed: int | None = None


class RosterDraftEditRequest(BaseModel):
    operation: Literal["assign", "move", "replace", "swap", "remove"]
    expected_draft_revision: int | None = Field(default=None, ge=1)
    doctor_id: int | None = None
    duty_date: date | None = None
    duty_type: DutyType | None = None
    source_draft_assignment_id: int | None = None
    target_draft_assignment_id: int | None = None
    notes: str | None = Field(default=None, max_length=255)


class RosterDraftEditResponse(BaseModel):
    allowed: bool
    changed: bool
    conflicts: list[ConflictRead]
    message: str
    draft: RosterDraftRead
    comparison: RosterDraftComparison
    assignments: list[RosterDraftAssignmentRead]


class RosterDraftValidateResponse(BaseModel):
    draft: RosterDraftRead
    comparison: RosterDraftComparison


class RosterDraftPublishRequest(BaseModel):
    expected_draft_revision: int = Field(ge=1)
    expected_revision: int | None = Field(default=None, ge=0)
    approval_note: str | None = Field(default=None, max_length=500)


class RosterVersionRead(BaseModel):
    id: int
    month: int
    year: int
    revision: int
    kind: str
    draft_id: int | None = None
    published_by_id: int | None = None
    published_by_name: str | None = None
    published_at: datetime
    reason: str | None = None
    rollback_of_version_id: int | None = None
    source_version_id: int | None = None
    assignment_count: int
    summary_json: dict[str, Any] | None = None
    is_current: bool


class RosterVersionDetail(RosterVersionRead):
    assignments: list[dict[str, Any]]


class RosterPublicationResponse(BaseModel):
    draft: RosterDraftRead
    version: RosterVersionRead
    comparison: RosterDraftComparison
    idempotent_replay: bool


class RosterRollbackRequest(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=500)


class RosterRollbackResponse(BaseModel):
    version: RosterVersionRead
    restored_from: RosterVersionRead
    notifications_queued: int


class RosterGenerateResponse(BaseModel):
    run: RosterRunRead | None = None
    assignments_created: int
    conflicts: list[ConflictRead]
    draft: RosterDraftRead | None = None
    comparison: RosterDraftComparison | None = None


class MonthlySummary(BaseModel):
    month: int
    year: int
    total_duties: int
    emergency_duties: int
    indoor_duties: int
    outdoor_duties: int
    night_duties: int
    overtime_hours: float
    by_doctor: list[dict[str, Any]]


class ReplacementCandidateRead(BaseModel):
    doctor_id: int
    doctor_name: str
    department: str
    designation: str
    monthly_duties: int
    max_monthly_duty: int
    night_duties: int
    preferred_shift: str
    suitability_score: float


class WhatsAppDigestRead(BaseModel):
    target_date: str
    clinic_name: str
    lang: str
    assignment_count: int
    message: str
