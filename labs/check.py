import asyncio
import sys

from . import solution, start

m = solution if "--answer" in sys.argv else start


def tool():
    t = m.register("A")
    assert t.name == "available" and "store" not in t.args
    assert asyncio.run(t.ainvoke({"sku": "TS-BLK-M"})) == 6


def race():
    stock = [2, 1]
    assert m.reserve(stock, 1, 1)
    assert not m.reserve(stock, 1, 1)
    assert not m.reserve(stock, 2, 2)
    assert stock == [1, 2]


def stream():
    assert m.resume([{"id": 6}, {"id": 3}, {"id": 4}], 3) == [{"id": 4}, {"id": 6}]


def version():
    assert m.filters("B", ["two"]) == {
        "must": [
            {"key": "store", "match": {"value": "B"}},
            {"key": "doc", "match": {"any": ["two"]}},
        ]
    }


def approval():
    assert m.recover("approved", False) == "alert"
    assert m.recover("pending", False) == "wait"
    assert m.recover("approved", True) == "resume"
    assert m.recover("rejected", False) == "resume"


def benchmark():
    assert m.accepted(1, 1, 0, 0)
    for inputs in [(1, 1, 1, 0), (2, 2, 0, 1), (0, 0, 0, 0), (1, 2, 0, 0)]:
        assert not m.accepted(*inputs)


if __name__ == "__main__":
    cases = [tool, race, stream, version, approval, benchmark]
    for i, f in enumerate(cases, 1):
        if sys.argv[1] in ("all", str(i)):
            f()
            print(i, f.__name__, "PASS")
