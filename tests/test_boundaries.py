import pytest

from app import purchase
from app.agent import offline
from app.auth import Actor
from app.db import Problem, Session, one, rows
from app.knowledge import search

from .conftest import signin
from .test_stream import ask


def test_combined():
    assert offline("按店里的制度补到七天", "TS-BLK-M")[0][0] == "suggest"


def test_ambiguous():
    assert isinstance(offline("黑色 M 和 L 库存", None), str)


async def test_candidates():
    async with Session.begin() as db:
        assert len(await search(db, "A", "目标库存", 20)) >= 8


async def test_expiry(monkeypatch):
    async with Session() as db:
        i = (await purchase.preview(db, "A", "clerk", "TS-BLK-M"))["preview"]
        await purchase.submit(db, "A", "clerk", i)
        original = purchase.snapshot

        async def delayed(*args, **kwargs):
            # 先进入核验，再等到数据库时钟越过有效期。
            await rows(
                db,
                "select pg_sleep(greatest(0,extract(epoch from expires-clock_timestamp()))::float8+0.05) from previews where id=:i",
                i=i,
            )
            return await original(*args, **kwargs)

        monkeypatch.setattr(purchase, "snapshot", delayed)
        await rows(
            db,
            "update previews set expires=clock_timestamp()+interval '0.5 second' where id=:i",
            i=i,
        )
        with pytest.raises(Problem) as err:
            await purchase.decide(Actor(db, "boss", "A", "manager"), i, 1, True)
        assert err.value.status == 409
        assert not await one(db, "select id from orders where application=:i", i=i)


def test_sync(client):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    ask(c, cid, "黑色 M 补货")
    path = ask(c, cid, "确认提交")
    signin(c, "boss")
    i = c.get("replenishments").json()[0]["id"]
    assert c.post(
        f"replenishments/{i}/decision", json=dict(approve=True, version=1)
    ).is_success
    signin(c)
    assert c.get(path).json()["status"] == "waiting"
    blocked = c.post(f"conversations/{cid}/messages", json={"text": "现在呢"})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "syncing"


async def test_refund_race():
    import asyncio

    from app.catalog import refund

    async with Session.begin() as db:
        sale = (await one(db, "select id from sales where store='A' and qty=30"))["id"]
    barrier = asyncio.Barrier(2)

    async def attempt():
        try:
            async with Session.begin() as db:
                await db.connection()
                await barrier.wait()
                await refund(db, "A", sale, 20)
            return 200
        except Problem as e:
            return e.status

    assert sorted(await asyncio.gather(attempt(), attempt())) == [200, 409]
    async with Session.begin() as db:
        assert (
            await one(
                db, "select returned,actual from refund_audit where id=:i", i=sale
            )
        ) == {"returned": 22, "actual": 22}
        assert (
            await one(
                db, "select stock from products where store='A' and sku='TS-BLK-M'"
            )
        )["stock"] == 26


def test_new_sku_requires_new_confirmation(client):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    ask(c, cid, "黑色 M 补货")
    c.post("sales", json={"TS-BLK-M": 1})
    old = ask(c, cid, "确认提交")
    assert c.get(old).json()["status"] == "failed"
    ask(c, cid, "黑色 L 补货")
    assert c.post(old + "/resume").status_code == 409
    assert not c.get("replenishments").json()
    path = ask(c, cid, "确认提交")
    items = c.get("replenishments").json()
    assert len(items) == 1 and items[0]["snapshot"]["sku"] == "TS-BLK-L"
    assert c.get(path).json()["preview_id"] == items[0]["id"]


@pytest.mark.parametrize(
    "bad", ["已退货，库存已增加 18 件", "白帽采购成功", "申请获批，单号 123", ""]
)
async def test_untrusted_model(bad, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from app import agent

    fake = Mock()
    fake.bind_tools.return_value.ainvoke = AsyncMock(
        return_value=agent.AIMessage(content=bad)
    )
    monkeypatch.setattr(agent, "ChatOpenAI", Mock(return_value=fake))
    monkeypatch.setattr(agent, "MODE", "real")
    monkeypatch.setenv("OPENAI_API_KEY", "local-test")
    monkeypatch.setenv("CHAT_MODEL", "local-test")
    result = await agent.Loop("A").choose(agent.initial("白帽还有多少"))
    assert result["answer"] == agent.CLARIFY and result["outcome"] == "clarify"
    fake.bind_tools.return_value.ainvoke.assert_awaited_once()


async def test_existing_over_refund_blocked():
    from app.catalog import refund

    async with Session.begin() as db:
        sale = (await one(db, "select id from sales where store='A' and qty=30"))["id"]
        await rows(db, "insert into refunds(sale,qty) values(:i,29)", i=sale)
        with pytest.raises(Problem) as exc:
            await refund(db, "A", sale, 1)
        assert exc.value.status == 409
        assert (await one(db, "select actual from refund_audit where id=:i", i=sale))[
            "actual"
        ] == 31
