"""按退货明细对账。历史超退保留原始流水，冻结继续退货，交人工复核。"""

from alembic import op

revision = "v9"
down_revision = "v8"


def upgrade():
    op.execute("""create view refund_audit as
    select s.id,s.store,s.sku,s.qty,s.returned,coalesce(sum(r.qty),0) as actual
    from sales s left join refunds r on r.sale=s.id group by s.id""")
    op.execute("""update sales s set returned=a.actual from refund_audit a
    where a.id=s.id and a.actual<=a.qty and a.returned is distinct from a.actual""")
    op.execute(
        "alter table runs add column outcome text, add column preview_id text references previews, add column finished timestamptz"
    )
