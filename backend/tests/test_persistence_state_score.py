"""落库校验器 —— state ↔ score 一一对应（PRD §三态判定）

PRD §三态判定：「state 与 score 一一对应，**落库校验器强制检查**
（满足↔{3,4,5}，部分满足↔{1,2}，未证明↔null）」。

**今天生产路径上一次都没调过这个校验器**（终审 I-4）——
`validate_state_score` 只被测试调用；
`analysis.py` 那句「否则落库校验器会拦下」的注释，引用的是一个**不存在的守卫**。

这个用例把守卫接上并钉住它的行为：

- 不匹配 → **降级为「简历未证明」并留痕**，**不抛异常**
  （抛异常会让整份分析失败，用户什么都看不到 —— 终审 I-4 的取舍）；
- 匹配 → 原样落库。
"""

import os
import sys
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import Base  # noqa: E402
from app.models.analysis import Judgement, ReportSnapshot  # noqa: E402
from app.services.analysis import AnalysisResult  # noqa: E402
from app.services.judging import (  # noqa: E402
    UNPROVEN_MISSING,
    UNPROVEN_REASON,
    JudgementOutcome,
)
from app.services.persistence import persist_analysis  # noqa: E402
from app.services.scoring import AggregateResult  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402

import app.main  # noqa: F401,E402  —— 触发模型注册


@pytest.fixture()
def db():
    """内存 SQLite —— 建出全部表（与 `test_analysis_id_space.py` 同一套做法）"""
    import app.models  # noqa: F401
    eng = create_engine("sqlite:///:memory:")
    with _sqlite_bigint_pk():
        Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng)
    s = Session()
    try:
        yield s
    finally:
        s.close()
        eng.dispose()


@contextmanager
def _sqlite_bigint_pk():
    """让 BigInteger 主键在 SQLite 上能自增（只在这个夹具里，用完还原）。"""
    from sqlalchemy import BigInteger, Integer

    patched = []
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if col.primary_key and isinstance(col.type, BigInteger):
                patched.append((col, col.type))
                col.type = BigInteger().with_variant(Integer, "sqlite")
    try:
        yield
    finally:
        for col, original in patched:
            col.type = original


def _result(state: str, score, req_code="R01") -> AnalysisResult:
    """造一份最小可落库的分析结果（判定结果故意做成 state/score 不匹配）。"""
    req = StructuredRequirement(
        req_code=req_code, text="熟悉 Java 开发", level="core",
        paragraph="要求段", wording="优先", count=1,
        signals=["Java"], rubric={},
    )
    judgement = JudgementOutcome(
        req_code=req_code, state=state, score=score,
        reason="理由", missing="缺失点",
        hit_signal_count=1,
        search_trace={"hits_basis": "命中 1 项"},
    )
    return AnalysisResult(
        requirements=[req],
        weights=[1.0],
        weight_details=[{}],
        evidences=[],
        judgements=[judgement],
        aggregate=AggregateResult(score=50.0, coverage=1.0),
        jd_hash="jd-hash",
        resume_hash="resume-hash",
        requirement_set_hash="req-set-hash",
    )


class TestStateScoreIsCheckedOnPersist:
    def test_a_mismatched_judgement_is_degraded_not_written_as_is(self, db):
        """**不匹配不许原样落库** —— 满足↔{3,4,5}，2 分不属于「满足」。"""
        result = _result("满足", 2)

        report_id = persist_analysis(db, user_id=1, result=result,
                                     jd_text="JD", resume_text="简历")

        row = db.query(Judgement).filter(
            Judgement.report_id == report_id).first() \
            if hasattr(Judgement, "report_id") else None
        if row is None:
            rows = db.query(Judgement).all()
            assert len(rows) == 1
            row = rows[0]
        assert row.state == "简历未证明"
        assert row.score is None

    def test_the_degradation_leaves_a_trace(self, db):
        """降级要**留痕** —— 否则事后没人知道这一条被改过。"""
        result = _result("满足", 2)

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(Judgement).all()[0]
        trace = row.search_trace or {}
        assert "state_score_degraded" in trace, trace

    def test_a_matching_judgement_is_written_as_is(self, db):
        """**匹配的不许动** —— 校验器不是降级器。"""
        result = _result("部分满足", 2)

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(Judgement).all()[0]
        assert row.state == "部分满足"
        assert row.score == 2
        assert "state_score_degraded" not in (row.search_trace or {})

    def test_the_report_is_still_produced(self, db):
        """**不许抛异常** —— 抛异常会让整份分析失败，用户什么都看不到。

        降级丢掉分数，但保住报告（终审 I-4 的取舍）。
        """
        result = _result("满足", 2)

        report_id = persist_analysis(db, user_id=1, result=result,
                                     jd_text="JD", resume_text="简历")

        report = db.query(ReportSnapshot).filter(
            ReportSnapshot.id == report_id).first()
        assert report is not None


class TestTheDegradationRewritesTheCopy:
    """降级时**文案也要一起降**（终审复审 N-1）。

    只降状态不降文案，落库行就是
    「简历未证明」配「有明确证据支持：主导，命中 4 项信号」——
    报告页上状态、正文、缺失三处自相矛盾。
    """

    def test_the_persisted_row_keeps_no_satisfied_tier_copy(self, db):
        result = _result("满足", 2)
        result.judgements[0].reason = "有明确证据支持：主导，命中 4 项信号"
        result.judgements[0].missing = "缺少可量化的成果或达标的规模证明"

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(Judgement).all()[0]
        assert row.state == "简历未证明"
        assert row.score is None
        assert "有明确证据支持" not in (row.reason or "")
        assert "缺少可量化的成果" not in (row.missing or "")
        assert row.reason == UNPROVEN_REASON
        assert row.missing == UNPROVEN_MISSING

    def test_the_degradation_trace_is_still_written(self, db):
        """降级留痕不许被这次修复弄丢。"""
        result = _result("满足", 2)

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(Judgement).all()[0]
        assert "state_score_degraded" in (row.search_trace or {})
