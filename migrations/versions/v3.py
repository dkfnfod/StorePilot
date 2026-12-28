from alembic import op

revision = "v3"
down_revision = "v2"


def upgrade():
    for sql in """create table users(login text primary key, password text);
create table members(login text references users,store text,role text,primary key(login,store));
create table tokens(hash text primary key,login text references users,expires timestamptz);
create table conversations(id text primary key,store text,owner text,sku text,preview text);
create table requests(store text,owner text,key text,payload text,response jsonb,primary key(store,owner,key))""".strip(
        ";\n"
    ).split(";"):
        op.execute(sql)
