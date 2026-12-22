from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment
from app.models.enums import DutyType, UserRole
from app.models.roster_publication import RosterDraft, RosterDraftAssignment
from app.models.user import User
from app.schemas.roster import (
    ConflictRead,
    DutyAssignmentRead,
    MonthlySummary,
    ReplacementCandidateRead,
    RosterDraftComparison,
    RosterDraftDetail,
    RosterDraftEditRequest,
    RosterDraftEditResponse,
    RosterDraftGenerateRequest,
    RosterDraftPublishRequest,
    RosterDraftRead,
    RosterDraftValidateResponse,
    RosterEditPreview,
    RosterEditRequest,
    RosterEditResponse,
    RosterGenerateRequest,
    RosterGenerateResponse,
    RosterGenerationImpact,
    RosterManualOverrideRequest,
    RosterPublicationResponse,
    RosterRevisionRead,
    RosterRollbackRequest,
    RosterRollbackResponse,
    RosterVersionDetail,
    RosterVersionRead,
    WhatsAppDigestRead,
)
from app.services.analytics_service import calculate_monthly_summary, month_bounds
from app.services.export_service import export_roster_pdf, export_roster_xlsx, format_whatsapp_digest
from app.services.roster_publication import RosterPublicationError, RosterPublicationService
from app.services.roster_scheduler import RosterScheduler, StaleRosterRevision

router = APIRouter()


def _serialize_assignment(assignment: DutyAssignment, *, include_contact: bool) -> dict:
    doctor = assignment.doctor
    department = doctor.department
    return {
        "id": assignment.id,
        "doctor_id": assignment.doctor_id,
        "duty_date": assignment.duty_date,
        "duty_type": assignment.duty_type,
        "shift": assignment.shift,
        "is_manual_override": assignment.is_manual_override,
        "source": assignment.source,
        "notes": assignment.notes,
        "created_at": assignment.created_at,
        "doctor": {
            "id": doctor.id,
            "name": doctor.name,
            "email": doctor.email if include_contact else None,
            "phone": doctor.phone if include_contact else None,
            "designation": doctor.designation,
            "is_active": doctor.is_active,
            "department": {
                "id": department.id,
                "name": department.name,
                "code": department.code,
                "is_active": department.is_active,
            },
        },
    }


def _serialize_draft(draft: RosterDraft, current_revision: int) -> dict:
    return {
        "id": draft.id,
        "month": draft.month,
        "year": draft.year,
        "status": draft.status,
        "draft_revision": draft.draft_revision,
        "base_revision": draft.base_revision,
        "base_snapshot_hash": draft.base_snapshot_hash,
        "seed": draft.seed,
        "created_by_id": draft.created_by_id,
        "created_at": draft.created_at,
        "updated_at": draft.updated_at,
        "validated_by_id": draft.validated_by_id,
        "validated_at": draft.validated_at,
        "published_by_id": draft.published_by_id,
        "published_at": draft.published_at,
        "published_version_id": draft.published_version_id,
        "summary_json": draft.summary_json,
        "validation_json": draft.validation_json,
        "current_revision": current_revision,
        "is_stale": draft.base_revision != current_revision,
    }


def _serialize_draft_assignments(rows: list[RosterDraftAssignment]) -> list[dict]:
    return [
        {
            "id": row.id,
            "doctor_id": row.doctor_id,
            "duty_date": row.duty_date,
            "duty_type": row.duty_type,
            "shift": row.shift,
            "is_manual_override": row.is_manual_override,
            "source": row.source,
            "notes": row.notes,
            "created_at": row.created_at,
            "doctor": {
                "id": row.doctor.id,
                "name": row.doctor.name,
                "email": row.doctor.email,
                "phone": row.doctor.phone,
                "designation": row.doctor.designation,
                "is_active": row.doctor.is_active,
                "department": {
                    "id": row.doctor.department.id,
                    "name": row.doctor.department.name,
                    "code": row.doctor.department.code,
                    "is_active": row.doctor.department.is_active,
                },
            },
        }
        for row in rows
    ]


def _publication_http_error(exc: RosterPublicationError) -> HTTPException:
    detail: dict = {"code": exc.code, "message": exc.message}
    if exc.conflicts:
        detail["conflicts"] = exc.conflicts
    if exc.current_revision is not None:
        detail["current_revision"] = exc.current_revision
        detail["current_revisions"] = exc.extra.get("current_revisions") or {}
    detail.update({key: value for key, value in exc.extra.items() if key != "current_revisions"})
    return HTTPException(status_code=exc.status_code, detail=detail)


@router.get("", response_model=list[DutyAssignmentRead])
def monthly_roster(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    department_id: int | None = None,
    doctor_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict]:
    start, end = month_bounds(month, year)
    query = (
        db.query(DutyAssignment)
        .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
        .filter(DutyAssignment.duty_date >= start, DutyAssignment.duty_date <= end)
    )
    include_contact = current_user.role in {UserRole.SUPER_ADMIN, UserRole.ADMIN}
    if current_user.role == UserRole.DOCTOR:
        if not current_user.doctor_profile:
            return []
        query = query.filter(DutyAssignment.doctor_id == current_user.doctor_profile.id)
    else:
        if doctor_id:
            query = query.filter(DutyAssignment.doctor_id == doctor_id)
        if department_id:
            query = query.join(Doctor).filter(Doctor.department_id == department_id)
    rows = query.order_by(DutyAssignment.duty_date.asc(), DutyAssignment.duty_type.asc()).all()
    return [_serialize_assignment(row, include_contact=include_contact) for row in rows]


@router.get("/revision", response_model=RosterRevisionRead)
def roster_revision(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    return RosterScheduler(db).roster_revision(month=month, year=year)


@router.get("/generation-impact", response_model=RosterGenerationImpact)
def generation_impact(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    return RosterScheduler(db).generation_impact(month=month, year=year)


@router.post("/generate", response_model=RosterGenerateResponse)
def generate_roster(
    payload: RosterGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        draft = service.generate_draft(
            month=payload.month,
            year=payload.year,
            actor=current_user,
            preserve_manual_overrides=payload.preserve_manual_overrides,
            seed=payload.seed,
        )
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    comparison = service.comparison(draft.id)
    current_revision = RosterScheduler(db).roster_revision(month=draft.month, year=draft.year)["revision"]
    return {
        "run": None,
        "assignments_created": len(draft.assignments),
        "conflicts": comparison["blocking_reasons"],
        "draft": _serialize_draft(draft, current_revision),
        "comparison": comparison,
    }


@router.get("/drafts", response_model=list[RosterDraftRead])
def list_roster_drafts(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[dict]:
    service = RosterPublicationService(db)
    current_revision = RosterScheduler(db).roster_revision(month=month, year=year)["revision"]
    return [_serialize_draft(draft, current_revision) for draft in service.list_drafts(month=month, year=year)]


@router.post("/drafts/generate", response_model=RosterDraftDetail, status_code=status.HTTP_201_CREATED)
def generate_roster_draft(
    payload: RosterDraftGenerateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        draft = service.generate_draft(
            month=payload.month,
            year=payload.year,
            actor=current_user,
            preserve_manual_overrides=payload.preserve_manual_overrides,
            seed=payload.seed,
        )
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    draft = service.get_draft(draft.id)
    current_revision = RosterScheduler(db).roster_revision(month=draft.month, year=draft.year)["revision"]
    return {
        "draft": _serialize_draft(draft, current_revision),
        "assignments": _serialize_draft_assignments(draft.assignments),
        "comparison": service.comparison(draft.id),
    }


@router.get("/drafts/{draft_id}", response_model=RosterDraftDetail)
def get_roster_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        draft = service.get_draft(draft_id)
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    current_revision = RosterScheduler(db).roster_revision(month=draft.month, year=draft.year)["revision"]
    return {
        "draft": _serialize_draft(draft, current_revision),
        "assignments": _serialize_draft_assignments(draft.assignments),
        "comparison": service.comparison(draft.id),
    }


@router.get("/drafts/{draft_id}/comparison", response_model=RosterDraftComparison)
def compare_roster_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    try:
        return RosterPublicationService(db).comparison(draft_id)
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc


@router.post("/drafts/{draft_id}/validate", response_model=RosterDraftValidateResponse)
def validate_roster_draft(
    draft_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        draft = service.validate_draft(draft_id, actor=current_user)
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    current_revision = RosterScheduler(db).roster_revision(month=draft.month, year=draft.year)["revision"]
    return {
        "draft": _serialize_draft(draft, current_revision),
        "comparison": service.comparison(draft.id),
    }


@router.post("/drafts/{draft_id}/edits", response_model=RosterDraftEditResponse)
def edit_roster_draft(
    draft_id: int,
    payload: RosterDraftEditRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        result = service.edit_draft(draft_id, actor=current_user, fields=payload.model_dump())
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    draft = service.get_draft(draft_id)
    current_revision = RosterScheduler(db).roster_revision(month=draft.month, year=draft.year)["revision"]
    return {
        "allowed": result["allowed"],
        "changed": result["changed"],
        "conflicts": result["conflicts"],
        "message": result["message"],
        "draft": _serialize_draft(draft, current_revision),
        "comparison": result["comparison"],
        "assignments": _serialize_draft_assignments(draft.assignments),
    }


@router.post("/drafts/{draft_id}/publish", response_model=RosterPublicationResponse)
def publish_roster_draft(
    draft_id: int,
    payload: RosterDraftPublishRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        result = service.publish_draft(
            draft_id,
            actor=current_user,
            expected_revision=payload.expected_revision,
            expected_draft_revision=payload.expected_draft_revision,
            approval_note=payload.approval_note,
        )
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    draft = result["draft"]
    version = result["version"]
    current_revision = RosterScheduler(db).roster_revision(month=draft.month, year=draft.year)["revision"]
    comparison = result.get("comparison") or service.comparison(draft.id)
    version_data = service._version_dict(version, current_revision=current_revision)
    return {
        "draft": _serialize_draft(draft, current_revision),
        "version": version_data,
        "comparison": comparison,
        "idempotent_replay": result["idempotent_replay"],
    }


@router.get("/versions", response_model=list[RosterVersionRead])
def list_roster_versions(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[dict]:
    return RosterPublicationService(db).list_versions(month=month, year=year)


@router.get("/versions/{version_id}", response_model=RosterVersionDetail)
def get_roster_version(
    version_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    try:
        return RosterPublicationService(db).version_detail(version_id)
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc


@router.post("/versions/{version_id}/rollback", response_model=RosterRollbackResponse)
def rollback_roster_version(
    version_id: int,
    payload: RosterRollbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    service = RosterPublicationService(db)
    try:
        result = service.rollback_version(
            version_id,
            actor=current_user,
            expected_revision=payload.expected_revision,
            reason=payload.reason,
        )
    except RosterPublicationError as exc:
        raise _publication_http_error(exc) from exc
    version = result["version"]
    restored_from = result["restored_from"]
    current_revision = RosterScheduler(db).roster_revision(month=version.month, year=version.year)["revision"]
    return {
        "version": service._version_dict(version, current_revision=current_revision),
        "restored_from": service._version_dict(restored_from, current_revision=current_revision),
        "notifications_queued": result["notifications_queued"],
    }


@router.post("/edits/preview", response_model=RosterEditPreview)
def preview_edit(
    payload: RosterEditRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    return RosterScheduler(db).preview_edit(**payload.model_dump())


@router.post("/edits", response_model=RosterEditResponse)
def apply_edit(
    payload: RosterEditRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    scheduler = RosterScheduler(db)
    try:
        assignments, plan = scheduler.apply_edit(actor=current_user, **payload.model_dump())
    except StaleRosterRevision as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=jsonable_encoder({
                "message": exc.conflicts[0]["message"],
                "conflicts": exc.conflicts,
                "current_revisions": exc.revisions,
            }),
        ) from exc
    if not plan["allowed"]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=jsonable_encoder({
                "message": plan["message"],
                "conflicts": plan["conflicts"],
                "preview": plan,
                "current_revisions": plan["current_revisions"],
            }),
        )
    return {
        "operation": plan["operation"],
        "changed": plan["changed"],
        "revisions": plan.get("resulting_revisions", plan["current_revisions"]),
        "assignments": [_serialize_assignment(item, include_contact=True) for item in assignments],
        "preview": plan,
    }


@router.post("/manual-override", response_model=DutyAssignmentRead)
def manual_override(
    payload: RosterManualOverrideRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> DutyAssignment:
    if payload.force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=[
                {
                    "code": "FORCE_DISABLED",
                    "severity": "high",
                    "message": "Forced overrides are disabled. Use an explicit assign, move, replace or swap operation.",
                }
            ],
        )
    assignment, conflicts = RosterScheduler(db).manual_override(actor=current_user, **payload.model_dump())
    if conflicts:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=conflicts)
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment was not created.")
    return assignment


@router.get("/replacements", response_model=list[ReplacementCandidateRead])
def suggest_replacements(
    duty_date: date,
    duty_type: DutyType,
    exclude_doctor_id: int | None = None,
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[dict]:
    return RosterScheduler(db).suggest_replacements(
        duty_date=duty_date,
        duty_type=duty_type,
        exclude_doctor_id=exclude_doctor_id,
        limit=limit,
    )


@router.get("/whatsapp-digest", response_model=WhatsAppDigestRead)
def whatsapp_digest(
    target_date: date = Query(default_factory=date.today),
    lang: Literal["bn", "en"] = "bn",
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    return format_whatsapp_digest(db, target_date, lang=lang)


@router.get("/conflicts", response_model=list[ConflictRead])
def roster_conflicts(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> list[dict]:
    return RosterScheduler(db).detect_conflicts(month=month, year=year)


@router.get("/summary", response_model=MonthlySummary)
def monthly_summary(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> dict:
    return calculate_monthly_summary(db, month, year)


@router.get("/export.xlsx")
def export_xlsx(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> StreamingResponse:
    stream = export_roster_xlsx(db, month, year)
    filename = f"hospital-roster-{year}-{month:02d}.xlsx"
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export.pdf")
def export_pdf(
    month: int = Query(ge=1, le=12),
    year: int = Query(ge=2020, le=2100),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN)),
) -> StreamingResponse:
    stream = export_roster_pdf(db, month, year)
    filename = f"hospital-roster-{year}-{month:02d}.pdf"
    return StreamingResponse(
        stream,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
