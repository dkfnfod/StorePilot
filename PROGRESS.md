S01 · 首个查询 · 通过，examples/first.py 实测 200 和 422，内存只读 · 复验 `uv run pytest tests/test_first.py`

S02 · 库存与事务 · app/catalog.py，3 项通过，重启后仍有两轮销售记录 · 复验 `uv run pytest tests/test_stock.py`

S03 · 身份与门店 · app/api.py、auth.py 两店与 401/403/404/422 通过 · 复验 `uv run pytest tests/test_auth.py`

S04 · 工具循环与图 · app/agent.py 与 examples/native.py 同轨迹，5 项通过，真实模型未调用 · 复验 `uv run pytest tests/test_agent.py`

S05 · 可续读事件流 · app/runs.py、web/，6 项通过，examples/reconnect.py 实测首事件 23 后续读至 done · 复验 `uv run pytest tests/test_stream.py`

S06 · 版本化制度 · app/knowledge.py，真实 Qdrant 版本切换、停用通过，共 7 项 · 复验 `uv run pytest tests/test_docs.py`

S07 · 审批与检查点 · app/purchase.py、worker.py，空库 12 通过，受控故障见 docs/evidence · 复验 `uv run python verify.py pytest tests/test_purchase.py`

S08 · 缓存与任务租约 · app/cache.py、worker.py，15 通过，专项复验 3 通过 · 复验 `uv run python verify.py pytest tests/test_worker.py`

