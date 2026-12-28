from alembic import op

revision = "v7"
down_revision = "v6"


def upgrade():
    for sql in """create table previews(id text primary key,store text,owner text,snapshot jsonb,expires timestamptz default now()+interval '30 minutes');
create table applications(id text primary key references previews,run text unique references runs,status text default 'pending',version int default 1,reviewer text);
create table orders(id text primary key,application text unique references applications,store text,sku text,qty int check(qty>0));
create table jobs(id text primary key,store text,kind text,arg text,status text default 'ready',attempts int default 0,lease timestamptz default now(),token text,error text,unique(store,kind,arg))""".strip(
        ";\n"
    ).split(";"):
        op.execute(sql)
