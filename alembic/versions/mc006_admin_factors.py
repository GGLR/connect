"""Per-admin second factor. Provision the activation digest separately."""

import sqlalchemy as sa

from alembic import op

revision = "mc006"
down_revision = "mc005"


def upgrade():
    op.create_table(
        "admin_factors",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("activation_hash", sa.String),
        sa.Column("encrypted_seed", sa.String),
        sa.Column("last_step", sa.Integer),
        sa.Column("recovery_hashes", sa.String),
        sa.Column("challenge_hash", sa.String, unique=True),
        sa.Column("challenge_expires", sa.DateTime(timezone=True)),
        sa.Column("pending_seed", sa.String),
    )


def downgrade():
    raise RuntimeError("Never discard the registered second factors on rollback.")
