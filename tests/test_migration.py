"""在额外的 v8 空库中模拟升级，不触碰 pytest 主库或用户库。"""

import os
import subprocess
import sys
import uuid

import psycopg

from app.agent import DSN


def test_upgrade():
    name = "test_" + uuid.uuid4().hex
    env = {
        **os.environ,
        "DATABASE_URL": os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/" + name,
    }
    with psycopg.connect(DSN, autocommit=True) as admin:
        admin.execute("create database " + name)
        try:

            def migrate(version):
                subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", version],
                    env=env,
                    check=True,
                )

            migrate("v8")
            with psycopg.connect(
                DSN.rsplit("/", 1)[0] + "/" + name, autocommit=True
            ) as db:
                db.execute(
                    "insert into products(store,sku,name,stock) values('A','M','上衣',6)"
                )
                db.execute(
                    "insert into sales(store,sku,qty) values('A','M',30),('A','M',30)"
                )
                db.execute("insert into refunds(sale,qty) values(1,2),(2,31)")
                db.execute(
                    "insert into conversations(id,preview) values('old','ambiguous')"
                )
                migrate("head")
                assert db.execute(
                    "select choices from conversations where id='old'"
                ).fetchone() == ([],)
                assert db.execute(
                    "select returned,actual from refund_audit order by id"
                ).fetchall() == [(2, 2), (0, 31)]
                assert db.execute("select stock from products").fetchone() == (6,)
        finally:
            admin.execute("drop database " + name + " with (force)")
