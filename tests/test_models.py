"""本地协议服务器只接受测试数据，不使用供应商凭据。"""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import AsyncMock, Mock

import pytest

from app import agent, knowledge
from app.db import Problem

from .conftest import signin
from .test_stream import ask, events


@pytest.fixture
def provider(monkeypatch):
    sent = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sent.append(req)
            self.send_response(200)
            streaming = req.get("stream")
            self.send_header(
                "Content-Type", "text/event-stream" if streaming else "application/json"
            )
            self.end_headers()
            usage = {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}
            if self.path.endswith("/embeddings"):
                self.wfile.write(
                    json.dumps(
                        dict(
                            data=[
                                dict(index=0, embedding=[0.5, 0.25], object="embedding")
                            ],
                            model="local",
                            object="list",
                            usage=usage,
                        )
                    ).encode()
                )
                return
            msg = req["messages"][-1]
            common = dict(id="test", model="local", created=1)
            if streaming:
                for text in (msg["content"][:2], msg["content"][2:]):
                    data = dict(
                        **common,
                        object="chat.completion.chunk",
                        choices=[
                            dict(index=0, delta={"content": text}, finish_reason=None)
                        ],
                    )
                    self.wfile.write(("data: " + json.dumps(data) + "\n\n").encode())
                    self.wfile.flush()
                data = dict(
                    **common, object="chat.completion.chunk", usage=usage, choices=[]
                )
                self.wfile.write(
                    ("data: " + json.dumps(data) + "\n\ndata: [DONE]\n\n").encode()
                )
                return
            reply = dict(role="assistant", content="")
            if msg["role"] != "tool":
                reply["tool_calls"] = [
                    dict(
                        type="function",
                        id="stock",
                        function={
                            "name": "inventory",
                            "arguments": json.dumps({"sku": "TS-BLK-M"}),
                        },
                    )
                ]
            result = dict(
                **common,
                object="chat.completion",
                choices=[
                    dict(
                        index=0,
                        message=reply,
                        finish_reason="tool_calls" if "tool_calls" in reply else "stop",
                    )
                ],
                usage=usage,
            )
            self.wfile.write(json.dumps(result).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    for kind in ("CHAT", "EMBED"):
        monkeypatch.setenv(
            kind + "_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1"
        )
        monkeypatch.setenv(kind + "_MODEL", "local")
        monkeypatch.setenv(kind + "_API_KEY", "local-test")
    monkeypatch.setattr(agent, "MODE", "real")
    try:
        yield sent
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_protocol(client, provider, monkeypatch):
    signin(client)
    cid = client.post("conversations").json()["conversation_id"]
    path = ask(client, cid, "黑色 M 库存")
    r = client.get(path).json()
    trace = events(client, path)
    assert r["status"] == "done", trace
    deltas = [e["data"] for e in trace if e["kind"] == "delta"]
    assert len(deltas) == 2 and all(d["source"] == "model" for d in deltas)
    assert "".join(d["text"] for d in deltas) == r["answer"]
    assert r["metrics"]["input_tokens"] == 21 and r["metrics"]["output_tokens"] == 9
    assert r["metrics"]["models"][-1]["first_token_ms"] is not None
    assert provider[1]["messages"][-1]["tool_call_id"] == "stock"
    monkeypatch.setattr(knowledge, "MODE", "real")
    assert asyncio.run(knowledge.vector("备货")) == [0.5, 0.25]


async def test_forged_stream():
    from langchain_core.messages import AIMessageChunk

    from app.model import stream_answer

    model = Mock(model_name="local")
    emit = AsyncMock()

    async def chunks(*args):
        yield AIMessageChunk(content="库存")
        assert emit.await_count == 1  # 消费下一片前已对外发送
        yield AIMessageChunk(content="已采购 100 件")

    model.astream = chunks
    await stream_answer(model, "库存 6 件", emit)
    assert (
        "".join(c.args[1]["text"] for c in emit.await_args_list if c.args[0] == "delta")
        == "库存 6 件"
    )


def test_model_failure_resume(client, monkeypatch):
    fake = Mock()
    fake.bind_tools.return_value.ainvoke = AsyncMock(
        side_effect=TimeoutError("不可泄露的错误详情")
    )
    monkeypatch.setattr(agent, "ChatOpenAI", Mock(return_value=fake))
    monkeypatch.setattr(agent, "MODE", "real")
    monkeypatch.setenv("CHAT_MODEL", "local")
    monkeypatch.setenv("CHAT_API_KEY", "local-test")
    signin(client)
    cid = client.post("conversations").json()["conversation_id"]
    path = ask(client, cid, "黑色 M 库存")
    trace = events(client, path)
    assert trace[-1]["kind"] == "failed" and "不可泄露" not in str(trace)
    assert client.get(path).json()["metrics"]["models"][0]["error"] == "TimeoutError"
    fake.bind_tools.return_value.ainvoke = AsyncMock(
        return_value=agent.AIMessage(content="")
    )
    new = client.post(path + "/resume").json()["run_id"]
    assert client.get("runs/" + new).json()["outcome"] == "clarify"


async def test_retry():
    loop = agent.Loop("A")
    read = AsyncMock(side_effect=[ConnectionError(), TimeoutError(), {"stock": 6}])
    loop.tools["inventory"] = Mock(ainvoke=read)
    assert await loop.invoke("inventory", {}) == ({"stock": 6}, 3)
    write = AsyncMock(side_effect=TimeoutError())
    loop.tools["suggest"] = Mock(ainvoke=write)
    with pytest.raises(TimeoutError):
        await loop.invoke("suggest", {})
    assert write.await_count == 1


def test_context(client):
    signin(client)
    cid = client.post("conversations").json()["conversation_id"]
    ask(client, cid, "缺货排行")
    assert "TS-BLK-L" in client.get(ask(client, cid, "第二名库存")).json()["answer"]
    client.post("sales", json={"TS-BLK-M": 1})
    assert "可用 5 件" in client.get(ask(client, cid, "上一款呢")).json()["answer"]
    second = client.post("conversations").json()["conversation_id"]
    assert client.get(ask(client, second, "上一款呢")).json()["outcome"] == "clarify"


async def test_config(monkeypatch):
    monkeypatch.setattr(agent, "MODE", "real")
    monkeypatch.delenv("CHAT_MODEL", raising=False)
    with pytest.raises(Problem) as err:
        await agent.Loop("A").choose(agent.initial("库存"))
    assert err.value.code == "config"


async def test_tool_exhausted():
    emit = AsyncMock()
    loop = agent.Loop("A", emit=emit)
    failing = Mock(
        args={"sku": str}, ainvoke=AsyncMock(side_effect=ConnectionError("私有详情"))
    )
    loop.tools["inventory"] = failing
    state = agent.initial("黑色 M 库存")
    state.update(await loop.choose(state))
    with pytest.raises(ConnectionError):
        await loop.execute(state)
    assert failing.ainvoke.await_count == 3
    kind, data = emit.await_args.args
    assert (
        kind == "tool_error" and data["code"] == "ConnectionError" and data["ms"] >= 0
    )
    assert "私有详情" not in str(data)


async def test_stream_break():
    from langchain_core.messages import AIMessageChunk

    from app.model import stream_answer

    async def chunks(*args):
        yield AIMessageChunk(content="库存")
        raise TimeoutError("上游中断")

    emit = AsyncMock()
    model = Mock(model_name="local")
    model.astream = chunks
    with pytest.raises(TimeoutError):
        await stream_answer(model, "库存 6 件", emit)
    assert emit.await_args.args[1]["error"] == "TimeoutError"
    assert sum(c.args[0] == "delta" for c in emit.await_args_list) == 1
