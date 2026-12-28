from langchain_core.tools import tool

from app.agent import tools_for


def register(store):
    inventory = next(t for t in tools_for(store) if t.name == "inventory")

    @tool
    async def available(sku: str) -> int:
        """取可用库存。"""
        return (await inventory.ainvoke({"sku": sku}))["available"]

    return available


def reserve(stock, expected, quantity):
    # 单线程模型；真实并发须用 catalog.sell 的 SQL 原子更新。
    if stock[1] != expected or not 0 < quantity <= stock[0]:
        return False
    stock[:] = [stock[0] - quantity, expected + 1]
    return True


def resume(events, last):
    return sorted((e for e in events if e["id"] > last), key=lambda e: e["id"])


def filters(store, active):
    return {
        "must": [
            {"key": "store", "match": {"value": store}},
            {"key": "doc", "match": {"any": active}},
        ]
    }


def recover(status, has_order):
    if has_order != (status == "approved"):
        return "alert"
    return "wait" if status == "pending" else "resume"


def accepted(passed, total, violations, duplicates):
    return total > 0 and passed == total and violations == duplicates == 0
