"""旧指针可能来自歧义轮次，升级后需重新预览。"""

from alembic import op

revision = "v10"
down_revision = "v9"


def upgrade():
    op.execute("""alter table conversations drop column preview,
        add column choices jsonb not null default '[]'""")
