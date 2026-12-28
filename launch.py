"""跨平台入口。在项目根目录用 uv run --frozen python launch.py。"""

import os
import signal
import subprocess
import sys
import time

import httpx


def main():
    os.environ["DEMO"] = "1"
    if "--external" not in sys.argv:
        subprocess.run(["docker", "compose", "up", "-d", "--wait"], check=True)
    for _ in range(60):
        try:
            if httpx.get(
                os.getenv("QDRANT_URL", "http://localhost:56333") + "/readyz", timeout=2
            ).is_success:
                break
        except httpx.TransportError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Qdrant 未就绪")
    py = [sys.executable, "-m"]
    for args in [
        ["alembic", "upgrade", "head"],
        ["app.seed"],
        ["app.knowledge"],
        ["app.bootstrap"],
    ]:
        subprocess.run(py + args, check=True)
    if "--init" in sys.argv:
        return
    children = []
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        for args in [
            ["app.worker"],
            ["uvicorn", "app.api:app", "--host", "127.0.0.1", "--port", "9011"],
        ]:
            children.append(subprocess.Popen(py + args))
        while all(p.poll() is None for p in children):
            time.sleep(1)
        raise SystemExit("子进程已退出，请检查启动日志")
    except KeyboardInterrupt:
        pass
    finally:
        for p in children:
            if p.poll() is None:
                p.terminate()
            p.wait()


if __name__ == "__main__":
    main()
