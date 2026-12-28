import pytest

from app.auth import uid
from app.db import Problem, Session
from app.knowledge import activate, add, rule, search


async def test_versions():
    async with Session.begin() as db:
        s = uid()
        with pytest.raises(Problem):
            await rule(db, s)
        for i in [1, 2]:
            doc = await add(db, s, "补货", i, f"# 制度\n\n目标库存：{i}天")
            await activate(db, s, doc["id"], True)
            assert (await rule(db, s))["target"] == i
        assert all(d["version"] == 2 for d in await search(db, s, "库存"))
        await activate(db, s, doc["id"], False)
        assert await search(db, s, "库存") == []
        assert (await rule(db, "B"))["target"] == 10
