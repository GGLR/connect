"""Private KRT letter images and safe submission retries."""

import sqlalchemy as sa

from alembic import op

revision = "mc007"
down_revision = "mc006"


def upgrade():
    op.add_column("volunteer_requests", sa.Column("submission_hash", sa.String()))
    op.add_column("volunteer_requests", sa.Column("payload_hash", sa.String()))
    op.create_index(
        "ux_volunteer_submission", "volunteer_requests", ["submission_hash"], unique=True
    )
    op.create_table(
        "volunteer_letters",
        sa.Column(
            "request_id",
            sa.Integer,
            sa.ForeignKey("volunteer_requests.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.CheckConstraint("position BETWEEN 1 AND 4", name="volunteer_letter_slot"),
    )


def downgrade():
    raise RuntimeError("Keep KRT letters intact. Roll back application code separately.")
