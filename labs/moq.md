# 综合题参考解法（尚未并入主程序）

1. 接 v8 新增迁移，执行 ALTER TABLE products ADD COLUMN moq integer NOT NULL DEFAULT 1 CHECK (moq>0)。演示 M 码设 30，修改时同步 rev+1。多供应商时应改用供应商、SKU 联合键。
2. 在 app/domain.py 写纯函数 apply_moq(base,moq)，返回 max(base,moq) if base>0 else 0。先算净需求再应用下限。起订量并非包装倍数，31 仍应为 31。
3. app/agent.py 的 suggest 加 include_moq_reason: bool=True，参数只影响解释，不允许模型自填起订量。app/purchase.py 的 snapshot 从 products 查询 moq 并存 base、moq、qty、原因和修订号。展示“净需 22 件，供应商起订 30 件，本次建议 30 件”。
4. current 的整份比较会拦住起订量变更。批准后只给 incoming 增加最终值。tests/test_purchase.py 加预览后把 30 改 31 的用例，预期 409、零采购单。
5. 在独立测试库运行 uv run python verify.py。再复制 evaluation/cases.json 建第二版，新增 0、22、30、31 边界，更新审批后数据库预期为在途 30，现货 6。对照旧评测结果解释变化。
