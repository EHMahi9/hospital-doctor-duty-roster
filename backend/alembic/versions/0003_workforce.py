"""Doctor self-service, read receipts and duty exchanges."""

from alembic import op
import sqlalchemy as sa

revision = "0003_workforce"
down_revision = "0002_phase02_publication"


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TYPE leave_status ADD VALUE IF NOT EXISTS 'cancelled'")
    op.add_column("notifications", sa.Column("read_at", sa.DateTime(timezone=True)))
    op.create_table(
        "swap_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("doctors.id"), nullable=False, index=True),
        sa.Column("recipient_id", sa.Integer(), sa.ForeignKey("doctors.id"), nullable=False, index=True),
        sa.Column("offered", sa.JSON(), nullable=False),
        sa.Column("requested", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    # Older clients cannot deserialize cancelled. Preserve a terminal state.
    op.execute("UPDATE leave_requests SET status='rejected' WHERE status='cancelled'")
    op.drop_table("swap_requests")
    op.drop_column("notifications", "read_at")
