"""只生成内部单。预览不可变，提交和审批都重读并比较业务事实。"""

import json

from .auth import uid
from .catalog import facts
from .db import one, require, rows
from .domain import calculate
from .knowledge import guard, rule


async def snapshot(db, s, sku, query="", emit=None):
    await guard(db, s)
    require(
        await one(
            db,
            "select sku from products where store=:s and sku=:k and active for update",
            s=s,
            k=sku,
        )
    )
    p = (await facts(db, s, sku))[0]
    ref = await rule(db, s, query, emit)
    qty = calculate(p["net"], p["available"], p["incoming"], ref["target"])["qty"]
    return dict(**p, qty=qty, citation=ref)


async def preview(db, s, user, sku, query="", emit=None):
    snap = await snapshot(db, s, sku, query, emit)
    i = uid()
    await rows(
        db,
        "insert into previews(id,store,owner,snapshot) values(:i,:s,:u,cast(:d as jsonb))",
        i=i,
        s=s,
        u=user,
        d=json.dumps(snap),
    )
    return dict(**snap, preview=i)


async def current(db, p):
    snap = p["snapshot"]
    require(
        p["valid"]
        and await snapshot(db, p["store"], snap["sku"]) == snap
        and snap["qty"] > 0,
        409,
        "stale",
        "建议已失效或无需补货，请重新预览",
    )


async def submit(db, s, user, i, rid=None):
    p = await one(
        db,
        "select *,expires>clock_timestamp() valid from previews where id=:i and store=:s and owner=:u for update",
        i=i,
        s=s,
        u=user,
    )
    require(p, 409, "confirm", "请先预览并明确确认")
    await current(db, p)
    application = await one(
        db,
        "insert into applications(id,run) select id,:r from previews where id=:i and expires>clock_timestamp() returning *",
        i=i,
        r=rid,
    )
    require(application, 409, "stale", "预览已过期")
    return application


async def decide(a, i, version, approve):
    a.manager()
    db = a.db
    p = await one(
        db,
        """select p.*,expires>clock_timestamp() valid,b.status,b.version,b.run
    from applications b join previews p using(id) where p.store=:s and b.id=:i for update of b""",
        s=a.store,
        i=i,
    )
    require(p)
    require(p["owner"] != a.user, 403, "self", "不可自审")
    require(
        p["status"] == "pending" and p["version"] == version,
        409,
        "state",
        "申请状态或版本已变更",
    )
    status = "approved" if approve else "rejected"
    if approve:
        await current(db, p)
        snap = p["snapshot"]
        args = dict(s=a.store, k=snap["sku"], q=snap["qty"])
        order = await one(
            db,
            "insert into orders select :id,id,:s,:k,:q from previews where id=:i and expires>clock_timestamp() returning id",
            id=uid(),
            i=i,
            **args,
        )
        require(order, 409, "stale", "审批时预览已过期")
        await rows(
            db,
            "update products set incoming=incoming+:q,rev=rev+1 where store=:s and sku=:k",
            **args,
        )
    await rows(
        db,
        "update applications set status=:t,reviewer=:u,version=version+1 where id=:i",
        t=status,
        u=a.user,
        i=i,
    )
    if p["run"]:
        await rows(
            db,
            "insert into jobs(id,store,kind,arg) values(:j,:s,'resume',:r)",
            j=uid(),
            s=a.store,
            r=p["run"],
        )
    return {"id": i, "status": status}


async def applications(a):
    return await rows(
        a.db,
        """select b.*,p.snapshot,p.expires,p.owner from applications b join previews p using(id)
    where p.store=:s and (p.owner=:u or :m) order by p.expires desc""",
        s=a.store,
        u=a.user,
        m=a.role == "manager",
    )
