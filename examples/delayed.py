"""verify.py 临时库内仅启动 API，浏览器看到同步提示后再释放 worker。"""

import os
import subprocess
import sys
import time

import httpx

if __name__ == "__main__":
    assert os.environ["STORE_TEST_DB"].startswith("test_")
    url = "http://127.0.0.1:9019"
    os.environ.update(DELAY_WORKER="1", DEMO_URL=url)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.api:app", "--port", "9019"]
    )
    try:
        for _ in range(90):
            if server.poll() is not None:
                raise RuntimeError("API 启动失败")
            try:
                if httpx.get(url + "/health").is_success:
                    break
            except httpx.TransportError:
                time.sleep(1)
        subprocess.run([sys.executable, "-m", "examples.browser"], check=True)
    finally:
        server.terminate()
        server.wait()
