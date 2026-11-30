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

from app.data.build_vocabulary import (  # noqa: E402
    clean_rows,
    derive_signals,
    parse_seed_sql,
)

# ⚠️ **词表种子必须在仓库里** ✓ ✓ —— 之前写死了**本机的绝对路径** ✓ ✗
# → 本机跑得过去 ✓ ✗ → **CI 上没有那个目录** ✗ → `FileNotFoundError` ✓ ✗
# → CI 第一次跑就红了 ✓ ✗（两个用例挂掉 ✓ ✗）
# → 现在这份种子**收进本仓库** ✓ ✓（`backend/seed/seed_standard_tags.sql` ✓ ✓）
# → **谁 clone 下来都能跑** ✓ ✓ → CI 也能跑 ✓ ✓
# → 保留环境变量口子 ✓ ✓ —— 想换源的时候能换 ✓ ✓
SEED = os.environ.get(
    "AIJM_V20_SEED",
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "seed",
        "seed_standard_tags.sql",
    ),
)
from app.services.vocabulary import (  # noqa: E402
    Candidate,
    SearchTrace,
    TagEntry,
    VocabularyIndex,
    contains_signal,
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


# ---------------------------------------------------------------- 匹配规则
#
# 这一组锁的是「实跑数据库时暴露出来的四个检索缺陷」，
# 每一个都会让挂靠落空或落错，症状是分数悄悄偏掉而不是报错。


class TestWordBoundary:
    """拉丁信号必须按词边界匹配 —— 子串匹配会造出幽灵命中"""

    def test_ascii_signal_does_not_match_inside_a_word(self):
        # `ai` 不是 `email` 的一部分
        assert contains_signal("负责 email 系统的对接", "ai") is False
        # `go` 不是 `django` 的一部分
        assert contains_signal("使用 django 框架开发", "go") is False
        # `ai` 不是 `main` 的一部分
        assert contains_signal("main 函数开发", "ai") is False

    def test_ascii_signal_matches_as_whole_word(self):
        assert contains_signal("使用 AI 能力建设平台", "ai") is True
        assert contains_signal("使用 go 语言开发", "go") is True

    def test_multiword_signal_matches(self):
        """多词信号必须整体命中。

        归一化如果把空格去掉，`spring cloud` 就变成 `springcloud`，
        词边界消失，信号匹配会莫名少一条 —— 判定层直接掉档。
        """
        assert contains_signal("使用 Spring Cloud 开发微服务", "spring cloud") is True
        assert contains_signal("使用springcloud开发微服务", "spring cloud") is False

    def test_chinese_signal_matches_as_substring(self):
        assert contains_signal("负责订单系统的后端开发", "订单系统") is True
        assert contains_signal("负责订单系统的后端开发", "支付系统") is False


class TestSignalLength:
    """单字符信号不参与命中判定"""

    def test_single_char_signal_never_matches(self):
        assert contains_signal("使用 Java 开发", "j") is False

    @pytest.mark.skipif(
        not os.path.exists(SEED), reason=f"找不到词表种子：{SEED}"
    )
    def test_single_char_signal_is_not_derived(self):
        """`A/B测试` 按斜杠切开是 `A` + `B测试` —— 单字符 `A` 必须被丢"""
        rows = clean_rows(parse_seed_sql(SEED))
        for r in rows:
            for s in derive_signals(r["desc"]):
                assert len(s) >= 2, f"派生出单字符信号：{s!r}（来自 {r['name']}）"


class TestSignalQuality:
    """信号必须是简历里会出现的原子短语，不是整句"""

    def test_signals_are_not_whole_desc_sentences(self):
        """`使用ActiveMQ进行JMS消息队列开发` 整句当信号，命中数恒为 1，
        三态判定会退化成二态。"""
        sigs = derive_signals("使用ActiveMQ进行JMS消息队列开发、主题与队列模式")
        assert "ActiveMQ" in sigs
        assert "JMS消息队列" in sigs
        assert not any(s.startswith("使用") for s in sigs)

    def test_generic_words_are_not_signals(self):
        """`开发` / `服务` 几乎出现在每条简历里，留着等于白送命中信号。"""
        sigs = derive_signals("熟悉MySQL开发、数据库服务运维")
        assert "开发" not in sigs
        assert "服务" not in sigs

    @pytest.mark.skipif(
        not os.path.exists(SEED), reason=f"找不到词表种子：{SEED}"
    )
    def test_every_entry_has_at_least_one_signal(self):
        rows = clean_rows(parse_seed_sql(SEED))
        empty = [r["name"] for r in rows if not derive_signals(r["desc"])]
        assert not empty, f"这些条目派不出任何信号：{empty[:5]}"


class TestRetrievalRanking:
    """挂靠排序：正确的标签必须排第一"""

    def test_name_core_beats_merely_synonymous_tag(self):
        """「Java后端开发」要挂到「Java程序开发」，
        不能挂到只是恰好有 `java` 同义词的其他标签。"""
        entries = [
            _entry(1, "Java程序开发", "后端开发", signals=["Java语言"], synonyms=["java"]),
            _entry(2, "Dubbo分布式服务框架", "后端开发", signals=["Dubbo框架"], synonyms=["java"]),
        ]
        idx = VocabularyIndex(entries)
        cands, _ = idx.search("Java后端开发", family="后端开发")
        assert cands[0].tag_name == "Java程序开发"

    def test_exact_beats_everything(self):
        entries = [
            _entry(1, "Kafka消息队列", "后端开发", signals=["消息投递"], synonyms=["kafka"]),
            _entry(2, "RocketMQ开发", "后端开发", signals=["kafka消息队列"], synonyms=["kafka"]),
        ]
        idx = VocabularyIndex(entries)
        cands, _ = idx.search("Kafka消息队列", family="后端开发")
        assert cands[0].match_type == "exact"

    def test_query_reaches_tag_through_synonym_substring(self):
        """「Java后端开发」不整段等于任何同义词，但必须能挂上标签。

        只做等值匹配的话，这条要求永远挂靠不上，
        判定层只能退回原文派生信号 —— 词表等于白建。
        """
        entries = [
            _entry(1, "Java程序开发", "后端开发", signals=["Java语言"], synonyms=["java"]),
        ]
        idx = VocabularyIndex(entries)
        cands, _ = idx.search("Java后端开发", family="后端开发")
        assert cands and cands[0].tag_name == "Java程序开发"
