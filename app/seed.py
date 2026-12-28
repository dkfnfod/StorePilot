import asyncio

from pwdlib import PasswordHash

from .catalog import create
from .db import Session, rows
from .domain import window

passwords = PasswordHash.recommended()


async def seed():
    async with Session.begin() as db:
        for login, s, role in [
            ("clerk", "A", "clerk"),
            ("boss", "A", "manager"),
            ("other", "B", "manager"),
        ]:
            await rows(
                db,
                "insert into users values(:u,:p) on conflict do nothing",
                u=login,
                p=passwords.hash("pilot-demo"),
            )
            await rows(
                db,
                "insert into members values(:u,:s,:r) on conflict do nothing",
                u=login,
                s=s,
                r=role,
            )
        for s in ["A", "B"]:
            if await rows(db, "select sku from products where store=:s", s=s):
                continue
            for k, n, q in [
                ("TS-BLK-M", "黑色 T 恤 M 码", 6 if s == "A" else 41),
                ("TS-BLK-L", "黑色 T 恤 L 码", 5),
                ("CAP", "白帽", 0),
            ]:
                await create(db, s, k, n, q)
            a, b = window()
            await rows(
                db,
                """insert into sales(store,sku,qty,at,cancelled,returned) values
            (:s,'TS-BLK-M',30,:a,false,2),(:s,'TS-BLK-M',80,:a,true,0),
            (:s,'TS-BLK-M',16,:b,false,0),(:s,'TS-BLK-L',14,:a,false,0)""",
                s=s,
                a=a,
                b=b,
            )
            await rows(
                db,
                "insert into refunds(sale,qty,at) select id,2,:a from sales where store=:s and qty=30",
                s=s,
                a=a,
            )


if __name__ == "__main__":
    asyncio.run(seed())
