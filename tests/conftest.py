import os

import pytest
from fastapi.testclient import TestClient

from verify import sandbox


def pytest_configure(config):
    # 裸跑 pytest 也必须使用临时库，在收集测试模块前切换连接。
    if not os.getenv("STORE_TEST_DB"):
        from contextlib import ExitStack

        stack = ExitStack()
        config.add_cleanup(stack.close)
        stack.enter_context(sandbox())
    from app.db import engine

    name = os.environ["STORE_TEST_DB"]
    if not name.startswith("test_") or engine.url.database != name:
        raise pytest.UsageError("拒绝在非临时库执行测试")


@pytest.fixture
def client():
    from app.api import app

    with TestClient(app, base_url="http://testserver/api/v1/") as c:
        yield c


def signin(c, name="clerk"):
    token = c.post("auth", json=dict(login=name, password="pilot-demo")).json()["token"]
    c.headers.update(
        {"Authorization": "Bearer " + token, "X-Store": "B" if name == "other" else "A"}
    )


@pytest.fixture(scope="session")
def clean_data():
    """快照只在已校验的临时库中使用，跨 HTTP 连接提交也能复原。"""
    import psycopg

    from app.agent import DSN

    with psycopg.connect(DSN, autocommit=True) as conn:
        assert conn.info.dbname == os.environ["STORE_TEST_DB"]
        for table in ("users", "members", "products", "sales", "refunds", "docs"):
            conn.execute(f"create temporary table seed_{table} as table {table}")
        yield conn


@pytest.fixture(autouse=True)
def restore(clean_data):
    import redis

    from app.cache import PREFIX

    with clean_data.transaction():
        clean_data.execute("""truncate users,products,docs,requests,conversations,previews,jobs,reports,
        checkpoints,checkpoint_blobs,checkpoint_writes cascade""")
        for table in ("users", "members", "products", "sales", "refunds", "docs"):
            clean_data.execute(f"insert into {table} table seed_{table}")
    with redis.Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:56379")
    ) as cache:
        keys = list(cache.scan_iter(PREFIX + ":*"))
        if keys:
            cache.delete(*keys)
