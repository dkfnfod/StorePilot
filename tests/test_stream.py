import json

from .conftest import signin


def ask(c, cid, q):
    x = c.post(f"conversations/{cid}/messages", json={"text": q})
    assert x.status_code == 200, x.text
    return "runs/" + x.json()["run_id"]


def events(c, path, last=0):
    res = c.get(path + "/events", headers={"Last-Event-ID": str(last)})
    assert res.headers["content-type"].startswith("text/event-stream")
    return [
        json.loads(line[6:])
        for line in res.text.splitlines()
        if line.startswith("data: ")
    ]


def test_stream(client):
    c = client
    signin(c)
    cid = c.post("conversations").json()["conversation_id"]
    path = ask(c, cid, "哪些商品撑不过三天")
    data = events(c, path)
    assert data[-1]["kind"] == "done", data
    assert events(c, path, data[1]["id"]) == data[2:]
    assert "1.5" in c.get(ask(c, cid, "为什么")).json()["answer"]
    signin(c, "other")
    assert c.get(path + "/events").status_code == 404
