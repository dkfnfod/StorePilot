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
