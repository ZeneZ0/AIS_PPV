from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    for statement in (
        Path(__file__).with_suffix(".sql").read_text(encoding="utf8").split(";")
    ):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("Для отката восстановите резервную копию в отдельную БД")
