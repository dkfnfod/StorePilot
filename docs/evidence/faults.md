# 受控故障记录

以下为开发机模拟，非生产事故。复现用 uv run python verify.py pytest tests/test_purchase.py -v。

## 崩溃窗口一，事务尚未提交

test_race 在 decide 已插入 orders 和增加 incoming 后主动抛 RuntimeError。若分次提交，后续两个审批都可能被拒绝，或在途翻倍。检查同一申请关联的订单和状态。保护措施是 Session.begin 统一回滚，申请行锁与唯一约束兜底。回归结果为两路竞争仅一个 200、一个 409，只有一张单。

## 崩溃窗口二，已提交但没有恢复图

test_demo 让独立消费者保持停机。HTTP 已能查到一张 22 件采购单，而 runs 仍为 waiting。排查先查 jobs.arg 是否为该 run，再查 LangGraph 的 pending。恢复时 tick 按申请读结果、向检查点发送 Command，禁止重走采购。再次 tick 后仍是现货 6、在途 22。该测试模拟延迟消费，不声称发生过线上宕机。

## 测试夹具修正

test_cancel 首次全量执行 11 通过、1 失败，日志 code=stale。新商品只有今天的销售，日均为零，不满足提交条件。把交易放到昨日，保留库存一件，既能提交也不改变主线排行。保留原业务口径。

## 领取后进程消失

运行 uv run python verify.py pytest tests/test_worker.py -v。test_takeover 领取后丢弃执行机会，第二次 claim 暂时为空。检查 lease 和 attempts。将租约调到一分钟前，再消费并让旧持有者回放。token 不匹配拒绝旧执行者，日报主键提供第二层保护。test_failure 故意输入非法日期，三轮失败后通过店长接口重置；如果没有先修正输入，重试仍会失败。
