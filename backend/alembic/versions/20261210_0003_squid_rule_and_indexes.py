"""update squid_access rule for human-readable timestamps and add log_entries created_at index"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "20261210_0003"
down_revision = "20261207_0002"
branch_labels = None
depends_on = None

OLD_SQUID_PATTERN = (
    r"^(?P<timestamp>\d+(?:\.\d+)?)\s+\S+\s+(?P<source>\S+)\s+\S+/(?P<status>\d{3})"
    r"\s+\S+\s+\S+\s+\S+\s+\S+\s+\S+\s+.*$"
)

NEW_SQUID_PATTERN = (
    r"^(?P<timestamp>"
    r"\d{4}[-/]\d{2}[-/]\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\[?\d{1,2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s+[+-]\d{4}\]?"
    r"|\d+(?:\.\d+)?"
    r")\s+\S+\s+(?P<source>\S+)\s+(?P<message>\S+/(?P<status>\d{3})\s+.*)$"
)


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        text(
            "UPDATE parsing_rules "
            "SET pattern = :new_pattern, timestamp_format = 'auto' "
            "WHERE code = 'squid_access' AND (is_builtin = true OR pattern = :old_pattern)"
        ),
        {"new_pattern": NEW_SQUID_PATTERN, "old_pattern": OLD_SQUID_PATTERN},
    )
    # 之前 scope_minutes 默认填了 60 但从未生效，升级启用时间窗口过滤前将未生效的旧默认值重置为 0（不限时间）
    bind.execute(text("UPDATE log_sources SET scope_minutes = 0 WHERE scope_minutes = 60"))
    op.create_index("ix_log_entries_created_at", "log_entries", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_log_entries_created_at", table_name="log_entries")
    bind = op.get_bind()
    bind.execute(
        text(
            "UPDATE parsing_rules "
            "SET pattern = :old_pattern, timestamp_format = 'epoch' "
            "WHERE code = 'squid_access' AND pattern = :new_pattern"
        ),
        {"old_pattern": OLD_SQUID_PATTERN, "new_pattern": NEW_SQUID_PATTERN},
    )
