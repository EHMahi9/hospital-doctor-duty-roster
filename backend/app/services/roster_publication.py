from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import hashlib
import json
from random import Random
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.db.base import utcnow
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment, RosterRevision
from app.models.enums import DutyType, LeaveStatus, ShiftType
from app.models.leave import LeaveRequest
from app.models.roster_publication import RosterDraft, RosterDraftAssignment, RosterVersion
from app.models.user import User
from app.services.analytics_service import calculate_monthly_summary, month_bounds, refresh_balance_ledgers
from app.services.audit_service import write_audit_log
from app.services.notification_service import queue_system_notification
from app.services.roster_scheduler import DUTY_DEFINITIONS, RosterContext, RosterScheduler


class RosterPublicationError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int = 409,
        conflicts: list[dict[str, Any]] | None = None,
        current_revision: int | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.conflicts = conflicts or []
        self.current_revision = current_revision
        self.extra = extra or {}


@dataclass
class _ValidationAssignment:
    id: int | None
    doctor_id: int
    duty_date: date
    duty_type: DutyType
    shift: ShiftType
    is_manual_override: bool = False
    source: str = "auto"
    notes: str | None = None
    doctor: Doctor | None = None


def _snapshot_item_from_model(row: DutyAssignment) -> dict[str, Any]:
    return {
        "assignment_id": row.id,
        "doctor_id": row.doctor_id,
        "doctor_name": row.doctor.name if row.doctor else None,
        "duty_date": row.duty_date.isoformat(),
        "duty_type": row.duty_type.value,
        "shift": row.shift.value,
        "is_manual_override": row.is_manual_override,
        "source": row.source,
        "notes": row.notes,
        "created_by_id": row.created_by_id,
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if hasattr(value, "value"):
        return value.value
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _snapshot_hash(items: list[dict[str, Any]]) -> str:
    canonical = [
        {
            "doctor_id": item.get("doctor_id"),
            "duty_date": item.get("duty_date"),
            "duty_type": item.get("duty_type"),
            "shift": item.get("shift"),
        }
        for item in sorted(items, key=lambda item: (str(item.get("duty_date")), str(item.get("duty_type")), int(item.get("doctor_id") or 0)))
    ]
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class RosterPublicationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.scheduler = RosterScheduler(db)

    # ------------------------------------------------------------------
    # Draft generation and review
    # ------------------------------------------------------------------
    def generate_draft(
        self,
        *,
        month: int,
        year: int,
        actor: User | None,
        preserve_manual_overrides: bool = True,
        seed: int | None = None,
    ) -> RosterDraft:
        start, end = month_bounds(month, year)
        base_revision = self.scheduler.roster_revision(month=month, year=year)["revision"]
        published_rows = self._published_rows(month, year)
        base_snapshot = [self._snapshot_item(row) for row in published_rows]
        base_hash = _snapshot_hash(base_snapshot)

        doctors = (
            self.db.query(Doctor)
            .options(joinedload(Doctor.department))
            .filter(Doctor.is_active.is_(True))
            .order_by(Doctor.name.asc())
            .all()
        )
        if not doctors:
            raise RosterPublicationError(
                "No active doctors are available for roster generation.",
                code="NO_ACTIVE_DOCTORS",
                status_code=422,
            )

        draft = RosterDraft(
            month=month,
            year=year,
            status="draft",
            draft_revision=1,
            base_revision=base_revision,
            base_snapshot_hash=base_hash,
            seed=seed,
            created_by_id=actor.id if actor else None,
        )
        self.db.add(draft)
        self.db.flush()

        try:
            if preserve_manual_overrides:
                for row in published_rows:
                    if not row.is_manual_override:
                        continue
                    preserved = RosterDraftAssignment(
                        draft_id=draft.id,
                        doctor_id=row.doctor_id,
                        duty_date=row.duty_date,
                        duty_type=row.duty_type,
                        shift=row.shift,
                        is_manual_override=True,
                        source=row.source or "manual",
                        notes=row.notes,
                        created_by_id=row.created_by_id,
                        doctor=row.doctor,
                    )
                    self.db.add(preserved)
            self.db.flush()

            adjacent_rows = self._adjacent_published_rows(month, year)
            period_rows = self._draft_rows(draft.id)
            context = self._build_context(start, end, period_rows, adjacent_rows)

            random = Random(seed)
            monthly_counts = defaultdict(int, context.monthly_counts)
            type_counts = defaultdict(lambda: defaultdict(int))
            for doctor_id, counts in context.type_counts.items():
                for duty_type, count in counts.items():
                    type_counts[doctor_id][duty_type] = count
            night_counts = defaultdict(int, context.night_counts)
            workload_scores = defaultdict(float, context.workload_scores)

            generated_count = 0
            slot_blockers: dict[str, list[dict[str, Any]]] = {}
            conflicts: list[dict[str, Any]] = []

            current = start
            while current <= end:
                for definition in DUTY_DEFINITIONS:
                    if (current, definition.duty_type) in context.by_slot:
                        continue

                    candidate_reasons: list[dict[str, Any]] = []
                    eligible: list[tuple[float, int, Doctor]] = []
                    for doctor in doctors:
                        reasons = self.scheduler._candidate_blockers(
                            doctor=doctor,
                            duty_date=current,
                            definition=definition,
                            context=context,
                            monthly_count=monthly_counts[doctor.id],
                        )
                        if reasons:
                            candidate_reasons.append(
                                {
                                    "doctor_id": doctor.id,
                                    "doctor_name": doctor.name,
                                    "reasons": [
                                        {"code": reason["code"], "message": reason["message"]}
                                        for reason in reasons
                                    ],
                                }
                            )
                            continue
                        score = self.scheduler._candidate_score(
                            doctor=doctor,
                            definition=definition,
                            monthly_count=monthly_counts[doctor.id],
                            type_count=type_counts[doctor.id][definition.duty_type],
                            night_count=night_counts[doctor.id],
                            workload_score=workload_scores[doctor.id],
                            random=random,
                        )
                        eligible.append((score, doctor.id, doctor))

                    if not eligible:
                        key = f"{current.isoformat()}|{definition.duty_type.value}"
                        slot_blockers[key] = candidate_reasons
                        conflicts.append(
                            {
                                "code": "UNFILLED_SLOT",
                                "severity": "high",
                                "message": f"No eligible doctor found for {definition.duty_type.value} on {current.isoformat()}.",
                                "duty_date": current,
                                "duty_type": definition.duty_type,
                                "blocking_reasons": candidate_reasons,
                            }
                        )
                        continue

                    eligible.sort(key=lambda item: (item[0], item[1]))
                    _, _, selected = eligible[0]
                    assignment = RosterDraftAssignment(
                        draft_id=draft.id,
                        doctor_id=selected.id,
                        duty_date=current,
                        duty_type=definition.duty_type,
                        shift=definition.shift,
                        is_manual_override=False,
                        source="auto",
                        created_by_id=actor.id if actor else None,
                        doctor=selected,
                    )
                    self.db.add(assignment)
                    self.db.flush()
                    generated_count += 1
                    context.by_slot[(current, definition.duty_type)] = assignment
                    context.by_doctor_day[(selected.id, current)].append(assignment)
                    monthly_counts[selected.id] += 1
                    type_counts[selected.id][definition.duty_type] += 1
                    workload_scores[selected.id] += definition.workload_weight
                    if definition.shift == ShiftType.NIGHT:
                        night_counts[selected.id] += 1

                current += timedelta(days=1)

            rows = self._draft_rows(draft.id)
            current_revision = self.scheduler.roster_revision(month=month, year=year)["revision"]
            validation_conflicts = self._validate_rows(
                month=month,
                year=year,
                rows=rows,
                base_revision=draft.base_revision,
                current_revision=current_revision,
                base_snapshot_hash=draft.base_snapshot_hash,
                check_stale=True,
                slot_blockers=slot_blockers,
            )
            if not validation_conflicts:
                validation_conflicts = conflicts
            valid = len(validation_conflicts) == 0
            total_slots = ((end - start).days + 1) * len(DUTY_DEFINITIONS)
            draft.validation_json = {
                "valid": valid,
                "conflicts": validation_conflicts,
                "validated_at": utcnow().isoformat(),
                "base_revision": draft.base_revision,
                "current_revision": current_revision,
            }
            draft.status = "blocked" if not valid else "draft"
            draft.summary_json = {
                "assignments_created": len(rows),
                "generated_assignments": generated_count,
                "preserved_manual": sum(1 for row in rows if row.is_manual_override),
                "total_slots": total_slots,
                "vacant_slots": max(0, total_slots - len(rows)),
                "conflict_count": len(validation_conflicts),
                "slot_blockers": slot_blockers,
            }
            write_audit_log(
                self.db,
                actor=actor,
                action="roster.draft.generate",
                entity_type="RosterDraft",
                entity_id=draft.id,
                metadata={
                    "month": month,
                    "year": year,
                    "base_revision": base_revision,
                    "assignments_created": len(rows),
                    "vacant_slots": draft.summary_json["vacant_slots"],
                    "blockers": len(validation_conflicts),
                },
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self.db.refresh(draft)
        return draft

    def get_draft(self, draft_id: int) -> RosterDraft:
        draft = (
            self.db.query(RosterDraft)
            .options(joinedload(RosterDraft.assignments).joinedload(RosterDraftAssignment.doctor).joinedload(Doctor.department))
            .filter(RosterDraft.id == draft_id)
            .one_or_none()
        )
        if not draft:
            raise RosterPublicationError("Draft not found.", code="DRAFT_NOT_FOUND", status_code=404)
        return draft

    def list_drafts(self, *, month: int, year: int) -> list[RosterDraft]:
        return (
            self.db.query(RosterDraft)
            .filter(RosterDraft.month == month, RosterDraft.year == year)
            .order_by(RosterDraft.created_at.desc(), RosterDraft.id.desc())
            .all()
        )

    def comparison(self, draft_id: int) -> dict[str, Any]:
        draft = self.get_draft(draft_id)
        return self._comparison_for_draft(draft)

    def validate_draft(self, draft_id: int, *, actor: User | None) -> RosterDraft:
        draft = (
            self.db.query(RosterDraft)
            .filter(RosterDraft.id == draft_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )
        if not draft:
            self.db.rollback()
            raise RosterPublicationError("Draft not found.", code="DRAFT_NOT_FOUND", status_code=404)
        if draft.status == "published":
            self.db.rollback()
            raise RosterPublicationError(
                "Draft has already been published.",
                code="DRAFT_ALREADY_PUBLISHED",
                current_revision=self.scheduler.roster_revision(month=draft.month, year=draft.year)["revision"],
            )

        rows = self._draft_rows(draft.id)
        current_revision = self.scheduler.roster_revision(month=draft.month, year=draft.year)["revision"]
        slot_blockers = (draft.summary_json or {}).get("slot_blockers") or {}
        conflicts = self._validate_rows(
            month=draft.month,
            year=draft.year,
            rows=rows,
            base_revision=draft.base_revision,
            current_revision=current_revision,
            base_snapshot_hash=draft.base_snapshot_hash,
            check_stale=True,
            slot_blockers=slot_blockers,
        )
        valid = len(conflicts) == 0
        draft.validation_json = {
            "valid": valid,
            "conflicts": conflicts,
            "validated_at": utcnow().isoformat(),
            "base_revision": draft.base_revision,
            "current_revision": current_revision,
        }
        draft.validated_by_id = actor.id if actor else None
        draft.validated_at = utcnow()
        draft.status = "validated" if valid else "blocked"
        draft.updated_at = utcnow()
        write_audit_log(
            self.db,
            actor=actor,
            action="roster.draft.validate",
            entity_type="RosterDraft",
            entity_id=draft.id,
            metadata={"month": draft.month, "year": draft.year, "valid": valid, "conflict_count": len(conflicts)},
        )
        self.db.commit()
        self.db.refresh(draft)
        return draft

    # ------------------------------------------------------------------
    # Draft editing / conflict resolution
    # ------------------------------------------------------------------
    def edit_draft(self, draft_id: int, *, actor: User, fields: dict[str, Any]) -> dict[str, Any]:
        draft = (
            self.db.query(RosterDraft)
            .filter(RosterDraft.id == draft_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )
        if not draft:
            self.db.rollback()
            raise RosterPublicationError("Draft not found.", code="DRAFT_NOT_FOUND", status_code=404)
        if draft.status == "published":
            self.db.rollback()
            raise RosterPublicationError("Published drafts cannot be edited.", code="DRAFT_ALREADY_PUBLISHED")

        current_revision = self.scheduler.roster_revision(month=draft.month, year=draft.year)["revision"]
        if draft.base_revision != current_revision:
            self.db.rollback()
            raise RosterPublicationError(
                f"Draft is stale: published revision is {current_revision}, draft was built from {draft.base_revision}.",
                code="STALE_DRAFT",
                current_revision=current_revision,
                conflicts=[
                    {
                        "code": "STALE_DRAFT",
                        "severity": "high",
                        "message": (
                            f"Draft was generated from published revision {draft.base_revision}, "
                            f"but the current published revision is {current_revision}. Generate a new draft."
                        ),
                        "expected_revision": draft.base_revision,
                        "current_revision": current_revision,
                    }
                ],
            )
        expected_draft_revision = fields.get("expected_draft_revision")
        if expected_draft_revision is not None and expected_draft_revision != draft.draft_revision:
            self.db.rollback()
            raise RosterPublicationError(
                "Draft changed since it was loaded. Reload and try again.",
                code="STALE_DRAFT_REVISION",
                conflicts=[
                    {
                        "code": "STALE_DRAFT_REVISION",
                        "severity": "high",
                        "message": "Draft changed since it was loaded. Reload and try again.",
                        "expected_revision": expected_draft_revision,
                        "current_revision": draft.draft_revision,
                    }
                ],
                extra={"draft_revision": draft.draft_revision},
            )

        operation = fields.get("operation")
        rows = self._draft_rows(draft.id)
        rows_by_id = {row.id: row for row in rows}
        start, end = month_bounds(draft.month, draft.year)
        conflicts: list[dict[str, Any]] = []
        changed = False
        before: dict[str, Any] | None = None
        after: dict[str, Any] | None = None

        def add_conflict(
            code: str,
            message: str,
            *,
            conflict_date: date | None = None,
            conflict_type: DutyType | None = None,
            doctor: Doctor | None = None,
            row: RosterDraftAssignment | None = None,
        ) -> None:
            conflicts.append(
                {
                    "code": code,
                    "severity": "high",
                    "message": message,
                    "duty_date": conflict_date,
                    "duty_type": conflict_type,
                    "doctor_id": doctor.id if doctor else (row.doctor_id if row else None),
                    "doctor_name": doctor.name if doctor else (row.doctor.name if row else None),
                    "assignment_id": row.id if row else None,
                }
            )

        def row_snapshot(row: RosterDraftAssignment) -> dict[str, Any]:
            return {
                "assignment_id": row.id,
                "doctor_id": row.doctor_id,
                "doctor_name": row.doctor.name if row.doctor else None,
                "duty_date": row.duty_date.isoformat(),
                "duty_type": row.duty_type.value,
                "shift": row.shift.value,
                "is_manual_override": row.is_manual_override,
                "source": row.source,
                "notes": row.notes,
            }

        def doctor_or_conflict(doctor_id: int | None, *, duty_date: date | None = None, duty_type: DutyType | None = None) -> Doctor | None:
            if doctor_id is None:
                add_conflict("INVALID_REQUEST", "doctor_id is required.", conflict_date=duty_date, conflict_type=duty_type)
                return None
            doctor = self.db.query(Doctor).options(joinedload(Doctor.department)).filter(Doctor.id == doctor_id).one_or_none()
            if not doctor:
                add_conflict("DOCTOR_NOT_FOUND", "Doctor does not exist.", conflict_date=duty_date, conflict_type=duty_type)
            return doctor

        def get_row(row_id: int | None, label: str) -> RosterDraftAssignment | None:
            if row_id is None:
                add_conflict("INVALID_REQUEST", f"{label} is required for this operation.")
                return None
            row = rows_by_id.get(row_id)
            if not row:
                add_conflict("ASSIGNMENT_NOT_FOUND", f"Draft assignment {row_id} was not found.")
            return row

        if operation == "assign":
            duty_date = fields.get("duty_date")
            duty_type = fields.get("duty_type")
            if duty_date is None or duty_type is None:
                add_conflict("INVALID_REQUEST", "doctor_id, duty_date and duty_type are required for an assignment.")
            elif duty_date < start or duty_date > end:
                add_conflict("PERIOD_MISMATCH", "Assignment date must be inside the draft month.", conflict_date=duty_date, conflict_type=duty_type)
            else:
                doctor = doctor_or_conflict(fields.get("doctor_id"), duty_date=duty_date, duty_type=duty_type)
                if doctor:
                    definition = self.scheduler._definition_for(duty_type)
                    context = self._draft_context(draft, exclude_ids=set())
                    existing = context.by_slot.get((duty_date, duty_type))
                    if existing:
                        if existing.doctor_id == doctor.id:
                            return self._draft_edit_result(draft, allowed=True, changed=False, conflicts=[], message="Doctor already holds this draft slot.")
                        add_conflict(
                            "SLOT_ALREADY_FILLED",
                            f"{existing.doctor.name} is already assigned to this draft slot. Use replace or remove first.",
                            conflict_date=duty_date,
                            conflict_type=duty_type,
                            doctor=doctor,
                            row=existing,
                        )
                    if not conflicts:
                        conflicts.extend(
                            self.scheduler._candidate_blockers(
                                doctor=doctor,
                                duty_date=duty_date,
                                definition=definition,
                                context=context,
                                monthly_count=context.monthly_counts[doctor.id],
                            )
                        )
                    if not conflicts:
                        new_row = RosterDraftAssignment(
                            draft_id=draft.id,
                            doctor_id=doctor.id,
                            duty_date=duty_date,
                            duty_type=duty_type,
                            shift=definition.shift,
                            is_manual_override=True,
                            source="manual",
                            notes=fields.get("notes"),
                            created_by_id=actor.id,
                            doctor=doctor,
                        )
                        self.db.add(new_row)
                        self.db.flush()
                        after = row_snapshot(new_row)
                        changed = True
        elif operation == "remove":
            source = get_row(fields.get("source_draft_assignment_id"), "source_draft_assignment_id")
            if source:
                before = row_snapshot(source)
                self.db.delete(source)
                self.db.flush()
                changed = True
        elif operation == "move":
            source = get_row(fields.get("source_draft_assignment_id"), "source_draft_assignment_id")
            if source:
                destination_date = fields.get("duty_date") or source.duty_date
                destination_type = fields.get("duty_type") or source.duty_type
                if destination_date < start or destination_date > end:
                    add_conflict("PERIOD_MISMATCH", "Move date must be inside the draft month.", conflict_date=destination_date, conflict_type=destination_type, row=source)
                elif destination_date == source.duty_date and destination_type == source.duty_type:
                    return self._draft_edit_result(draft, allowed=True, changed=False, conflicts=[], message="Duty is already in the requested draft slot.")
                else:
                    definition = self.scheduler._definition_for(destination_type)
                    context = self._draft_context(draft, exclude_ids={source.id})
                    existing = context.by_slot.get((destination_date, destination_type))
                    if existing:
                        add_conflict(
                            "SLOT_ALREADY_FILLED",
                            f"{existing.doctor.name} is already assigned to the destination draft slot.",
                            conflict_date=destination_date,
                            conflict_type=destination_type,
                            row=existing,
                        )
                    else:
                        conflicts.extend(
                            self.scheduler._candidate_blockers(
                                doctor=source.doctor,
                                duty_date=destination_date,
                                definition=definition,
                                context=context,
                                monthly_count=context.monthly_counts[source.doctor_id],
                                ignore_ids=frozenset({source.id}),
                            )
                        )
                    if not conflicts:
                        before = row_snapshot(source)
                        source.duty_date = destination_date
                        source.duty_type = destination_type
                        source.shift = definition.shift
                        source.is_manual_override = True
                        source.source = "manual"
                        source.created_by_id = actor.id
                        self.db.flush()
                        after = row_snapshot(source)
                        changed = True
        elif operation == "replace":
            source = get_row(fields.get("source_draft_assignment_id"), "source_draft_assignment_id")
            if source:
                doctor = doctor_or_conflict(fields.get("doctor_id"), duty_date=source.duty_date, duty_type=source.duty_type)
                if doctor:
                    if doctor.id == source.doctor_id:
                        return self._draft_edit_result(draft, allowed=True, changed=False, conflicts=[], message="Doctor already holds this draft duty.")
                    definition = self.scheduler._definition_for(source.duty_type)
                    context = self._draft_context(draft, exclude_ids={source.id})
                    conflicts.extend(
                        self.scheduler._candidate_blockers(
                            doctor=doctor,
                            duty_date=source.duty_date,
                            definition=definition,
                            context=context,
                            monthly_count=context.monthly_counts[doctor.id],
                            ignore_ids=frozenset({source.id}),
                        )
                    )
                    if not conflicts:
                        before = row_snapshot(source)
                        source.doctor_id = doctor.id
                        source.doctor = doctor
                        source.is_manual_override = True
                        source.source = "manual"
                        source.created_by_id = actor.id
                        if fields.get("notes") is not None:
                            source.notes = fields["notes"]
                        self.db.flush()
                        after = row_snapshot(source)
                        changed = True
        elif operation == "swap":
            source = get_row(fields.get("source_draft_assignment_id"), "source_draft_assignment_id")
            target = get_row(fields.get("target_draft_assignment_id"), "target_draft_assignment_id")
            if source and target:
                if source.id == target.id or source.doctor_id == target.doctor_id:
                    return self._draft_edit_result(draft, allowed=True, changed=False, conflicts=[], message="No swap is needed for these draft duties.")
                exclude_ids = {source.id, target.id}
                context = self._draft_context(draft, exclude_ids=exclude_ids)
                source_definition = self.scheduler._definition_for(source.duty_type)
                target_definition = self.scheduler._definition_for(target.duty_type)
                conflicts.extend(
                    self.scheduler._candidate_blockers(
                        doctor=source.doctor,
                        duty_date=target.duty_date,
                        definition=target_definition,
                        context=context,
                        monthly_count=context.monthly_counts[source.doctor_id],
                        ignore_ids=frozenset(exclude_ids),
                    )
                )
                conflicts.extend(
                    self.scheduler._candidate_blockers(
                        doctor=target.doctor,
                        duty_date=source.duty_date,
                        definition=source_definition,
                        context=context,
                        monthly_count=context.monthly_counts[target.doctor_id],
                        ignore_ids=frozenset(exclude_ids),
                    )
                )
                if not conflicts:
                    before = row_snapshot(source)
                    before_target = row_snapshot(target)
                    source_doctor = source.doctor
                    target_doctor = target.doctor
                    source.doctor_id = target_doctor.id
                    source.doctor = target_doctor
                    target.doctor_id = source_doctor.id
                    target.doctor = source_doctor
                    for row in (source, target):
                        row.is_manual_override = True
                        row.source = "manual"
                        row.created_by_id = actor.id
                    self.db.flush()
                    after = {"source": row_snapshot(source), "target": row_snapshot(target), "before": [before, before_target]}
                    changed = True
        else:
            add_conflict("INVALID_REQUEST", f"Unsupported draft operation: {operation}")

        if conflicts:
            self.db.rollback()
            conflicts = _json_safe(conflicts)
            raise RosterPublicationError(
                conflicts[0]["message"],
                code="DRAFT_EDIT_BLOCKED",
                conflicts=conflicts,
                current_revision=current_revision,
            )

        draft.draft_revision += 1
        draft.updated_at = utcnow()
        draft.validated_by_id = None
        draft.validated_at = None
        rows = self._draft_rows(draft.id)
        current_revision = self.scheduler.roster_revision(month=draft.month, year=draft.year)["revision"]
        validation_conflicts = self._validate_rows(
            month=draft.month,
            year=draft.year,
            rows=rows,
            base_revision=draft.base_revision,
            current_revision=current_revision,
            base_snapshot_hash=draft.base_snapshot_hash,
            check_stale=True,
            slot_blockers=(draft.summary_json or {}).get("slot_blockers") or {},
        )
        draft.validation_json = {
            "valid": len(validation_conflicts) == 0,
            "conflicts": validation_conflicts,
            "validated_at": utcnow().isoformat(),
            "base_revision": draft.base_revision,
            "current_revision": current_revision,
        }
        draft.status = "draft" if not validation_conflicts else "blocked"
        total_slots = ((end - start).days + 1) * len(DUTY_DEFINITIONS)
        summary = dict(draft.summary_json or {})
        summary.update(
            {
                "assignments_created": len(rows),
                "preserved_manual": sum(1 for row in rows if row.is_manual_override),
                "total_slots": total_slots,
                "vacant_slots": max(0, total_slots - len(rows)),
                "conflict_count": len(validation_conflicts),
            }
        )
        draft.summary_json = summary
        write_audit_log(
            self.db,
            actor=actor,
            action="roster.draft.edit",
            entity_type="RosterDraft",
            entity_id=draft.id,
            metadata={
                "operation": operation,
                "before": before,
                "after": after,
                "draft_revision": draft.draft_revision,
            },
        )
        self.db.commit()
        self.db.refresh(draft)
        return self._draft_edit_result(draft, allowed=True, changed=changed, conflicts=[], message="Draft edit saved.")

    def _draft_edit_result(self, draft: RosterDraft, *, allowed: bool, changed: bool, conflicts: list[dict[str, Any]], message: str) -> dict[str, Any]:
        return {
            "allowed": allowed,
            "changed": changed,
            "conflicts": conflicts,
            "message": message,
            "draft": draft,
            "comparison": self._comparison_for_draft(draft),
        }

    # ------------------------------------------------------------------
    # Publication and rollback
    # ------------------------------------------------------------------
    def publish_draft(
        self,
        draft_id: int,
        *,
        actor: User,
        expected_draft_revision: int,
        expected_revision: int | None = None,
        approval_note: str | None = None,
    ) -> dict[str, Any]:
        try:
            draft = self.db.query(RosterDraft).filter(RosterDraft.id == draft_id).one_or_none()
            if not draft:
                raise RosterPublicationError("Draft not found.", code="DRAFT_NOT_FOUND", status_code=404)
            month, year = draft.month, draft.year
            revision_row = self.scheduler._lock_revision_rows([(month, year)])[(month, year)]
            draft = (
                self.db.query(RosterDraft)
                .filter(RosterDraft.id == draft_id)
                .populate_existing()
                .with_for_update()
                .one()
            )

            if draft.draft_revision != expected_draft_revision:
                current = draft.draft_revision
                self.db.rollback()
                raise RosterPublicationError(
                    f"Draft changed from revision {expected_draft_revision} to {current}. Review it again before publishing.",
                    code="STALE_DRAFT_REVISION",
                    extra={"draft_revision": current, "expected_draft_revision": expected_draft_revision},
                )

            if draft.status == "published" and draft.published_version_id is not None:
                version = self.db.query(RosterVersion).filter(RosterVersion.id == draft.published_version_id).one()
                comparison = self._comparison_for_draft(draft)
                result = {"draft": draft, "version": version, "idempotent_replay": True, "comparison": comparison}
                self.db.commit()
                self.db.refresh(version)
                self.db.refresh(draft)
                return result

            current_revision = revision_row.revision
            if expected_revision is not None and expected_revision != current_revision:
                self.db.rollback()
                raise RosterPublicationError(
                    f"Published revision is {current_revision}, not {expected_revision}. Reload and review the latest draft.",
                    code="STALE_DRAFT",
                    current_revision=current_revision,
                    conflicts=[
                        {
                            "code": "STALE_DRAFT",
                            "severity": "high",
                            "message": (
                                f"Published revision is {current_revision}, not expected {expected_revision}. "
                                "Reload and review the latest draft."
                            ),
                            "expected_revision": expected_revision,
                            "current_revision": current_revision,
                        }
                    ],
                )

            current_snapshot = [self._snapshot_item(row) for row in self._published_rows(month, year)]
            current_hash = _snapshot_hash(current_snapshot)
            if draft.base_revision != current_revision or (
                draft.base_snapshot_hash and draft.base_snapshot_hash != current_hash
            ):
                self.db.rollback()
                raise RosterPublicationError(
                    "Draft is stale because the published roster changed after it was generated.",
                    code="STALE_DRAFT",
                    current_revision=current_revision,
                    conflicts=[
                        {
                            "code": "STALE_DRAFT",
                            "severity": "high",
                            "message": (
                                f"Draft was generated from published revision {draft.base_revision}, "
                                f"but the current published revision is {current_revision}. Generate a new draft."
                            ),
                            "expected_revision": draft.base_revision,
                            "current_revision": current_revision,
                        }
                    ],
                )

            rows = self._draft_rows(draft.id)
            slot_blockers = (draft.summary_json or {}).get("slot_blockers") or {}
            conflicts = self._validate_rows(
                month=month,
                year=year,
                rows=rows,
                base_revision=draft.base_revision,
                current_revision=current_revision,
                base_snapshot_hash=draft.base_snapshot_hash,
                check_stale=False,
                slot_blockers=slot_blockers,
            )
            if conflicts:
                self.db.rollback()
                raise RosterPublicationError(
                    "Draft validation failed. Resolve all blockers before publishing.",
                    code="DRAFT_VALIDATION_FAILED",
                    current_revision=current_revision,
                    conflicts=conflicts,
                )

            comparison = self._comparison_for_draft(draft)

            # Preserve a baseline version for the published rows that existed before
            # the first draft-based publication of this period.
            existing_version = (
                self.db.query(RosterVersion)
                .filter(
                    RosterVersion.month == month,
                    RosterVersion.year == year,
                    RosterVersion.revision == current_revision,
                )
                .one_or_none()
            )
            if not existing_version and current_snapshot:
                baseline = RosterVersion(
                    month=month,
                    year=year,
                    revision=current_revision,
                    kind="baseline",
                    draft_id=None,
                    published_by_id=revision_row.updated_by_id,
                    published_at=revision_row.updated_at or utcnow(),
                    reason="Baseline captured before first draft publication.",
                    snapshot_json=current_snapshot,
                    summary_json={"assignment_count": len(current_snapshot)},
                )
                self.db.add(baseline)
                self.db.flush()

            self.db.query(DutyAssignment).filter(
                DutyAssignment.duty_date >= month_bounds(month, year)[0],
                DutyAssignment.duty_date <= month_bounds(month, year)[1],
            ).delete(synchronize_session=False)
            self.db.flush()
            for row in rows:
                self.db.add(
                    DutyAssignment(
                        doctor_id=row.doctor_id,
                        duty_date=row.duty_date,
                        duty_type=row.duty_type,
                        shift=row.shift,
                        is_manual_override=row.is_manual_override,
                        source=row.source,
                        notes=row.notes,
                        created_by_id=row.created_by_id or actor.id,
                    )
                )
            self.db.flush()

            new_revision = self.scheduler._bump_revision(month, year, actor)
            refresh_balance_ledgers(self.db, month, year)
            summary = calculate_monthly_summary(self.db, month, year)
            snapshot = [self._snapshot_item(row) for row in self._published_rows(month, year)]
            version = RosterVersion(
                month=month,
                year=year,
                revision=new_revision,
                kind="publication",
                draft_id=draft.id,
                published_by_id=actor.id,
                published_at=utcnow(),
                reason=approval_note,
                snapshot_json=snapshot,
                summary_json={
                    "assignment_count": len(snapshot),
                    "total_duties": summary["total_duties"],
                    "emergency_duties": summary["emergency_duties"],
                    "indoor_duties": summary["indoor_duties"],
                    "outdoor_duties": summary["outdoor_duties"],
                    "night_duties": summary["night_duties"],
                },
            )
            self.db.add(version)
            self.db.flush()

            draft.status = "published"
            draft.published_by_id = actor.id
            draft.published_at = utcnow()
            draft.published_version_id = version.id
            draft.validation_json = {
                "valid": True,
                "conflicts": [],
                "validated_at": utcnow().isoformat(),
                "base_revision": draft.base_revision,
                "current_revision": current_revision,
            }
            draft.updated_at = utcnow()
            notification_count = self._notify_published(
                actor=actor,
                month=month,
                year=year,
                revision=new_revision,
                rows=snapshot,
                kind="published",
            )
            write_audit_log(
                self.db,
                actor=actor,
                action="roster.publish",
                entity_type="RosterVersion",
                entity_id=version.id,
                metadata={
                    "month": month,
                    "year": year,
                    "revision": new_revision,
                    "draft_id": draft.id,
                    "approval_note": approval_note,
                    "assignment_count": len(snapshot),
                    "notifications_queued": notification_count,
                },
            )
            self.db.commit()
            self.db.refresh(version)
            self.db.refresh(draft)
            return {
                "draft": draft,
                "version": version,
                "idempotent_replay": False,
                "comparison": comparison,
            }
        except RosterPublicationError:
            raise
        except Exception:
            self.db.rollback()
            raise

    def list_versions(self, *, month: int, year: int) -> list[dict[str, Any]]:
        current_revision = self.scheduler.roster_revision(month=month, year=year)["revision"]
        rows = (
            self.db.query(RosterVersion)
            .options(joinedload(RosterVersion.published_by))
            .filter(RosterVersion.month == month, RosterVersion.year == year)
            .order_by(RosterVersion.revision.desc(), RosterVersion.id.desc())
            .all()
        )
        return [self._version_dict(row, current_revision=current_revision) for row in rows]

    def get_version(self, version_id: int) -> RosterVersion:
        version = (
            self.db.query(RosterVersion)
            .options(joinedload(RosterVersion.published_by))
            .filter(RosterVersion.id == version_id)
            .one_or_none()
        )
        if not version:
            raise RosterPublicationError("Roster version not found.", code="VERSION_NOT_FOUND", status_code=404)
        return version

    def version_detail(self, version_id: int) -> dict[str, Any]:
        version = self.get_version(version_id)
        current_revision = self.scheduler.roster_revision(month=version.month, year=version.year)["revision"]
        data = self._version_dict(version, current_revision=current_revision)
        data["assignments"] = version.snapshot_json
        return data

    def rollback_version(
        self,
        version_id: int,
        *,
        actor: User,
        expected_revision: int | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        try:
            version = self.db.query(RosterVersion).filter(RosterVersion.id == version_id).one_or_none()
            if not version:
                raise RosterPublicationError("Roster version not found.", code="VERSION_NOT_FOUND", status_code=404)
            month, year = version.month, version.year
            revision_row = self.scheduler._lock_revision_rows([(month, year)])[(month, year)]
            version = (
                self.db.query(RosterVersion)
                .filter(RosterVersion.id == version_id)
                .populate_existing()
                .one()
            )
            current_revision = revision_row.revision
            if expected_revision is not None and expected_revision != current_revision:
                self.db.rollback()
                raise RosterPublicationError(
                    f"Published revision is {current_revision}, not {expected_revision}. Reload history and try again.",
                    code="STALE_REVISION",
                    current_revision=current_revision,
                    conflicts=[
                        {
                            "code": "STALE_REVISION",
                            "severity": "high",
                            "message": (
                                f"Published revision is {current_revision}, not expected {expected_revision}. "
                                "Reload history and try again."
                            ),
                            "expected_revision": expected_revision,
                            "current_revision": current_revision,
                        }
                    ],
                )
            if version.revision == current_revision:
                self.db.rollback()
                raise RosterPublicationError(
                    "That version is already the current published revision.",
                    code="ALREADY_CURRENT",
                    current_revision=current_revision,
                    conflicts=[
                        {
                            "code": "ALREADY_CURRENT",
                            "severity": "low",
                            "message": "That version is already the current published revision.",
                            "current_revision": current_revision,
                        }
                    ],
                )

            rows = self._rows_from_snapshot(version.snapshot_json or [])
            conflicts = self._validate_rows(
                month=month,
                year=year,
                rows=rows,
                base_revision=None,
                current_revision=current_revision,
                base_snapshot_hash=None,
                check_stale=False,
            )
            if conflicts:
                self.db.rollback()
                raise RosterPublicationError(
                    "The historical version is no longer valid against current leave, activity, and coverage rules.",
                    code="ROLLBACK_VALIDATION_FAILED",
                    current_revision=current_revision,
                    conflicts=conflicts,
                )

            start, end = month_bounds(month, year)
            self.db.query(DutyAssignment).filter(
                DutyAssignment.duty_date >= start,
                DutyAssignment.duty_date <= end,
            ).delete(synchronize_session=False)
            self.db.flush()
            for row in rows:
                self.db.add(
                    DutyAssignment(
                        doctor_id=row.doctor_id,
                        duty_date=row.duty_date,
                        duty_type=row.duty_type,
                        shift=row.shift,
                        is_manual_override=row.is_manual_override,
                        source=row.source,
                        notes=row.notes,
                        created_by_id=actor.id,
                    )
                )
            self.db.flush()
            new_revision = self.scheduler._bump_revision(month, year, actor)
            refresh_balance_ledgers(self.db, month, year)
            summary = calculate_monthly_summary(self.db, month, year)
            snapshot = [self._snapshot_item(row) for row in self._published_rows(month, year)]
            restored = RosterVersion(
                month=month,
                year=year,
                revision=new_revision,
                kind="rollback",
                draft_id=None,
                published_by_id=actor.id,
                published_at=utcnow(),
                reason=reason,
                rollback_of_version_id=version.id,
                source_version_id=version.id,
                snapshot_json=snapshot,
                summary_json={
                    "assignment_count": len(snapshot),
                    "total_duties": summary["total_duties"],
                    "emergency_duties": summary["emergency_duties"],
                    "indoor_duties": summary["indoor_duties"],
                    "outdoor_duties": summary["outdoor_duties"],
                    "night_duties": summary["night_duties"],
                    "restored_from_revision": version.revision,
                },
            )
            self.db.add(restored)
            self.db.flush()
            notification_count = self._notify_published(
                actor=actor,
                month=month,
                year=year,
                revision=new_revision,
                rows=snapshot,
                kind="rolled_back",
            )
            write_audit_log(
                self.db,
                actor=actor,
                action="roster.rollback",
                entity_type="RosterVersion",
                entity_id=restored.id,
                metadata={
                    "month": month,
                    "year": year,
                    "revision": new_revision,
                    "rollback_of_version_id": version.id,
                    "rollback_of_revision": version.revision,
                    "reason": reason,
                    "notifications_queued": notification_count,
                },
            )
            self.db.commit()
            self.db.refresh(restored)
            return {"version": restored, "restored_from": version, "notifications_queued": notification_count}
        except RosterPublicationError:
            raise
        except Exception:
            self.db.rollback()
            raise

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _published_rows(self, month: int, year: int) -> list[DutyAssignment]:
        start, end = month_bounds(month, year)
        return (
            self.db.query(DutyAssignment)
            .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
            .filter(DutyAssignment.duty_date >= start, DutyAssignment.duty_date <= end)
            .order_by(DutyAssignment.duty_date.asc(), DutyAssignment.duty_type.asc())
            .all()
        )

    def _adjacent_published_rows(self, month: int, year: int) -> list[DutyAssignment]:
        start, end = month_bounds(month, year)
        window_start = start - timedelta(days=1)
        window_end = end + timedelta(days=1)
        return (
            self.db.query(DutyAssignment)
            .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
            .filter(
                DutyAssignment.duty_date >= window_start,
                DutyAssignment.duty_date <= window_end,
                or_(DutyAssignment.duty_date < start, DutyAssignment.duty_date > end),
            )
            .all()
        )

    def _draft_rows(self, draft_id: int) -> list[RosterDraftAssignment]:
        return (
            self.db.query(RosterDraftAssignment)
            .options(joinedload(RosterDraftAssignment.doctor).joinedload(Doctor.department))
            .filter(RosterDraftAssignment.draft_id == draft_id)
            .order_by(RosterDraftAssignment.duty_date.asc(), RosterDraftAssignment.duty_type.asc())
            .all()
        )

    def _snapshot_item(self, row: DutyAssignment | RosterDraftAssignment) -> dict[str, Any]:
        return {
            "assignment_id": getattr(row, "id", None),
            "doctor_id": row.doctor_id,
            "doctor_name": row.doctor.name if row.doctor else None,
            "duty_date": row.duty_date.isoformat(),
            "duty_type": row.duty_type.value,
            "shift": row.shift.value,
            "is_manual_override": row.is_manual_override,
            "source": row.source,
            "notes": row.notes,
            "created_by_id": row.created_by_id,
        }

    def _rows_from_snapshot(self, items: list[dict[str, Any]]) -> list[_ValidationAssignment]:
        doctor_ids = {int(item["doctor_id"]) for item in items if item.get("doctor_id") is not None}
        doctors = {
            doctor.id: doctor
            for doctor in (
                self.db.query(Doctor)
                .options(joinedload(Doctor.department))
                .filter(Doctor.id.in_(doctor_ids))
                .all()
                if doctor_ids
                else []
            )
        }
        rows: list[_ValidationAssignment] = []
        for item in items:
            doctor_id = int(item["doctor_id"])
            duty_type = item["duty_type"]
            shift = item["shift"]
            rows.append(
                _ValidationAssignment(
                    id=item.get("assignment_id"),
                    doctor_id=doctor_id,
                    duty_date=date.fromisoformat(str(item["duty_date"])),
                    duty_type=duty_type if isinstance(duty_type, DutyType) else DutyType(duty_type),
                    shift=shift if isinstance(shift, ShiftType) else ShiftType(shift),
                    is_manual_override=bool(item.get("is_manual_override")),
                    source=str(item.get("source") or "auto"),
                    notes=item.get("notes"),
                    doctor=doctors.get(doctor_id),
                )
            )
        return rows

    def _build_context(
        self,
        start: date,
        end: date,
        period_rows: list[RosterDraftAssignment],
        adjacent_rows: list[DutyAssignment],
    ) -> RosterContext:
        window_rows = list(adjacent_rows) + list(period_rows)
        by_doctor_day: dict[tuple[int, date], list[Any]] = defaultdict(list)
        for item in window_rows:
            by_doctor_day[(item.doctor_id, item.duty_date)].append(item)
        by_slot = {(item.duty_date, item.duty_type): item for item in period_rows}
        approved_leaves = self.scheduler._approved_leave_dates(start - timedelta(days=1), end + timedelta(days=1))
        context = RosterContext(
            start=start,
            end=end,
            window_assignments=window_rows,
            in_period=period_rows,
            by_doctor_day=by_doctor_day,
            by_slot=by_slot,
            approved_leaves=approved_leaves,
        )
        for item in period_rows:
            context.monthly_counts[item.doctor_id] += 1
            context.type_counts[item.doctor_id][item.duty_type] += 1
            context.workload_scores[item.doctor_id] += self.scheduler._definition_for(item.duty_type).workload_weight
            if item.shift == ShiftType.NIGHT:
                context.night_counts[item.doctor_id] += 1
        return context

    def _draft_context(self, draft: RosterDraft, *, exclude_ids: set[int]) -> RosterContext:
        start, end = month_bounds(draft.month, draft.year)
        rows = [row for row in self._draft_rows(draft.id) if row.id not in exclude_ids]
        adjacent_rows = self._adjacent_published_rows(draft.month, draft.year)
        return self._build_context(start, end, rows, adjacent_rows)

    def _validate_rows(
        self,
        *,
        month: int,
        year: int,
        rows: list[RosterDraftAssignment] | list[_ValidationAssignment],
        base_revision: int | None,
        current_revision: int,
        base_snapshot_hash: str | None,
        check_stale: bool,
        slot_blockers: dict[str, list[dict[str, Any]]] | None = None,
    ) -> list[dict[str, Any]]:
        start, end = month_bounds(month, year)
        slot_blockers = slot_blockers or {}
        conflicts: list[dict[str, Any]] = []
        seen_conflicts: set[tuple[Any, ...]] = set()

        def add_conflict(
            code: str,
            message: str,
            *,
            severity: str = "high",
            duty_date: date | None = None,
            duty_type: DutyType | None = None,
            doctor_id: int | None = None,
            doctor_name: str | None = None,
            assignment_id: int | None = None,
            extra: dict[str, Any] | None = None,
        ) -> None:
            key = (code, duty_date, duty_type, doctor_id, assignment_id)
            if key in seen_conflicts:
                return
            seen_conflicts.add(key)
            item = {
                "code": code,
                "severity": severity,
                "message": message,
                "duty_date": duty_date.isoformat() if isinstance(duty_date, date) else duty_date,
                "duty_type": duty_type.value if isinstance(duty_type, DutyType) else duty_type,
                "doctor_id": doctor_id,
                "doctor_name": doctor_name,
                "assignment_id": assignment_id,
            }
            if extra:
                item.update(extra)
            conflicts.append(item)

        if check_stale and base_revision is not None:
            stale = base_revision != current_revision
            if not stale and base_snapshot_hash:
                published_snapshot = [self._snapshot_item(row) for row in self._published_rows(month, year)]
                stale = base_snapshot_hash != _snapshot_hash(published_snapshot)
            if stale:
                add_conflict(
                    "STALE_DRAFT",
                    (
                        f"Draft was generated from published revision {base_revision}, "
                        f"but the current published revision is {current_revision}. Generate a new draft."
                    ),
                    duty_date=None,
                    extra={"expected_revision": base_revision, "current_revision": current_revision},
                )

        doctor_ids = {row.doctor_id for row in rows}
        doctors = {
            doctor.id: doctor
            for doctor in (
                self.db.query(Doctor)
                .options(joinedload(Doctor.department))
                .filter(Doctor.id.in_(doctor_ids))
                .all()
                if doctor_ids
                else []
            )
        }
        approved_leaves = self.scheduler._approved_leave_dates(start - timedelta(days=1), end + timedelta(days=1))
        adjacent_rows = self._adjacent_published_rows(month, year)

        by_slot: dict[tuple[date, DutyType], Any] = {}
        by_doctor_day: dict[tuple[int, date], list[Any]] = defaultdict(list)
        monthly_counts: dict[int, int] = defaultdict(int)
        for row in rows:
            key = (row.duty_date, row.duty_type)
            if key in by_slot:
                add_conflict(
                    "DUPLICATE_SLOT",
                    f"More than one draft assignment targets {row.duty_type.value} on {row.duty_date.isoformat()}.",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctors.get(row.doctor_id).name if doctors.get(row.doctor_id) else getattr(row.doctor, "name", None),
                    assignment_id=getattr(row, "id", None),
                )
            else:
                by_slot[key] = row
            by_doctor_day[(row.doctor_id, row.duty_date)].append(row)
            if start <= row.duty_date <= end:
                monthly_counts[row.doctor_id] += 1

        for row in adjacent_rows:
            by_doctor_day[(row.doctor_id, row.duty_date)].append(row)

        for row in rows:
            doctor = doctors.get(row.doctor_id) or getattr(row, "doctor", None)
            doctor_name = doctor.name if doctor else None
            assignment_id = getattr(row, "id", None)
            if not doctor:
                add_conflict(
                    "DOCTOR_NOT_FOUND",
                    "Assigned doctor does not exist.",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctor_name,
                    assignment_id=assignment_id,
                )
            elif not doctor.is_active:
                add_conflict(
                    "DOCTOR_INACTIVE",
                    f"{doctor.name} is inactive and cannot receive duties.",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=doctor.id,
                    doctor_name=doctor.name,
                    assignment_id=assignment_id,
                )

            same_day = by_doctor_day.get((row.doctor_id, row.duty_date), [])
            if len(same_day) > 1:
                add_conflict(
                    "DOUBLE_DUTY",
                    f"{doctor_name or 'Doctor'} has more than one duty on {row.duty_date.isoformat()}.",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctor_name,
                    assignment_id=assignment_id,
                )
            if (row.doctor_id, row.duty_date) in approved_leaves:
                add_conflict(
                    "ON_LEAVE",
                    f"{doctor_name or 'Doctor'} is on approved leave on {row.duty_date.isoformat()}.",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctor_name,
                    assignment_id=assignment_id,
                )
            if doctor and self.scheduler._is_weekly_off(doctor, row.duty_date):
                add_conflict(
                    "WEEKLY_OFF",
                    f"{doctor.name} has weekly off on {row.duty_date.isoformat()}.",
                    severity="medium",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctor.name,
                    assignment_id=assignment_id,
                )
            if doctor and monthly_counts[row.doctor_id] > doctor.max_monthly_duty:
                add_conflict(
                    "OVERLOADED",
                    f"{doctor.name} exceeds max monthly duty ({doctor.max_monthly_duty}).",
                    severity="medium",
                    duty_date=row.duty_date,
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctor.name,
                    assignment_id=assignment_id,
                )

        night_pairs_seen: set[tuple[int, date, date]] = set()
        for row in rows:
            if row.shift != ShiftType.NIGHT:
                continue
            for offset in (-1, 1):
                other_date = row.duty_date + timedelta(days=offset)
                adjacent_nights = [
                    item
                    for item in by_doctor_day.get((row.doctor_id, other_date), [])
                    if item.shift == ShiftType.NIGHT
                ]
                if not adjacent_nights:
                    continue
                pair = (row.doctor_id, min(row.duty_date, other_date), max(row.duty_date, other_date))
                if pair in night_pairs_seen:
                    continue
                night_pairs_seen.add(pair)
                doctor = doctors.get(row.doctor_id) or getattr(row, "doctor", None)
                doctor_name = doctor.name if doctor else None
                add_conflict(
                    "CONSECUTIVE_NIGHT",
                    f"{doctor_name or 'Doctor'} has consecutive night duties on {pair[1].isoformat()} and {pair[2].isoformat()}.",
                    severity="medium",
                    duty_date=max(row.duty_date, other_date),
                    duty_type=row.duty_type,
                    doctor_id=row.doctor_id,
                    doctor_name=doctor_name,
                    assignment_id=getattr(row, "id", None),
                )

        current = start
        while current <= end:
            for definition in DUTY_DEFINITIONS:
                if (current, definition.duty_type) in by_slot:
                    continue
                key = f"{current.isoformat()}|{definition.duty_type.value}"
                blockers = slot_blockers.get(key, [])
                add_conflict(
                    "UNFILLED_SLOT",
                    f"No doctor assigned for {definition.duty_type.value} on {current.isoformat()}.",
                    duty_date=current,
                    duty_type=definition.duty_type,
                    extra={"blocking_reasons": blockers, "candidate_reasons": blockers},
                )
            current += timedelta(days=1)

        return conflicts

    def _comparison_for_draft(self, draft: RosterDraft) -> dict[str, Any]:
        draft_rows = self._draft_rows(draft.id)
        published_rows = self._published_rows(draft.month, draft.year)
        draft_by_slot = {(row.duty_date, row.duty_type): row for row in draft_rows}
        published_by_slot = {(row.duty_date, row.duty_type): row for row in published_rows}
        start, end = month_bounds(draft.month, draft.year)

        added: list[dict[str, Any]] = []
        changed: list[dict[str, Any]] = []
        retained: list[dict[str, Any]] = []
        removed: list[dict[str, Any]] = []
        vacant: list[dict[str, Any]] = []

        for slot in sorted(set(draft_by_slot) | set(published_by_slot), key=lambda item: (item[0], item[1].value)):
            draft_row = draft_by_slot.get(slot)
            published_row = published_by_slot.get(slot)
            if draft_row and not published_row:
                added.append(self._snapshot_item(draft_row))
            elif draft_row and published_row:
                if draft_row.doctor_id == published_row.doctor_id:
                    retained.append(self._snapshot_item(draft_row))
                else:
                    before = self._snapshot_item(published_row)
                    after = self._snapshot_item(draft_row)
                    changed.append(
                        {
                            "duty_date": slot[0].isoformat(),
                            "duty_type": slot[1].value,
                            "before": before,
                            "after": after,
                            "from": before,
                            "to": after,
                            "previous_doctor_id": published_row.doctor_id,
                            "previous_doctor_name": published_row.doctor.name if published_row.doctor else None,
                            "new_doctor_id": draft_row.doctor_id,
                            "new_doctor_name": draft_row.doctor.name if draft_row.doctor else None,
                        }
                    )
            elif published_row and not draft_row:
                removed.append(self._snapshot_item(published_row))

        current = start
        while current <= end:
            for definition in DUTY_DEFINITIONS:
                if (current, definition.duty_type) not in draft_by_slot:
                    vacant.append(
                        {
                            "duty_date": current.isoformat(),
                            "duty_type": definition.duty_type.value,
                            "shift": definition.shift.value,
                        }
                    )
            current += timedelta(days=1)

        workload_differences = self._workload_differences(draft_rows, published_rows)
        current_revision = self.scheduler.roster_revision(month=draft.month, year=draft.year)["revision"]
        current_snapshot = [self._snapshot_item(row) for row in published_rows]
        is_published = draft.status == "published"
        is_stale = False if is_published else (
            draft.base_revision != current_revision
            or (bool(draft.base_snapshot_hash) and draft.base_snapshot_hash != _snapshot_hash(current_snapshot))
        )
        blockers = self._validate_rows(
            month=draft.month,
            year=draft.year,
            rows=draft_rows,
            base_revision=draft.base_revision,
            current_revision=current_revision,
            base_snapshot_hash=draft.base_snapshot_hash,
            check_stale=not is_published,
            slot_blockers=(draft.summary_json or {}).get("slot_blockers") or {},
        )
        return {
            "draft_id": draft.id,
            "month": draft.month,
            "year": draft.year,
            "status": draft.status,
            "draft_revision": draft.draft_revision,
            "base_revision": draft.base_revision,
            "current_revision": current_revision,
            "is_stale": is_stale,
            "counts": {
                "added": len(added),
                "changed": len(changed),
                "retained": len(retained),
                "removed": len(removed),
                "vacant": len(vacant),
                "total_slots": len(vacant) + len(draft_rows),
            },
            "added": added,
            "changed": changed,
            "retained": retained,
            "removed": removed,
            "vacant": vacant,
            "workload_differences": workload_differences,
            "blocking_reasons": blockers,
            "validation": {"valid": len(blockers) == 0, "conflicts": blockers},
        }

    def _workload_differences(
        self,
        draft_rows: list[RosterDraftAssignment],
        published_rows: list[DutyAssignment],
    ) -> list[dict[str, Any]]:
        doctors = self.db.query(Doctor).order_by(Doctor.name.asc()).all()
        stats: dict[int, dict[str, Any]] = {}
        for doctor in doctors:
            stats[doctor.id] = {
                "doctor_id": doctor.id,
                "doctor_name": doctor.name,
                "department": doctor.department.name if doctor.department else None,
                "is_active": doctor.is_active,
                "max_monthly_duty": doctor.max_monthly_duty,
                "published_total": 0,
                "draft_total": 0,
                "published_workload": 0.0,
                "draft_workload": 0.0,
            }
        for row in published_rows:
            entry = stats.setdefault(
                row.doctor_id,
                {
                    "doctor_id": row.doctor_id,
                    "doctor_name": row.doctor.name if row.doctor else f"Doctor {row.doctor_id}",
                    "department": row.doctor.department.name if row.doctor and row.doctor.department else None,
                    "is_active": row.doctor.is_active if row.doctor else False,
                    "max_monthly_duty": row.doctor.max_monthly_duty if row.doctor else 0,
                    "published_total": 0,
                    "draft_total": 0,
                    "published_workload": 0.0,
                    "draft_workload": 0.0,
                },
            )
            entry["published_total"] += 1
            entry["published_workload"] += self.scheduler._definition_for(row.duty_type).workload_weight
        for row in draft_rows:
            entry = stats.setdefault(
                row.doctor_id,
                {
                    "doctor_id": row.doctor_id,
                    "doctor_name": row.doctor.name if row.doctor else f"Doctor {row.doctor_id}",
                    "department": row.doctor.department.name if row.doctor and row.doctor.department else None,
                    "is_active": row.doctor.is_active if row.doctor else False,
                    "max_monthly_duty": row.doctor.max_monthly_duty if row.doctor else 0,
                    "published_total": 0,
                    "draft_total": 0,
                    "published_workload": 0.0,
                    "draft_workload": 0.0,
                },
            )
            entry["draft_total"] += 1
            entry["draft_workload"] += self.scheduler._definition_for(row.duty_type).workload_weight
        result = []
        for entry in sorted(stats.values(), key=lambda item: item["doctor_name"]):
            entry["total_delta"] = entry["draft_total"] - entry["published_total"]
            entry["workload_delta"] = round(entry["draft_workload"] - entry["published_workload"], 2)
            entry["published_workload"] = round(entry["published_workload"], 2)
            entry["draft_workload"] = round(entry["draft_workload"], 2)
            result.append(entry)
        return result

    def _notify_published(
        self,
        *,
        actor: User,
        month: int,
        year: int,
        revision: int,
        rows: list[dict[str, Any]],
        kind: str,
    ) -> int:
        doctor_ids = {int(item["doctor_id"]) for item in rows if item.get("doctor_id") is not None}
        if not doctor_ids:
            return 0
        doctors = (
            self.db.query(Doctor)
            .options(joinedload(Doctor.user))
            .filter(Doctor.id.in_(doctor_ids))
            .all()
        )
        count = 0
        title = f"Roster {kind} for {month:02d}/{year}"
        for doctor in doctors:
            if not doctor.user or not doctor.user.is_active:
                continue
            queue_system_notification(
                self.db,
                user=doctor.user,
                title=title,
                message=(
                    f"The duty roster for {month:02d}/{year} has been {kind} at revision {revision} "
                    f"by {actor.full_name}. Open your schedule to review your assigned duties."
                ),
            )
            count += 1
        return count

    def _version_dict(self, version: RosterVersion, *, current_revision: int) -> dict[str, Any]:
        return {
            "id": version.id,
            "month": version.month,
            "year": version.year,
            "revision": version.revision,
            "kind": version.kind,
            "draft_id": version.draft_id,
            "published_by_id": version.published_by_id,
            "published_by_name": version.published_by.full_name if version.published_by else None,
            "published_at": version.published_at,
            "reason": version.reason,
            "rollback_of_version_id": version.rollback_of_version_id,
            "source_version_id": version.source_version_id,
            "assignment_count": len(version.snapshot_json or []),
            "summary_json": version.summary_json,
            "is_current": version.revision == current_revision,
        }
