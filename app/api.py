from typing import Annotated
from fastapi import FastAPI, Depends, Request, Query, APIRouter
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field, PositiveInt
from . import catalog
from .auth import Actor, actor, identity, session, uid, login, write
from .db import rows, Problem

app = FastAPI(title="StorePilot")
api = APIRouter(prefix="/api/v1")
User = Annotated[Actor, Depends(actor)]
DB = Annotated[object, Depends(session, scope="function")]


@app.middleware("http")
async def trace(request: Request, call_next):
    request.state.rid = uid()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.rid
    return response


@app.exception_handler(Problem)
async def error(request, exc):
    return JSONResponse(
        dict(code=exc.code, message=exc.detail, request_id=request.state.rid),
        status_code=exc.status,
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return await error(request, Problem(422, "params", "请求参数不合法"))


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return await error(request, Problem(409, "conflict", "数据冲突"))


class Credentials(BaseModel):
    login: str
    password: str


@api.post("/auth")
async def authenticate(data: Credentials, db: DB):
    return {"token": await login(db, data.login, data.password)}


@api.get("/stores")
@api.get("/me")
async def me(db: DB, user=Depends(identity)):
    return dict(
        user=user,
        stores=await rows(db, "select store,role from members where login=:u", u=user),
    )


class Product(BaseModel):
    sku: str = Field(pattern="^[A-Za-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=80)
    stock: int = Field(ge=0, le=10000000)


class Change(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    active: bool


@api.post("/products")
async def add(a: User, data: Product, r: Request):
    a.manager()
    return await write(a, r, lambda: catalog.create(a.db, a.store, **data.model_dump()))


@api.patch("/products/{sku}")
async def change(a: User, sku: str, data: Change, r: Request):
    a.manager()
    return await write(
        a, r, lambda: catalog.edit(a.db, a.store, sku, **data.model_dump())
    )


@api.get("/products")
async def products(
    a: User, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)
):
    return await catalog.page(a.db, a.store, offset, limit)


@api.get("/inventory")
async def inventory(a: User, sku: str | None = None, low: bool = False):
    from .cache import inventory as cached

    return await cached(a.db, a.store, sku, low)


@api.post("/sales")
async def sell(
    a: User, r: Request, lines: Annotated[dict[str, PositiveInt], Field(min_length=1)]
):
    return await write(a, r, lambda: catalog.sell(a.db, a.store, lines))


@api.post("/refunds")
async def refund(a: User, r: Request, data: dict[str, PositiveInt]):
    if set(data) != {"sale", "qty"}:
        raise Problem(422, "params", "需要 sale 和 qty")
    return await write(a, r, lambda: catalog.refund(a.db, a.store, **data))


@api.post("/conversations")
async def new(a: User, r: Request):
    async def action():
        cid = uid()
        await rows(
            a.db,
            "insert into conversations(id,store,owner) values(:i,:s,:u)",
            i=cid,
            s=a.store,
            u=a.user,
        )
        return {"conversation_id": cid}

    return await write(a, r, action)


@api.get("/conversations/{cid}")
async def history(a: User, cid: str):
    c = await a.conversation(cid)
    c["runs"] = await rows(
        a.db, "select * from runs where cid=:c order by started", c=cid
    )
    return c


from fastapi import BackgroundTasks, Header
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from . import runs, agent
from .db import require


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=800)


@api.post("/conversations/{cid}/messages")
async def message(cid: str, a: User, data: Question, r: Request, bg: BackgroundTasks):
    return await write(a, r, lambda: runs.enqueue(a, cid, data.text, r.state.rid, bg))


@api.get("/runs/{rid}")
async def status(a: User, rid: str):
    return await runs.owned(a, rid)


@api.post("/runs/{rid}/cancel")
async def cancel(a: User, rid: str, r: Request):
    return await write(a, r, lambda: runs.cancel(a, rid))


@api.post("/runs/{rid}/resume")
async def resume(a: User, rid: str, bg: BackgroundTasks, r: Request):
    async def action():
        old = await runs.owned(a, rid)
        require(old["status"] == "failed", 409, "state", "仅失败运行可重试")
        return await runs.enqueue(a, old["cid"], old["q"], r.state.rid, bg)

    return await write(a, r, action)


@api.get("/runs/{rid}/events")
async def events(a: User, rid: str, last: int = Header(0, alias="Last-Event-ID", ge=0)):
    await runs.owned(a, rid)
    return StreamingResponse(
        runs.stream(rid, last),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/health")
async def health(db: DB):
    await rows(db, "select 1")
    return {"mode": agent.MODE}


@app.get("/")
async def home():
    return FileResponse("web/index.html")


app.mount("/web", StaticFiles(directory="web"))
from . import knowledge


class Document(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    version: PositiveInt
    body: str = Field(min_length=1, max_length=12000)


@api.post("/documents")
async def document(a: User, r: Request, data: Document):
    a.manager()
    return await write(a, r, lambda: knowledge.add(a.db, a.store, **data.model_dump()))


@api.get("/documents")
async def documents(a: User):
    return await rows(a.db, "select * from docs where store=:s", s=a.store)


class Switch(BaseModel):
    active: bool


@api.patch("/documents/{i}")
async def toggle(a: User, i: str, data: Switch, r: Request):
    a.manager()
    return await write(a, r, lambda: knowledge.activate(a.db, a.store, i, data.active))


@api.get("/search")
async def search(a: User, q: str = Query(min_length=1, max_length=200)):
    return await knowledge.search(a.db, a.store, q)


from . import purchase


class Item(BaseModel):
    sku: str


class Confirm(BaseModel):
    preview: str
    confirm: bool


class Decision(BaseModel):
    version: PositiveInt
    approve: bool


@api.post("/replenishments/preview")
async def preview(a: User, data: Item, r: Request):
    return await write(a, r, lambda: purchase.preview(a.db, a.store, a.user, data.sku))


@api.post("/replenishments")
async def submit(a: User, data: Confirm, r: Request):
    require(data.confirm, 409, "confirm", "请明确确认")
    return await write(
        a, r, lambda: purchase.submit(a.db, a.store, a.user, data.preview)
    )


@api.get("/replenishments")
async def applications(a: User):
    return await purchase.applications(a)


@api.post("/replenishments/{i}/decision")
async def decide(a: User, i: str, data: Decision, r: Request):
    a.manager()
    return await write(a, r, lambda: purchase.decide(a, i, data.version, data.approve))


@api.get("/purchase-orders")
async def orders(a: User):
    return await rows(a.db, "select * from orders where store=:s", s=a.store)


from datetime import date
from .worker import schedule
from .db import one
from .domain import clock


class Report(BaseModel):
    day: date


@api.post("/reports")
async def generate(a: User, r: Request, data: Report):
    a.manager()
    require(data.day < clock().date(), 422, "day", "只能生成已结束的营业日")
    return await write(a, r, lambda: schedule(a.db, a.store, data.day))


@api.get("/reports")
async def reports(a: User):
    return await rows(
        a.db, "select * from reports where store=:s order by day desc", s=a.store
    )


@api.get("/jobs")
async def jobs(a: User):
    a.manager()
    return await rows(
        a.db,
        "select id,kind,arg,status,attempts,error,lease from jobs where store=:s",
        s=a.store,
    )


@api.post("/jobs/{i}/retry")
async def retry(a: User, i: str, r: Request):
    a.manager()

    async def action():
        job = await one(
            a.db,
            "select * from jobs where id=:i and store=:s for update",
            i=i,
            s=a.store,
        )
        require(job)
        require(job["status"] == "failed", 409, "state", "只能重试失败任务")
        await rows(
            a.db,
            "update jobs set status='ready',attempts=0,lease=now() where id=:i",
            i=i,
        )
        return {"id": i}

    return await write(a, r, action)


app.include_router(api)
