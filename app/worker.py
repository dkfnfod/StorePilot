import asyncio
import logging
from datetime import date, datetime, time, timedelta

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command

from .agent import DSN, Loop
from .auth import uid
from .db import Session, one, require, rows
from .domain import TZ, clock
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
    require(
        bool(order) == (b["status"] == "approved"), 409, "receipt", "订单与审批不一致"
    )
    await finish(
        db,
        rid,
        "done",
        f"已批准，内部单 {order['id']}，在途增加 {order['qty']} 件"
        if order
        else "已拒绝",
        outcome=b["status"],
    )


async def schedule(db, s, day):
    return await one(
        db,
        """insert into jobs(id,store,kind,arg) values(:i,:s,'report',:d)
    on conflict(store,kind,arg) do update set arg=excluded.arg returning id,status""",
        i=uid(),
        s=s,
        d=str(day),
    )


async def report(db, s, day):
    start = datetime.combine(date.fromisoformat(day), time.min, TZ)
    await rows(
        db,
        """insert into reports(store,day,net)
    select :s,:d,
    coalesce((select sum(qty) from sales where store=:s and not cancelled and at>=:a and at<:b),0)
    -coalesce((select sum(r.qty) from refunds r join sales x on r.sale=x.id where x.store=:s and not x.cancelled and r.at>=:a and r.at<:b),0)
    on conflict do nothing""",
        s=s,
        d=start.date(),
        a=start,
        b=start + timedelta(days=1),
    )


async def claim():
    # 领取和执行分开提交，崩溃后由过期租约重新暴露任务。
    async with Session.begin() as db:
        await rows(
            db,
            "update jobs set status='failed',error='LeaseExpired' where status='busy' and attempts>=3 and lease<now()",
        )
        return await one(
            db,
            """update jobs set status='busy',token=:t,lease=now()+interval '45 seconds',attempts=attempts+1
        where id=(select id from jobs where status in ('ready','busy') and lease<=now() and attempts<3
        order by lease for update skip locked limit 1) returning *""",
            t=uid(),
        )


async def execute(job):
    args = dict(i=job["id"], t=job["token"])
    try:
        async with Session.begin() as db:
            if not await one(
                db,
                "select id from jobs where id=:i and token=:t and status='busy' and lease>now() for update",
                **args,
            ):
                return
            async with asyncio.timeout(30):
                if job["kind"] == "resume":
                    await recover(db, job["arg"])
                else:
                    await report(db, job["store"], job["arg"])
            await rows(
                db, "update jobs set status='done' where id=:i and token=:t", **args
            )
    except Exception as exc:
        async with Session.begin() as db:
            await rows(
                db,
                """update jobs set status=case when attempts>=3 then 'failed' else 'ready' end,
            lease=now()+attempts*interval '2 seconds',error=:e where id=:i and token=:t""",
                e=type(exc).__name__,
                **args,
            )
        logging.getLogger(__name__).warning(
            "job=%s attempt=%s code=%s", job["id"], job["attempts"], type(exc).__name__
        )


async def tick():
    job = await claim()
    if job:
        await execute(job)
    return bool(job)


async def daily():
    async with Session.begin() as db:
        for row in await rows(db, "select distinct store from members"):
            await schedule(db, row["store"], clock().date() - timedelta(days=1))


async def sweep():
    async with Session.begin() as db:
        # 进程退出时遗留的运行不能一直占用会话。
        stale = await rows(
            db,
            """select id from runs where status in ('queued','running')
        and started<now()-interval '2 minutes' for update skip locked""",
        )
        for r in stale:
            await finish(db, r["id"], "failed", "运行中断，可重新发起")


async def main():
    last = None
    next_sweep = 0.0
    while True:
        if last != clock().date():
            await daily()
            last = clock().date()
        now = asyncio.get_running_loop().time()
        if now >= next_sweep:
            await sweep()
            next_sweep = now + 60
        if not await tick():
            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
