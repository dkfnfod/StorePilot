from alembic import op

revision = "v5"
down_revision = "v3"


def upgrade():
    for sql in """create table runs(id text primary key,cid text references conversations,request_id text,q text,status text,answer text default '',started timestamptz default now());
create unique index single_run on runs(cid) where status in ('queued','running','waiting');
create table events(id bigserial primary key,run text references runs,kind text,data jsonb,at timestamptz default clock_timestamp());
create index event_lookup on events(run,id)""".strip(";\n").split(";"):
        op.execute(sql)
