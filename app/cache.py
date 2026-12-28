import json
import os
import time

from redis.asyncio import Redis

from .catalog import facts
from .db import one, require, url
from .domain import clock

PREFIX = "pilot:" + url.rsplit("/", 1)[1]


def redis():
    return Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:56379"),
        decode_responses=True,
        socket_timeout=2,
    )


async def limit(user, maximum=240):
    key = f"{PREFIX}:rate:{user}:{int(time.time() // 60)}"
    async with redis() as r:
        async with r.pipeline() as pipe:
            n, _ = await pipe.incr(key).expire(key, 65).execute()
    require(n <= maximum, 429, "rate", "请求过多，请稍后再试")


async def inventory(db, s, sku, low):
    # 商品只新增或停用，版本总和单调增长，提交后旧键自动不可达。
    rev = (
        await one(db, "select coalesce(sum(rev),0) v from products where store=:s", s=s)
    )["v"]
    key = f"{PREFIX}:stock:{s}:{clock().date()}:{rev}:{json.dumps([sku, low])}"
    async with redis() as r:
        data = await r.get(key)
        if data is not None:
            return json.loads(data)
        result = await facts(db, s, sku, low)
        await r.set(key, json.dumps(result), ex=30)
        return result
