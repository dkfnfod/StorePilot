import asyncio
from langgraph.types import Command
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from .agent import Loop, DSN
from .db import Session, one, rows, require
from .runs import finish, lock


async def recover(db, rid):
    r = await lock(db, rid)
    if r["status"] == "done":
        return
    c = await one(db, "select * from conversations where id=:i", i=r["cid"])
    b = await one(db, "select * from applications where run=:i", i=rid)
    require(b["status"] in ("approved", "rejected"))
    thread = f"{c['store']}:{c['owner']}:{c['id']}"
    cfg = {"configurable": {"thread_id": thread}}
    async with AsyncPostgresSaver.from_conn_string(DSN) as cp:
        graph = Loop(c["store"]).graph(cp)
        state = await graph.aget_state(cfg)
        require(state.values["pending"] == b["id"])
        if state.next:
            await graph.ainvoke(Command(resume=b["status"]), cfg)
    order = await one(db, "select * from orders where application=:i", i=b["id"])
    await finish(
        db,
        rid,
        "done",
        f"已批准，内部单 {order['id']}，在途增加 {order['qty']} 件"
        if order
        else "已拒绝",
    )


async def tick():
    async with Session.begin() as db:
        j = await one(
            db, "select * from jobs where status='ready' for update skip locked limit 1"
        )
        if j:
            await recover(db, j["arg"])
            await rows(db, "update jobs set status='done' where id=:i", i=j["id"])


async def main():
    while True:
        await tick()
        await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
