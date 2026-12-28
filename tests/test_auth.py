from .conftest import signin


def test_auth(client):
    c = client
    assert c.get("me").status_code == 401
    signin(c)
    assert c.get("inventory?sku=TS-BLK-M").json()[0]["stock"] == 6
    cid = c.post("conversations").json()["conversation_id"]
    assert c.get("conversations/" + cid).status_code == 200
    assert c.post("products", json=dict(sku="X", name="X", stock=1)).status_code == 403
    assert c.post("sales", json={"X": 0}).status_code == 422
    signin(c, "other")
    assert c.get("inventory?sku=TS-BLK-M").json()[0]["stock"] == 41
    assert c.get("conversations/" + cid).status_code == 404
    c.headers["X-Store"] = "A"
    assert c.get("inventory").status_code == 404
