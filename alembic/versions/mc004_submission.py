"""One saved complaint per form, including simultaneous requests."""

import sqlalchemy as sa

from alembic import op

revision = "mc004"
down_revision = "mc003"


def upgrade():
    op.add_column("complaints", sa.Column("submission_hash", sa.String(64)))
    op.add_column("complaints", sa.Column("payload_hash", sa.String(64)))
    op.create_index("ux_complaints_submission", "complaints", ["submission_hash"], unique=True)


def downgrade():
    op.drop_index("ux_complaints_submission", table_name="complaints")
    op.drop_column("complaints", "payload_hash")
    op.drop_column("complaints", "submission_hash")
