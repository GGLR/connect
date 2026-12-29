"""Short-lived admin sessions and bounded audit history."""

import sqlalchemy as sa

from alembic import op

revision = "mc003"
down_revision = "mc002"


def upgrade():
    op.add_column("admin_sessions", sa.Column("last_seen", sa.DateTime(timezone=True)))
    op.create_table(
        "security_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("action", sa.String, nullable=False),
        sa.Column("actor", sa.Integer),
        sa.Column("subject", sa.Integer),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_security_events_created_at", "security_events", ["created_at"])
    op.create_index("ix_rate_limits_created_at", "rate_limits", ["created_at"])
    op.create_table(
        "security_preferences",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("alerts", sa.Boolean, nullable=False),
    )


def downgrade():
    raise RuntimeError("Retain security history and roll back the application independently.")
