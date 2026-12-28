import asyncio
from uuid import uuid4

import pytest

from app.catalog import refund, sell
from app.db import Problem, Session, one, rows
from app.domain import calculate


def test_math():
    assert calculate(28, 6, 0, 7) == dict(daily=4, days=1.5, low=True, qty=22)
    assert calculate(-1, 0, 0)["days"] == "暂无消耗"
    assert calculate(1, 0, 0, 8)["qty"] == 2


@pytest.mark.asyncio
async def test_last():
    s = str(uuid4())
    async with Session.begin() as db:
        await rows(
            db,
            "insert into products(store,sku,name,stock) values(:s,'X','测试',1)",
            s=s,
        )
    barrier = asyncio.Barrier(2)

    async def buy():
        try:
            async with Session.begin() as db:
                await db.connection()
                await barrier.wait()
                return await sell(db, s, {"X": 1})
        except Problem as e:
            assert e.code == "stock"

    results = await asyncio.gather(buy(), buy())
    assert results.count(None) == 1
    async with Session.begin() as db:
        await refund(db, s, next(x for x in results if x)[0], 1)
    with pytest.raises(Problem):
        async with Session.begin() as db:
            await sell(db, s, {"X": 1, "Y": 1})
    async with Session.begin() as db:
        assert (await one(db, "select stock from products where store=:s", s=s))[
            "stock"
        ] == 1
        assert (await one(db, "select count(*) n from sales where store=:s", s=s))[
            "n"
        ] == 1
