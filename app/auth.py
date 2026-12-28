import hashlib
import json
import secrets
from dataclasses import dataclass
from uuid import uuid4

from fastapi import Depends, Header, Request
from fastapi.encoders import jsonable_encoder

from .db import Session, one, require, rows
from .seed import passwords


def uid():
    return uuid4().hex


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


async def login(db, user, password):
    row = await one(db, "select * from users where login=:u", u=user)
    require(
        row and passwords.verify(password, row["password"]),
        401,
        "login",
        "账号或密码错误",
    )
    token = secrets.token_urlsafe()
    await rows(
        db,
        "insert into tokens values(:h,:u,now()+interval '2 hours')",
        h=digest(token),
        u=user,
    )
    return token


async def session():
    async with Session.begin() as db:
        yield db


async def identity(request: Request, db=Depends(session, scope="function")):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    row = await one(
        db, "select login from tokens where hash=:h and expires>now()", h=digest(token)
    )
    require(row, 401, "auth", "请重新登录")
    return row["login"]


@dataclass
class Actor:
    db: object
    user: str
    store: str
    role: str

    def manager(self):
        require(self.role == "manager", 403, "role", "仅店长可操作")

    async def conversation(self, cid):
        row = await one(
            self.db,
            "select * from conversations where id=:i and store=:s and owner=:u",
            i=cid,
            s=self.store,
            u=self.user,
        )
        require(row)
        return row


async def actor(
    x_store: str = Header(),
    user=Depends(identity),
    db=Depends(session, scope="function"),
):
    m = await one(
        db, "select role from members where login=:u and store=:s", u=user, s=x_store
    )
    require(m)
    from .cache import limit

    await limit(user)
    return Actor(db, user, x_store, m["role"])


async def write(a, request, action):
    # 同一业务键先串行化，响应与业务一起提交。连接断开后可用原键读回。
    key = request.headers.get("idempotency-key")
    if not key:
        return await action()
    require(len(key) <= 128, 422, "key", "键过长")
    args = dict(s=a.store, u=a.user, k=key)
    payload = digest(
        request.method
        + request.url.path
        + json.dumps(
            await request.json() if await request.body() else {}, sort_keys=True
        )
    )
    await rows(
        a.db, "select pg_advisory_xact_lock(hashtextextended(:x,0))", x=str(args)
    )
    old = await one(
        a.db, "select * from requests where store=:s and owner=:u and key=:k", **args
    )
    if old:
        require(old["payload"] == payload, 409, "reuse", "同键请求内容不同")
        return old["response"]
    result = await action()
    await rows(
        a.db,
        "insert into requests values(:s,:u,:k,:p,cast(:r as jsonb))",
        **args,
        p=payload,
        r=json.dumps(jsonable_encoder(result)),
    )
    return result
