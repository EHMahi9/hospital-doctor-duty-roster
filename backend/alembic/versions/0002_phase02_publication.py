"""Phase 02 roster drafts and publication versions

Revision ID: 0002_phase02_publication
Revises: 0001_phase01_baseline
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase02_publication"
down_revision: Union[str, None] = "0001_phase01_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DUTY_TYPE_VALUES = (
    "Emergency Morning",
    "Emergency Evening",
    "Emergency Night",
    "Indoor Morning",
    "Indoor Night",
    "Outdoor",
)
SHIFT_TYPE_VALUES = ("morning", "evening", "night", "outdoor")


def _enum(name: str, values: tuple[str, ...]) -> sa.Enum:
    if op.get_bind().dialect.name == "postgresql":
        return postgresql.ENUM(*values, name=name, create_type=False)
    return sa.Enum(*values, name=name)


def upgrade() -> None:
    op.create_table(
        "roster_drafts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), server_default="draft", nullable=False),
        sa.Column("draft_revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("base_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column("base_snapshot_hash", sa.String(length=64), nullable=True),
        sa.Column("seed", sa.Integer(), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("validated_by_id", sa.Integer(), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by_id", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_version_id", sa.Integer(), nullable=True),
        sa.Column("summary_json", sa.JSON(), nullable=True),
        sa.Column("validation_json", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["validated_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["published_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_roster_drafts_id"), "roster_drafts", ["id"], unique=False)
    op.create_index(op.f("ix_roster_drafts_month"), "roster_drafts", ["month"], unique=False)
    op.create_index(op.f("ix_roster_drafts_year"), "roster_drafts", ["year"], unique=False)
    op.create_index(op.f("ix_roster_drafts_status"), "roster_drafts", ["status"], unique=False)

    op.create_table(
        "roster_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=30), server_default="publication", nullable=False),
        sa.Column("draft_id", sa.Integer(), nullable=True),
        sa.Column("published_by_id", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("rollback_of_version_id", sa.Integer(), nullable=True),
        sa.Column("source_version_id", sa.Integer(), nullable=True),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["draft_id"], ["roster_drafts.id"]),
        sa.ForeignKeyConstraint(["published_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["rollback_of_version_id"], ["roster_versions.id"]),
        sa.ForeignKeyConstraint(["source_version_id"], ["roster_versions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("month", "year", "revision", name="uq_roster_version_period_revision"),
    )
    op.create_index(op.f("ix_roster_versions_id"), "roster_versions", ["id"], unique=False)
    op.create_index(op.f("ix_roster_versions_month"), "roster_versions", ["month"], unique=False)
    op.create_index(op.f("ix_roster_versions_year"), "roster_versions", ["year"], unique=False)

    with op.batch_alter_table("roster_drafts") as batch_op:
        batch_op.create_foreign_key(
            "fk_roster_drafts_published_version_id",
            "roster_versions",
            ["published_version_id"],
            ["id"],
        )

    op.create_table(
        "roster_draft_assignments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("draft_id", sa.Integer(), nullable=False),
        sa.Column("doctor_id", sa.Integer(), nullable=False),
        sa.Column("duty_date", sa.Date(), nullable=False),
        sa.Column("duty_type", _enum("duty_type", DUTY_TYPE_VALUES), nullable=False),
        sa.Column("shift", _enum("shift_type", SHIFT_TYPE_VALUES), nullable=False),
        sa.Column("is_manual_override", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("source", sa.String(length=40), server_default="auto", nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctors.id"]),
        sa.ForeignKeyConstraint(["draft_id"], ["roster_drafts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("draft_id", "doctor_id", "duty_date", name="uq_draft_doctor_one_duty_per_day"),
        sa.UniqueConstraint("draft_id", "duty_date", "duty_type", name="uq_draft_roster_slot_once"),
    )
    op.create_index(op.f("ix_roster_draft_assignments_id"), "roster_draft_assignments", ["id"], unique=False)
    op.create_index(op.f("ix_roster_draft_assignments_draft_id"), "roster_draft_assignments", ["draft_id"], unique=False)
    op.create_index(op.f("ix_roster_draft_assignments_doctor_id"), "roster_draft_assignments", ["doctor_id"], unique=False)
    op.create_index(op.f("ix_roster_draft_assignments_duty_date"), "roster_draft_assignments", ["duty_date"], unique=False)
    op.create_index(op.f("ix_roster_draft_assignments_duty_type"), "roster_draft_assignments", ["duty_type"], unique=False)
    op.create_index(op.f("ix_roster_draft_assignments_shift"), "roster_draft_assignments", ["shift"], unique=False)


def downgrade() -> None:
    op.drop_table("roster_draft_assignments")
    with op.batch_alter_table("roster_drafts") as batch_op:
        batch_op.drop_constraint("fk_roster_drafts_published_version_id", type_="foreignkey")
    op.drop_table("roster_versions")
    op.drop_table("roster_drafts")
