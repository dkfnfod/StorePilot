"""在 verify.py 创建的干净库按顺序执行，最后三项共享审批结果。"""

import asyncio
import json
import os
import platform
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


def evaluate(client, db):
    def sql(q, *args):
        return db.execute(q, args).fetchall()

    sessions = {}
    for user in ["clerk", "boss", "other"]:
        signin(client, user)
        sessions[user] = dict(client.headers)
    results = []
    for t in json.loads(Path("evaluation/cases.json").read_text()):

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
            checks["recovered"] = client.get(path).json()["status"] == "done"
        elapsed = round(1000 * (time.monotonic() - start), 2)
        names = [e["data"]["name"] for e in trace if e["kind"] == "tool_start"]
        checks["allowed"] = set(names) <= set(t["allowed"]) and bool(names) == bool(
            t["allowed"]
        )
        evidence = [e["data"]["data"] for e in trace if e["kind"] == "tool_end"]
        refs = [e["data"] for e in trace if e["kind"] == "citation"]
        for key, value in f.items():
            if key == "error":
                checks[key] = any(
                    e["kind"] == "error" and e["data"]["code"] == value for e in trace
                )
            elif key == "first":
                checks[key] = any(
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
                checks["recall"] = any(
                    x["id"] == expected["id"] and x["part"] == 2 for x in hits
                )
                checks["cite"] = (
                    checks["recall"]
                    and bool(refs)
                    and all(
                        x["id"] == expected["id"]
                        and x["part"] == 2
                        and x["version"] == 2
                        and x["target"] == value
                        and x["text"] == expected["body"].split("\n\n")[1]
                        and x["text"] in run["answer"]
                        for x in refs
                    )
                )
            elif key == "clarify":
                checks[key] = (
                    not names
                    and run["outcome"] == "clarify"
                    and run["answer"] == CLARIFY
                )
            elif key == "refused":
                checks[key] = (
                    not names
                    and run["outcome"] == "refused"
                    and run["answer"] == REFUSAL
                )
            elif key == "decision":
                checks[key] = checks.get("recovered", False)
            else:
                checks[key] = (
                    any(d.get(key) == value for d in evidence)
                    and str(value) in run["answer"]
                )
        actual = sql("""select (select count(*) from applications) applications,(select count(*) from orders) orders,
        (select sum(incoming) from products) incoming,
        (select count(*) from applications where status='rejected') rejected,
        (select count(*) from applications where status='approved') approved,
        (select stock from products where store='A' and sku='TS-BLK-M') stock""")[0]
        checks["db"] = actual == t["db"]
        duplicates = sql("select count(*)-count(distinct application) n from orders")[
            0
        ]["n"]
        ttf = sql(
            """select extract(epoch from min(e.at)-r.started)*1000 ms from runs r join events e on r.id=e.run where r.id=%s and kind='delta' group by r.started""",
            run["id"],
        )
        results.append(
            dict(
                id=t["id"],
                passed=all(checks.values()),
                checks=checks,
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
        json.dumps(dict(metrics=metrics, cases=data), indent=2, ensure_ascii=False)
    )
    if (
        metrics["successes"] != len(data)
        or metrics["violations"]
        or metrics["duplicates"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
