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
    logs = await rows(
        a.db,
        "select kind,data from events where run=:i and kind in ('model','tool_end','tool_error') order by id",
        i=rid,
    )
    models = [row["data"] for row in logs if row["kind"] == "model"]
    usage = {
        key: sum(m[key] for m in models)
        if models and all(m.get(key) is not None for m in models)
        else None
        for key in ("input_tokens", "output_tokens")
    }
    x["metrics"] = {
        **usage,
        "models": models,
        "tools": len(logs) - len(models),
        "elapsed_ms": round((x["finished"] - x["started"]).total_seconds() * 1000)
        if x["finished"]
        else None,
    }
    return x


async def event(db, rid, kind, data):
    await rows(
        db,
        "insert into events(run,kind,data) values(:i,:k,cast(:d as jsonb))",
        i=rid,
        k=kind,
        d=json.dumps(data, ensure_ascii=False),
    )


def binding(i, snap):
    ref = snap["citation"]
    return dict(
        preview_id=i,
        sku=snap["sku"],
        qty=snap["qty"],
        rev=snap["rev"],
        rule_id=ref["id"],
        version=ref["version"],
        rule_rev=ref["rev"],
    )


async def enqueue(a, cid, q, request_id, bg, preview_id=None):
    await a.conversation(cid)
    c = await one(
        a.db, "select choices from conversations where id=:i for update", i=cid
    )
    active = await one(
        a.db,
        "select status from runs where cid=:c and status in ('queued','running','waiting')",
        c=cid,
    )
    require(not active, 409, "syncing", "会话处理中或等待审批同步")
    choices = c["choices"]
    bound = None
    require(not preview_id or confirmation(q), 409, "confirm", "请明确确认提交")
    if confirmation(q) and (choices or preview_id):
        if preview_id is None and len(choices) == 1:
            preview_id = choices[0]["preview_id"]
        selected = next((x for x in choices if x["preview_id"] == preview_id), None)
        require(selected, 409, "choice", "请选择本轮的一份补货预览再确认")
        snap = await one(
            a.db,
            "select snapshot from previews where id=:i and store=:s and owner=:u",
            i=preview_id,
            s=a.store,
            u=a.user,
        )
        require(
            snap and binding(preview_id, snap["snapshot"]) == selected,
            409,
            "stale",
            "预览已变更，请重新预览",
        )
        bound = preview_id
    # 校验失败不消费候选。接受新消息后，旧选项全部失效。
    await rows(a.db, "update conversations set choices='[]' where id=:i", i=cid)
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


async def finish(db, rid, status, answer, outcome=None, streamed=False):
    await rows(
        db,
        "update runs set status=:s,answer=:a,outcome=:o,finished=clock_timestamp() where id=:i",
        o=outcome or status,
        s=status,
        a=answer,
        i=rid,
    )
    logging.getLogger("uvicorn.error").info(
        "run=%s status=%s outcome=%s", rid, status, outcome
    )
    for i in range(0, 0 if streamed else len(answer), 24):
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
        # 只读同会话最近四轮已提交的指代，不把旧库存当作当前事实。
        history = [
            e["data"]
            for e in await rows(
                db,
                """select e.data from events e join runs r on r.id=e.run
        where r.cid=:c and r.status='done' and e.kind='context' order by e.id desc limit 4""",
                c=c["id"],
            )
        ]
    try:
        thread = f"{c['store']}:{c['owner']}:{c['id']}"
        result = await run(
            Loop(
                c["store"],
                emit,
                user=c["owner"],
                preview=r["preview_id"],
                query=r["q"],
                history=history,
            ),
            thread,
            initial(r["q"], c["sku"]),
        )
        async with Session.begin() as db:
            if (await lock(db, rid))["status"] != "running":
                return
            choices = [
                binding(d["preview"], d)
                for t in result["results"]
                if "preview" in (d := t["data"])
            ]
            if len(choices) > 1:
                result["sku"] = None
            if result["pending"]:
                await submit(db, c["store"], c["owner"], result["pending"], rid)
                await event(db, rid, "application", {"id": result["pending"]})
            await rows(
                db,
                "update conversations set sku=:k,choices=cast(:p as jsonb) where id=:c",
                p=json.dumps(choices),
                k=result["sku"],
                c=c["id"],
            )
            ranking = next(
                (
                    [p["sku"] for p in x["data"]["items"][:5]]
                    for x in result["results"]
                    if "items" in x["data"]
                ),
                [],
            )
            await event(
                db,
                rid,
                "context",
                dict(
                    sku=result["sku"],
                    ranking=ranking,
                    tools=[x["name"] for x in result["results"]],
                    outcome=result["outcome"],
                ),
            )
            await finish(
                db,
                rid,
                result["status"],
                result["answer"],
                result["outcome"],
                result["streamed"],
            )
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
