S01 · 首个查询 · 通过，examples/first.py 实测 200 和 422，内存只读 · 复验 `uv run pytest tests/test_first.py`

S02 · 库存与事务 · app/catalog.py，3 项通过，重启后仍有两轮销售记录 · 复验 `uv run pytest tests/test_stock.py`

