import asyncio
import json
import logging

from .agent import Loop, confirmation, initial, run
from .auth import uid
from .db import Problem, Session, one, require, rows
from .purchase import submit


async def owned(a, rid):
    x = await one(
        a.db,
        """select r.* from runs r join conversations c on c.id=r.cid
    where r.id=:i and c.store=:s and c.owner=:u""",
        i=rid,
        s=a.store,
        u=a.user,
    )
    require(x)
    return x


async def event(db, rid, kind, data):
    await rows(
        db,
        "insert into events(run,kind,data) values(:i,:k,cast(:d as jsonb))",
        i=rid,
        k=kind,
        d=json.dumps(data, ensure_ascii=False),
    )


async def enqueue(a, cid, q, request_id, bg):
    await a.conversation(cid)
    c = await one(
        a.db, "select preview from conversations where id=:i for update", i=cid
    )
    active = await one(
        a.db,
        "select status from runs where cid=:c and status in ('queued','running','waiting')",
        c=cid,
    )
    require(not active, 409, "syncing", "会话处理中或等待审批同步")
    bound = c["preview"] if confirmation(q) else None
    # 确认只能指向紧邻的成功预览，任何新输入均消费该指针。
    await rows(a.db, "update conversations set preview=null where id=:i", i=cid)
    rid = uid()
    await rows(
        a.db,
        "insert into runs(id,cid,q,request_id,status,preview_id) values(:i,:c,:q,:r,'queued',:p)",
        i=rid,
        c=cid,
        q=q,
        r=request_id,
        p=bound,
    )
    bg.add_task(process, rid)
    return dict(run_id=rid, conversation_id=cid, request_id=request_id)


async def lock(db, rid):
    return await one(db, "select * from runs where id=:i for update", i=rid)


async def finish(db, rid, status, answer, outcome=None):
    await rows(
        db,
        "update runs set status=:s,answer=:a,outcome=:o,finished=clock_timestamp() where id=:i",
        o=outcome or status,
        s=status,
        a=answer,
        i=rid,
    )
    for i in range(0, len(answer), 24):
        await event(db, rid, "delta", {"text": answer[i : i + 24]})
    await event(db, rid, status, {})


async def process(rid):
    async def emit(kind, data):
        async with Session.begin() as db:
            require(
                (await lock(db, rid))["status"] == "running",
                409,
                "cancel",
                "任务已停止",
            )
            await event(db, rid, kind, data)

    async with Session.begin() as db:
        r = await one(
            db,
            "update runs set status='running', started=clock_timestamp() where id=:i and status='queued' returning *",
            i=rid,
        )
        if not r:
            return
        c = await one(db, "select * from conversations where id=:c", c=r["cid"])
    try:
        thread = f"{c['store']}:{c['owner']}:{c['id']}"
        result = await run(
            Loop(
                c["store"], emit, user=c["owner"], preview=r["preview_id"], query=r["q"]
            ),
            thread,
            initial(r["q"], c["sku"]),
        )
        async with Session.begin() as db:
            if (await lock(db, rid))["status"] != "running":
                return
            preview = next(
                (
                    t["data"]["preview"]
                    for t in reversed(result["results"])
                    if "preview" in t["data"]
                ),
                None,
            )
            if result["pending"]:
                await submit(db, c["store"], c["owner"], result["pending"], rid)
                await event(db, rid, "application", {"id": result["pending"]})
            await rows(
                db,
                "update conversations set sku=:k,preview=:p where id=:c",
                p=preview,
                k=result["sku"],
                c=c["id"],
            )
            await finish(db, rid, result["status"], result["answer"], result["outcome"])
    except Exception as exc:
        code = exc.code if isinstance(exc, Problem) else type(exc).__name__
        logging.warning("run=%s request=%s code=%s", rid, r["request_id"], code)
        async with Session.begin() as db:
            if (await lock(db, rid))["status"] == "running":
                await event(db, rid, "error", {"code": code})
                await finish(
                    db,
                    rid,
                    "failed",
                    exc.detail if isinstance(exc, Problem) else "执行失败，请重试",
                )


async def stream(rid, last):
    while True:
        async with Session.begin() as db:
            batch = await rows(
                db,
                "select id,kind,data from events where run=:i and id>:n order by id",
                i=rid,
                n=last,
            )
            status = await one(db, "select status from runs where id=:i", i=rid)
        for e in batch:
            last = e["id"]
            yield f"id: {last}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"
        if status["status"] not in ("queued", "running") and not batch:
            async with Session.begin() as db:
                if not await one(
                    db, "select 1 from events where run=:i and id>:n", i=rid, n=last
                ):
                    return
        await asyncio.sleep(0.08)


async def cancel(a, rid):
    await owned(a, rid)
    r = await lock(a.db, rid)
    require(r["status"] in ("queued", "running", "waiting"), 409, "state", "已结束")
    if r["status"] == "waiting":
        changed = await one(
            a.db,
            "update applications set status='cancelled',version=version+1 where run=:i and status='pending' returning id",
            i=rid,
        )
        require(changed, 409, "state", "已经审批")
    await finish(a.db, rid, "cancelled", "已取消")
    return {"status": "cancelled"}
