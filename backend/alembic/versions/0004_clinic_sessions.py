"""Add independently managed clinic sessions and change events.

Revision ID: 0004_clinic_sessions
Revises: 0003_workforce
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_clinic_sessions"
down_revision: Union[str, None] = "0003_workforce"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "clinic_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("doctor_id", sa.Integer(), nullable=True),
        sa.Column("display_title", sa.String(length=160), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("location_name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("public_note", sa.String(length=500), nullable=True),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("published_by_id", sa.Integer(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by_id", sa.Integer(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'published', 'cancelled', 'completed')", name="ck_clinic_sessions_status"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_clinic_sessions_end_after_start"),
        sa.CheckConstraint("revision > 0", name="ck_clinic_sessions_revision_positive"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctors.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["published_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cancelled_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_clinic_sessions_id", "clinic_sessions", ["id"], unique=False)
    op.create_index("ix_clinic_sessions_department_id", "clinic_sessions", ["department_id"], unique=False)
    op.create_index("ix_clinic_sessions_doctor_id", "clinic_sessions", ["doctor_id"], unique=False)
    op.create_index("ix_clinic_sessions_starts_at", "clinic_sessions", ["starts_at"], unique=False)
    op.create_index("ix_clinic_sessions_status", "clinic_sessions", ["status"], unique=False)
    op.create_index("ix_clinic_sessions_status_starts_at", "clinic_sessions", ["status", "starts_at"], unique=False)

    op.create_table(
        "clinic_session_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_session_id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("change_reason", sa.String(length=500), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("before_json", sa.JSON(), nullable=True),
        sa.Column("after_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["clinic_session_id"], ["clinic_sessions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_clinic_session_events_id", "clinic_session_events", ["id"], unique=False)
    op.create_index("ix_clinic_session_events_clinic_session_id", "clinic_session_events", ["clinic_session_id"], unique=False)
    op.create_index(
        "ix_clinic_session_events_session_created",
        "clinic_session_events",
        ["clinic_session_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("clinic_session_events")
    op.drop_table("clinic_sessions")
