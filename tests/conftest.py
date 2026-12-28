import os

os.environ["DEMO"] = "1"
import pytest
from fastapi.testclient import TestClient
from app.api import app


@pytest.fixture
def client():
    with TestClient(app, base_url="http://testserver/api/v1/") as c:
        yield c


def signin(c, name="clerk"):
    token = c.post("auth", json=dict(login=name, password="pilot-demo")).json()["token"]
    c.headers.update(
        {"Authorization": "Bearer " + token, "X-Store": "B" if name == "other" else "A"}
    )
