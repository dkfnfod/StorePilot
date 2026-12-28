# Windows 本地运行指南

适用 Windows 11 或支持 WSL 2 的 Windows 10 x64，使用 PowerShell 和 Docker Desktop 的 Linux 容器。以下是复现步骤；本轮实测平台为 Linux，未在 Windows 实机执行。项目仅监听本机，使用合成数据。先跑离线版。

## 1. 安装与预检

在管理员 PowerShell 运行 `wsl --status`，如果没有 WSL 2，执行 `wsl --install` 后按提示重启。需要开启 CPU 虚拟化。已有 Git、uv 或 Docker Desktop 可跳过对应安装。

```powershell
winget install --id Git.Git -e
winget install --id astral-sh.uv -e
winget install --id Docker.DockerDesktop -e
```

重开普通 PowerShell，启动 Docker Desktop，设置中启用 WSL 2 引擎，等待 Engine running。公司设备请先确认安装许可。以下全部在 Windows PowerShell 执行，不与 WSL 里的 Python 混用。

```powershell
git --version
uv --version
uv python install 3.12
docker version
docker compose version
docker info --format '{{.OSType}}'
```

最后一条应显示 linux。若只有 Docker Client 而没有 Server，先启动 Desktop。Windows 的时区数据库由锁文件中的 tzdata 提供。

## 2. 获取本次分支

```powershell
Set-Location $HOME
git clone --branch feature/review-agent-v2 https://github.com/dkfnfod/StorePilot.git StorePilot-v2
Set-Location .\StorePilot-v2
$env:PYTHONUTF8 = "1"
$env:MODEL_MODE = "offline"
uv sync --frozen --python 3.12
uv run --frozen python launch.py
```

已有仓库时先用 git status 检查本地修改，干净后执行 git fetch origin、git switch feature/review-agent-v2。无需激活虚拟环境。首次启动会拉取镜像，依次等待 PostgreSQL、Redis、Qdrant，升级到 v9、写入种子、创建检查点，最后启动 API 和 worker。若已有旧数据库，先看 [退货对账](evidence/review.md) 并备份。

## 3. 验收

保持第一窗口运行。另开 PowerShell 进入同一目录。等 Uvicorn 就绪后执行：

```powershell
Set-Location "$HOME\StorePilot-v2"
$env:MODEL_MODE = "offline"
$env:PYTHONUTF8 = "1"
docker compose ps
Invoke-RestMethod http://127.0.0.1:9011/health
Start-Process http://127.0.0.1:9011/
```

应显示 offline。按 README 的五问，用 A 店员查排行、追问、预览、提交，再切 A 店长批准。回到店员后等待“内部单”，第五问应建议 0 件。登录请求样例见 [README](../README.md)。Swagger 在 /docs。

```powershell
uv run --frozen python verify.py
uv run --frozen python verify.py evaluation.run
Get-Content .\docs\evidence\offline-v2.json -Raw -Encoding UTF8 | ConvertFrom-Json | Select-Object -ExpandProperty metrics
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

只学第 1 课时可跳过 Docker，运行 `uv run pytest --noconftest tests/test_first.py`。其他集成测试需要数据库用户可以创建临时库。不要在实际营业库运行。

## 4. 停止、重启与故障

- 在第一窗口按 Ctrl+C，等待两个 Python 进程退出。执行 `docker compose stop` 保留卷。下次仍从根目录执行启动命令。重启不会清空已批准的订单。
- 若端口冲突，用 `Get-NetTCPConnection -State Listen | Where-Object LocalPort -in 9011,55432,56379,56333` 排查。只停止自己的进程。修改 PG_PORT 时同步更改 DATABASE_URL，CACHE_PORT、VECTOR_PORT 同理。每个终端都要设置。
- 拉取依赖失败先核对公司代理、证书和 Docker Desktop 网络。不要禁用 TLS。中文乱码时使用 PowerShell 7 并设置 PYTHONUTF8。文件找不到时用 `Test-Path .\pyproject.toml` 核对项目根目录。
- 运行 `docker compose logs --tail 50 db redis vectors` 排查服务。升级后若仍查不到制度，停止 API 后重新运行 `uv run python launch.py --init`。若审批不同步，检查同一启动窗口中的 worker 输出和店长 jobs，避免重新提交。
- 可选浏览器测试需单独安装 Playwright 浏览器。在同一项目执行 `uv run --with playwright python -m playwright install chromium`，再运行 `uv run --with playwright python verify.py examples.delayed`。它使用临时库和 9019 端口。
