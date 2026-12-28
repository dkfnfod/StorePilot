# 真实模型 API 接入

默认 offline 无需密钥。真实模式会把合成文档、问题、简短上下文、工具数据和核验文本发给配置的供应商，索引初始化也可能产生费用。本次只验证本机模拟 HTTP 协议，真实供应商结果为 NOT_RUN。未经数据与费用授权请保持 offline。

## 先验证本地协议

在三个基础服务运行时执行 `uv run python verify.py pytest tests/test_models.py -v`。test_protocol 在回环地址动态端口实现测试服务，真实 LangChain 客户端解析工具调用、SSE 和向量返回。固定 usage 只验证统计逻辑，不用于成本估算。

## 配置契约

|变量|要求|
|---|---|
|MODEL_MODE|显式 real 或默认 offline。没有自动切换|
|CHAT_MODEL、EMBED_MODEL|供应商实际提供的聊天和向量模型 ID|
|CHAT_BASE_URL、EMBED_BASE_URL|各服务 API 根地址，如 https://api.openai.com/v1。SDK 会追加 chat/completions 或 embeddings|
|CHAT_API_KEY、EMBED_API_KEY|按服务独立注入；使用不同供应商时必须分开管理|
|OPENAI_BASE_URL、OPENAI_API_KEY|同一供应商共享值，优先级低于各自的配置。缺地址时默认 OpenAI v1|

聊天服务需支持 OpenAI Chat Completions、tool_calls、tool_call_id、max_completion_tokens、流式 SSE 和 stream_options.include_usage。向量接口应返回数值向量。远程只用 HTTPS。换向量模型时用新的 Qdrant 实例并重新索引，避免不同模型混合或维数冲突。真实集合 pilot_real 与离线集合 pilot_offline 分开。

## 已获授权后的最小步骤

先停止正在运行的进程。把密钥注入当前终端或密钥管理器，不要写在代码、命令行参数、聊天记录和仓库里。本项目不自动加载 .env。下面以同一服务为例，替换两个模型占位符。

Linux Bash：

```bash
export MODEL_MODE=real
export CHAT_MODEL='替换成聊天模型ID'
export EMBED_MODEL='替换成向量模型ID'
export OPENAI_BASE_URL='https://api.openai.com/v1'
read -rs -p 'API key: ' OPENAI_API_KEY
export OPENAI_API_KEY
uv run --frozen python launch.py
```

Windows PowerShell 7：

```powershell
$env:MODEL_MODE = "real"
$env:CHAT_MODEL = "替换成聊天模型ID"
$env:EMBED_MODEL = "替换成向量模型ID"
$env:OPENAI_BASE_URL = "https://api.openai.com/v1"
$env:OPENAI_API_KEY = Read-Host "API key" -MaskInput
uv run --frozen python launch.py
```

先用一个明确问题“黑色 M 库存”检查页面模式和工具时间线。GET /api/v1/runs/{id} 带 Authorization 和 X-Store，检查 metrics.models、input_tokens、output_tokens、elapsed_ms。验证后按 Ctrl+C，在同一终端仅在预算允许时跑 `uv run --frozen python verify.py evaluation.run`，查看 docs/evidence/real-v2.json。保存基线后再改 prompt。服务端未返回 usage 时显示 null，统计只包含聊天请求，向量费用按供应商账单核算。Bash 用 unset 清除密钥，PowerShell 用 Remove-Item Env:OPENAI_API_KEY，并切回 offline。

## 怎样解释流

1. app/agent.py 的 choose 使用 bind_tools 和 ainvoke 获取决策。最多四轮工具，每轮至多四个。没有依据时用固定拒答或澄清；模型自由文本不进入采购结果。
2. 取得工具结果后，应用生成可核对文本，再单独调用 app/model.py 的 astream 输出同一内容。这样增加一次模型调用以验证流式协议。供应商片段可能含多个 Token。每片先核对前缀，再独立提交 delta，source=model。偏离或提前结束会记录 guard，剩余内容从核验文本补齐，source=verified。连接异常会失败，前端回读终态，不伪装成成功。
3. first_token_ms 仅统计 answer 阶段进入流到首个非空内容片段，评测 first_ms 是运行领取到首个可见 delta。两者不能混用。offline 分片不代表模型实测。确认、批准和拒绝由业务服务处理，不交给模型生成。
4. 配置错误查 config，凭据错误检查地址和权限，429 看限额，连接超时检查网络与 15 秒客户端超时、30 秒运行预算。失败读操作可重试，确认必须重新预览。不要把真实密钥、账单或用户文本粘到日志。
