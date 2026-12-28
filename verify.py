"""每次创建独立测试库，避免污染演示订单。"""

import os
import subprocess
import sys
import uuid
from contextlib import contextmanager

import psycopg

from app.settings import database_url


@contextmanager
def sandbox():
    url = database_url()
    name = "test_" + uuid.uuid4().hex
    with psycopg.connect(url.replace("+asyncpg", ""), autocommit=True) as admin:
        admin.execute("create database " + name)
        try:
            os.environ.update(
                DEMO="1",
                STORE_TEST_DB=name,
                DATABASE_URL=url.rsplit("/", 1)[0] + "/" + name,
            )
            for cmd in [
                ["alembic", "upgrade", "head"],
                ["app.seed"],
                ["app.knowledge"],
                ["app.bootstrap"],
            ]:
                subprocess.run([sys.executable, "-m", *cmd], check=True)
            yield
        finally:
            admin.execute("drop database " + name + " with (force)")


def main(args):
    with sandbox():
        subprocess.run([sys.executable, "-m", *(args or ["pytest", "-q"])], check=True)


if __name__ == "__main__":
    main(sys.argv[1:])
