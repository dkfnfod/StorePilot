"""连接本地真实 HTTP 服务，收到首事件就主动断线。"""

import json

import httpx

with httpx.Client(base_url="http://127.0.0.1:9011/api/v1/", timeout=40) as c:
    token = c.post("auth", json={"login": "clerk", "password": "pilot-demo"}).json()[
        "token"
    ]
    c.headers.update({"X-Store": "A", "Authorization": "Bearer " + token})
    cid = c.post("conversations").json()["conversation_id"]
    rid = c.post(f"conversations/{cid}/messages", json={"text": "黑色 M 库存"}).json()[
        "run_id"
    ]
    path = f"runs/{rid}/events"
    with c.stream("GET", path) as response:
        first = next(response.iter_lines()).split(": ")[1]
    follow = c.get(path, headers={"Last-Event-ID": first})
    data = [
        json.loads(x[6:]) for x in follow.text.splitlines() if x.startswith("data: ")
    ]
    assert int(first) < data[0]["id"] and data[-1]["kind"] == "done", data
    print(first, [x["kind"] for x in data])
