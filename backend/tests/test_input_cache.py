"""模型输入缓存 —— **要求集 / 证据集**命中即复用 ✓ ✓

## 为什么测这个 ✓ ✓

PRD §上线门槛第 2 条：「同一输入连跑三次，极差不大于 8 的比例不低于 90%」。
实测（`docs/V3.1-稳定性实测报告.md` §2）把方差拆成两半：

| 来源 | 方差 | 修法 |
|---|---|---|
| 上游（结构化 + 抽证，**2 次模型调用**） | **5.28 分** | **本文件** ✓ ✓ |
| 判定（21 次模型调用） | 5.22 分 | 修法 ①（`model_judging`）✓ ✓ |

上游那 5.28 分的根因：**同一份 JD 每次结构化出来的要求集都不一样**
⇒ 要求集哈希每次都变 ⇒ 权重档案**永远对不上**
⇒ PRD §权重第 4 条「同一 jd_hash 不重算」在生产上**根本不成立** ✓ ✗。

⇒ 要求集按 `jd_hash` 缓存、证据集按 `resume_hash` 缓存，命中即复用 ✓ ✓。

## 本文件守的三条 ✓ ✓

1. **命中 ⇒ 不调模型** ✓ ✓（省 2 次调用，上游方差归零 ✓ ✓）
2. **缓存的是「对齐前」的要求集** ✓ ✓
   （对齐会改写 `capability`；存对齐后的 ⇒ 再对齐挂靠到别的标签 ⇒ 分数变了 ✓ ✗）
3. **降级兜底的结果不进缓存** ✓ ✓
   （缓存兜底结果 ⇒ 以后永远不再重试模型 ✓ ✗）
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
from app.services.analysis import run_analysis  # noqa: E402
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.input_cache import (  # noqa: E402
    KIND_JD_REQUIREMENTS,
    KIND_RESUME_EVIDENCES,
    load_jd_requirements,
    load_resume_evidences,
    store_jd_requirements,
    store_resume_evidences,
)
from app.services.structuring import StructuredRequirement  # noqa: E402

import app.main  # noqa: F401,E402  —— 触发模型注册
from test_pipeline import (  # noqa: E402
    EVIDENCE,
    JD,
    RESUME,
    STRUCTURED,
    FakeLLM,
)


# ---------------------------------------------------------------- 夹具


@pytest.fixture()
def db():
    """内存 SQLite —— 与 `test_interception_log.py` 同一套做法 ✓ ✓"""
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


@pytest.fixture()
def index():
    """一个小词表 —— 与 `test_pipeline.py` 同一份 ✓ ✓"""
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
        TagEntry(
            id=3, name="Docker容器化", family_id="后端开发",
            desc="容器化部署",
            required_signals=["Docker", "Kubernetes", "容器"],
        ),
    ])


def _llm():
    return FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)


def _pre_alignment(result):
    """把快照还原成要求对象 —— **对齐前**的那一份 ✓ ✓"""
    return [StructuredRequirement(**row) for row in result.structured_requirements]


# ---------------------------------------------------------------- 编排层


class TestCachedUpstreamSkipsTheModel:
    """**命中缓存 ⇒ 那两次模型调用不发生** ✓ ✓"""

    def test_a_cached_requirement_set_skips_the_structuring_call(self, index):
        """⚠️ **变异复现** ✓ ✓ —— 去掉「命中就复用」这段，
        `structuring_calls` 会从 0 变回 1 ✓ ✗。
        """
        base = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)

        llm = _llm()
        run_analysis(JD, RESUME, llm, index, stability_enabled=False,
                     stored_requirements=_pre_alignment(base))
        assert llm.structuring_calls == 0

    def test_a_cached_evidence_set_skips_the_extraction_call(self, index):
        """⚠️ **变异复现** ✓ ✓"""
        base = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)

        llm = _llm()
        run_analysis(JD, RESUME, llm, index, stability_enabled=False,
                     stored_evidences=base.evidences)
        assert llm.evidence_calls == 0

    def test_the_reuse_is_visible_in_the_notes(self, index):
        """复用**不许静默** ✓ ✓ —— notes 里要看得见 ✓ ✓。"""
        base = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)

        again = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                             stored_requirements=_pre_alignment(base),
                             stored_evidences=base.evidences)
        assert any("已复用该 JD 的结构化要求集" in n for n in again.notes)
        assert any("已复用该简历的证据集" in n for n in again.notes)


class TestTheSnapshotIsTakenBeforeAlignment:
    """⚠️ **要求集快照必须在「对齐之前」取** ✓ ✓

    对齐会改写 `capability`（换成词表标签名）与 `signals`（回填证据信号），
    而对齐的检索查询串是 `retrieval_query(r.capability, r.text)`
    ⇒ 存对齐后的 ⇒ 再对齐时挂靠到**另一个标签** ⇒ 信号变了 ⇒ 分数变了 ✓ ✗。
    """

    def test_the_snapshot_has_no_aligned_signals(self, index):
        result = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)
        assert result.structured_requirements
        assert all(not row.get("signals") for row in result.structured_requirements)

    def test_the_snapshot_keeps_the_capability_hint(self, index):
        """**capability 也必须是「对齐前」的** ✓ ✓

        对齐会把它换成**词表标签名** ✓ ✓ ⇒ 拿标签名再对齐，
        检索查的是标签名而不是原始能力名 ⇒ 可能挂靠到**另一个标签** ✓ ✗
        ⇒ 信号全集变了 ⇒ 命中数变了 ⇒ 分数变了 ✓ ✗。

        ⚠️ **变异复现** ✓ ✓ —— 快照挪到对齐之后取，这条立刻红 ✓ ✗。
        """
        result = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)
        hints = {r["capability_hint"] for r in STRUCTURED["requirements"]}
        assert {row["capability"] for row in result.structured_requirements} == hints

    def test_the_reused_set_is_aligned_the_same_way(self, index):
        """复用后对齐结果必须与第一次**逐条相同** ✓ ✓

        ⚠️ **变异复现** ✓ ✓ —— 把快照改成「对齐后」的，
        复用时就会拿标签名去检索 ⇒ 挂靠到别的标签 ⇒ 这条断言变红 ✓ ✗。
        """
        base = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)

        again = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                             stored_requirements=_pre_alignment(base))

        def shape(result):
            return [
                (r.req_code, r.capability, r.capability_tag_id, tuple(r.signals))
                for r in result.requirements
            ]
        assert shape(again) == shape(base)

    def test_the_requirement_set_hash_is_stable_across_runs(self, index):
        """**要求集哈希逐位相同** ⇒ 权重档案真的能复用 ✓ ✓

        PRD §权重第 4 条：「同一 jd_hash 只允许一条记录，
        重复提交命中即返回既有权重，**不重算**」。
        """
        base = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)
        again = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False,
                             stored_requirements=_pre_alignment(base))
        assert again.requirement_set_hash == base.requirement_set_hash

    def test_the_weight_profile_is_reused_when_the_hash_matches(self, index):
        """命中缓存后权重档案**真的被复用** ✓ ✓
        —— notes 里要写「权重不重算」✓ ✓。
        """
        base = run_analysis(JD, RESUME, _llm(), index, stability_enabled=False)
        stored = {r.req_code: r.weight for r in base.requirements}

        again = run_analysis(
            JD, RESUME, _llm(), index, stability_enabled=False,
            stored_requirements=_pre_alignment(base),
            stored_weights=stored,
            stored_requirement_set_hash=base.requirement_set_hash,
        )
        assert any("权重不重算" in n for n in again.notes)


class TestDegradedResultsAreNotCached:
    """⚠️ **降级兜底的结果不进缓存** ✓ ✓

    结构化失败时退回规则匹配 —— 那是「模型这次没调成」的临时结果。
    缓存它 ⇒ 以后每次都直接用兜底 ⇒ **永远不再重试模型** ✓ ✗。
    """

    def test_a_failed_structuring_is_not_cacheable(self, index):
        class _BoomLLM(FakeLLM):
            def chat_json(self, system, user, schema_hint="", temperature=0.0,
                          timeout=None):
                if "拆解成结构化的要求清单" in system:
                    raise RuntimeError("模型挂了")
                return super().chat_json(
                    system, user, schema_hint, temperature, timeout)

        result = run_analysis(JD, RESUME, _BoomLLM(
            structuring=STRUCTURED, evidence=EVIDENCE),
            index, stability_enabled=False)
        assert result.degraded is True
        assert result.structure_cacheable is False

    def test_a_failed_extraction_is_not_cacheable(self, index):
        class _BoomLLM(FakeLLM):
            def chat_json(self, system, user, schema_hint="", temperature=0.0,
                          timeout=None):
                if "抽取**可验证的证据**" in system:
                    raise RuntimeError("模型挂了")
                return super().chat_json(
                    system, user, schema_hint, temperature, timeout)

        result = run_analysis(JD, RESUME, _BoomLLM(
            structuring=STRUCTURED, evidence=EVIDENCE),
            index, stability_enabled=False)
        assert result.degraded is True
        assert result.evidence_cacheable is False


# ---------------------------------------------------------------- 缓存服务


class TestInputCacheService:
    """存取本身 —— **存取错了，上面那些用例全白搭** ✓ ✓"""

    def test_requirements_round_trip(self, db):
        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java 开发", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="Java后端开发", signals=["Java", "Spring"], rubric={},
        )
        store_jd_requirements(db, "hash-1", [req])
        db.commit()

        got = load_jd_requirements(db, "hash-1")
        assert got is not None
        assert len(got) == 1
        assert got[0].req_code == "R01"
        assert got[0].capability == "Java后端开发"
        assert got[0].signals == ["Java", "Spring"]

    def test_evidences_round_trip(self, db):
        ev = EvidenceBlock(
            ev_code="E01", raw_quote="使用 Java 开发订单系统", source="工作经历",
            time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True},
            role="主导", action="开发订单系统", tech="Java",
            result_quant="P99 从 800ms 降到 120ms",
        )
        store_resume_evidences(db, "hash-2", [ev])
        db.commit()

        got = load_resume_evidences(db, "hash-2")
        assert got is not None
        assert got[0].ev_code == "E01"
        assert got[0].raw_quote == "使用 Java 开发订单系统"
        assert got[0].time_range["recent_3y"] is True
        assert got[0].result_quant == "P99 从 800ms 降到 120ms"

    def test_a_miss_returns_none(self, db):
        assert load_jd_requirements(db, "没有这条") is None
        assert load_resume_evidences(db, "没有这条") is None

    def test_the_two_kinds_do_not_share_a_row(self, db):
        """**要求集与证据集不许串** ✓ ✓ —— 键里带着 kind ✓ ✓。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java 开发", level="core",
            paragraph="要求段", wording="优先", count=1, rubric={},
        )
        store_jd_requirements(db, "同一个哈希", [req])
        store_resume_evidences(db, "同一个哈希", [])
        db.commit()

        assert load_jd_requirements(db, "同一个哈希") is not None
        # 证据集那条是空集 ⇒ 存不进去 ⇒ 读出来也是没有 ✓ ✓
        assert load_resume_evidences(db, "同一个哈希") is None

    def test_one_row_per_kind_and_hash(self, db):
        """**同一 (kind, hash) 只允许一条** ✓ ✓
        —— PRD §权重第 4 条的同一个精神 ✓ ✓。
        """
        from app.models.cache import ModelInputCache

        r1 = StructuredRequirement(
            req_code="R01", text="一", level="core", paragraph="要求段",
            wording="优先", count=1, rubric={},
        )
        r2 = StructuredRequirement(
            req_code="R01", text="二", level="core", paragraph="要求段",
            wording="优先", count=1, rubric={},
        )
        store_jd_requirements(db, "同一个哈希", [r1])
        db.commit()
        store_jd_requirements(db, "同一个哈希", [r2])
        db.commit()

        rows = db.query(ModelInputCache).filter(
            ModelInputCache.kind == KIND_JD_REQUIREMENTS).all()
        assert len(rows) == 1
        assert load_jd_requirements(db, "同一个哈希")[0].text == "二"

    def test_a_payload_that_no_longer_fits_is_treated_as_a_miss(self, db):
        """**结构改过 ⇒ 当作没命中** ✓ ✓
        —— 宁可重跑一次模型，也不要拿一份对不上的要求集去算分数 ✓ ✗。
        """
        from app.models.cache import ModelInputCache

        db.add(ModelInputCache(
            kind=KIND_JD_REQUIREMENTS,
            content_hash="老数据",
            payload=[{"req_code": "R01", "一个早就删掉的字段": 1}],
        ))
        db.commit()
        assert load_jd_requirements(db, "老数据") is None
