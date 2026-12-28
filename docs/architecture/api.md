# 用接口追一笔申请

先按 README 的 Linux 示例设置 base 和 token。以下函数仅传认证头，不把令牌放到 URL。打开 /docs 可核对结构；请求 ID 也在响应头 X-Request-ID。

```bash
pilot_post() {
  curl -fsS "$base/$1" -H "Authorization: Bearer $token" -H 'X-Store: A' -H 'Content-Type: application/json' -H "Idempotency-Key: $2" -d "$3"
}
key=$(uv run python -c 'import uuid;print(uuid.uuid4())')
cid=$(pilot_post conversations "$key-new" '{}' | uv run python -c 'import json,sys;print(json.load(sys.stdin)["conversation_id"])')
rid=$(pilot_post "conversations/$cid/messages" "$key-q" '{"text":"黑色 M 库存"}' | uv run python -c 'import json,sys;print(json.load(sys.stdin)["run_id"])')
curl -N "$base/runs/$rid/events" -H "Authorization: Bearer $token" -H 'X-Store: A' -H 'Last-Event-ID: 0'
```

实验：将 0 改成第一条事件的数字 ID。已有事件不会重复，运行 ID 不变。uv run python -m examples.reconnect 会真正断开连接后续读。

|路径（统一前缀 /api/v1）|输入、观察点|
|---|---|
|GET me、stores|当前用户和角色，其他业务接口另带 X-Store|
|POST products、PATCH products/{sku}|店长新增 {"name":"衬衣","sku":"SH","stock":2}，修改 {"name":"旧款","active":false}|
|GET products?offset=0&limit=20|含停用记录，库存列表只含有效商品|
|POST sales、refunds|{"SH":1} 得销售 ID 列表；{"sale":1,"qty":1} 用真实返回 ID|
|GET conversations/{cid}、runs/{rid}|历史、状态。POST runs/{rid}/cancel 取消；失败后 POST runs/{rid}/resume 建新运行|
|POST documents、PATCH documents/{id}|店长导入 {"name":"补货制度","version":3,"body":"# 新版\n\n目标库存：8天"}，再传 {"active":true}。GET search?q=补货 核对段号|
|POST replenishments/preview|{"sku":"TS-BLK-M"}，读 preview 与 citation|
|POST replenishments|{"preview":"实际预览ID","confirm":true}，店员创建待审申请；独立接口路径没有等待中的图|
|GET replenishments、POST replenishments/{id}/decision|店长独立登录，按列表中的版本传 {"version":1,"approve":true}。false 为拒绝。GET purchase-orders 回读|
|POST reports、GET reports|{"day":"2026-06-01"}，按上海日汇总净件数；同店同日复用任务|
|GET jobs、POST jobs/{id}/retry|店长查 attempts、lease、error，只能重试失败任务|

错误示例：店员向决策接口发有效载荷，得到 403 和 code=role、message、request_id。跨店与不存在均 404。相同业务重试保留原键，同键改参数 409。登录本身签发新令牌，不复用业务幂等键。

## v2 调用链与可观测性

```text
message → write → enqueue（锁会话、写 preview_id）→ process
  → Loop.choose → Loop.execute → invoke → 服务与数据库
  → model.stream_answer（仅真实模式且有工具依据）→ emit → events
  → finish → GET runs/{rid} 和 SSE
明确确认 → interrupt → submit → waiting → 店长 decide → jobs
  → worker.execute → recover → 核对订单 → finish → 页面 watch 解锁
```

GET runs/{rid} 可读 outcome、preview_id、metrics。status 标记运行进度，outcome 表达服务端结果，如 facts、preview、clarify、refused、submitted、approved、rejected。后者与订单不一致时恢复失败并记录任务错误。确认失败时 resume 返回 409 和 confirm，重新预览再发新确认；处理中或等待时新消息返回 409 和 syncing。等待事件结束当前 SSE 连接，切回店员后 watch 轮询至服务端终态。

在 tool_start 查看工具名、受限参数与调用 ID；tool_end 含 attempts 和 ms；tool_error 含错误类别。retrieval.hits 保留真正送入规则校验的候选，citation 是选中的可核验条款。model 事件区分 plan 与 answer。elapsed_ms 从领取到最近一次 finish，已恢复的运行包括人工等待。token 只加总已报告的聊天用量，有缺失则返回 null。

### 多份预览的确认协议（v10）

从 `GET conversations/{cid}` 的 `choices` 读取本轮候选。每项包含 preview_id、sku、qty、商品 rev、制度 rule_id、version 和 rule_rev。网页在“审批与采购”区显示对应按钮。向 `POST conversations/{cid}/messages` 发送下列结构，示例 ID 需换成选中项的完整值。

```json
{"text":"确认提交","preview_id":"0123456789abcdef0123456789abcdef"}
```

单份允许省略 ID。多份未选或 ID 不在本轮返回 409 choice，原候选仍可选。确认入队后整组失效，其他新问题也会清空候选。等待审批时再确认返回 409 syncing。执行阶段发现过期或版本漂移，运行以 failed 结束并发出 stale 错误，需重新预览。不得自动换成其他有效候选。
