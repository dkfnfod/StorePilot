from unittest.mock import patch

import pytest

from app import agent

from .conftest import signin
from .test_stream import ask, events


def multi(c, cid, order):
    # 在模型决策边界注入同轮多调用，保留真实图、工具和事务。
    original = agent.offline

    def plan(q, sku):
        if q == "展示补货方案":
            return [("suggest", {"sku": "TS-BLK-" + size}) for size in order]
        return original(q, sku)

    with patch.object(agent, "offline", plan):
        path = ask(c, cid, "展示补货方案")
    return [e["data"]["data"] for e in events(c, path) if e["kind"] == "tool_end"]


@pytest.mark.parametrize("order", ["ML", "LM"])
def test_no_implicit_choice(client, order):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    first, second = multi(c, cid, order)
    assert (
        c.post(f"conversations/{cid}/messages", json={"text": "确认提交"}).status_code
        == 409
    )
    assert confirm(c, cid, "0" * 32).status_code == 409
    assert not c.get("replenishments").json()

    choices = c.get(f"conversations/{cid}").json()["choices"]
    assert {x["preview_id"] for x in choices} == {first["preview"], second["preview"]}
    assert choices[0]["qty"] == first["qty"]
    assert choices[0]["rev"] == first["rev"]
    assert choices[0]["version"] == first["citation"]["version"]
    i = first["preview"]
    path = "runs/" + confirm(c, cid, i).json()["run_id"]
    assert c.get(path).json()["preview_id"] == i
    assert confirm(c, cid, i).status_code == 409
    (item,) = c.get("replenishments").json()
    assert item["id"] == i
    assert item["snapshot"] == {k: v for k, v in first.items() if k != "preview"}


def test_inventory_only(client):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    ask(c, cid, "黑色 M 库存")
    path = ask(c, cid, "不用补货，只查库存")
    assert [
        e["data"]["name"] for e in events(c, path) if e["kind"] == "tool_start"
    ] == ["inventory"]


def confirm(c, cid, i):
    return c.post(
        f"conversations/{cid}/messages", json={"text": "确认提交", "preview_id": i}
    )


@pytest.mark.parametrize("change", ["expired", "version"])
def test_stale_choice(client, clean_data, change):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    first, second = multi(c, cid, "ML")
    i = first["preview"]
    if change == "expired":
        clean_data.execute("update previews set expires=now() where id=%s", (i,))
    else:
        clean_data.execute(
            "update products set rev=rev+1 where store='A' and sku=%s", (first["sku"],)
        )
    path = "runs/" + confirm(c, cid, i).json()["run_id"]
    assert c.get(path).json()["status"] == "failed"
    assert confirm(c, cid, second["preview"]).status_code == 409
    assert not c.get("replenishments").json()


def test_same_sku_and_replaced_choices(client):
    signin(client)
    cid = client.post("conversations").json()["conversation_id"]
    a, b = multi(client, cid, "MM")
    assert a["preview"] != b["preview"]
    assert (
        client.post(
            f"conversations/{cid}/messages", json={"text": "确认提交"}
        ).status_code
        == 409
    )
    ask(client, cid, "黑色 M 补货")
    assert confirm(client, cid, b["preview"]).status_code == 409
    assert not client.get("replenishments").json()
