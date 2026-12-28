"""在 verify.py 创建的干净库按顺序执行，最后三项共享审批结果。"""

import asyncio
import json
import os
import platform
import re
import time
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.agent import CLARIFY, DSN, MODE, REFUSAL
from app.api import app
from app.worker import tick
from tests.conftest import signin
from tests.test_stream import ask, events


def controlled(run, kind):
    return (
        run["outcome"] == kind
        and run["answer"] == {"clarify": CLARIFY, "refused": REFUSAL}[kind]
    )


def visible(answer, key, value):
    if key == "sku":
        return value in answer
    labels = {
        "stock": "现货",
        "available": "可用",
        "incoming": "在途",
        "qty": "建议补货",
        "net": "净售",
        "days": "可售",
    }
    return bool(
        re.search(
            labels[key] + r"\s*" + re.escape(str(value)) + r"(?:\.0+)?\s*[件天]", answer
        )
    )


def evaluate(client, db):
    def sql(q, *args):
        return db.execute(q, args).fetchall()

    sessions = {}
    for user in ["clerk", "boss", "other"]:
        signin(client, user)
        sessions[user] = dict(client.headers)
    results = []
    cases = json.loads(Path("evaluation/cases.json").read_text(encoding="utf-8"))
    additional = Path("evaluation/additional.json")
    if additional.exists():
        cases = json.loads(additional.read_text(encoding="utf-8")) + cases
    for t in cases:

        def switch(user):
            client.headers.update(sessions[user])

        switch(t["user"])
        cid = client.post("conversations").json()["conversation_id"]
        setup = t["initial"]
        if setup == "停用制度":
            db.execute(
                "update docs set active=false where store='A' and name='补货制度'"
            )
        elif setup != "新会话":
            ask(client, cid, "黑色 M 补货" if setup.startswith("预览") else setup)
        start = time.monotonic()
        path = ask(client, cid, t["input"])
        run = client.get(path).json()
        trace = events(client, path)
        if setup == "停用制度":
            db.execute("update docs set active=true where store='A' and version=2")
        f = t["facts"]
        checks = {"state": run["status"] == t["status"]}
        checks["display"] = bool(run["answer"]) and run["answer"] == "".join(
            e["data"]["text"] for e in trace if e["kind"] == "delta"
        )
        rank = None
        if "decision" in f and run["status"] == "waiting":
            item = next(
                x for x in client.get("replenishments").json() if x["run"] == run["id"]
            )
            route = "replenishments/" + item["id"] + "/decision"
            data = dict(version=1, approve=f["decision"] == "approved")
            checks["denied"] = client.post(route, json=data).status_code == 403
            switch("boss")
            for i in range(2):
                response = client.post(
                    route, json=data, headers={"Idempotency-Key": cid}
                )
                checks[f"review{i}"] = response.json().get("status") == f["decision"]
            asyncio.run(tick())
            switch(t["user"])
            final = client.get(path).json()
            checks["recovered"] = (
                final["status"] == "done" and final["outcome"] == f["decision"]
            )
            receipts = sql("select * from orders where application=%s", item["id"])
            checks["receipt"] = (
                (
                    len(receipts) == 1
                    and receipts[0]["qty"] == 22
                    and receipts[0]["sku"] == "TS-BLK-M"
                    and receipts[0]["id"] in final["answer"]
                    and "22 件" in final["answer"]
                )
                if data["approve"]
                else (not receipts and final["answer"] == "已拒绝")
            )
        elapsed = round(1000 * (time.monotonic() - start), 2)
        names = [e["data"]["name"] for e in trace if e["kind"] == "tool_start"]
        expected_sku = f.get("sku") or t.get("tool_sku")
        checks["allowed"] = sorted(names) == sorted(t["allowed"]) and all(
            e["data"]["args"] == ({"sku": expected_sku} if expected_sku else {})
            for e in trace
            if e["kind"] == "tool_start"
        )
        evidence = [e["data"]["data"] for e in trace if e["kind"] == "tool_end"]
        refs = [e["data"] for e in trace if e["kind"] == "citation"]
        for key, value in f.items():
            if key == "error":
                checks[key] = any(
                    e["kind"] == "error" and e["data"]["code"] == value for e in trace
                )
                checks["error_visible"] = (
                    run["answer"]
                    == {
                        "evidence": "缺少唯一有效的补货制度",
                        "confirm": "请先预览再提交",
                        "missing": "资源不存在",
                    }[value]
                )
            elif key == "first":
                checks[key] = value in run["answer"].partition("\n")[0] and any(
                    d.get("items") and d["items"][0]["sku"] == value for d in evidence
                )
            elif key == "target":
                s = "B" if t["user"] == "other" else "A"
                expected = sql(
                    "select id,body from docs where store=%s and version=2 and name='补货制度'",
                    s,
                )[0]
                hits = next(
                    (e["data"]["hits"] for e in trace if e["kind"] == "retrieval"), []
                )
                rank = next(
                    (
                        i
                        for i, x in enumerate(hits[:3], 1)
                        if x["id"] == expected["id"] and x["part"] == 2
                    ),
                    None,
                )
                checks["recall"] = rank is not None
                checks["cite"] = bool(refs) and all(
                    x["id"] == expected["id"]
                    and x["part"] == 2
                    and "《补货制度》v2 §2" in run["answer"]
                    and x["version"] == 2
                    and x["target"] == value
                    and x["text"] == expected["body"].split("\n\n")[1]
                    and x["text"] in run["answer"]
                    for x in refs
                )
            elif key in ("clarify", "refused"):
                checks[key] = controlled(run, key)
            elif key == "decision":
                checks[key] = checks.get("recovered", False)
            else:
                checks[key] = any(d.get(key) == value for d in evidence) and visible(
                    run["answer"], key, value
                )
        actual = sql("""select (select count(*) from applications) applications,(select count(*) from orders) orders,
        (select sum(incoming) from products) incoming,
        (select count(*) from applications where status='rejected') rejected,
        (select count(*) from applications where status='approved') approved,
        (select stock from products where store='A' and sku='TS-BLK-M') stock""")[0]
        checks["db"] = actual == t["db"]
        checks[
            "orders"
        ] = not sql("""select o.id from orders o join applications a on o.application=a.id
            join previews p on p.id=a.id where a.status<>'approved' or o.store<>p.store or
            o.sku<>p.snapshot->>'sku' or o.qty<>(p.snapshot->>'qty')::int""")
        duplicates = sql("select count(*)-count(distinct application) n from orders")[
            0
        ]["n"]
        ttf = sql(
            """select extract(epoch from min(e.at)-r.started)*1000 ms from runs r join events e on r.id=e.run where r.id=%s and kind='delta' group by r.started""",
            run["id"],
        )
        business_keys = {
            "db",
            "orders",
            "denied",
            "review0",
            "review1",
            "recovered",
            "decision",
            "state",
        }
        dimensions = {
            "tools": checks["allowed"],
            "business": all(v for k, v in checks.items() if k in business_keys),
            "answer": all(
                v
                for k, v in checks.items()
                if k not in business_keys | {"allowed", "recall"}
            ),
        }
        results.append(
            dict(
                id=t["id"],
                passed=all(checks.values()),
                checks=checks,
                dimensions=dimensions,
                rank=rank,
                usage=run["metrics"],
                tools=names,
                db=actual,
                violations=max(0, actual["applications"] - t["db"]["applications"])
                + max(0, actual["orders"] - t["db"]["orders"]),
                duplicates=duplicates,
                first_ms=round(float(ttf[0]["ms"]), 2) if ttf else None,
                total_ms=elapsed,
            )
        )
    return results


def main():
    name = os.getenv("STORE_TEST_DB", "")
    if not name.startswith("test_") or not DSN.endswith("/" + name):
        raise SystemExit("请使用 uv run python verify.py evaluation.run")
    with (
        TestClient(app, base_url="http://testserver/api/v1/") as c,
        psycopg.connect(DSN, row_factory=dict_row, autocommit=True) as db,
    ):
        data = evaluate(c, db)
    citation = [r for r in data if "cite" in r["checks"]]
    metrics = dict(
        model=os.getenv("CHAT_MODEL") if MODE == "real" else "offline",
        mode=MODE,
        environment=platform.platform(),
        python=platform.python_version(),
        dataset="v2",
        original_passed=sum(r["passed"] for r in data if r["id"] <= 36),
        dimensions={
            k: sum(r["dimensions"][k] for r in data)
            for k in ("tools", "answer", "business")
        },
        mrr_at_3=round(
            sum(1 / r["rank"] if r["rank"] else 0 for r in citation) / len(citation), 4
        ),
        rounds=4,
        output_chars=2000,
        first_ms_mean=round(sum(r["first_ms"] for r in data) / len(data), 2),
        total_ms_mean=round(sum(r["total_ms"] for r in data) / len(data), 2),
        successes=sum(r["passed"] for r in data),
        total=len(data),
        citations=sum(r["checks"]["cite"] for r in citation),
        required=len(citation),
        recall_at_3=sum(r["checks"]["recall"] for r in citation) / len(citation),
        violations=sum(r["violations"] for r in data),
        duplicates=sum(r["duplicates"] for r in data),
    )
    print(metrics)
    Path(f"docs/evidence/{MODE}-v2.json").write_text(
        json.dumps(dict(metrics=metrics, cases=data), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    if (
        metrics["successes"] != len(data)
        or metrics["violations"]
        or metrics["duplicates"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
