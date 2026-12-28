from alembic import op

revision = "v6"
down_revision = "v5"


def upgrade():
    for sql in """create table docs(id text primary key,store text,name text,version int,body text,target int,active bool default false,rev int default 1,unique(store,name,version));
create unique index current_doc on docs(store,name) where active""".strip(";\n").split(
        ";"
    ):
        op.execute(sql)
