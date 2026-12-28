"""只改此文件，每个函数独立。"""


def register(store):
    """返回名为 available 的 LangChain 工具，门店由闭包绑定。"""
    raise NotImplementedError


def reserve(stock, expected, quantity):
    """模拟一次带版本号的比较交换，stock 为 [余额,版本]。"""
    raise NotImplementedError


def resume(events, last):
    """返回 id 大于 last 的有序事件。"""
    raise NotImplementedError


def filters(store, active):
    """生成 Qdrant 的 must 两个条件。"""
    raise NotImplementedError


def recover(status, has_order):
    """返回 wait、alert、resume 之一，禁止创建采购单。"""
    raise NotImplementedError


def accepted(passed, total, violations, duplicates):
    """空集不可过关。"""
    raise NotImplementedError
