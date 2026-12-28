import asyncio
import pytest
from app.auth import Actor, uid
from app.purchase import preview, submit, decide
from app.db import Session, Problem, rows, one
from app.worker import tick
from .test_stream import ask, events
from .conftest import signin


def test_demo(client):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]

    def chat(q):
        path = ask(c, cid, q)
        return c.get(path).json()["answer"]

    assert "1.5" in chat("过去七个完整自然日，哪些商品按这个销量撑不过三天？")
    assert "28" in chat("黑色 M 码为什么排第一？")
    assert "22" in chat("按店里的规定补到七天，先让我看看。")
    assert not c.get("purchase-orders").json()
    path = ask(c, cid, "就按这个提交申请。")
    assert c.get(path).json()["status"] == "waiting", events(c, path)
    i = c.get("replenishments").json()[0]["id"]
    route = f"replenishments/{i}/decision"
    data = dict(approve=True, version=1)
    assert c.post(route, json=data).status_code == 403
    signin(c, "other")
    assert c.post(route, json=data).status_code == 404
    signin(c, "boss")
    h = {"Idempotency-Key": uid()}
    for _ in range(2):
        assert c.post(route, json=data, headers=h).status_code == 200
    assert (
        c.post(route, json=dict(approve=False, version=1), headers=h).status_code == 409
    )
    assert c.post(route, json=data).status_code == 409
    orders = c.get("purchase-orders").json()
    assert len(orders) == 1 and orders[0]["qty"] == 22
    signin(c)
    assert c.get(path).json()["status"] == "waiting"
    asyncio.run(tick())
    asyncio.run(tick())
    assert c.get(path).json()["status"] == "done"
    assert "补货 0 件" in chat("现在还要再补多少？")
    p = c.get("inventory?sku=TS-BLK-M").json()[0]
    assert (p["stock"], p["incoming"]) == (6, 22)


async def test_race():
    async with Session.begin() as db:
        i = (await preview(db, "A", "clerk", "TS-BLK-L"))["preview"]
        await submit(db, "A", "clerk", i)
    with pytest.raises(RuntimeError):
        async with Session.begin() as db:
            await decide(Actor(db, "boss", "A", "manager"), i, 1, True)
            raise RuntimeError("模拟提交前崩溃")
    barrier = asyncio.Barrier(2)

    async def approve():
        try:
            async with Session.begin() as db:
                await db.connection()
                await barrier.wait()
                await decide(Actor(db, "boss", "A", "manager"), i, 1, True)
                return 200
        except Problem as e:
            return e.status

    assert sorted(await asyncio.gather(approve(), approve())) == [200, 409]
    async with Session.begin() as db:
        assert (
            len(await rows(db, "select * from orders where application=:i", i=i)) == 1
        )


async def test_stale():
    async with Session.begin() as db:
        i = (await preview(db, "A", "clerk", "TS-BLK-M"))["preview"]
        await rows(db, "update previews set expires=now() where id=:i", i=i)
        with pytest.raises(Problem) as exc:
            await submit(db, "A", "clerk", i)
        assert exc.value.code == "stale"


def test_cancel(client):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    # 独立 SKU，避免依赖其他用例已审批的库存。
    signin(c, "boss")
    assert (
        c.post("products", json=dict(sku="TS-RED-S", name="红", stock=3)).status_code
        == 200
    )
    signin(c)
    assert c.post("sales", json={"TS-RED-S": 2}).status_code == 200

    async def historical():
        async with Session.begin() as db:
            await rows(
                db, "update sales set at=at-interval '1 day' where sku='TS-RED-S'"
            )

    asyncio.run(historical())
    ask(c, cid, "TS-RED-S 补货")
    path = ask(c, cid, "确认提交")
    assert c.get(path).json()["status"] == "waiting"
    assert c.post(path + "/cancel").status_code == 200
    i = next(
        x["id"]
        for x in c.get("replenishments").json()
        if x["run"] == path.split("/")[1]
    )
    signin(c, "boss")
    assert (
        c.post(
            f"replenishments/{i}/decision", json=dict(version=1, approve=True)
        ).status_code
        == 409
    )
    assert not any(o["application"] == i for o in c.get("purchase-orders").json())


async def test_revision():
    async with Session.begin() as db:
        await rows(db, "update products set stock=1 where store='B' and sku='TS-BLK-M'")
        i = (await preview(db, "B", "other", "TS-BLK-M"))["preview"]
        await rows(
            db,
            "update products set rev=rev+1,stock=41 where store='B' and sku='TS-BLK-M'",
        )
        with pytest.raises(Problem) as exc:
            await submit(db, "B", "other", i)
        assert exc.value.code == "stale"
