import asyncio

from app.agent import Loop, initial


async def native(q):
    loop = Loop("A")
    state = initial(q)
    while True:
        state.update(await loop.choose(state))
        if state["status"] == "done":
            return state
        state.update(await loop.execute(state))


if __name__ == "__main__":
    print(asyncio.run(native("黑色 M 码为什么排第一？"))["answer"])
