import asyncio

from alembic import context

from app.db import engine


def migrate(conn):
    context.configure(connection=conn)
    with context.begin_transaction():
        context.run_migrations()


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(migrate)


asyncio.run(main())
