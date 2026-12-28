from datetime import timedelta

from app.cache import PREFIX, redis
from app.db import Session, one, rows
from app.domain import clock
from app.worker import claim, execute, schedule, tick

from .conftest import signin


async def test_takeover():
    day = clock().date() - timedelta(days=7)
    async with Session.begin() as db:
        assert await schedule(db, "A", day) == await schedule(db, "A", day)
    abandoned = await claim()
    assert not await claim()
    async with Session.begin() as db:
        await rows(
            db,
            "update jobs set lease=now()-interval '1 minute' where id=:i",
            i=abandoned["id"],
        )
    await tick()
    await execute(abandoned)
    async with Session.begin() as db:
        data = await rows(db, "select * from reports where store='A' and day=:d", d=day)
        assert len(data) == 1 and data[0]["net"] == 42
        assert (
            await one(db, "select attempts from jobs where id=:i", i=abandoned["id"])
        )["attempts"] == 2


async def test_cache(client):
    c = client
    signin(c, "boss")
    c.post("products", json=dict(sku="CACHE", name="测试", stock=3))
    assert c.get("inventory?sku=CACHE").json()[0]["stock"] == 3
    async with redis() as r:
        assert await r.keys(PREFIX + ":stock:A:*")
    assert c.post("sales", json={"CACHE": 1}).status_code == 200
    assert c.get("inventory?sku=CACHE").json()[0]["stock"] == 2
    from unittest.mock import patch

    import app.cache as cache

    original = cache.limit
    with patch.object(cache, "limit", lambda u: original(u, 0)):
        assert c.get("products").status_code == 429


async def test_failure(client):
    async with Session.begin() as db:
        await rows(
            db,
            "insert into jobs(id,store,kind,arg) values('broken','A','report','invalid-date')",
        )
    for _ in range(3):
        async with Session.begin() as db:
            await rows(db, "update jobs set lease=now() where id='broken'")
        await tick()
    signin(client, "boss")
    job = next(x for x in client.get("jobs").json() if x["id"] == "broken")
    assert job["status"] == "failed" and job["error"] == "ValueError"
    assert client.post("jobs/broken/retry").status_code == 200
    assert client.post("jobs/broken/retry").status_code == 409
