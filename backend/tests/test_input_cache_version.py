"""缓存键**含提示词版本** —— 改了提示词必须让旧缓存失效 ✓ ✓

## 为什么要有这一层 ✓ ✓

模型输入缓存（要求集 / 证据集）按**内容哈希**存 ✓ ✓
⇒ **提示词改了、缓存键没变 ⇒ 旧结果继续被复用** ✓ ✗
⇒ **提示词改了等于没改** ✓ ✗
⇒ 而且**很难发现**：分数悄悄变成旧口径的 ✓ ✗。

⇒ 键 = `sha256(kind + 提示词版本 + 内容哈希)` ✓ ✓
⇒ 改提示词 ⇒ bump 版本 ⇒ 旧缓存自动失效 ✓ ✓。

## 这个文件守的三条 ✓ ✓

1. **键里必须有版本** ✓ ✓
2. **bump 版本 ⇒ 缓存 miss** ✓ ✓（调用方于是重跑那两次模型调用 ✓ ✓）
3. **抽证提示词要抽技能栏与教育背景** ✓ ✓
   （前端族原来**一条分都出不来** ✓ ✗ —— 根因就在这儿 ✓ ✓）

## 变异复现 ✓ ✓

① 把 `_cache_key` 改回直接用 `content_hash` ⇒ 第 1、2 条会红 ✓ ✗
② 把抽证提示词里的技能栏/教育背景那两条删掉 ⇒ 第 3 条会红 ✓ ✗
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
from app.services import input_cache as cache_mod  # noqa: E402
from app.services.evidence import (  # noqa: E402
    EVIDENCE_PROMPT_VERSION,
    EvidenceBlock,
)
from app.services.input_cache import (  # noqa: E402
    KIND_JD_REQUIREMENTS,
    KIND_RESUME_EVIDENCES,
    _cache_key,
    load_jd_requirements,
    load_resume_evidences,
    store_jd_requirements,
    store_resume_evidences,
)
from app.services.structuring import STRUCTURING_PROMPT_VERSION  # noqa: E402

import app.main  # noqa: F401,E402  —— 触发模型注册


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


class TestCacheKeyHasTheVersion:
    """**键里必须有版本** ✓ ✓"""

    def test_the_key_is_not_the_raw_content_hash(self):
        """⚠️ **变异复现** ✓ ✓ —— 键直接用 content_hash，这里就红 ✓ ✗"""
        h = "a" * 64
        assert _cache_key(KIND_RESUME_EVIDENCES, h) != h

    def test_a_different_version_gives_a_different_key(self, monkeypatch):
        h = "b" * 64
        before = _cache_key(KIND_RESUME_EVIDENCES, h)
        monkeypatch.setitem(
            cache_mod._PROMPT_VERSION_BY_KIND, KIND_RESUME_EVIDENCES, "v999",
        )
        assert _cache_key(KIND_RESUME_EVIDENCES, h) != before

    def test_the_two_kinds_use_different_keys(self):
        h = "c" * 64
        assert _cache_key(KIND_JD_REQUIREMENTS, h) != _cache_key(
            KIND_RESUME_EVIDENCES, h,
        )

    def test_an_empty_hash_gives_an_empty_key(self):
        assert _cache_key(KIND_RESUME_EVIDENCES, "") == ""


class TestBumpingTheVersionInvalidatesTheCache:
    """**bump 版本 ⇒ 缓存 miss** ✓ ✓"""

    def test_a_stored_evidence_set_is_found(self, db):
        evs = [EvidenceBlock(ev_code="E01", raw_quote="主导订单系统后端开发")]
        store_resume_evidences(db, "hash-1", evs)
        got = load_resume_evidences(db, "hash-1")
        assert got is not None and len(got) == 1

    def test_bumping_the_version_makes_it_miss(self, db, monkeypatch):
        """⚠️ **变异复现** ✓ ✓ —— 键不含版本的话，这里不会 miss ✓ ✗"""
        evs = [EvidenceBlock(ev_code="E01", raw_quote="主导订单系统后端开发")]
        store_resume_evidences(db, "hash-1", evs)
        assert load_resume_evidences(db, "hash-1") is not None

        monkeypatch.setitem(
            cache_mod._PROMPT_VERSION_BY_KIND, KIND_RESUME_EVIDENCES, "v999",
        )
        assert load_resume_evidences(db, "hash-1") is None, (
            "bump 了提示词版本，旧证据集还在被命中 —— "
            "提示词改了等于没改"
        )

    def test_the_requirement_set_also_honours_the_version(self, db, monkeypatch):
        from app.services.structuring import StructuredRequirement

        reqs = [StructuredRequirement(
            req_code="R01", text="主导订单系统的后端开发", level="must",
            paragraph="要求段", wording="必须",
        )]
        store_jd_requirements(db, "jd-hash-1", reqs)
        assert load_jd_requirements(db, "jd-hash-1") is not None

        monkeypatch.setitem(
            cache_mod._PROMPT_VERSION_BY_KIND, KIND_JD_REQUIREMENTS, "v999",
        )
        assert load_jd_requirements(db, "jd-hash-1") is None


class TestPromptVersionsExist:
    """**版本常量住在提示词旁边** ✓ ✓"""

    def test_the_evidence_prompt_has_a_version(self):
        assert EVIDENCE_PROMPT_VERSION

    def test_the_structuring_prompt_has_a_version(self):
        assert STRUCTURING_PROMPT_VERSION


class TestEvidencePromptCoversSkillsAndEducation:
    """**技能栏与教育背景要抽** ✓ ✓

    ⚠️ **这是前端族出不了分的根因** ✓ ✓ ——
    技能栏与教育背景**根本没被抽成证据** ✓ ✓
    ⇒ 「精通 JavaScript」「熟悉 Webpack」「本科及以上学历」全是「简历未证明」✓ ✗
    ⇒ 而简历里明明写着 ✓ ✓ ⇒ 覆盖度 0.568 < 0.60 ⇒ **一条分都出不来** ✓ ✗。
    """

    def test_the_prompt_says_the_skills_section_must_be_extracted(self):
        from app.services.evidence import EVIDENCE_SYSTEM

        assert "技能栏" in EVIDENCE_SYSTEM
        assert "专业技能" in EVIDENCE_SYSTEM

    def test_the_prompt_says_the_education_background_must_be_extracted(self):
        from app.services.evidence import EVIDENCE_SYSTEM

        assert "教育背景" in EVIDENCE_SYSTEM
        assert "学历" in EVIDENCE_SYSTEM

    def test_the_prompt_does_not_forbid_the_school_name_itself(self):
        """⚠️ **不许把院校名当能力，但逐字引用可以** ✓ ✓"""
        from app.services.evidence import EVIDENCE_SYSTEM

        assert "院校名称本身不算能力证据" in EVIDENCE_SYSTEM
