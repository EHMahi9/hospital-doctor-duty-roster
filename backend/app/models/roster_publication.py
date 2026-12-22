from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow
from app.models.enums import DutyType, ShiftType, enum_values


class RosterDraft(Base):
    __tablename__ = "roster_drafts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(40), default="draft", nullable=False, index=True)
    draft_revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    base_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    base_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )
    validated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_version_id: Mapped[int | None] = mapped_column(ForeignKey("roster_versions.id"), nullable=True)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    validation_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])
    validated_by = relationship("User", foreign_keys=[validated_by_id])
    published_by = relationship("User", foreign_keys=[published_by_id])
    published_version = relationship("RosterVersion", foreign_keys=[published_version_id], post_update=True)
    assignments = relationship(
        "RosterDraftAssignment",
        back_populates="draft",
        cascade="all, delete-orphan",
        order_by="RosterDraftAssignment.duty_date.asc(), RosterDraftAssignment.duty_type.asc()",
    )


class RosterDraftAssignment(Base):
    __tablename__ = "roster_draft_assignments"
    __table_args__ = (
        UniqueConstraint("draft_id", "doctor_id", "duty_date", name="uq_draft_doctor_one_duty_per_day"),
        UniqueConstraint("draft_id", "duty_date", "duty_type", name="uq_draft_roster_slot_once"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("roster_drafts.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"), nullable=False, index=True)
    duty_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    duty_type: Mapped[DutyType] = mapped_column(
        Enum(DutyType, values_callable=enum_values, name="duty_type"),
        nullable=False,
        index=True,
    )
    shift: Mapped[ShiftType] = mapped_column(
        Enum(ShiftType, values_callable=enum_values, name="shift_type"),
        nullable=False,
        index=True,
    )
    is_manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(40), default="auto", nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    draft = relationship("RosterDraft", back_populates="assignments")
    doctor = relationship("Doctor")
    created_by = relationship("User")


class RosterVersion(Base):
    __tablename__ = "roster_versions"
    __table_args__ = (UniqueConstraint("month", "year", "revision", name="uq_roster_version_period_revision"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(30), default="publication", nullable=False)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("roster_drafts.id"), nullable=True)
    published_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rollback_of_version_id: Mapped[int | None] = mapped_column(ForeignKey("roster_versions.id"), nullable=True)
    source_version_id: Mapped[int | None] = mapped_column(ForeignKey("roster_versions.id"), nullable=True)
    snapshot_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    draft = relationship("RosterDraft", foreign_keys=[draft_id])
    published_by = relationship("User", foreign_keys=[published_by_id])
    rollback_of = relationship("RosterVersion", remote_side="RosterVersion.id", foreign_keys=[rollback_of_version_id])
    source_version = relationship("RosterVersion", remote_side="RosterVersion.id", foreign_keys=[source_version_id])
