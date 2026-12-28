import os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

url = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://postgres:localdemo@localhost:55432/store"
)
engine = create_async_engine(url, poolclass=NullPool)
Session = async_sessionmaker(engine)


async def rows(db, sql, **args):
    result = await db.execute(text(sql), args)
    return [dict(r) for r in result.mappings()] if result.returns_rows else []


async def one(db, sql, **args):
    return next(iter(await rows(db, sql, **args)), None)


class Problem(Exception):
    def __init__(self, status=404, code="missing", detail="资源不存在"):
        self.status, self.code, self.detail = status, code, detail


def require(condition, status=404, code="missing", detail="资源不存在"):
    if not condition:
        raise Problem(status, code, detail)
