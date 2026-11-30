"""检索层的单元测试 —— 锁住 C2 核对里列出的 5 个检索层缺陷

《C2-词表形态可行性核对》§2 识别出 5 个缺陷，这里逐条变成断言：
1. 词表从来没进过提示词 → 检索层必须存在且可离线跑
2. 同义词目标名写错 → 反查必须能容错
3. 标准名带字面反斜杠 → 归一后必须能命中
4. 同名跨域 + `.first()` 非确定 → 必须能按族消歧
5. embedding 失败返回零向量 → 不得让检索塌成空结果
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.vocabulary import (  # noqa: E402
    Candidate,
    SearchTrace,
    TagEntry,
    VocabularyIndex,
    cosine,
    normalize_text,
)


def _entry(id, name, family, desc="", signals=None, synonyms=None, vector=None):
    return TagEntry(
        id=id,
        name=name,
        family_id=family,
        desc=desc,
        required_signals=signals or [],
        synonyms=synonyms or [],
        vector=vector,
    )


@pytest.fixture
def index():
    entries = [
        _entry(1, "Java程序开发", "后端开发", signals=["使用Java开发企业级系统"], synonyms=["java", "j2ee"]),
        _entry(2, "SpringBoot框架开发", "后端开发", signals=["基于SpringBoot构建微服务"], synonyms=["spring boot"]),
        _entry(3, "MySQL数据库开发", "后端开发", signals=["MySQL数据库设计"], synonyms=["mysql"]),
        _entry(4, "FastAPI开发", "后端开发", signals=["基于FastAPI构建Python API服务"], synonyms=["fastapi"]),
        _entry(5, "领导力", "软技能", signals=["团队引领", "目标感召"], synonyms=[]),
        _entry(6, "抗压能力", "个人素养", signals=["高压环境", "挫折应对"], synonyms=[]),
        _entry(7, "抗压能力", "职业素养", signals=["应对高强度工作", "心理韧性"], synonyms=[]),
    ]
    return VocabularyIndex(entries)


# ---------------------------------------------------------------- 归一


class TestNormalization:
    def test_lowercases_and_strips_whitespace(self):
        assert normalize_text("  Java  开发 ") == "java开发"

    def test_converts_fullwidth_brackets(self):
        assert normalize_text("Node（JS）") == "node(js)"

    def test_empty(self):
        assert normalize_text("") == ""
        assert normalize_text(None) == ""

    def test_backslash_is_normalized_away(self):
        """缺陷 3：标准名带字面反斜杠，归一后必须能命中模型输出的写法。"""
        assert normalize_text("Node\\.js后端开发") == "node.js后端开发"


# ---------------------------------------------------------------- 余弦


class TestCosine:
    def test_identical_vectors(self):
        assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)

    def test_orthogonal(self):
        assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    def test_empty_vectors_return_zero_not_error(self):
        """缺陷 5：零向量不得被当成「相似度未知」而抛错或返回 1.0。"""
        assert cosine([], []) == 0.0
        assert cosine([1.0], []) == 0.0
        assert cosine([0.0, 0.0], [1.0, 1.0]) == 0.0

    def test_length_mismatch_returns_zero(self):
        assert cosine([1.0, 2.0], [1.0]) == 0.0


# ---------------------------------------------------------------- 精确名与同义词


class TestExactResolution:
    def test_exact_name(self, index):
        hits = index.by_name_exact("Java程序开发")
        assert [h.id for h in hits] == [1]

    def test_synonym(self, index):
        hits = index.by_synonym_exact("java")
        assert [h.id for h in hits] == [1]

    def test_case_insensitive_synonym(self, index):
        assert index.by_synonym_exact("JAVA")[0].id == 1

    def test_resolve_falls_back_to_synonym(self, index):
        hits = index.resolve("fastapi")
        assert [h.id for h in hits] == [4]

    def test_resolve_prefers_name_over_synonym(self, index):
        """名字与某条目同名的，以名字为准。"""
        assert index.resolve("领导力")[0].id == 5

    def test_unknown_returns_empty(self, index):
        assert index.resolve("完全不存在的东西") == []


# ---------------------------------------------------------------- 同名跨域消歧


class TestFamilyDisambiguation:
    """缺陷 4：同名跨域（抗压能力）必须能按族消歧。"""

    def test_duplicate_name_returns_multiple(self, index):
        hits = index.by_name_exact("抗压能力")
        assert {h.id for h in hits} == {6, 7}

    def test_family_filter_disambiguates(self, index):
        hits = index.by_name_exact("抗压能力", family="个人素养")
        assert [h.id for h in hits] == [6]

    def test_other_family_disambiguates(self, index):
        hits = index.by_name_exact("抗压能力", family="职业素养")
        assert [h.id for h in hits] == [7]

    def test_wrong_family_returns_empty(self, index):
        assert index.by_name_exact("抗压能力", family="后端开发") == []


# ---------------------------------------------------------------- 检索


class TestSearch:
    def test_exact_match_scores_1_0(self, index):
        cands, trace = index.search("Java程序开发", family="后端开发")
        assert cands[0].tag_id == 1
        assert cands[0].score == pytest.approx(1.00)
        assert cands[0].match_type == "exact"

    def test_synonym_match(self, index):
        cands, _ = index.search("j2ee", family="后端开发")
        assert cands[0].tag_id == 1
        assert cands[0].match_type == "synonym"

    def test_signal_match(self, index):
        """查询串包含信号短语 → signal 命中。"""
        cands, _ = index.search("使用Java开发企业级系统", family="后端开发")
        assert cands[0].tag_id == 1
        assert cands[0].match_type == "signal"

    def test_signal_scores_above_min(self, index):
        cands, _ = index.search("基于FastAPI构建Python API服务", family="后端开发")
        assert cands[0].tag_id == 4
        assert cands[0].score >= 0.60

    def test_family_filter_excludes_other_families(self, index):
        """族内命中时，候选里不会混进别的族。"""
        cands, trace = index.search("团队引领", family="软技能")
        assert trace.fallback_used is False
        assert all(c.family_id == "软技能" for c in cands)
        assert cands[0].tag_id == 5

    def test_fallback_results_are_flagged_as_cross_family(self, index):
        """回退全表时，候选可能跨族 —— trace 必须明确标出这件事。"""
        cands, trace = index.search("团队引领", family="后端开发")
        assert trace.fallback_used is True
        assert any(c.family_id != "后端开发" for c in cands)
        assert trace.notes

    def test_trace_records_candidate_pool_sizes(self, index):
        _, trace = index.search("Java", family="后端开发")
        assert trace.total_in_family == 4
        assert trace.total_in_table == 7

    def test_trace_has_reason_for_each_candidate(self, index):
        _, trace = index.search("java", family="后端开发")
        for c in trace.candidates:
            assert c.detail

    def test_empty_query_returns_no_candidates(self, index):
        cands, _ = index.search("", family="后端开发")
        assert cands == []

    def test_no_match_returns_empty_with_note(self, index):
        cands, trace = index.search("量子纠缠计算", family="后端开发")
        assert cands == []
        assert trace.notes


class TestFallback:
    """族内无命中时回退全表，但要留痕。"""

    def test_fallback_used_when_family_has_no_hit(self, index):
        cands, trace = index.search("团队引领", family="后端开发")
        assert trace.fallback_used is True
        assert trace.notes

    def test_fallback_finds_the_soft_skill_tag(self, index):
        cands, _ = index.search("团队引领", family="后端开发")
        assert any(c.tag_id == 5 for c in cands)

    def test_no_fallback_when_family_hits(self, index):
        _, trace = index.search("Java程序开发", family="后端开发")
        assert trace.fallback_used is False

    def test_search_without_family_never_falls_back(self, index):
        _, trace = index.search("任意不存在的词")
        assert trace.fallback_used is False


# ---------------------------------------------------------------- 向量检索


class TestVectorSearch:
    def test_vector_similarity_used_when_no_text_match(self, index):
        entries = [
            _entry(10, "机器学习", "AI行业", vector=[1.0, 0.0, 0.0]),
            _entry(11, "深度学习", "AI行业", vector=[0.0, 1.0, 0.0]),
        ]
        idx = VocabularyIndex(entries)
        cands, _ = idx.search("完全无关的词", family="AI行业", vector=[0.9, 0.1, 0.0])
        assert cands[0].tag_id == 10
        assert cands[0].match_type == "vector"
        assert cands[0].score > 0.8

    def test_zero_vector_does_not_collapse_retrieval(self, index):
        """缺陷 5：零向量不得让整个检索塌成空结果。

        V2.0 里 embedding 失败会返回零向量，随后余弦全为 0，
        检索静默变成「什么都没找到」，用户看不到任何错误。
        """
        entries = [
            _entry(10, "机器学习", "AI行业", vector=[1.0, 0.0]),
        ]
        idx = VocabularyIndex(entries)
        cands, trace = idx.search("机器学习", family="AI行业", vector=[0.0, 0.0])
        # 文本匹配仍然命中，不因向量是零而丢失
        assert cands[0].tag_id == 10
        assert cands[0].match_type == "exact"

    def test_text_match_survives_missing_vectors(self):
        """条目没有向量时不应导致异常。"""
        entries = [_entry(10, "机器学习", "AI行业")]
        idx = VocabularyIndex(entries)
        cands, _ = idx.search("机器学习", family="AI行业", vector=[1.0, 0.0])
        assert cands[0].tag_id == 10

    def test_vector_only_pool_without_text_query(self):
        entries = [
            _entry(10, "机器学习", "AI行业", vector=[1.0, 0.0]),
            _entry(11, "深度学习", "AI行业", vector=[0.0, 1.0]),
        ]
        idx = VocabularyIndex(entries)
        cands, _ = idx.search("", family="AI行业", vector=[0.9, 0.1])
        assert cands[0].tag_id == 10


# ---------------------------------------------------------------- 规模与族


class TestIndexStructure:
    def test_family_listing(self, index):
        assert index.families == ["个人素养", "后端开发", "职业素养", "软技能"]

    def test_len(self, index):
        assert len(index) == 7

    def test_by_id(self, index):
        assert index.by_id[3].name == "MySQL数据库开发"

    def test_empty_index_is_safe(self):
        idx = VocabularyIndex([])
        cands, trace = idx.search("任何词")
        assert cands == []
        assert trace.total_in_table == 0
