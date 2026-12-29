"""Additional private photo slots without rewriting existing complaints."""

import sqlalchemy as sa

from alembic import op

revision = "mc005"
down_revision = "mc004"


def upgrade():
    op.create_table(
        "complaint_extra_photos",
        sa.Column("complaint_id", sa.Integer, sa.ForeignKey("complaints.id"), primary_key=True),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.CheckConstraint("position BETWEEN 2 AND 4", name="extra_photo_slot"),
    )


def downgrade():
    raise RuntimeError("Keep existing photos and roll back the application separately.")
