from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fractions import Fraction
from math import ceil
import os

TZ = ZoneInfo("Asia/Shanghai")


def clock():
    if os.getenv("DEMO") == "1":
        return datetime(2026, 6, 8, 10, tzinfo=TZ)
    return datetime.now(TZ)


def window():
    end = clock().replace(hour=0, minute=0, second=0, microsecond=0)
    return end - timedelta(days=7), end


def calculate(net: int, available: int, incoming: int, target: int = 0) -> dict:
    # 分数保持精度，展示时才转浮点。
    rate = Fraction(max(net, 0), 7)
    return dict(
        daily=float(rate),
        days=float(available / rate) if rate else "暂无消耗",
        low=available < 3 * rate,
        qty=max(0, ceil(rate * target) - available - incoming),
    )
