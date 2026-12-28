"""每次创建独立测试库，避免污染演示订单。"""

import os, sys, subprocess, uuid
import psycopg
from app.db import url


def main(args):
    name = "test_" + uuid.uuid4().hex
    with psycopg.connect(url.replace("+asyncpg", ""), autocommit=True) as admin:
        admin.execute("create database " + name)
        try:
            os.environ.update(DEMO="1", DATABASE_URL=url.rsplit("/", 1)[0] + "/" + name)
            for cmd in [
                ["alembic", "upgrade", "head"],
                ["app.seed"],
                ["app.knowledge"],
                ["app.bootstrap"],
                args or ["pytest", "-q"],
            ]:
                subprocess.run([sys.executable, "-m", *cmd], check=True)
        finally:
            admin.execute("drop database " + name + " with (force)")


if __name__ == "__main__":
    main(sys.argv[1:])
