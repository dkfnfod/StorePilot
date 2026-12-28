"""原文由 PostgreSQL 保管，向量库只保存段落定位信息。"""

import hashlib
import os
import re
import uuid

import httpx
from langchain_openai import OpenAIEmbeddings

from .auth import uid
from .db import Problem, Session, one, require, rows

MODE = os.getenv("MODEL_MODE", "offline")
BASE = os.getenv("QDRANT_URL", "http://localhost:56333") + "/collections/pilot_" + MODE


def chunks(body):
    return [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]


async def vector(text):
    if MODE == "offline":
        v = [0] * 256
        for char in text:
            v[hashlib.sha256(char.encode()).digest()[0]] += 1
        return v
    require(
        MODE == "real" and os.getenv("OPENAI_API_KEY") and os.getenv("EMBED_MODEL"),
        503,
        "config",
        "语义模型未配置",
    )
    return await OpenAIEmbeddings(
        model=os.environ["EMBED_MODEL"],
        base_url=os.getenv("OPENAI_BASE_URL"),
        check_embedding_ctx_length=False,
    ).aembed_query(text)


async def index(doc):
    points = []
    for i, p in enumerate(chunks(doc["body"]), 1):
        points.append(
            dict(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, doc["id"] + ":" + str(i))),
                vector=await vector(p),
                payload=dict(store=doc["store"], doc=doc["id"], part=i),
            )
        )
    async with httpx.AsyncClient(timeout=10) as client:
        if (await client.get(BASE)).status_code == 404:
            res = await client.put(
                BASE,
                json={
                    "vectors": {"size": len(points[0]["vector"]), "distance": "Cosine"}
                },
            )
            if res.status_code != 409:
                res.raise_for_status()
        (
            await client.put(BASE + "/points?wait=true", json={"points": points})
        ).raise_for_status()


async def add(db, store, name, version, body):
    require(chunks(body), 422, "empty", "制度为空")
    matches = re.findall(r"目标库存[：: ]*(\d+)天", body)
    target = (
        int(matches[0]) if len(matches) == 1 and 1 <= int(matches[0]) <= 90 else None
    )
    doc = await one(
        db,
        "insert into docs(id,store,name,version,body,target) values(:i,:s,:n,:v,:b,:t) returning *",
        i=uid(),
        s=store,
        n=name,
        v=version,
        b=body,
        t=target,
    )
    await index(doc)
    return doc


async def guard(db, s):
    await rows(db, "select pg_advisory_xact_lock(hashtextextended(:s,1))", s=s)


async def activate(db, s, i, active):
    await guard(db, s)
    doc = await one(db, "select * from docs where store=:s and id=:i", s=s, i=i)
    require(doc)
    if active:
        await rows(
            db,
            "update docs set active=false,rev=rev+1 where store=:s and name=:n and active",
            s=s,
            n=doc["name"],
        )
    return await one(
        db, "update docs set active=:a,rev=rev+1 where id=:i returning *", a=active, i=i
    )


async def search(db, s, q, k=3):
    docs = {
        d["id"]: d
        for d in await rows(db, "select * from docs where store=:s and active", s=s)
    }
    if not docs:
        return []
    filters = [
        dict(key="store", match={"value": s}),
        dict(key="doc", match={"any": list(docs)}),
    ]
    async with httpx.AsyncClient() as client:
        r = await client.post(
            BASE + "/points/query",
            json={
                "query": await vector(q),
                "filter": {"must": filters},
                "limit": k,
                "with_payload": True,
            },
        )
        r.raise_for_status()
    result = []
    for point in r.json()["result"]["points"]:
        hit = point["payload"]
        d = docs[hit["doc"]]
        i = hit["part"]
        result.append(
            dict(
                id=d["id"],
                name=d["name"],
                version=d["version"],
                rev=d["rev"],
                part=i,
                text=chunks(d["body"])[i - 1],
                target=d["target"],
            )
        )
    return result


async def rule(db, s, query="", emit=None):
    docs = await rows(
        db,
        "select * from docs where store=:s and active and (name like '%补货%' or body like '%目标库存%')",
        s=s,
    )
    require(
        len(docs) == 1 and docs[0]["target"], 409, "evidence", "缺少唯一有效的补货制度"
    )
    # 召回时保留用户原始问法，附加领域同义词。记录当次候选，评分时不另发请求。
    hits = await search(db, s, query + " 目标库存 天 扣除可用及有效在途")
    if emit:
        await emit("retrieval", {"hits": hits})
    for ref in hits:
        if ref["id"] == docs[0]["id"] and re.search(
            r"目标库存[：: ]*\d+天", ref["text"]
        ):
            return ref
    raise Problem(409, "evidence", "没有可核对的条款")


async def seed_docs():
    async with Session.begin() as db:
        for s, t in [("A", 7), ("B", 10)]:
            old = await rows(db, "select * from docs where store=:s", s=s)
            if not any(d["name"] == "门店手册" for d in old):
                manual = await add(
                    db,
                    s,
                    "门店手册",
                    1,
                    "\n\n".join(
                        [
                            "盘点日需核实可用库存和在途数量。",
                            "安全库存预警每天检查。",
                            "退货完成后恢复可用数量。",
                            "每七天复查一次陈列目标。",
                            "在途超时需联系仓管。",
                            "库存调拨由店长登记。",
                            "销售目标按月统计。",
                            "采购制度要求核对货号和尺码。",
                            "物流政策只适用于发货。",
                        ]
                    ),
                )
                await activate(db, s, manual["id"], True)
            if old:
                for d in old:
                    await index(d)
                continue
            for v, days in [(1, 5), (2, t)]:
                doc = await add(
                    db,
                    s,
                    "补货制度",
                    v,
                    f"# {s} 店补货制度\n\n目标库存：{days}天。扣除可用及有效在途。",
                )
                await activate(db, s, doc["id"], True)


if __name__ == "__main__":
    import asyncio

    asyncio.run(seed_docs())
