from fastapi.testclient import TestClient

from examples.first import app


def test_first():
    c = TestClient(app)
    assert c.get("/ask?q=库存").json() == {
        "tool": "inventory",
        "result": {"TS-BLK-M": 6},
    }
    assert c.get("/ask?q=").status_code == 422
