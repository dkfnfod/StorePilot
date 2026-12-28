from typing import Protocol

from fastapi import FastAPI, Query

app = FastAPI()
stock = {"TS-BLK-M": 6}


class Model(Protocol):
    def choose(self, question: str) -> str: ...


def offline(question: str) -> str:
    return "inventory" if "库存" in question else "clarify"


@app.get("/ask")
def ask(q: str = Query(min_length=1)):
    tool = offline(q)
    return {"tool": tool, "result": stock if tool == "inventory" else "请问库存吗？"}
