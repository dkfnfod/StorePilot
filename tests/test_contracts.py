from app.auth import uid

from .conftest import signin


def test_crud(client):
    c = client
    signin(c, "boss")
    sku = uid()
    data = dict(sku=sku, name="衬衣", stock=3)
    assert c.post("products", json=data).json()["active"]
    assert c.post("products", json=data).status_code == 409
    assert len(c.get("products?limit=1").json()) == 1
    h = {"Idempotency-Key": uid()}
    sale = c.post("sales", json={sku: 2}, headers=h).json()
    assert c.post("sales", json={sku: 2}, headers=h).json() == sale
    assert c.post("refunds", json={"sale": sale[0], "qty": 1}).status_code == 200
    assert c.get("inventory?sku=" + sku).json()[0]["stock"] == 2
    assert (
        c.patch("products/" + sku, json=dict(name="旧款", active=False)).status_code
        == 200
    )
    assert c.get("inventory?sku=" + sku).json() == []


def test_contract(client):
    c = client
    signin(c)
    bad = c.post("sales", json={"ZERO": 0})
    assert (
        bad.status_code == 422
        and bad.json()["request_id"] == bad.headers["X-Request-ID"]
    )
    assert c.get("jobs").status_code == 403
    assert (
        c.post(
            "replenishments", json=dict(preview="missing", confirm=False)
        ).status_code
        == 409
    )
    assert c.get("search?q=补货").json()[0]["version"] == 2
    assert "/api/v1/sales" in c.get("http://testserver/openapi.json").json()["paths"]


async def test_conflict():
    import pytest

    from app.db import Problem, Session
    from app.knowledge import activate, add, rule

    s = uid()
    async with Session.begin() as db:
        for name in ["门店补货", "通用补货"]:
            doc = await add(db, s, name, 1, "目标库存：7天")
            await activate(db, s, doc["id"], True)
        with pytest.raises(Problem) as err:
            await rule(db, s)
        assert err.value.code == "evidence"


async def test_rule_changed():
    import pytest

    from app.auth import Actor
    from app.db import Problem, Session, one, rows
    from app.knowledge import activate
    from app.purchase import decide, preview, submit

    # 显式回滚整份夹具，避免修改其他测试依赖的制度。
    async with Session() as db:
        await rows(db, "update products set stock=1 where store='B' and sku='TS-BLK-M'")
        i = (await preview(db, "B", "staff", "TS-BLK-M"))["preview"]
        await submit(db, "B", "staff", i)
        old = await one(db, "select id from docs where store='B' and version=1")
        await activate(db, "B", old["id"], True)
        with pytest.raises(Problem) as exc:
            await decide(Actor(db, "other", "B", "manager"), i, 1, True)
        assert exc.value.code == "stale"
        assert not await one(db, "select id from orders where application=:i", i=i)
        await db.rollback()
