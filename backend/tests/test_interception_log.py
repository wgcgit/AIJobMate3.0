"""拦截日志要**查得到** —— PRD §上线门槛第 3 条

PRD §上线门槛第 3 条：「编造证据进入报告的数量为零，**拦截日志可查**」。

**前半条早就成立** ✓ ✓ —— 引用逐字回查，对不上就剔除（`evidence.py` 的
`notes`，验收用例 6 钉着）✓ ✓。

**后半条以前不成立** ✓ ✗ —— 那批 notes：
- `ReportSnapshot` **没有 notes 列** ✓ ✗ → **不落库** ✓ ✗；
- API 响应**没有 notes 字段** ✓ ✗ → **不进响应** ✓ ✗；
- `analysis.py` 里**一行 `logger.` 都没有** ✓ ✗ → **不打算志** ✓ ✗。

⇒ **拦截了，却查不到** ✓ ✗。

这一波把三处都接上 ✓ ✓，并给「阶段级耗时」也留了落库的位置
（端到端 95 分位 ≤90 秒那条目标，**没有分解就优化不了** ✓ ✗）。
"""

import os
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import Base  # noqa: E402
from app.models.analysis import ReportSnapshot  # noqa: E402
from app.services.analysis import AnalysisResult  # noqa: E402
from app.services.judging import JudgementOutcome  # noqa: E402
from app.services.persistence import persist_analysis  # noqa: E402
from app.services.scoring import AggregateResult  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402

import app.main  # noqa: F401,E402  —— 触发模型注册


@pytest.fixture()
def db():
    """内存 SQLite —— 建出全部表（与 `test_persistence_state_score.py` 同一套做法）"""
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


def _result(notes=None, stage_timings=None) -> AnalysisResult:
    """造一份最小可落库的分析结果。"""
    req = StructuredRequirement(
        req_code="R01", text="熟悉 Java 开发", level="core",
        paragraph="要求段", wording="优先", count=1,
        signals=["Java"], rubric={},
    )
    judgement = JudgementOutcome(
        req_code="R01", state="满足", score=3,
        reason="理由", missing=None,
        hit_signal_count=1,
        search_trace={},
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
        notes=list(notes or []),
        stage_timings=dict(stage_timings or {}),
    )


class TestTheInterceptionNoteIsPersisted:
    """**拦截记录要落库** ✓ ✓ —— 不落库就等于没有 ✓ ✗"""

    def test_the_note_reaches_the_snapshot_row(self, db):
        result = _result(notes=["第 3 条证据的引用未能在简历中回查，已剔除"])

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(ReportSnapshot).first()
        assert row.notes == ["第 3 条证据的引用未能在简历中回查，已剔除"]

    def test_the_notes_are_capped(self, db):
        """**notes 要有上限** ✓ ✓ —— 每条证据都可能产生一条 ✓ ✗
        → 不封顶会把快照撑大 ✓ ✗。前 50 条 ✓ ✓。"""
        result = _result(notes=[f"第 {i} 条被剔除" for i in range(80)])

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(ReportSnapshot).first()
        assert len(row.notes) == 50
        assert row.notes[0] == "第 0 条被剔除"

    def test_the_stage_timings_reach_the_snapshot_row(self, db):
        """**阶段耗时要落库** ✓ ✓ —— 没有分解就优化不了 90 秒 ✓ ✗"""
        result = _result(stage_timings={"structuring": 1.5, "judging": 12.25})

        persist_analysis(db, user_id=1, result=result,
                         jd_text="JD", resume_text="简历")

        row = db.query(ReportSnapshot).first()
        assert row.stage_timings == {"structuring": 1.5, "judging": 12.25}


class TestTheReportResponseCarriesThem:
    """**报告接口要带出来** ✓ ✓ —— 落库了但接口不返回 ⇒ 页面还是查不到 ✓ ✗"""

    def _resp(self, **kw):
        from app.api.v1.analysis import build_report_response

        report = SimpleNamespace(
            id=7, score=50.0, coverage=0.8, band=None, stability=None,
            high_cost=0, degraded=0,
            notes=["第 1 条证据的引用未能在简历中回查，已剔除"],
            stage_timings={"judging": 9.5},
            **kw,
        )
        return build_report_response(report=report, reqs=[], judgements=[],
                                     evidences=[], job_id=7)

    def test_the_notes_are_in_the_response(self):
        assert self._resp().notes == [
            "第 1 条证据的引用未能在简历中回查，已剔除"
        ]

    def test_the_stage_timings_are_in_the_response(self):
        assert self._resp().stage_timings == {"judging": 9.5}

    def test_an_old_row_without_notes_does_not_break_the_response(self):
        """**老数据行没有这两列** ✓ ✓ —— 迁移之前落的行就是那样 ✓ ✓
        → 接口不能因此炸 ✓ ✗（炸了 = 整个报告页打不开 ✓ ✗）。"""
        report = SimpleNamespace(
            id=7, score=50.0, coverage=0.8, band=None, stability=None,
            high_cost=0, degraded=0, notes=None, stage_timings=None,
        )
        from app.api.v1.analysis import build_report_response

        resp = build_report_response(report=report, reqs=[], judgements=[],
                                     evidences=[], job_id=7)
        assert resp.notes == []
        assert resp.stage_timings == {}


class TestTheSchemaPatchKeepsBothColumns:
    """**补丁表不能被悄悄删掉** ✓ ✓"""

    def test_both_columns_are_in_the_patch_list(self):
        from app.data.schema_patch import PATCHES

        pairs = {(t, c) for t, c, _ in PATCHES}
        assert ("report_snapshots", "notes") in pairs
        assert ("report_snapshots", "stage_timings") in pairs

    def test_the_patch_is_idempotent(self):
        """**幂等** ✓ ✓ —— 每次启动都会跑 ✓ ✓ → 跑第二遍必须什么都不做 ✓ ✓"""
        from app.data.schema_patch import _column_exists, apply_patches

        eng = create_engine("sqlite:///:memory:")
        try:
            with eng.begin() as conn:
                conn.exec_driver_sql(
                    "CREATE TABLE report_snapshots (id INTEGER PRIMARY KEY)"
                )
                conn.exec_driver_sql(
                    "ALTER TABLE report_snapshots ADD COLUMN notes JSON"
                )
                conn.exec_driver_sql(
                    "ALTER TABLE report_snapshots ADD COLUMN stage_timings JSON"
                )
            # 两列都在 ⇒ 不该再补任何东西
            assert apply_patches(eng) == []
            with eng.connect() as conn:
                assert _column_exists(eng, "report_snapshots", "notes")
                assert _column_exists(eng, "report_snapshots", "stage_timings")
        finally:
            eng.dispose()
