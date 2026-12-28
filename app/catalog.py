from .db import one, require, rows
from .domain import calculate, clock, window


async def sell(db, store, lines):
    ids = []
    # 固定锁顺序，任一 SKU 不足时异常交由外层事务回滚。
    for sku, qty in sorted(lines.items()):
        require(qty > 0, 422, "quantity", "数量须为正")
        ok = await one(
            db,
            """update products set stock=stock-:q,rev=rev+1
        where store=:s and sku=:k and active and stock-reserved>=:q returning stock""",
            s=store,
            k=sku,
            q=qty,
        )
        require(ok, 409, "stock", "库存不足或商品无效")
        sale = await one(
            db,
            "insert into sales(store,sku,qty,at) values(:s,:k,:q,:t) returning id",
            s=store,
            k=sku,
            q=qty,
            t=clock(),
        )
        ids.append(sale["id"])
    return ids


async def refund(db, store, sale, qty):
    require(qty > 0, 422, "quantity", "数量须为正")
    # 锁住销售行后再读明细，两个连接不能基于同一份剩余额度退款。
    await rows(
        db, "select id from sales where store=:s and id=:i for update", s=store, i=sale
    )
    item = await one(
        db,
        "update sales set returned=returned+:q where store=:s and id=:i and not cancelled and returned=(select actual from refund_audit where id=:i) and returned+:q<=qty returning sku",
        q=qty,
        s=store,
        i=sale,
    )
    require(item, 409, "refund", "不可退货")
    await rows(
        db,
        "update products set stock=stock+:q,rev=rev+1 where store=:s and sku=:k",
        q=qty,
        s=store,
        k=item["sku"],
    )
    await rows(
        db,
        "insert into refunds(sale,qty,at) values(:i,:q,:t)",
        i=sale,
        q=qty,
        t=clock(),
    )


async def facts(db, store, sku=None, low=False):
    start, end = window()
    data = await rows(
        db,
        """select p.*,stock-reserved available,
    coalesce((select sum(qty) from sales where store=p.store and sku=p.sku and not cancelled and at>=:a and at<:b),0)
    -coalesce((select sum(r.qty) from refunds r join sales x on x.id=r.sale where x.store=p.store and x.sku=p.sku and not x.cancelled and r.at>=:a and r.at<:b),0) net
    from products p where active and store=:s and sku=coalesce(:k,sku) order by sku""",
        s=store,
        k=sku,
        a=start,
        b=end,
    )
    for p in data:
        metrics = calculate(p["net"], p["available"], p["incoming"])
        metrics.pop("qty")
        p.update(metrics, period=f"{start.date()} 至 {end.date()}（不含结束日，上海）")
    if low:
        return sorted([p for p in data if p["low"]], key=lambda p: p["days"])
    return data


async def create(db, store, sku, name, stock):
    return await one(
        db,
        "insert into products(store,sku,name,stock) values(:s,:k,:n,:q) returning *",
        s=store,
        k=sku,
        n=name,
        q=stock,
    )


async def edit(db, store, sku, name, active):
    product = await one(
        db,
        "update products set name=:n,active=:a,rev=rev+1 where store=:s and sku=:k returning *",
        s=store,
        k=sku,
        n=name,
        a=active,
    )
    require(product)
    return product


async def page(db, store, offset, limit):
    return await rows(
        db,
        "select * from products where store=:s order by sku offset :o limit :l",
        s=store,
        o=offset,
        l=limit,
    )
