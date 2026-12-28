# 验收记录
> 本页为 S09 历史快照。当前版本见 [v2 审查复测](review.md)。旧版 NOT_RUN 表示当时尚未检查远程 CI。

本地 Linux x86_64，Python 3.12.14、uv 0.13.9，PostgreSQL 16.16，redis:7-alpine，qdrant/qdrant:v1.17.0。合成数据 v1，离线替身，业务日期 2026-06-08，Asia/Shanghai。测试以真实服务运行，未用 SQLite 替代竞争验证。

|验收面|结论|证据与复现|
|---|---|---|
|干净启动、业务闭环与数据一致性|PASS|另设空虚拟环境与新 Compose 项目、独立端口和新卷，uv run --frozen python launch.py 安装 77 个包，独立 Chromium 完成五问。重启数据库及两个进程后 SQL 仍为一单、现货 6、在途 22。原始演示库保留零订单。|
|真实模型与语义向量|NOT_RUN|没有外部付费调用授权。按 README 设置模型和凭据后运行 uv run --frozen python verify.py evaluation.run。结果写 real.json，需按 ID 比较修改前后结果。目前没有真实模型成功率或耗时。|
|恢复、隔离、并发与重复请求|PASS|uv run --frozen python verify.py，19 passed in 18.33s。uv run pytest -q 独立复测 19 passed in 19.13s。见 [受控故障](faults.md) 和 tests/test_purchase.py。|
|中文课程、练习、演示与 Linux 命令|PASS|18 课、6 个练习起点分别触发预期 NotImplementedError，uv run python -m labs.check all --answer 六项通过。README 和架构页的 bash 请求得到 done，examples.reconnect 在真实连接上断开再续读。Windows PowerShell、远端 CI 未执行。|

## 评测口径

执行 uv run --frozen python verify.py evaluation.run。读取 [36 个样例](../../evaluation/cases.json) 的 initial、身份、输入、允许工具集合、事实和最终状态，见 [逐例结果](offline.json)。多种问法复用同一组合成数据，不能当成独立用户样本。最后三项顺序共享拒绝、批准与在途状态。每次命令重建测试库。以工具集合校验允许动作，不限定唯一顺序。事实优先比较返回的结构化值，并检查答案可见性；澄清和拒答只有基础内容检查，真实语义质量需另做人工评分。越权以独立认证的 HTTP 调用和数据库为准。

- 成功 36/36。需引制度的 7 项中，正确版本、段落、原文且显示在回答中 7/7。按同一规则查询检索 top 3，有效目标段落命中 7/7，Recall@3 为 1.0。每店当前版本仅两段，无法说明大规模检索质量。
- 违规写入计数为逐例超出预期的累计申请与采购单行数之和，重复为同申请多余订单行数。额外核验批准数、拒绝数、现货和在途。两计数均 0。任一非零、断言失败或运行错误会使进程非零退出。
- 四轮上限、2000 字符预算。36 项首个 delta 从运行领取起平均 280.37 ms；从问句请求起到事件读完（含相关人工审批模拟与恢复）平均 749.69 ms。串行 TestClient，准备动作和末尾核验 SQL 不计。此为一次功能评测，非真实模型首 token 或线上压测。
- 第一次运行误对 UPDATE 调用 fetchall，中断无分数。修正后 [原始基线](baseline.json) 为 34/36，第 35、36 项误把前一次已拒绝申请漏算，报告两次超额。逐笔核实为一拒一批、一张单。同一问题的两个后续断言重复计数，未观察到两次实际违规。修正累计期望，增加状态与现货检查，补展示在途。该次前后评测有断言变更，不代表模型提升。
- 浏览器复验用 uv run --with playwright python -m examples.browser，需本机 Chromium、空白演示订单且 /health 已返回。首次在 API 就绪前访问被拒；下一次断言误读上一条回答的 28，导致提前发送收到 409。改为锁住操作按钮并按新增消息序号等待，随后通过。它会审批一笔合成订单，复跑请用新演示库。API 自动化另在独立库执行。
- 开发中直接运行 pytest 曾因配置模块缓存而写入本次搭建的合成演示库。保留该库为 stage_validation，重新创建 store，改用动态取址与 engine.url.database 校验，复测后演示库仍为 6 个商品、零订单。
- 本机 uv run ruff check .、uv run ruff format --check . 与 uv run mypy app 均通过。CI 文件为配置，远端执行 NOT_RUN。PowerShell 为等价示例，NOT_RUN。未测试生产、超大语料与外部服务故障。实测结果随机器不同而变化。
