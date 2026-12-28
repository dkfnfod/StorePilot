# StorePilot · AI 店长

给服装店员的中文单智能体演示。从“还能卖几天”到“按制度补货”，每个数字可以回查，每笔内部采购都要经人审批。数据全部合成，边界止于内部单，不接真实下单、付款或通知。

**第一次学习**先开 [START-HERE](docs/START-HERE.md)。[架构、时序和源码路线](docs/architecture/README.md) · [请求示例](docs/architecture/api.md) · [面试演示](docs/interview/README.md) · [实测记录](docs/evidence/README.md) · [阶段版本](PROGRESS.md)

[Windows 完整指南](docs/WINDOWS.md) · [模型接入与流式协议](docs/MODELS.md) · [审查复盘与旧库升级](docs/evidence/review.md) · [v2 评测结果](docs/evidence/offline-v2.json)

## 在根目录启动

需要 Python 3.12、uv、运行中的 Docker Engine 和 Compose v2。首次需要下载依赖与 PostgreSQL 16、Redis 7、Qdrant 1.17 镜像。Linux 请确认当前用户能执行 docker info。Windows 请安装 Docker Desktop 并选择 Linux 容器。在 PowerShell 或 Linux shell 进入本目录后运行同一条命令：

```
uv run --frozen python launch.py
```

脚本用 Compose 启动三个基础服务并等待就绪，执行 Alembic、填充示例、索引制度、创建检查点，再启动本机 API 与独立 worker。等待 Uvicorn 提示后在本机浏览器访问 127.0.0.1 的 9011 端口，路径 / 为店长页面，/docs 为 OpenAPI，/health 返回模式。只用于隔离的本地演示，勿对外暴露。Ctrl+C 停止两个 Python 进程，docker compose stop 暂停数据服务，保留卷。

**一条验证命令**，另开终端在相同目录运行：

```
uv run --frozen python verify.py
```

每次建独立 PostgreSQL 测试库、升级到 head、填充数据并测试，结束后只清理本次临时库。验证需要 CREATEDB；不要指向生产数据库。Redis 临时键有 TTL，测试向量按随机文档 ID 隔离，反复测试会留下不可见向量。默认使用离线模式。运行原 36 例与 8 个增量样例用 uv run --frozen python verify.py evaluation.run，它会更新 docs/evidence 下对应模式的 -v2.json（保留旧口径）。静态检查用 uv run ruff check .、uv run ruff format --check . 和 uv run mypy app。CI 配置见 .github/workflows/check.yml。

## 第一条请求

Linux 下查看缺货排行：

```bash
base=http://127.0.0.1:9011/api/v1
token=$(curl -fsS "$base/auth" -H 'Content-Type: application/json' -d '{"login":"clerk","password":"pilot-demo"}' | uv run python -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -fsS "$base/inventory?low=true" -H "Authorization: Bearer $token" -H 'X-Store: A'
```

Windows PowerShell：

```powershell
$base = 'http://127.0.0.1:9011/api/v1'
$auth = Invoke-RestMethod -Method Post -Uri "$base/auth" -ContentType 'application/json' -Body '{"login":"clerk","password":"pilot-demo"}'
$headers = @{ Authorization = "Bearer $($auth.token)"; 'X-Store' = 'A' }
Invoke-RestMethod -Uri "$base/inventory?low=true" -Headers $headers
```

## 从干净数据演示

登录按钮使用公开的合成演示口令 pilot-demo，账号 clerk、boss、other 分别对应 A 店员、A 店长、B 店长。浏览器用内存保存令牌，刷新后重新选择身份。请按顺序点击页面上的五个问题，第四问后先完成审批。

1. A 店员问哪些商品撑不过三天。上海时间固定在 2026-06-08 10:00，统计 6 月 1 至 7 日。取消与当天销售排除，30 减 2 得 28。
2. 追问黑色 M 码为什么排第一。可用 6，日均 4，可售 1.5 天；L 码 2.5 天，白帽暂无消耗。展开执行记录核对工具。
3. 按制度补到七天。A 店《补货制度》v2 第 2 段。4 × 7 − 6 − 0 = 22，此时只有预览。
4. 明确提交后切到 A 店长，查看申请、批准。独立 worker 稍后恢复图。回到店员可看到同步状态，等内部单回执出现后再追问。刷新审批列表回读采购单。回到同一页的 A 店员继续同一会话。
5. 问还需多少。重新读取在途 22，现货 6，建议 0。B 店同款现货 41，制度为 10 天。重启会保留已批准结果；想重复从零演示优先用 verify.py 的 test_demo，不要删除已有数据。

## 环境变量和排查

- launch.py 固定 DEMO=1。直接启动 app.api:app 时默认系统时间，演示进程必须使用相同模式。独立已有服务可用 uv run python launch.py --external。只初始化用 uv run python launch.py --init。
- DATABASE_URL 采用 postgresql+asyncpg，默认本机 55432/store。REDIS_URL 默认 redis://localhost:56379，QDRANT_URL 默认 http://localhost:56333。改 Compose 端口 PG_PORT、CACHE_PORT、VECTOR_PORT 时同步更新对应连接地址。访问失败先看 docker compose ps，再查 docker compose logs db 和 Qdrant 的 /readyz。
- MODEL_MODE 默认 offline。真实模式需先获得外部调用授权，在安全环境设置 MODEL_MODE=real、OPENAI_API_KEY、CHAT_MODEL、EMBED_MODEL 与兼容地址 OPENAI_BASE_URL，再执行上述初始化或评测命令。聊天模型需支持工具调用，向量模型需支持 embeddings。会向供应商发送问题和合成资料，可能计费。缺配置报错，不降级。未授权时不要开启。
- 401 重新登录，403 核对角色，404 核对资源归属，409 查询状态、版本或重做预览，422 看字段约束，429 等下一分钟。审批后一直 waiting 先看 jobs 的状态和错误码，勿重新下单。页面空白先检查是否在项目根启动和 9011 是否被占用。
- 若旧环境没有 uv，先按 Astral 官方说明安装。可用 uv python install 3.12 安装解释器。未测试 Windows 本机及付费服务。S01 至 S09 标签保留原版，本次修改位于 feature/review-agent-v2 分支。
