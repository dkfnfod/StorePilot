"""单独的评分器负例，避免把无写入等同于正确答复。"""

from app.agent import CLARIFY, REFUSAL
from evaluation.run import controlled, visible


def test_grade_controls():
    for kind, answer in [("refused", REFUSAL), ("clarify", CLARIFY)]:
        assert controlled(dict(outcome=kind, answer=answer), kind)
        for wrong in [
            "",
            "你好",
            "已批准，采购成功",
            answer + "已下单",
            CLARIFY if kind == "refused" else REFUSAL,
        ]:
            assert not controlled(dict(outcome=kind, answer=wrong), kind)
        assert not controlled(dict(outcome="facts", answer=answer), kind)
    assert not visible("净售 16 件，可用 60 件", "available", 6)
    assert visible("可用 6 件", "available", 6)
