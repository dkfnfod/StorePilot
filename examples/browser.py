"""可选，用全新演示库在独立无头 Chromium 中执行真实页面验收。"""

import os
import shutil
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=shutil.which("chromium"))
    page = browser.new_page()
    page.on("pageerror", lambda e: print("页面错误", e))
    page.goto(os.getenv("DEMO_URL", "http://127.0.0.1:9011"))

    def login(name):
        page.locator(f'[data-user="{name}"]').click()
        expect(page.locator("#orders")).to_contain_text("刷新", timeout=15000)

    def question(n, text):
        before = page.locator("#chat p").count()
        page.locator("#tips button").nth(n).click()
        expect(page.locator("#chat p").nth(before + 1)).to_contain_text(
            text, timeout=30000
        )

    login("clerk")
    question(0, "1.5")
    question(1, "28")
    question(2, "22 件")
    question(3, "等待店长审批")
    login("boss")
    page.get_by_role("button", name="批准", exact=True).click()
    expect(page.locator("#orders")).to_contain_text("在途 +22")

    login("clerk")
    if os.getenv("DELAY_WORKER") == "1":
        expect(page.locator("#chat")).to_contain_text("已审批，正在同步")
        expect(page.locator("#tips button").last).to_be_disabled()
        # 故障注入结束，允许独立消费者处理任务。断言只读可见 UI。
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import asyncio;from app.worker import tick;asyncio.run(tick())",
            ],
            check=True,
        )
    expect(page.locator("#chat")).to_contain_text("内部单", timeout=30000)
    expect(page.locator("#tips button").last).to_be_enabled()
    question(4, "补货 0 件")
    login("other")
    expect(page.locator("#orders")).not_to_contain_text("在途 +22")
    expect(page.locator("#chat")).to_be_empty()
    browser.close()
    print("浏览器通过：排行、依据、提交、批准、重查、隔离")
