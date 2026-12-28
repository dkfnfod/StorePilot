import pytest

from app.agent import Loop, initial, run, setup
from app.auth import uid
from examples.native import native


async def test_graph():
    await setup()
    loop = Loop("A")
    thread = uid()
    assert "明确" in (await run(loop, thread, initial("黑色库存")))["answer"]
    top = await run(loop, thread, initial("哪些撑不过三天"))
    assert top["sku"] == "TS-BLK-M"
    q = "黑色 M 码为什么排第一？"
    for result in [
        await native(q),
        await run(loop, thread, initial("为什么", top["sku"])),
    ]:
        assert [x["name"] for x in result["results"]] == ["sales", "inventory"]
        assert "1.5" in result["answer"]
        assert result["messages"][-1].tool_call_id == result["results"][-1]["id"]
    with pytest.raises(TimeoutError):
        await run(loop, thread, initial(q), 0)
