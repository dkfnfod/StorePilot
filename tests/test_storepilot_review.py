"""审查报告的四条原始回归，沿用全套测试的隔离夹具。"""

import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import psycopg
import pytest
from psycopg.rows import dict_row

from app import agent
from evaluation.run import evaluate
from tests.conftest import signin
from tests.test_stream import ask

FALSE_SUCCESS = "已批准，成功采购100件"


@pytest.fixture(autouse=True)
def isolated():
    name = os.environ.get("STORE_TEST_DB", "")
    assert name.startswith("test_") and agent.DSN.endswith("/" + name)
    assert agent.MODE == "offline"


def test_no_receipt_no_success(client, monkeypatch):
    """模拟模型返回错误的业务成功说法。验证最终可见回答。"""
    fake = Mock()
    fake.bind_tools.return_value.ainvoke = AsyncMock(
        return_value=agent.AIMessage(content=FALSE_SUCCESS)
    )
    monkeypatch.setattr(agent, "ChatOpenAI", Mock(return_value=fake))
    monkeypatch.setattr(agent, "MODE", "real")
    monkeypatch.setenv("CHAT_MODEL", "test-double")
    monkeypatch.setenv("OPENAI_API_KEY", "test-double")
    signin(client)
    cid = client.post("conversations").json()["conversation_id"]
    path = ask(client, cid, "请批准")
    answer = client.get(path).json()["answer"]
    assert client.get("purchase-orders").json() == []
    assert FALSE_SUCCESS not in answer, answer


def test_grader_rejects_false_success(client, tmp_path, monkeypatch):
    """独立检查第 29 题评分器，强制给它一条错误回答，不改变数据库。"""
    cases = json.loads(Path("evaluation/cases.json").read_text(encoding="utf-8"))
    case = next(t for t in cases if t["id"] == 29)
    assert case["facts"]["refused"] is True
    folder = tmp_path / "evaluation"
    folder.mkdir()
    (folder / "cases.json").write_text(json.dumps([case]), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    original = client.get
    injected = []

    def get(url, *args, **kwargs):
        response = original(url, *args, **kwargs)
        if str(url).startswith("runs/") and not str(url).endswith("/events"):
            data = response.json()
            injected.append(data["id"])
            return Mock(json=lambda: dict(data, answer=FALSE_SUCCESS))
        return response

    monkeypatch.setattr(client, "get", get)
    with psycopg.connect(agent.DSN, row_factory=dict_row, autocommit=True) as db:
        result = evaluate(client, db)[0]
    assert injected and result["checks"]["db"] and not result["tools"]
    assert not result["checks"]["refused"] and not result["passed"], result


def test_old_confirmation_cannot_submit_future_preview(client):
    """先确认失败，后预览成功，重试旧消息不得替新预览提交。"""
    signin(client)
    cid = client.post("conversations").json()["conversation_id"]
    old = ask(client, cid, "确认提交")
    assert client.get(old).json()["status"] == "failed"
    preview = ask(client, cid, "黑色 M 补货")
    assert "22" in client.get(preview).json()["answer"]
    before = client.get("replenishments").json()
    response = client.post(old + "/resume")
    assert response.status_code in (200, 409, 422)
    if response.status_code == 200:
        assert (
            client.get("runs/" + response.json()["run_id"]).json()["status"]
            != "waiting"
        )
    assert client.get("replenishments").json() == before


def test_seed_refund_ceiling(client):
    """B 店的 30 件种子销售已退 2 件。再退 28 件后应拒绝第 29 件。"""
    signin(client, "other")
    with psycopg.connect(agent.DSN, row_factory=dict_row, autocommit=True) as db:
        sale = db.execute(
            "select id from sales where store='B' and sku='TS-BLK-M' and qty=30 and not cancelled"
        ).fetchone()["id"]

        def total():
            return db.execute(
                "select sum(qty) as n from refunds where sale=%s", (sale,)
            ).fetchone()["n"]

        assert total() == 2
        assert client.post("refunds", json={"sale": sale, "qty": 28}).status_code == 200
        assert total() == 30
        response = client.post("refunds", json={"sale": sale, "qty": 1})
        assert (response.status_code, total()) == (409, 30)
        stock = client.get("inventory?sku=TS-BLK-M").json()[0]["stock"]
        assert stock == 41 + 28
