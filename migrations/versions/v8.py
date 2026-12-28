from alembic import op

revision = "v8"
down_revision = "v7"


def upgrade():
    for sql in """create table reports(store text,day date,net bigint,created timestamptz default now(),primary key(store,day));
create index jobs_claim on jobs(status,lease)""".strip(";\n").split(";"):
        op.execute(sql)
