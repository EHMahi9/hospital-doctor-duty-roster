from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from heapq import heappop, heappush
from random import Random
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, joinedload

from app.db.base import utcnow
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment, RosterRevision, RosterRun
from app.models.enums import DutyType, LeaveStatus, PreferredShift, ShiftType
from app.models.leave import LeaveRequest
from app.models.user import User
from app.services.analytics_service import calculate_monthly_summary, month_bounds, refresh_balance_ledgers
from app.services.audit_service import write_audit_log


class StaleRosterRevision(Exception):
    def __init__(self, conflicts: list[dict[str, Any]], revisions: dict[str, int] | None = None) -> None:
        super().__init__(conflicts[0]["message"] if conflicts else "Roster revision is stale.")
        self.conflicts = conflicts
        self.revisions = revisions or {}

WEEKDAY_INDEX = {
    "Monday": 0,
    "Tuesday": 1,
    "Wednesday": 2,
    "Thursday": 3,
    "Friday": 4,
    "Saturday": 5,
    "Sunday": 6,
}


@dataclass(frozen=True)
class DutyDefinition:
    duty_type: DutyType
    shift: ShiftType
    workload_weight: float


DUTY_DEFINITIONS: tuple[DutyDefinition, ...] = (
    DutyDefinition(DutyType.EMERGENCY_MORNING, ShiftType.MORNING, 1.2),
    DutyDefinition(DutyType.EMERGENCY_EVENING, ShiftType.EVENING, 1.2),
    DutyDefinition(DutyType.EMERGENCY_NIGHT, ShiftType.NIGHT, 1.6),
    DutyDefinition(DutyType.INDOOR_MORNING, ShiftType.MORNING, 1.0),
    DutyDefinition(DutyType.INDOOR_NIGHT, ShiftType.NIGHT, 1.4),
    DutyDefinition(DutyType.OUTDOOR, ShiftType.OUTDOOR, 0.9),
)


@dataclass
class RosterContext:
    start: date
    end: date
    window_assignments: list[DutyAssignment]
    in_period: list[DutyAssignment]
    by_doctor_day: dict[tuple[int, date], list[DutyAssignment]]
    by_slot: dict[tuple[date, DutyType], DutyAssignment]
    approved_leaves: set[tuple[int, date]]
    monthly_counts: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    type_counts: dict[int, dict[DutyType, int]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(int))
    )
    night_counts: dict[int, int] = field(default_factory=lambda: defaultdict(int))
    workload_scores: dict[int, float] = field(default_factory=lambda: defaultdict(float))


class RosterScheduler:
    def __init__(self, db: Session) -> None:
        self.db = db

    def generate_monthly_roster(
        self,
        *,
        month: int,
        year: int,
        actor: User | None,
        overwrite: bool = False,
        preserve_manual_overrides: bool = True,
        seed: int | None = None,
    ) -> dict[str, Any]:
        start, end = month_bounds(month, year)
        random = Random(seed)
        self._lock_revision_rows([(month, year)])

        if overwrite:
            delete_query = self.db.query(DutyAssignment).filter(
                DutyAssignment.duty_date >= start,
                DutyAssignment.duty_date <= end,
            )
            if preserve_manual_overrides:
                delete_query = delete_query.filter(DutyAssignment.is_manual_override.is_(False))
            delete_query.delete(synchronize_session=False)
            self.db.flush()

        doctors = (
            self.db.query(Doctor)
            .options(joinedload(Doctor.department))
            .filter(Doctor.is_active.is_(True))
            .order_by(Doctor.name.asc())
            .all()
        )
        if not doctors:
            raise ValueError("No active doctors are available for roster generation.")

        context = self._build_context(start, end)
        monthly_counts = defaultdict(int, context.monthly_counts)
        type_counts = defaultdict(lambda: defaultdict(int))
        for doctor_id, counts in context.type_counts.items():
            for duty_type, count in counts.items():
                type_counts[doctor_id][duty_type] = count
        night_counts = defaultdict(int, context.night_counts)
        workload_scores = defaultdict(float, context.workload_scores)

        run = RosterRun(month=month, year=year, generated_by_id=actor.id if actor else None, seed=seed, status="running")
        self.db.add(run)
        self.db.flush()

        created_count = 0
        conflicts: list[dict[str, Any]] = []
        current = start
        while current <= end:
            for definition in DUTY_DEFINITIONS:
                if (current, definition.duty_type) in context.by_slot:
                    continue

                heap: list[tuple[float, int, Doctor]] = []
                for doctor in doctors:
                    reasons = self._candidate_blockers(
                        doctor=doctor,
                        duty_date=current,
                        definition=definition,
                        context=context,
                        monthly_count=monthly_counts[doctor.id],
                    )
                    if reasons:
                        continue

                    score = self._candidate_score(
                        doctor=doctor,
                        definition=definition,
                        monthly_count=monthly_counts[doctor.id],
                        type_count=type_counts[doctor.id][definition.duty_type],
                        night_count=night_counts[doctor.id],
                        workload_score=workload_scores[doctor.id],
                        random=random,
                    )
                    heappush(heap, (score, doctor.id, doctor))

                if not heap:
                    conflicts.append(
                        {
                            "code": "UNFILLED_SLOT",
                            "severity": "high",
                            "message": f"No eligible doctor found for {definition.duty_type.value} on {current.isoformat()}.",
                            "duty_date": current,
                            "duty_type": definition.duty_type,
                        }
                    )
                    continue

                _, _, selected = heappop(heap)
                assignment = DutyAssignment(
                    doctor_id=selected.id,
                    duty_date=current,
                    duty_type=definition.duty_type,
                    shift=definition.shift,
                    roster_run_id=run.id,
                    created_by_id=actor.id if actor else None,
                    is_manual_override=False,
                    source="auto",
                )
                self.db.add(assignment)
                self.db.flush()
                created_count += 1
                context.by_slot[(current, definition.duty_type)] = assignment
                context.by_doctor_day[(selected.id, current)].append(assignment)
                monthly_counts[selected.id] += 1
                type_counts[selected.id][definition.duty_type] += 1
                workload_scores[selected.id] += definition.workload_weight
                if definition.shift == ShiftType.NIGHT:
                    night_counts[selected.id] += 1

            current += timedelta(days=1)

        if created_count > 0 or overwrite:
            self._bump_revision(month, year, actor)
        refresh_balance_ledgers(self.db, month, year)
        summary = calculate_monthly_summary(self.db, month, year)
        run.status = "completed_with_conflicts" if conflicts else "completed"
        run.summary_json = {
            "assignments_created": created_count,
            "conflict_count": len(conflicts),
            "total_duties": summary["total_duties"],
        }
        write_audit_log(
            self.db,
            actor=actor,
            action="roster.generate",
            entity_type="RosterRun",
            entity_id=run.id,
            metadata={"month": month, "year": year, "assignments_created": created_count, "conflicts": len(conflicts)},
        )
        self.db.commit()
        self.db.refresh(run)
        return {"run": run, "assignments_created": created_count, "conflicts": conflicts}

    def manual_override(
        self,
        *,
        doctor_id: int,
        duty_date: date,
        duty_type: DutyType,
        notes: str | None,
        force: bool,
        actor: User,
    ) -> tuple[DutyAssignment | None, list[dict[str, Any]]]:
        if force:
            return None, [
                {
                    "code": "FORCE_DISABLED",
                    "severity": "high",
                    "message": "Forced overrides are disabled. Use an explicit assign, move, replace or swap operation.",
                    "duty_date": duty_date,
                    "duty_type": duty_type,
                    "doctor_id": doctor_id,
                }
            ]

        month, year = duty_date.month, duty_date.year
        fields = {
            "operation": "assign",
            "month": month,
            "year": year,
            "expected_revision": self._current_revision(month, year),
            "expected_revisions": None,
            "doctor_id": doctor_id,
            "duty_date": duty_date,
            "duty_type": duty_type,
            "source_assignment_id": None,
            "target_assignment_id": None,
            "notes": notes,
            "reason": None,
        }
        plan, actions = self._evaluate_edit(fields)
        if not plan["allowed"]:
            return None, plan["conflicts"]
        if not plan["changed"]:
            existing = (
                self.db.query(DutyAssignment)
                .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
                .filter(DutyAssignment.duty_date == duty_date, DutyAssignment.duty_type == duty_type)
                .one_or_none()
            )
            return existing, []
        try:
            assignments = self._apply_actions(actions, actor=actor, operation="assign", plan=plan, reason=None, fields=fields)
        except StaleRosterRevision as exc:
            return None, exc.conflicts
        return assignments[0] if assignments else None, []

    def preview_edit(self, **fields: Any) -> dict[str, Any]:
        plan, _ = self._evaluate_edit(fields)
        return plan

    def apply_edit(self, *, actor: User, **fields: Any) -> tuple[list[DutyAssignment], dict[str, Any]]:
        plan, actions = self._evaluate_edit(fields)
        if not plan["allowed"]:
            return [], plan
        if not plan["changed"]:
            assignments = self._assignments_for_noop(fields)
            return assignments, plan
        assignments = self._apply_actions(
            actions,
            actor=actor,
            operation=fields["operation"],
            plan=plan,
            reason=fields.get("reason"),
            fields=fields,
        )
        return assignments, plan

    def _evaluate_edit(self, fields: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        operation = fields.get("operation")
        month = fields.get("month")
        year = fields.get("year")
        expected_revision = fields.get("expected_revision")
        expected_revisions = fields.get("expected_revisions")
        doctor_id = fields.get("doctor_id")
        duty_date = fields.get("duty_date")
        duty_type = fields.get("duty_type")
        source_id = fields.get("source_assignment_id")
        target_id = fields.get("target_assignment_id")
        notes = fields.get("notes")

        conflicts: list[dict[str, Any]] = []
        actions: list[dict[str, Any]] = []
        removed_duties: list[dict[str, Any]] = []
        added_duties: list[dict[str, Any]] = []
        changed_duties: list[dict[str, Any]] = []
        resulting_gaps: list[dict[str, Any]] = []
        affected_months: set[tuple[int, int]] = set()

        def add_conflict(
            code: str,
            message: str,
            *,
            severity: str = "high",
            conflict_date: date | None = None,
            conflict_type: DutyType | None = None,
            doctor: Doctor | None = None,
            assignment: DutyAssignment | None = None,
        ) -> None:
            conflicts.append(
                {
                    "code": code,
                    "severity": severity,
                    "message": message,
                    "duty_date": conflict_date,
                    "duty_type": conflict_type,
                    "doctor_id": doctor.id if doctor else (assignment.doctor_id if assignment else None),
                    "doctor_name": doctor.name if doctor else (assignment.doctor.name if assignment else None),
                    "assignment_id": assignment.id if assignment else None,
                }
            )

        source: DutyAssignment | None = None
        target: DutyAssignment | None = None
        if operation in {"move", "replace", "swap"}:
            if source_id is None:
                add_conflict("INVALID_REQUEST", "source_assignment_id is required for this operation.")
            else:
                source = self._get_assignment(source_id)
                if not source:
                    add_conflict("ASSIGNMENT_NOT_FOUND", f"Assignment {source_id} was not found.")
        if operation == "swap":
            if target_id is None:
                add_conflict("INVALID_REQUEST", "target_assignment_id is required for a swap.")
            else:
                target = self._get_assignment(target_id)
                if not target:
                    add_conflict("ASSIGNMENT_NOT_FOUND", f"Assignment {target_id} was not found.")

        if not conflicts:
            if operation == "assign":
                if doctor_id is None or duty_date is None or duty_type is None:
                    add_conflict("INVALID_REQUEST", "doctor_id, duty_date and duty_type are required for an assignment.")
                elif (duty_date.month, duty_date.year) != (month, year):
                    add_conflict(
                        "PERIOD_MISMATCH",
                        "Assignment date must be inside the selected roster period.",
                        conflict_date=duty_date,
                        conflict_type=duty_type,
                    )
                else:
                    doctor = self.db.query(Doctor).options(joinedload(Doctor.department)).filter(Doctor.id == doctor_id).one_or_none()
                    if not doctor:
                        add_conflict(
                            "DOCTOR_NOT_FOUND",
                            "Doctor does not exist.",
                            conflict_date=duty_date,
                            conflict_type=duty_type,
                        )
                    else:
                        definition = self._definition_for(duty_type)
                        start, end = month_bounds(month, year)
                        context = self._build_context(start, end)
                        affected_months.add((month, year))
                        existing_slot = context.by_slot.get((duty_date, duty_type))
                        if existing_slot:
                            if existing_slot.doctor_id == doctor.id:
                                return self._plan_result(
                                    operation,
                                    allowed=True,
                                    changed=False,
                                    conflicts=[],
                                    removed_duties=[],
                                    added_duties=[],
                                    changed_duties=[],
                                    resulting_gaps=[],
                                    affected_months=affected_months,
                                    fields=fields,
                                    actions=[],
                                    message="Doctor is already assigned to this slot; nothing changed.",
                                ), []
                            add_conflict(
                                "SLOT_ALREADY_FILLED",
                                f"{existing_slot.doctor.name} is already assigned to this slot. Use replace to change the doctor.",
                                severity="medium",
                                conflict_date=duty_date,
                                conflict_type=duty_type,
                                doctor=doctor,
                                assignment=existing_slot,
                            )
                        else:
                            conflicts.extend(
                                self._candidate_blockers(
                                    doctor=doctor,
                                    duty_date=duty_date,
                                    definition=definition,
                                    context=context,
                                    monthly_count=context.monthly_counts[doctor.id],
                                )
                            )
                            if not conflicts:
                                actions.append(
                                    {
                                        "type": "create",
                                        "doctor_id": doctor.id,
                                        "duty_date": duty_date,
                                        "duty_type": duty_type,
                                        "shift": definition.shift,
                                        "notes": notes,
                                    }
                                )
                                added_duties.append(
                                    self._planned_duty(doctor=doctor, duty_date=duty_date, duty_type=duty_type, shift=definition.shift)
                                )
            elif operation == "move" and source:
                destination_date = duty_date or source.duty_date
                destination_type = duty_type or source.duty_type
                doctor = source.doctor
                if doctor_id is not None and doctor_id != doctor.id:
                    add_conflict(
                        "INVALID_REQUEST",
                        "Move keeps the same doctor. Use replace to change the doctor in a slot.",
                        conflict_date=destination_date,
                        conflict_type=destination_type,
                        doctor=doctor,
                        assignment=source,
                    )
                elif destination_date == source.duty_date and destination_type == source.duty_type:
                    return self._plan_result(
                        operation,
                        allowed=True,
                        changed=False,
                        conflicts=[],
                        removed_duties=[],
                        added_duties=[],
                        changed_duties=[],
                        resulting_gaps=[],
                        affected_months={(source.duty_date.month, source.duty_date.year)},
                        fields=fields,
                        actions=[],
                        message="Duty is already in the requested slot; nothing changed.",
                    ), []
                else:
                    definition = self._definition_for(destination_type)
                    start, end = month_bounds(destination_date.month, destination_date.year)
                    context = self._build_context(start, end, exclude_ids={source.id})
                    affected_months.add((source.duty_date.month, source.duty_date.year))
                    affected_months.add((destination_date.month, destination_date.year))
                    existing_dest = context.by_slot.get((destination_date, destination_type))
                    if existing_dest:
                        add_conflict(
                            "SLOT_ALREADY_FILLED",
                            f"{existing_dest.doctor.name} is already assigned to the destination slot.",
                            severity="medium",
                            conflict_date=destination_date,
                            conflict_type=destination_type,
                            doctor=doctor,
                            assignment=existing_dest,
                        )
                    else:
                        conflicts.extend(
                            self._candidate_blockers(
                                doctor=doctor,
                                duty_date=destination_date,
                                definition=definition,
                                context=context,
                                monthly_count=context.monthly_counts[doctor.id],
                                ignore_ids=frozenset({source.id}),
                            )
                        )
                    if not conflicts:
                        before = self._snapshot(source)
                        after = self._snapshot(
                            source,
                            duty_date=destination_date,
                            duty_type=destination_type,
                            shift=definition.shift,
                        )
                        actions.append(
                            {
                                "type": "update",
                                "assignment_id": source.id,
                                "doctor_id": doctor.id,
                                "duty_date": destination_date,
                                "duty_type": destination_type,
                                "shift": definition.shift,
                                "notes": notes,
                            }
                        )
                        removed_duties.append(before)
                        added_duties.append(after)
                        changed_duties.append({"assignment_id": source.id, "before": before, "after": after})
                        resulting_gaps.append(
                            {
                                "duty_date": source.duty_date.isoformat(),
                                "duty_type": source.duty_type.value,
                                "doctor_id": doctor.id,
                                "doctor_name": doctor.name,
                                "reason": "Source slot becomes vacant after move.",
                            }
                        )
            elif operation == "replace" and source:
                new_doctor = None
                if doctor_id is None:
                    add_conflict(
                        "INVALID_REQUEST",
                        "doctor_id is required to replace a duty.",
                        conflict_date=source.duty_date,
                        conflict_type=source.duty_type,
                        assignment=source,
                    )
                else:
                    new_doctor = (
                        self.db.query(Doctor)
                        .options(joinedload(Doctor.department))
                        .filter(Doctor.id == doctor_id)
                        .one_or_none()
                    )
                    if not new_doctor:
                        add_conflict(
                            "DOCTOR_NOT_FOUND",
                            "Replacement doctor does not exist.",
                            conflict_date=source.duty_date,
                            conflict_type=source.duty_type,
                        )
                    elif new_doctor.id == source.doctor_id:
                        return self._plan_result(
                            operation,
                            allowed=True,
                            changed=False,
                            conflicts=[],
                            removed_duties=[],
                            added_duties=[],
                            changed_duties=[],
                            resulting_gaps=[],
                            affected_months={(source.duty_date.month, source.duty_date.year)},
                            fields=fields,
                            actions=[],
                            message="Doctor already holds this duty; nothing changed.",
                        ), []
                if duty_date and duty_date != source.duty_date:
                    add_conflict("INVALID_REQUEST", "Replace must target the source assignment's date.")
                if duty_type and duty_type != source.duty_type:
                    add_conflict("INVALID_REQUEST", "Replace must target the source assignment's duty type.")
                if new_doctor and not conflicts:
                    definition = self._definition_for(source.duty_type)
                    start, end = month_bounds(source.duty_date.month, source.duty_date.year)
                    context = self._build_context(start, end, exclude_ids={source.id})
                    affected_months.add((source.duty_date.month, source.duty_date.year))
                    conflicts.extend(
                        self._candidate_blockers(
                            doctor=new_doctor,
                            duty_date=source.duty_date,
                            definition=definition,
                            context=context,
                            monthly_count=context.monthly_counts[new_doctor.id],
                            ignore_ids=frozenset({source.id}),
                        )
                    )
                    if not conflicts:
                        before = self._snapshot(source)
                        after = self._planned_duty(
                            doctor=new_doctor,
                            duty_date=source.duty_date,
                            duty_type=source.duty_type,
                            shift=source.shift,
                            assignment_id=source.id,
                        )
                        actions.append(
                            {
                                "type": "update",
                                "assignment_id": source.id,
                                "doctor_id": new_doctor.id,
                                "duty_date": source.duty_date,
                                "duty_type": source.duty_type,
                                "shift": source.shift,
                                "notes": notes,
                            }
                        )
                        removed_duties.append(before)
                        added_duties.append(after)
                        changed_duties.append({"assignment_id": source.id, "before": before, "after": after})
            elif operation == "swap" and source and target:
                if source.id == target.id:
                    return self._plan_result(
                        operation,
                        allowed=True,
                        changed=False,
                        conflicts=[],
                        removed_duties=[],
                        added_duties=[],
                        changed_duties=[],
                        resulting_gaps=[],
                        affected_months={(source.duty_date.month, source.duty_date.year)},
                        fields=fields,
                        actions=[],
                        message="Same assignment selected; nothing changed.",
                    ), []
                if source.doctor_id == target.doctor_id:
                    return self._plan_result(
                        operation,
                        allowed=True,
                        changed=False,
                        conflicts=[],
                        removed_duties=[],
                        added_duties=[],
                        changed_duties=[],
                        resulting_gaps=[],
                        affected_months={
                            (source.duty_date.month, source.duty_date.year),
                            (target.duty_date.month, target.duty_date.year),
                        },
                        fields=fields,
                        actions=[],
                        message="Both duties belong to the same doctor; nothing changed.",
                    ), []
                exclude_ids = {source.id, target.id}
                source_doctor = source.doctor
                target_doctor = target.doctor
                affected_months.add((source.duty_date.month, source.duty_date.year))
                affected_months.add((target.duty_date.month, target.duty_date.year))

                target_definition = self._definition_for(target.duty_type)
                target_start, target_end = month_bounds(target.duty_date.month, target.duty_date.year)
                target_context = self._build_context(target_start, target_end, exclude_ids=exclude_ids)
                conflicts.extend(
                    self._candidate_blockers(
                        doctor=source_doctor,
                        duty_date=target.duty_date,
                        definition=target_definition,
                        context=target_context,
                        monthly_count=target_context.monthly_counts[source_doctor.id],
                        ignore_ids=frozenset(exclude_ids),
                    )
                )

                source_definition = self._definition_for(source.duty_type)
                source_start, source_end = month_bounds(source.duty_date.month, source.duty_date.year)
                source_context = self._build_context(source_start, source_end, exclude_ids=exclude_ids)
                conflicts.extend(
                    self._candidate_blockers(
                        doctor=target_doctor,
                        duty_date=source.duty_date,
                        definition=source_definition,
                        context=source_context,
                        monthly_count=source_context.monthly_counts[target_doctor.id],
                        ignore_ids=frozenset(exclude_ids),
                    )
                )

                if not conflicts:
                    before_source = self._snapshot(source)
                    before_target = self._snapshot(target)
                    after_source = self._planned_duty(
                        doctor=target_doctor,
                        duty_date=source.duty_date,
                        duty_type=source.duty_type,
                        shift=source.shift,
                    )
                    after_target = self._planned_duty(
                        doctor=source_doctor,
                        duty_date=target.duty_date,
                        duty_type=target.duty_type,
                        shift=target.shift,
                    )
                    actions.append(
                        {
                            "type": "swap",
                            "delete_ids": [source.id, target.id],
                            "creates": [
                                {
                                    "doctor_id": target_doctor.id,
                                    "duty_date": source.duty_date,
                                    "duty_type": source.duty_type,
                                    "shift": source.shift,
                                    "notes": source.notes,
                                },
                                {
                                    "doctor_id": source_doctor.id,
                                    "duty_date": target.duty_date,
                                    "duty_type": target.duty_type,
                                    "shift": target.shift,
                                    "notes": target.notes,
                                },
                            ],
                        }
                    )
                    removed_duties.extend([before_source, before_target])
                    added_duties.extend([after_source, after_target])
                    changed_duties.extend(
                        [
                            {"assignment_id": source.id, "before": before_source, "after": after_source},
                            {"assignment_id": target.id, "before": before_target, "after": after_target},
                        ]
                    )
            elif operation not in {"assign", "move", "replace", "swap"}:
                add_conflict("INVALID_REQUEST", f"Unsupported operation: {operation}")

        if operation == "assign" and not conflicts and not affected_months and duty_date is not None:
            affected_months.add((duty_date.month, duty_date.year))
        if operation == "assign" and not conflicts and not affected_months:
            affected_months.add((month, year))

        current_revisions = {
            self._period_key(m, y): self._current_revision(m, y) for m, y in affected_months
        }
        for m, y in sorted(affected_months):
            key = self._period_key(m, y)
            current = current_revisions[key]
            expected = expected_revision
            if expected_revisions and key in expected_revisions:
                expected = expected_revisions[key]
            if expected is not None and expected != current:
                conflicts.append(
                    {
                        "code": "STALE_REVISION",
                        "severity": "high",
                        "message": (
                            f"Roster changed since it was loaded for {m:02d}/{y} "
                            f"(expected revision {expected}, current revision {current}). Reload and try again."
                        ),
                        "duty_date": None,
                        "duty_type": None,
                        "doctor_id": None,
                        "doctor_name": None,
                        "assignment_id": None,
                        "expected_revision": expected,
                        "current_revision": current,
                    }
                )

        allowed = len(conflicts) == 0
        changed = allowed and len(actions) > 0
        if conflicts:
            message = conflicts[0]["message"]
        elif not changed:
            message = "No changes required."
        else:
            message = "Edit validated successfully."

        plan = self._plan_result(
            operation,
            allowed=allowed,
            changed=changed,
            conflicts=conflicts,
            removed_duties=removed_duties,
            added_duties=added_duties,
            changed_duties=changed_duties,
            resulting_gaps=resulting_gaps,
            affected_months=affected_months,
            fields=fields,
            actions=actions,
            message=message,
        )
        return plan, actions

    def _plan_result(
        self,
        operation: Any,
        *,
        allowed: bool,
        changed: bool,
        conflicts: list[dict[str, Any]],
        removed_duties: list[dict[str, Any]],
        added_duties: list[dict[str, Any]],
        changed_duties: list[dict[str, Any]],
        resulting_gaps: list[dict[str, Any]],
        affected_months: set[tuple[int, int]],
        fields: dict[str, Any],
        actions: list[dict[str, Any]],
        message: str,
    ) -> dict[str, Any]:
        current_revisions = {
            self._period_key(m, y): self._current_revision(m, y) for m, y in affected_months
        }
        expected_revisions = fields.get("expected_revisions") or {}
        expected_default = fields.get("expected_revision")
        month = fields.get("month")
        year = fields.get("year")
        affected_rows = []
        for m, y in sorted(affected_months):
            key = self._period_key(m, y)
            if key in expected_revisions:
                expected = expected_revisions[key]
            else:
                expected = expected_default
            affected_rows.append(
                {
                    "month": m,
                    "year": y,
                    "current_revision": current_revisions[key],
                    "expected_revision": expected,
                }
            )
        return {
            "operation": operation,
            "allowed": allowed,
            "changed": changed,
            "conflicts": conflicts,
            "removed_duties": removed_duties,
            "added_duties": added_duties,
            "changed_duties": changed_duties,
            "resulting_gaps": resulting_gaps,
            "affected_months": affected_rows,
            "current_revisions": current_revisions,
            "message": message,
        }

    def _apply_actions(
        self,
        actions: list[dict[str, Any]],
        *,
        actor: User,
        operation: str,
        plan: dict[str, Any],
        reason: str | None,
        fields: dict[str, Any],
    ) -> list[DutyAssignment]:
        touched_ids: list[int] = []
        try:
            affected_months = sorted(
                {(row["month"], row["year"]) for row in plan["affected_months"]}
            )
            stale_conflicts: list[dict[str, Any]] = []
            expected_revisions = fields.get("expected_revisions") or {}
            expected_default = fields.get("expected_revision")
            locked_rows = self._lock_revision_rows(affected_months)
            current_revisions_by_key: dict[str, int] = {}
            for month, year in affected_months:
                row = locked_rows[(month, year)]
                key = self._period_key(month, year)
                expected = expected_revisions.get(key, expected_default)
                if expected is not None and expected != row.revision:
                    stale_conflicts.append(
                        {
                            "code": "STALE_REVISION",
                            "severity": "high",
                            "message": (
                                f"Roster changed since it was loaded for {month:02d}/{year} "
                                f"(expected revision {expected}, current revision {row.revision}). Reload and try again."
                            ),
                            "duty_date": None,
                            "duty_type": None,
                            "doctor_id": None,
                            "doctor_name": None,
                            "assignment_id": None,
                            "expected_revision": expected,
                            "current_revision": row.revision,
                        }
                    )
                current_revisions_by_key[key] = row.revision
            if stale_conflicts:
                self.db.rollback()
                raise StaleRosterRevision(stale_conflicts, current_revisions_by_key)

            for action in actions:
                if action["type"] == "create":
                    assignment = DutyAssignment(
                        doctor_id=action["doctor_id"],
                        duty_date=action["duty_date"],
                        duty_type=action["duty_type"],
                        shift=action["shift"],
                        is_manual_override=True,
                        source="manual",
                        notes=action.get("notes"),
                        created_by_id=actor.id,
                    )
                    self.db.add(assignment)
                    self.db.flush()
                    touched_ids.append(assignment.id)
                elif action["type"] == "update":
                    assignment = self.db.query(DutyAssignment).filter(DutyAssignment.id == action["assignment_id"]).one()
                    assignment.doctor_id = action["doctor_id"]
                    assignment.duty_date = action["duty_date"]
                    assignment.duty_type = action["duty_type"]
                    assignment.shift = action["shift"]
                    assignment.is_manual_override = True
                    assignment.source = "manual"
                    if action.get("notes") is not None:
                        assignment.notes = action["notes"]
                    assignment.created_by_id = actor.id
                    self.db.flush()
                    touched_ids.append(assignment.id)
                elif action["type"] == "swap":
                    delete_ids = action["delete_ids"]
                    for row in self.db.query(DutyAssignment).filter(DutyAssignment.id.in_(delete_ids)).all():
                        self.db.delete(row)
                    self.db.flush()
                    for create in action["creates"]:
                        assignment = DutyAssignment(
                            doctor_id=create["doctor_id"],
                            duty_date=create["duty_date"],
                            duty_type=create["duty_type"],
                            shift=create["shift"],
                            is_manual_override=True,
                            source="manual",
                            notes=create.get("notes"),
                            created_by_id=actor.id,
                        )
                        self.db.add(assignment)
                        self.db.flush()
                        touched_ids.append(assignment.id)

            revisions = {}
            for month, year in affected_months:
                revisions[self._period_key(month, year)] = self._bump_revision(month, year, actor)
                refresh_balance_ledgers(self.db, month, year)
            plan["resulting_revisions"] = revisions

            write_audit_log(
                self.db,
                actor=actor,
                action=f"roster.{operation}",
                entity_type="DutyAssignment",
                entity_id=touched_ids[0] if touched_ids else None,
                metadata={
                    "operation": operation,
                    "reason": reason,
                    "before": plan["removed_duties"] or [item["before"] for item in plan["changed_duties"]],
                    "after": plan["added_duties"] or [item["after"] for item in plan["changed_duties"]],
                    "affected_assignment_ids": touched_ids,
                    "affected_months": [
                        {"month": m, "year": y, "revision": revisions[self._period_key(m, y)]}
                        for m, y in affected_months
                    ],
                },
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        rows = (
            self.db.query(DutyAssignment)
            .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
            .filter(DutyAssignment.id.in_(touched_ids))
            .order_by(DutyAssignment.id.asc())
            .all()
            if touched_ids
            else []
        )
        return rows

    def _assignments_for_noop(self, fields: dict[str, Any]) -> list[DutyAssignment]:
        ids = [
            item
            for item in (fields.get("source_assignment_id"), fields.get("target_assignment_id"))
            if item is not None
        ]
        query = self.db.query(DutyAssignment).options(
            joinedload(DutyAssignment.doctor).joinedload(Doctor.department)
        )
        if ids:
            return query.filter(DutyAssignment.id.in_(ids)).order_by(DutyAssignment.id.asc()).all()
        if fields.get("duty_date") and fields.get("duty_type"):
            existing = query.filter(
                DutyAssignment.duty_date == fields["duty_date"],
                DutyAssignment.duty_type == fields["duty_type"],
            ).one_or_none()
            return [existing] if existing else []
        return []

    def generation_impact(self, *, month: int, year: int) -> dict[str, Any]:
        start, end = month_bounds(month, year)
        assignments = (
            self.db.query(DutyAssignment)
            .filter(DutyAssignment.duty_date >= start, DutyAssignment.duty_date <= end)
            .all()
        )
        manual = sum(1 for item in assignments if item.is_manual_override)
        auto = len(assignments) - manual
        days = (end - start).days + 1
        total_slots = days * len(DUTY_DEFINITIONS)
        return {
            "month": month,
            "year": year,
            "total_assignments": len(assignments),
            "manual_overrides": manual,
            "auto_assignments": auto,
            "would_remove": auto,
            "preserved_manual": manual,
            "total_slots": total_slots,
            "vacant_slots": max(0, total_slots - len(assignments)),
        }

    def roster_revision(self, *, month: int, year: int) -> dict[str, Any]:
        row = (
            self.db.query(RosterRevision)
            .filter(RosterRevision.month == month, RosterRevision.year == year)
            .one_or_none()
        )
        return {
            "month": month,
            "year": year,
            "revision": row.revision if row else 0,
            "updated_at": row.updated_at if row else None,
        }

    def suggest_replacements(
        self,
        *,
        duty_date: date,
        duty_type: DutyType,
        exclude_doctor_id: int | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Rank eligible zero-conflict replacement doctors by lowest current workload."""
        definition = self._definition_for(duty_type)
        start, end = month_bounds(duty_date.month, duty_date.year)
        doctors = (
            self.db.query(Doctor)
            .options(joinedload(Doctor.department))
            .filter(Doctor.is_active.is_(True))
            .order_by(Doctor.name.asc())
            .all()
        )
        context = self._build_context(start, end)

        ranked: list[tuple[float, int, dict[str, Any]]] = []
        deterministic_rng = Random(0)
        for doctor in doctors:
            if exclude_doctor_id is not None and doctor.id == exclude_doctor_id:
                continue
            blockers = self._candidate_blockers(
                doctor=doctor,
                duty_date=duty_date,
                definition=definition,
                context=context,
                monthly_count=context.monthly_counts[doctor.id],
            )
            if blockers:
                continue
            score = self._candidate_score(
                doctor=doctor,
                definition=definition,
                monthly_count=context.monthly_counts[doctor.id],
                type_count=context.type_counts[doctor.id][definition.duty_type],
                night_count=context.night_counts[doctor.id],
                workload_score=context.workload_scores[doctor.id],
                random=deterministic_rng,
            )
            ranked.append(
                (
                    score,
                    doctor.id,
                    {
                        "doctor_id": doctor.id,
                        "doctor_name": doctor.name,
                        "department": doctor.department.name if doctor.department else "",
                        "designation": doctor.designation,
                        "monthly_duties": context.monthly_counts[doctor.id],
                        "max_monthly_duty": doctor.max_monthly_duty,
                        "night_duties": context.night_counts[doctor.id],
                        "preferred_shift": doctor.preferred_shift.value,
                        "suitability_score": round(score, 2),
                    },
                )
            )

        ranked.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in ranked[: max(1, limit)]]

    def detect_conflicts(self, *, month: int, year: int) -> list[dict[str, Any]]:
        start, end = month_bounds(month, year)
        context = self._build_context(start, end)
        assignments = context.in_period
        conflicts: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()

        current = start
        while current <= end:
            for definition in DUTY_DEFINITIONS:
                if (current, definition.duty_type) not in context.by_slot:
                    key = ("UNFILLED_SLOT", current, definition.duty_type)
                    if key not in seen:
                        seen.add(key)
                        conflicts.append(
                            {
                                "code": "UNFILLED_SLOT",
                                "severity": "high",
                                "message": f"No doctor assigned for {definition.duty_type.value}.",
                                "duty_date": current,
                                "duty_type": definition.duty_type,
                            }
                        )
            current += timedelta(days=1)

        for assignment in assignments:
            doctor = assignment.doctor
            definition = self._definition_for(assignment.duty_type)
            total_for_doctor = context.monthly_counts[doctor.id]
            ignore_ids = frozenset({assignment.id})
            blockers = self._candidate_blockers(
                doctor=doctor,
                duty_date=assignment.duty_date,
                definition=definition,
                context=context,
                monthly_count=max(0, total_for_doctor - 1),
                ignore_ids=ignore_ids,
            )
            for blocker in blockers:
                code = blocker["code"]
                if code == "CONSECUTIVE_NIGHT":
                    adjacent_dates = self._adjacent_night_dates(
                        doctor.id, assignment.duty_date, context.by_doctor_day, ignore_ids
                    )
                    for adjacent in adjacent_dates:
                        pair = (doctor.id, min(assignment.duty_date, adjacent), max(assignment.duty_date, adjacent))
                        key = ("CONSECUTIVE_NIGHT", pair)
                        if key in seen:
                            continue
                        seen.add(key)
                        conflict = dict(blocker)
                        conflict["duty_date"] = max(assignment.duty_date, adjacent)
                        conflict["duty_type"] = assignment.duty_type
                        conflict["assignment_id"] = assignment.id
                        conflict["message"] = (
                            f"{doctor.name} has consecutive night duties on "
                            f"{pair[1].isoformat()} and {pair[2].isoformat()}."
                        )
                        conflicts.append(conflict)
                    continue
                key = (code, doctor.id, assignment.duty_date)
                if key in seen:
                    continue
                seen.add(key)
                conflict = dict(blocker)
                conflict["duty_date"] = assignment.duty_date
                conflict["duty_type"] = assignment.duty_type
                conflict["assignment_id"] = assignment.id
                conflicts.append(conflict)
        return conflicts

    def _build_context(
        self,
        start: date,
        end: date,
        *,
        exclude_ids: set[int] | None = None,
    ) -> RosterContext:
        exclude_ids = exclude_ids or set()
        window_start = start - timedelta(days=1)
        window_end = end + timedelta(days=1)
        query = (
            self.db.query(DutyAssignment)
            .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
            .filter(DutyAssignment.duty_date >= window_start, DutyAssignment.duty_date <= window_end)
        )
        if exclude_ids:
            query = query.filter(DutyAssignment.id.notin_(exclude_ids))
        window_assignments = query.all()
        in_period = [item for item in window_assignments if start <= item.duty_date <= end]

        by_doctor_day: dict[tuple[int, date], list[DutyAssignment]] = defaultdict(list)
        for item in window_assignments:
            by_doctor_day[(item.doctor_id, item.duty_date)].append(item)

        by_slot = {(item.duty_date, item.duty_type): item for item in in_period}
        approved_leaves = self._approved_leave_dates(window_start, window_end)

        context = RosterContext(
            start=start,
            end=end,
            window_assignments=window_assignments,
            in_period=in_period,
            by_doctor_day=by_doctor_day,
            by_slot=by_slot,
            approved_leaves=approved_leaves,
        )
        for item in in_period:
            context.monthly_counts[item.doctor_id] += 1
            context.type_counts[item.doctor_id][item.duty_type] += 1
            context.workload_scores[item.doctor_id] += self._definition_for(item.duty_type).workload_weight
            if item.shift == ShiftType.NIGHT:
                context.night_counts[item.doctor_id] += 1
        return context

    def _candidate_blockers(
        self,
        *,
        doctor: Doctor,
        duty_date: date,
        definition: DutyDefinition,
        context: RosterContext,
        monthly_count: int,
        ignore_ids: frozenset[int] = frozenset(),
    ) -> list[dict[str, Any]]:
        blockers: list[dict[str, Any]] = []
        if not doctor.is_active:
            blockers.append(
                {
                    "code": "DOCTOR_INACTIVE",
                    "severity": "high",
                    "message": f"{doctor.name} is inactive and cannot receive duties.",
                    "duty_date": duty_date,
                    "duty_type": definition.duty_type,
                    "doctor_id": doctor.id,
                    "doctor_name": doctor.name,
                }
            )
        existing_today = [
            item
            for item in context.by_doctor_day.get((doctor.id, duty_date), [])
            if item.id not in ignore_ids
        ]
        if existing_today:
            blockers.append(self._conflict("DOUBLE_DUTY", doctor, duty_date, existing_today[0], definition.duty_type))
        if (doctor.id, duty_date) in context.approved_leaves:
            blockers.append(self._conflict("ON_LEAVE", doctor, duty_date, None, definition.duty_type))
        if self._is_weekly_off(doctor, duty_date):
            blockers.append(self._conflict("WEEKLY_OFF", doctor, duty_date, None, definition.duty_type))
        if monthly_count >= doctor.max_monthly_duty:
            blockers.append(
                {
                    "code": "OVERLOADED",
                    "severity": "medium",
                    "message": f"{doctor.name} already reached max monthly duty ({doctor.max_monthly_duty}).",
                    "duty_date": duty_date,
                    "duty_type": definition.duty_type,
                    "doctor_id": doctor.id,
                    "doctor_name": doctor.name,
                }
            )
        if definition.shift == ShiftType.NIGHT and self._has_adjacent_night(
            doctor.id,
            duty_date,
            context.by_doctor_day,
            ignore_ids,
        ):
            blockers.append(self._conflict("CONSECUTIVE_NIGHT", doctor, duty_date, None, definition.duty_type))
        return blockers

    def _candidate_score(
        self,
        *,
        doctor: Doctor,
        definition: DutyDefinition,
        monthly_count: int,
        type_count: int,
        night_count: int,
        workload_score: float,
        random: Random,
    ) -> float:
        preferred_penalty = 0.0
        if doctor.preferred_shift != PreferredShift.FLEXIBLE and doctor.preferred_shift.value != definition.shift.value:
            preferred_penalty = 1.5
        night_penalty = night_count * 2.5 if definition.shift == ShiftType.NIGHT else night_count * 0.4
        load_ratio = monthly_count / max(doctor.max_monthly_duty, 1)
        return (
            monthly_count * 10
            + type_count * 3
            + workload_score * 2
            + load_ratio * 8
            + night_penalty
            + preferred_penalty
            + random.random() * 0.1
        )

    def _approved_leave_dates(self, start: date, end: date) -> set[tuple[int, date]]:
        rows = (
            self.db.query(LeaveRequest.doctor_id, LeaveRequest.leave_date)
            .filter(
                LeaveRequest.status == LeaveStatus.APPROVED,
                LeaveRequest.leave_date >= start,
                LeaveRequest.leave_date <= end,
            )
            .all()
        )
        return {(doctor_id, leave_date) for doctor_id, leave_date in rows}

    def _get_assignment(self, assignment_id: int) -> DutyAssignment | None:
        return (
            self.db.query(DutyAssignment)
            .options(joinedload(DutyAssignment.doctor).joinedload(Doctor.department))
            .filter(DutyAssignment.id == assignment_id)
            .one_or_none()
        )

    @staticmethod
    def _definition_for(duty_type: DutyType) -> DutyDefinition:
        for definition in DUTY_DEFINITIONS:
            if definition.duty_type == duty_type:
                return definition
        raise ValueError(f"Unsupported duty type: {duty_type}")

    @staticmethod
    def _is_weekly_off(doctor: Doctor, duty_date: date) -> bool:
        return WEEKDAY_INDEX.get(doctor.weekly_off_day, -1) == duty_date.weekday()

    @staticmethod
    def _adjacent_night_dates(
        doctor_id: int,
        duty_date: date,
        assignments_by_doctor_day: dict[tuple[int, date], list[DutyAssignment]],
        ignore_ids: frozenset[int] = frozenset(),
    ) -> list[date]:
        adjacent: list[date] = []
        for offset in (-1, 1):
            other_date = duty_date + timedelta(days=offset)
            if any(
                item.shift == ShiftType.NIGHT and item.id not in ignore_ids
                for item in assignments_by_doctor_day.get((doctor_id, other_date), [])
            ):
                adjacent.append(other_date)
        return adjacent

    @classmethod
    def _has_adjacent_night(
        cls,
        doctor_id: int,
        duty_date: date,
        assignments_by_doctor_day: dict[tuple[int, date], list[DutyAssignment]],
        ignore_ids: frozenset[int] = frozenset(),
    ) -> bool:
        return bool(cls._adjacent_night_dates(doctor_id, duty_date, assignments_by_doctor_day, ignore_ids))

    @staticmethod
    def _conflict(
        code: str,
        doctor: Doctor,
        duty_date: date,
        assignment: DutyAssignment | None,
        duty_type: DutyType | None = None,
    ) -> dict[str, Any]:
        messages = {
            "DOUBLE_DUTY": f"{doctor.name} already has a duty on {duty_date.isoformat()}.",
            "ON_LEAVE": f"{doctor.name} is on approved leave on {duty_date.isoformat()}.",
            "WEEKLY_OFF": f"{doctor.name} has weekly off on {duty_date.isoformat()}.",
            "CONSECUTIVE_NIGHT": f"{doctor.name} would receive consecutive night shifts.",
            "DOCTOR_INACTIVE": f"{doctor.name} is inactive and cannot receive duties.",
        }
        return {
            "code": code,
            "severity": "high" if code in {"DOUBLE_DUTY", "ON_LEAVE", "DOCTOR_INACTIVE"} else "medium",
            "message": messages.get(code, "Roster conflict detected."),
            "duty_date": duty_date,
            "duty_type": duty_type or (assignment.duty_type if assignment else None),
            "doctor_id": doctor.id,
            "doctor_name": doctor.name,
            "assignment_id": assignment.id if assignment else None,
        }

    @staticmethod
    def _snapshot(
        assignment: DutyAssignment,
        *,
        duty_date: date | None = None,
        duty_type: DutyType | None = None,
        shift: ShiftType | None = None,
    ) -> dict[str, Any]:
        return {
            "assignment_id": assignment.id,
            "doctor_id": assignment.doctor_id,
            "doctor_name": assignment.doctor.name if assignment.doctor else None,
            "duty_date": (duty_date or assignment.duty_date).isoformat(),
            "duty_type": (duty_type or assignment.duty_type).value,
            "shift": (shift or assignment.shift).value,
        }

    @staticmethod
    def _planned_duty(
        *,
        doctor: Doctor,
        duty_date: date,
        duty_type: DutyType,
        shift: ShiftType,
        assignment_id: int | None = None,
    ) -> dict[str, Any]:
        return {
            "assignment_id": assignment_id,
            "doctor_id": doctor.id,
            "doctor_name": doctor.name,
            "duty_date": duty_date.isoformat(),
            "duty_type": duty_type.value,
            "shift": shift.value,
        }

    @staticmethod
    def _period_key(month: int, year: int) -> str:
        return f"{year:04d}-{month:02d}"

    def _current_revision(self, month: int, year: int) -> int:
        row = (
            self.db.query(RosterRevision)
            .filter(RosterRevision.month == month, RosterRevision.year == year)
            .one_or_none()
        )
        return row.revision if row else 0

    def _lock_revision_rows(self, periods: list[tuple[int, int]]) -> dict[tuple[int, int], RosterRevision]:
        """Ensure each month has a revision row, then lock rows in a stable order."""
        rows: dict[tuple[int, int], RosterRevision] = {}
        dialect = self.db.get_bind().dialect.name
        for month, year in sorted(set(periods)):
            values = {
                "month": month,
                "year": year,
                "revision": 0,
                "updated_by_id": None,
                "updated_at": utcnow(),
            }
            if dialect == "postgresql":
                statement = (
                    pg_insert(RosterRevision)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=["month", "year"])
                )
                self.db.execute(statement)
            elif dialect == "sqlite":
                statement = (
                    sqlite_insert(RosterRevision)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=["month", "year"])
                )
                self.db.execute(statement)
            row = (
                self.db.query(RosterRevision)
                .filter(RosterRevision.month == month, RosterRevision.year == year)
                .populate_existing()
                .with_for_update()
                .one_or_none()
            )
            if row is None:
                row = RosterRevision(month=month, year=year, revision=0)
                self.db.add(row)
                self.db.flush()
            rows[(month, year)] = row
        return rows

    def _bump_revision(self, month: int, year: int, actor: User | None) -> int:
        row = self._lock_revision_rows([(month, year)])[(month, year)]
        row.revision += 1
        row.updated_by_id = actor.id if actor else None
        row.updated_at = utcnow()
        self.db.flush()
        return row.revision
