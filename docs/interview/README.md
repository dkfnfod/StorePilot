# 用证据讲项目

## 90 秒介绍（学习后用自己的话复述）

StorePilot 是一个面向服装店的中文经营助手。案例从一件黑色 M 码 T 恤开始。店员想知道库存能撑多久、按哪条制度补多少、谁能批准。系统查最近七个完整自然日，扣掉退货后净售 28 件，可用 6 件，可售 1.5 天。A 店制度要求覆盖七天，因此先给出 22 件的预览。模型可以选查询工具，批准权只在店长接口。提交时绑定商品、数量和原文版本，批准前重新核算。数据库把审批、采购单、在途与恢复任务一次提交。即使图暂时没恢复，订单也不会因恢复重建。验证方法包括真实数据库抢最后一件、并发审批、断线续读和 36 个合成样例。离线模型能验证流程，真实模型效果、生产吞吐和线上业务收益仍需另测。

## 五分钟演示

- 0–1 分钟：按 README 启动，展示门店、身份、离线模式。询问哪些货撑不过三天。
- 1–2 分钟：点开工具时间线，对照 6 月 1–7 日净售与可用库存，追问第一名。
- 2–3 分钟：按制度给出预览，展开引用，强调此时没有采购单。明确提交。
- 3–4 分钟：切店长批准，刷新回读订单，回到原店员追问。看到建议归零。
- 4–5 分钟：切 B 店查同款，展示 41 件和独立制度。翻开 tests/test_purchase.py 的重复请求断言，再看 docs/evidence/offline.json。

## 十五分钟深挖

0–3 分钟从 app/api.py message 画到 app/runs.py process；3–6 分钟对照 examples/native.py 和 app/agent.py 的 choose、execute；6–9 分钟读 app/knowledge.py rule 和 app/purchase.py current；9–12 分钟标出 decide 的事务边界与唯一约束；12–15 分钟运行 uv run python verify.py pytest tests/test_purchase.py -v，结合 [受控故障](../evidence/faults.md) 说明何时可重试。实验：将一个批准的版本改成 2，预测 409 并定位保护条件。

## 递进追问

|问题|从哪里验证及取舍|
|---|---|
|1 为什么先做替身？|examples/first.py offline 让协议可预测，不能衡量语言泛化。|
|2 Python 类型标注能拦输入吗？|app/api.py Product 靠 Pydantic 执行校验，标注本身不会拦截。|
|3 会话为什么按请求创建？|app/auth.py session 避免并发共享事务，额外连接有成本。|
|4 为什么销售日不用 UTC 日期？|app/domain.py window 先构造上海零点，避免切错营业日。|
|5 为何不四舍五入日均？|app/domain.py calculate 分数延迟舍入，影响 ceil 边界。|
|6 为什么扣退款流水？|app/catalog.py facts 按完成时间算，累计字段无法分期。|
|7 如何处理无销量？|tests/test_stock.py test_math 不除零，也不把零库存直接当短缺。|
|8 最后一件怎么抢？|app/catalog.py sell 条件更新串行化争用，热点可能等待。|
|9 为什么排序再写？|同一函数按 SKU 锁定，减少逆序锁等待。|
|10 为什么使用随机令牌？|app/auth.py login 可集中撤销，需要查库和清理过期记录。|
|11 为什么跨店是 404？|tests/test_auth.py 降低存在性泄露，排障依赖请求号。|
|12 thread_id 能当权限吗？|app/runs.py owned 必须先校验用户及门店，线程仅做寻址。|
|13 谁负责挑工具？|app/agent.py choose 用模型或替身，execute 限制实际可用集合。|
|14 同轮两个工具如何核对？|tests/test_agent.py 按 ID 回传，串行执行便于审计但耗时相加。|
|15 如何防无限循环？|app/agent.py run 的总超时与 execute 重复上限，可能截断复杂任务。|
|16 文档指令能批准吗？|app/agent.py tools_for 不提供审批工具，app/purchase.py 强制审查身份。|
|17 过滤与召回先后？|app/knowledge.py search 使用预过滤，避免无权内容占用 top-k。|
|18 离线向量短板？|app/knowledge.py vector 字符桶成本低，近义改写可能漏召回。|
|19 同键不同载荷呢？|app/auth.py write 比较规范化载荷，冲突返回 409，响应表需规划保留期。|
|20 为什么预览要版本？|app/purchase.py current 数量相同也可能规则变更，严格失效提高安全性。|
|21 两次批准怎么办？|tests/test_purchase.py test_race 行锁与唯一键，异键二次点击返回冲突。|
|22 为什么等待时不持锁？|app/agent.py interrupt 将等待持久化，审批时必须复算。|
|23 图恢复失败怎么办？|app/worker.py recover 读结果后推进，不再次插单。|
|24 缓存失效遇到并发回填呢？|app/cache.py inventory 旧版本键不可达，代价是每次读版本总和。|
|25 为什么不用普通内存队列？|app/worker.py claim 保留租约和重试，代价是轮询负担。|
|26 SSE 会不会重复写？|app/runs.py stream 仅读事件，断线不会重发消息。|
|27 如何证明评测可靠？|evaluation/run.py 同时查事实、引用和数据库，仍需更多分布与真实模型。|
|28 何时拆分服务？|app/purchase.py decide 依赖本地原子性，独立扩缩容收益超过一致性成本再拆。|

## 贡献与简历模板

按实际完成记录日期、起始标签、本人设计或修改、AI 辅助范围、失败现象、定位依据、修复提交、复验命令、限制。保留可现场复现的证据。

可填句式：“在 StorePilot 教学项目中独立完成〔具体变更〕，通过〔测试名〕复现〔故障条件〕，从〔基线〕改进到〔同口径实测〕，限制为〔环境和样本〕。” 尚未亲自实现的功能应注明为阅读、复验或 AI 辅助生成。不得将模拟故障写成线上故障。
