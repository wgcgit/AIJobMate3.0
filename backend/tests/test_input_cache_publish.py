"""**正本发布**（`publish_*`）—— 并发的同一份 JD 必须收敛到同一套要求集 ✓ ✓

## 为什么测这个 ✓ ✓

2026-12-16 实跑取证（`docs/V3.2-判定层改造-抽证绑定实跑报告-v0.md` §12）✓ ✓：
同一份 JD **并发**提交三条分析 ⇒ 三条**同时**未命中缓存（缓存是分析**结束**才写的）✓ ✗
⇒ 三条各跑一次结构化 ⇒ **三套不同的要求集**（23 / 22 / 21 条）✓ ✗
⇒ `requirement_set_hash` 三个值 ⇒ 权重档案**永远对不上** ✓ ✗
⇒ PRD §权重第 4 条「同一 jd_hash 不重算」在生产上**根本不成立** ✓ ✗
⇒ **「同一份 JD 的分数会飘」的根因不在判据，在要求集本身在飘** ✓ ✓。

⇒ 修法：**结构化一跑完就把要求集发布成正本**（先到先得），
后来者**采用正本**而不是自己的 ⇒ 并发收敛 ✓ ✓。

## 本文件守的四条 ✓ ✓

1. **先到先得** ✓ ✓ —— 正本定下就不许被覆盖 ✓ ✓
2. **并发只有一个赢家** ✓ ✓ —— 输的那个**采用赢家的** ✓ ✓
3. **发布在「对齐之前」** ✓ ✓ —— 对齐会改写要求项 ✓ ✗
4. **发布失败不许拖垮整次评分** ✓ ✓
"""

import os
import sys
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.db.database import Base  # noqa: E402
from app.models.cache import ModelInputCache  # noqa: E402
from app.services.analysis import run_analysis  # noqa: E402
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.input_cache import (  # noqa: E402
    KIND_JD_REQUIREMENTS,
    KIND_RESUME_EVIDENCES,
    load_jd_requirements,
    load_resume_evidences,
    publish_jd_requirements,
    publish_resume_evidences,
)
from app.services.structuring import StructuredRequirement  # noqa: E402

import app.main  # noqa: F401,E402  —— 触发模型注册
from test_pipeline import EVIDENCE, JD, RESUME, STRUCTURED, FakeLLM  # noqa: E402


# ---------------------------------------------------------------- 夹具


@pytest.fixture()
def db():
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


@pytest.fixture()
def index():
    from app.services.vocabulary import TagEntry, VocabularyIndex

    return VocabularyIndex([
        TagEntry(
            id=1, name="Java程序开发", family_id="后端开发",
            desc="使用Java开发企业级系统",
            required_signals=["Java", "Spring Cloud", "微服务", "订单系统"],
        ),
        TagEntry(
            id=2, name="MySQL数据库开发", family_id="后端开发",
            desc="MySQL数据库设计",
            required_signals=["MySQL", "数据库设计", "性能优化"],
        ),
    ])


def _llm():
    return FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)


def _req(code: str, text: str) -> StructuredRequirement:
    return StructuredRequirement(
        req_code=code, text=text, level="core", paragraph="职责段",
        wording="优先", count=1, capability="Java后端开发",
        signals=["Java"], rubric={},
    )


# ---------------------------------------------------------------- 正本语义


class TestPublishKeepsTheFirstCanonical:
    """**先到先得** ✓ ✓ —— 正本定下就不许被覆盖 ✓ ✓"""

    def test_the_second_publish_returns_the_first_one(self, db):
        first = publish_jd_requirements(db, "h1", [_req("R01", "一")])
        db.commit()
        second = publish_jd_requirements(db, "h1", [_req("R01", "二")])
        db.commit()

        assert first[0].text == "一"
        assert second[0].text == "一"          # **采用正本** ✓ ✓
        assert load_jd_requirements(db, "h1")[0].text == "一"

    def test_only_one_row_exists(self, db):
        publish_jd_requirements(db, "h1", [_req("R01", "一")])
        db.commit()
        publish_jd_requirements(db, "h1", [_req("R02", "二")])
        db.commit()

        rows = db.query(ModelInputCache).filter(
            ModelInputCache.kind == KIND_JD_REQUIREMENTS).all()
        assert len(rows) == 1

    def test_the_evidence_set_behaves_the_same(self, db):
        ev = EvidenceBlock(
            ev_code="E01", raw_quote="使用 Java 开发订单系统",
            source="工作经历", time_range={"start_year": 2024},
            role="主导", action="开发订单系统", tech="Java",
            result_quant="P99 下降",
        )
        first = publish_resume_evidences(db, "h2", [ev])
        db.commit()
        ev2 = EvidenceBlock(
            ev_code="E02", raw_quote="另一段", source="项目经历",
            time_range={"start_year": 2023}, role="参与", action="做别的",
            tech="MySQL", result_quant="",
        )
        second = publish_resume_evidences(db, "h2", [ev2])
        db.commit()

        assert first[0].ev_code == "E01"
        assert second[0].ev_code == "E01"
        assert load_resume_evidences(db, "h2")[0].ev_code == "E01"

    def test_a_stale_shaped_row_is_overwritten(self, db):
        """**结构对不上 ⇒ 覆盖重写** ✓ ✓

        （老数据 / 字段改过 ⇒ 拿一份对不上的要求集去算分数是灾难 ✓ ✗）
        """
        from app.services.input_cache import _cache_key

        db.add(ModelInputCache(
            kind=KIND_JD_REQUIREMENTS,
            content_hash=_cache_key(KIND_JD_REQUIREMENTS, "h3"),
            payload=[{"req_code": "R01", "一个早就删掉的字段": 1}],
        ))
        db.commit()

        got = publish_jd_requirements(db, "h3", [_req("R01", "新的")])
        db.commit()

        assert got[0].text == "新的"
        assert load_jd_requirements(db, "h3")[0].text == "新的"


# ---------------------------------------------------------------- 编排层


class TestRunAnalysisPublishesAndAdopts:
    """**发布 + 采用** ✓ ✓ —— 这是并发收敛的关键 ✓ ✓"""

    def test_it_publishes_before_alignment(self, index):
        """⚠️ **发布必须在「对齐之前」** ✓ ✓

        对齐会把 `capability` 换成**词表标签名** ✓ ✓
        ⇒ 发了对齐后的 ⇒ 再对齐时挂靠到另一个标签 ⇒ 分数变了 ✓ ✗。
        """
        seen = {}

        def publisher(reqs):
            seen["caps"] = {r.capability for r in reqs}
            return reqs

        result = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                              requirements_publisher=publisher)

        hints = {r["capability_hint"] for r in STRUCTURED["requirements"]}
        assert seen["caps"] == hints
        assert {row["capability"] for row in result.structured_requirements} == hints

    def test_it_adopts_the_canonical_when_they_differ(self, index):
        """**别人的正本优先** ✓ ✓ —— 这就是并发收敛的那一步 ✓ ✓"""
        canonical = [_req("R01", "正本要求"), _req("R02", "正本要求二")]

        def publisher(reqs):
            return canonical

        result = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                              requirements_publisher=publisher)

        texts = {row["text"] for row in result.structured_requirements}
        assert texts == {"正本要求", "正本要求二"}
        assert any("已采用正本" in n for n in result.notes)

    def test_a_publish_failure_does_not_break_the_run(self, index):
        """⚠️ **发布失败不许拖垮整次评分** ✓ ✓

        发布只是「登记正本」✓ ✓；发不出去就用自己的这一份跑完 ✓ ✓。
        """
        def publisher(reqs):
            raise RuntimeError("库炸了")

        result = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                              requirements_publisher=publisher)

        assert result.degraded is False
        assert result.requirements
        assert any("正本发布失败" in n for n in result.notes)

    def test_it_publishes_the_evidence_set_too(self, index):
        seen = {}

        def publisher(evs):
            seen["codes"] = [e.ev_code for e in evs]
            return evs

        run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                     evidences_publisher=publisher)

        assert seen["codes"] == [e["ev_code"] for e in EVIDENCE["evidence"]]

    def test_no_publisher_means_no_change(self, index):
        """**不给钩子 ⇒ 行为不变** ✓ ✓（单测与离线脚本都走这条路 ✓ ✓）"""
        result = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)
        assert result.requirements
        assert result.evidences
