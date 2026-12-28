# StorePilot 阶段记录

续接先执行 git status -sb 与 git log --oneline --decorate -9，核对当前工作树及标签。S01–S09 是本地 work 分支上的阶段版本。以下复验命令在最终版本根目录运行，先用 uv run --frozen python launch.py --init 准备基础服务。

S01 · 首个查询 · 通过，examples/first.py 实测 200 和 422，内存只读 · 复验 `uv run pytest tests/test_first.py`

S02 · 库存与事务 · app/catalog.py，3 项通过，重启后仍有两轮销售记录 · 复验 `uv run pytest tests/test_stock.py`

S03 · 身份与门店 · app/api.py、auth.py 两店与 401/403/404/422 通过 · 复验 `uv run pytest tests/test_auth.py`

S04 · 工具循环与图 · app/agent.py 与 examples/native.py 同轨迹，5 项通过，真实模型未调用 · 复验 `uv run pytest tests/test_agent.py`

S05 · 可续读事件流 · app/runs.py、web/，6 项通过，examples/reconnect.py 实测首事件 23 后续读至 done · 复验 `uv run pytest tests/test_stream.py`

S06 · 版本化制度 · app/knowledge.py，真实 Qdrant 版本切换、停用通过，共 7 项 · 复验 `uv run pytest tests/test_docs.py`

S07 · 审批与检查点 · app/purchase.py、worker.py，空库 12 通过，受控故障见 docs/evidence · 复验 `uv run python verify.py pytest tests/test_purchase.py`

S08 · 缓存与任务租约 · app/cache.py、worker.py，15 通过，专项复验 3 通过 · 复验 `uv run python verify.py pytest tests/test_worker.py`

S09 · 交付 · evaluation/、labs/、docs/、launch.py、.github/workflows/check.yml · 本地 19 项测试、36 项离线评测、浏览器和静态检查通过。详见 [实测报告](docs/evidence/README.md)。下一步复验 `uv run --frozen python verify.py`。

仅真实模型评测待另行授权与配置。远端 CI、Windows 实机未运行。未推送、未部署。学习从 [这里](docs/START-HERE.md) 开始。

## 审查后续 · feature/review-agent-v2

1. 已复现并修复四项 P1 与四项 P2，见 [审查复测](docs/evidence/review.md) 和 migrations/versions/v9.py。
2. 增加受控模型增量、四轮上下文、工具与用量事件、真实召回记录及三维评分。复验 uv run --frozen python verify.py 和 uv run --frozen python verify.py evaluation.run。
3. 更新 18 课、架构图、面试复盘、Windows 和模型指南。从 [学习入口](docs/START-HERE.md) 开始。真实供应商测试待明确授权，Windows 待实机验证。保留原版标签，不合并主线。
