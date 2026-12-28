# 实验室

启动演示后，只改 start.py。用 uv run python -m labs.check 1 先看到 NotImplementedError，再写到 PASS。编号 1–6 可独立运行。验收全部用 uv run python -m labs.check all。参考实现单独放在 [solution.py](solution.py)，用 uv run python -m labs.check all --answer 对照。

|编号|入口|验收与延伸|
|---|---|---|
|1|register|加 available 工具，仅暴露 sku；切 B 店预期 41|
|2|reserve|第二位买家使用旧版本应失败；再跟 tests/test_stock.py 对比真正行锁|
|3|resume|从乱序输入排出断线后新事件，不要重复边界|
|4|filters|组合门店和有效文档两个过滤器；对照 app/knowledge.py|
|5|recover|订单和批准不一致时报警，不能补写；对照 app/worker.py|
|6|accepted|即使全答对，重复下单也必须失败；对照 evaluation/run.py|

综合题：供应商最小起订量。新增迁移、规则、工具参数、审批快照和评测，让 22 件提升为 30 件并解释。无需补货时不能起订。完成后再读 [参考解答](moq.md)。
