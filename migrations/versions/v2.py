from alembic import op

revision = "v2"
down_revision = None


def upgrade():
    for sql in """create table products(store text, sku text, name text not null, stock int not null, reserved int default 0, incoming int default 0, active bool default true, rev int default 1, primary key(store,sku),check(stock>=reserved and reserved>=0 and incoming>=0));
create table sales(id serial primary key, store text,sku text, qty int not null check(qty>0), returned int default 0, cancelled bool default false, at timestamptz default now(), foreign key(store,sku) references products);
create table refunds(id serial primary key,sale int references sales,qty int check(qty>0), at timestamptz default now())""".strip(
        ";\n"
    ).split(";"):
        op.execute(sql)
