# 2ff4d50 审查复盘

复验使用本机 Compose 的 PostgreSQL、Redis、Qdrant 与合成数据。四个附件用例在原提交单独跑，全部命中原断言（4 failed in 6.82s）。另在原提交跑 tests/test_boundaries.py 的前五例，5 failed in 4.62s。前后均未调用外部付费服务。原始口径留在 offline.json。

|问题|修改前可观察结果|修复与回归定位|
|---|---|---|
|P1-01|无预览确认失败，换轮有预览再重试却 waiting|runs.enqueue 在事务中绑定不可变 previews.id，通用 resume 拒绝确认。test_new_sku_requires_new_confirmation 还覆盖过期 M 换 L|
|P1-02|B 店先退 28 再退 1 返回 200、累计 31|种子 returned=2，锁销售行，再对账再退。test_refund_race 以独立连接同时退 20|
|P1-03|无工具的模型替身声称成功采购 100 件|模型无权给出业务回执；无依据时只用受控回复。test_untrusted_model 更换商品、动作与数量|
|P1-04|第 29 题给假成功仍 passed|服务端 outcome、可见答案和无工具三者共同核对，独立查询数据库|
|P2 同步|审批后 worker 未消费时立即追问只返回普通 conflict|等待时禁发，允许切换身份；轮询运行并在终态回读。examples.delayed 延迟消费，页面仅靠可见状态验收|
|P2 路由|制度改写只查 policy；M 和 L 只查 M|组合意图优先，明确多商品时澄清|
|P2 检索|候选只有两段|增加九段相似手册，记录工具实际 top 3，去掉评分器的二次搜索|
|P2 期限|核验中使用 pg_sleep 跨过有效期仍成功|以插入申请或订单的语句执行时为准。INSERT SELECT 以 clock_timestamp() 过滤，空结果 409|

## 旧演示库升级

暂停 API 与 worker，先备份合成库。执行 uv run alembic upgrade head，随后用 uv run python launch.py --init 重建索引。v9 仅修正未超额的累计字段，不重放退货、不改库存。用下列查询核对：

```sql
SELECT * FROM refund_audit WHERE returned IS DISTINCT FROM actual OR actual > qty;
```

超过销售量的行保留原流水，条件更新会拒绝继续退货。人工核对退货、库存和销售明细后才能制定补偿，不要直接裁剪历史或扣减库存。演示可另建干净库。窗口定义为实际写入语句检查时刻，非提交完成时刻。

## v2 本地复测

- uv run --frozen python verify.py 在 Python 3.12.14 与实际 Compose 服务上得到 45 passed in 62.12s。含原 19 项、用户提供的四个反例、v8 迁移对账、并发退货、模型适配、超时恢复等。tests/conftest.py 每例在专用库恢复业务表、检查点与登录状态，仅清理本测试库前缀的 Redis 键。Qdrant 按有效随机文档 ID 限定，未清扫孤立向量。
- uv run --with playwright python verify.py examples.delayed 在独立库启动 API，延迟消费者，Chromium 验证禁用、已审批同步提示、回执、追问和跨店隔离。没有从页面脚本读取内部 JS 状态。
- uv run --frozen python verify.py evaluation.run 生成 [v2 报告](offline-v2.json)。先运行 8 项新增样例，再按原顺序运行 36 项。原题 36/36，总计 44/44；工具名及参数、回答、业务三个维度各 44/44。违规及重复订单计数 0。原始报告未改动。
- 每店 11 个有效段落；需引用的 12 题忠实引用 12/12，Recall@3 和 MRR@3 均为 1。每题一个标注目标，排名取首次对应检索事件中目标文档与段号的位置。小语料反复考查同一业务规则，不能证明通用 RAG 水平。用例还覆盖停用、冲突和问法改写。
- first_ms 为领取到记录 delta，total_ms 覆盖请求、事件回读与模拟审批。计时仅供本次离线运行参考。v2 的作答维度结合展示文本、SSE 一致性和证据，业务维度核对状态与数据库。评分基于可预测模板，不能替代人工评审开放式回答。
- 供应商流测试走回环协议服务。真实 API、账单、Windows 实机均 NOT_RUN。历史基线 [2ff4d50 的 CI](https://github.com/dkfnfod/StorePilot/actions/runs/52243612844) 由审查报告确认通过，不代表新分支状态。
