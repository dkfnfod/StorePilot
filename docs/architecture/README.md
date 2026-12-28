# 从店员问题到数据库事实

```mermaid
flowchart LR
 U[同源网页] -->|Bearer + X-Store| API[FastAPI]
 API --> Auth[身份与门店]
 Auth --> S[业务服务]
 API --> G[LangGraph 单智能体]
 G -->|选择工具| T[LangChain 工具]
 T --> S
 S --> DB[(PostgreSQL)]
 S --> R[(Redis)]
 S --> V[(Qdrant)]
 W[独立 worker] --> DB
 W -->|恢复| G
 G -->|检查点| DB
 G -->|real 决策与 astream| L[兼容模型服务]
 L -->|文本增量| Guard[逐片核对业务事实]
 Guard -->|独立事务记录 delta| DB
 DB -->|事件| API
```

```mermaid
sequenceDiagram
 participant U as 店员
 participant A as API
 participant G as 图
 participant D as PostgreSQL
 participant V as Qdrant
 participant L as 模型服务
 participant M as 店长
 participant W as Worker
 U->>A: 发消息，指定会话与请求键
 A->>D: 登录态、成员、所有者、写 queued
 A-->>U: request_id + run_id + conversation_id
 A->>G: 领取运行，读取最近四轮指代和本次预览绑定
 opt real
 G->>L: 选工具，结构化入参
 L-->>G: tool_calls
 end
 G->>D: 读取销量和可用库存、定位生效文档
 G->>V: 预过滤后查段落
 V-->>G: 文档 ID 与段号
 G->>D: 回查原文，记录候选与预览
 opt real 有依据
 G->>L: 请求流式输出核验结果
 loop 每个文本片段
 L-->>G: chunk 与可选用量
 G->>D: 前缀一致才提交增量
 end
 end
 U->>A: GET events，断线带 Last-Event-ID
 A-->>U: 依据、预览和完成
 U->>A: 同会话确认，多份时指定 preview_id
 A->>D: 行锁校验并消费 choices，写入 runs.preview_id
 A->>G: 只使用已绑定的不可变预览 ID
 G->>D: interrupt 持久化，随后事务写申请与 waiting
 M->>A: 独立认证，传申请 ID、版本和批准决定
 A->>D: 锁行复算，原子写批准、内部单、在途、任务
 U->>A: 禁用发送，轮询同步状态
 W->>D: 领取任务并检查令牌
 W->>G: Command 恢复等待节点
 W->>D: 回读订单、追加完成事件
 U->>A: 追问还要补多少
 A->>D: 重新查询在途
 A-->>U: 0 件
```

## 源码阅读顺序

1. tests/test_purchase.py 的 test_demo 给出整体用例。先标出四次 ask 和两次身份切换。
2. app/api.py 的 message 处理协议，app/auth.py 的 actor 负责成员约束，write 以门店、用户、键串行化相同请求。scope=function 让事务先于响应和后台任务结束，流式读取另开短会话。
3. app/runs.py 的 enqueue、process、finish 区分请求、运行、对话。一个对话只能有一个未结束的运行；thread_id 为门店、账号、会话 UUID 拼接。身份验证在读取线程之前。跨轮保留商品、最近四轮成功上下文中的工具名与前五名 SKU 和紧邻预览，重置本轮 messages/results/steps，不把上轮库存传给模型。
4. examples/native.py 对照 app/agent.py 的 Loop。模型选择只读查询或建议；价格、库存、制度和订单由代码掌握。确认短语走确定分支，模型没有审批工具。工具参数与返回 ID 配对；总超时 30 秒，最多四轮、每轮四个工具，同参数至多两次，输出截断至 2000 字符。临时连接失败最多三次，只自动重试读工具。生成预览有落库动作，因此不自动重放。
5. app/catalog.py 和 app/domain.py 管时间窗口和口径。app/knowledge.py 解析 Markdown 空行分段，离线把每个字符散列至 256 个桶，补充目标天数的同义短语特征后按余弦比较；同义词、否定、哈希碰撞都是弱项。有效文档 ID 与门店同时进入过滤器。Qdrant 只保留定位，回查 SQL。提交和审批只接受唯一的“目标库存：数字天”条款，缺失、多个文档冲突或召回失败都会阻止采购。
6. app/purchase.py 的 current、decide 看事务，再读 app/worker.py 的 claim、recover。跟踪同一申请 ID 到预览、审批、采购单。app/cache.py 最后读，缓存只优化 GET inventory。
7. 运行 uv run python verify.py pytest tests/test_purchase.py -v，在 decide 内改变版本条件观察回归失败。撤销后复测。

## ER 与状态

```mermaid
erDiagram
 USERS ||--o{ MEMBERS : belongs
 USERS ||--o{ TOKENS : authenticates
 USERS ||--o{ CONVERSATIONS : owns
 CONVERSATIONS ||--o{ RUNS : contains
 RUNS ||--o{ EVENTS : appends
 PRODUCTS ||--o{ SALES : sells
 SALES ||--o{ REFUNDS : returns
 DOCS ||--o{ PREVIEWS : snapshot
 PREVIEWS o|--o{ RUNS : bound_confirmation
 SALES ||--|| REFUND_AUDIT : aggregate
 CONVERSATIONS {
   text id PK
   jsonb choices
 }
 RUNS {
   text id PK
   text cid FK
   text preview_id FK
   text outcome
   timestamptz finished
 }
 PREVIEWS ||--o| APPLICATIONS : confirms
 RUNS o|--o| APPLICATIONS : waits
 APPLICATIONS ||--o| ORDERS : creates
 APPLICATIONS ||--o| JOBS : resumes
 JOBS ||--o| REPORTS : aggregates
```

图含逻辑关系。商品主键为 store、sku，制度引用嵌入快照，任务用 kind 和 arg 定位对象。业务时间字段为 timestamptz，演示日期按上海时区；登录、租约、预览过期使用真实时钟。

```mermaid
flowchart TD
 Q[queued] --> R[running]
 R --> C{代码检查确认短语}
 C -->|否| L{模型选择}
 L -->|查数、制度、建议| T[代码校验参数和预算]
 T -->|结果按 ID 回传| L
 L -->|结束或澄清| D[done]
 C -->|是| P[代码核对预览并中断]
 P --> H[waiting]
 H -->|认证审批或拒绝| W[worker 恢复]
 W --> D
 R -->|异常| F[failed]
 F -->|受理新 run| Q
 H --> X[cancelled]
 R --> X
```

## 设计复盘

普通函数算净销量，输入明确且需要单测；审批用固定流程，转换必须可审计；自然语言选工具适合模型。单体共享事务，独立 worker 无需分布式提交。SQLAlchemy 异步会话封装参数化 SQL，复杂锁和窗口清晰可见，代价是行字典依赖运行期测试。演示 NullPool 避免教学脚本跨事件循环复用连接，生产容量与连接池未测。

等待审批不持有数据库连接。先写检查点，再提交业务；前者成功后若后者失败，不会生成有效申请或恢复任务。批准时持锁访问规则与向量服务会增加延迟，外部依赖故障应拒绝写入。超期或状态变化导致审批失败时，取消旧等待再预览。API 请求失败先用相同键查询式重放；worker 只恢复图和回读，不重做审批。离线 delta 按 24 字符切片，真实模式以供应商 chunk 为单位验证写入，见 [模型指南](../MODELS.md)。取消是协作式，已经出发的只读请求可能继续至下一次状态检查。

[接口练习](api.md) · [故障演练](../evidence/faults.md)
