"""syslog ISO8601 timestamps + system_settings table"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "20261207_0002"
down_revision = "20261207_0001"
branch_labels = None
depends_on = None

# Exact pattern the builtin syslog rule had before this change (seed.py).
OLD_SYSLOG_PATTERN = (
    r"^(?P<timestamp>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})\s+"
    r"(?:(?P<hostname>\S+)\s+)?(?P<source>[\w\-\./]+)(?:\[(?P<pid>\d+)\])?:\s+"
    r"(?P<message>.*)$"
)

# New pattern: timestamp accepts classic "Dec  7 10:00:01" or ISO8601
# "2026-10-26T20:30:01.666738+08:00" (optional fraction, Z or ±HH:MM offset).
NEW_SYSLOG_PATTERN = (
    r"^(?P<timestamp>(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}|"
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?))\s+"
    r"(?:(?P<hostname>\S+)\s+)?(?P<source>[\w\-\./]+)(?:\[(?P<pid>\d+)\])?:\s+"
    r"(?P<message>.*)$"
)


def upgrade() -> None:
    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False, server_default=sa.text("''")),
    )
    # Only update rules nobody customised: the WHERE clause matches the exact
    # old builtin pattern, so an edited syslog rule is left untouched.
    bind = op.get_bind()
    bind.execute(
        text(
            "UPDATE parsing_rules SET pattern = :new_pattern "
            "WHERE code = 'syslog' AND pattern = :old_pattern"
        ),
        {"new_pattern": NEW_SYSLOG_PATTERN, "old_pattern": OLD_SYSLOG_PATTERN},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        text(
            "UPDATE parsing_rules SET pattern = :old_pattern "
            "WHERE code = 'syslog' AND pattern = :new_pattern"
        ),
        {"old_pattern": OLD_SYSLOG_PATTERN, "new_pattern": NEW_SYSLOG_PATTERN},
    )
    op.drop_table("system_settings")
