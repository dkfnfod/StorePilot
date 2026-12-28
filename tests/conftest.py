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
