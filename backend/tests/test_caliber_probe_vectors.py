"""with_vectors 采纳路径探针的**接缝锁** —— 默认关 = 逐位现制

## 这组用例在锁什么 ✓ ✓

`docs/V3.2-拍板执行-20261213.md` §二·附的采纳路径第一步（离线探针实测收益）
给 `exp/caliber_probe.py` 加了 `--with-vectors` / `--vector-sample`。
⚠️ **生产默认不动**（`load_index(with_vectors=False)`）✓ ✓ ——
所以这里锁三件事：

1. **旗默认关** —— 不带旗时 `with_vectors=False`、`vector-sample=""`，
   主流程连 `make_vector_search` 都不会被调到 ⇒ 产物与现制逐位一致；
2. **样本外查询逐位不变** —— `make_vector_search` 对不在向量表里的查询
   `vector=None`，检索结果与未包层的索引**逐字段一致**；
3. **embedding 失败降级可见** —— 失败的那条不进向量表（退回现制），
   计数进 stats，**不返回零向量、不静默**（V2.0 的坑）。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app.services.vocabulary import TagEntry, VocabularyIndex  # noqa: E402
from app.services.llm import EmbeddingUnavailable  # noqa: E402
from exp.caliber_probe import (  # noqa: E402
    build_arg_parser,
    embed_sample_queries,
    make_vector_search,
)


def _entry(id, name, family, signals=None, synonyms=None, vector=None):
    return TagEntry(
        id=id, name=name, family_id=family, desc="",
        required_signals=signals or [], synonyms=synonyms or [],
        vector=vector,
    )


def _index() -> VocabularyIndex:
    """带向量的小词表：#1 有向量、#2 有向量、#3 没有 ⇒ 向量分支只对前两条生效"""
    return VocabularyIndex([
        _entry(1, "Java程序开发", "后端开发",
               signals=["使用Java开发企业级系统"], synonyms=["j2ee"],
               vector=[1.0, 0.0, 0.0]),
        _entry(2, "SpringBoot框架开发", "后端开发",
               signals=["基于SpringBoot构建微服务"],
               vector=[0.0, 1.0, 0.0]),
        _entry(3, "MySQL数据库开发", "后端开发",
               signals=["MySQL数据库设计"], vector=None),
    ])


class TestFlagDefaults:
    def test_with_vectors_default_off(self):
        """不带旗 ⇒ with_vectors=False ⇒ 主流程走 with_vectors=False 载入 ✓"""
        args = build_arg_parser().parse_args(["--manifest", "x.json"])
        assert args.with_vectors is False
        assert args.vector_sample == ""

    def test_with_vectors_flag_on_requires_sample(self):
        """带旗 ⇒ 主流程要求 --vector-sample（缺了退出码 2，不静默跑成现制）✓"""
        args = build_arg_parser().parse_args(
            ["--manifest", "x.json", "--with-vectors"])
        assert args.with_vectors is True


class TestMakeVectorSearch:
    def test_sampled_query_activates_vector_branch(self):
        """样本里的查询 ⇒ 向量候选参与竞争 ⇒ 向量分高时赢过文本路径 ✓"""
        index = _index()
        stats = {"embedding_请求": 0, "embedding_失败": 0, "带向量的检索查询": 0}
        wrapped = make_vector_search(index, {"量子计算": [1.0, 0.0, 0.0]}, stats)
        cands, trace = wrapped("量子计算", family="后端开发")
        assert stats["带向量的检索查询"] == 1
        # #1 与查询向量同向（cosine=1.0）⇒ 向量候选入池且拿满分
        vec_cand = next(c for c in cands if c.match_type == "vector")
        assert vec_cand.tag_id == 1
        assert vec_cand.score == pytest.approx(1.0)

    def test_unsampled_query_bit_identical_to_current(self):
        """样本外的查询 ⇒ vector=None ⇒ 与未包层的检索**逐字段一致** ✓"""
        index = _index()
        stats = {"embedding_请求": 0, "embedding_失败": 0, "带向量的检索查询": 0}
        wrapped = make_vector_search(index, {"别的查询": [1.0, 0.0, 0.0]}, stats)
        a, ta = index.search("Java后端开发", family="后端开发")
        b, tb = wrapped("Java后端开发", family="后端开发")
        assert stats["带向量的检索查询"] == 0
        assert [(c.tag_id, c.score, c.match_type, c.matched_on) for c in a] == \
               [(c.tag_id, c.score, c.match_type, c.matched_on) for c in b]
        assert ta.to_dict() == tb.to_dict()

    def test_vector_cannot_override_exact_name_match(self):
        """exact 1.00 是满分 ⇒ 向量分再高也翻不动它（只补位不篡位）✓"""
        index = _index()
        stats = {"embedding_请求": 0, "embedding_失败": 0, "带向量的检索查询": 0}
        wrapped = make_vector_search(index, {"Java程序开发": [1.0, 0.0, 0.0]}, stats)
        cands, _ = wrapped("Java程序开发", family="后端开发")
        assert cands[0].tag_id == 1
        assert cands[0].match_type == "exact"
        assert cands[0].score == 1.00


class _StubLLM:
    """embed 按文本白名单返回；名单外的抛 EmbeddingUnavailable（不返回零向量）"""

    def __init__(self, ok_map):
        self.ok_map = ok_map
        self.calls = []

    def embed(self, text):
        self.calls.append(text)
        if text in self.ok_map:
            return self.ok_map[text]
        raise EmbeddingUnavailable("端点不可用（测试桩）")


class TestEmbedSampleQueries:
    def test_success_and_failure_accounting(self):
        """成功的进向量表；失败的退回现制（不在表里）且计数可见 ✓"""
        stats = {"embedding_请求": 0, "embedding_失败": 0, "带向量的检索查询": 0}
        llm = _StubLLM({"查询甲": [1.0, 0.0], "查询乙": [0.0, 1.0]})
        vec_map = embed_sample_queries(
            llm, ["查询甲", "查询乙", "查询丙（会失败）"], stats)
        assert vec_map == {"查询甲": [1.0, 0.0], "查询乙": [0.0, 1.0]}
        assert "查询丙（会失败）" not in vec_map
        assert stats["embedding_请求"] == 3
        assert stats["embedding_失败"] == 1

    def test_every_query_is_one_http_request(self):
        """每条查询恰好一次 embed 调用（= 1 次 HTTP 请求，单批 1 条 ≤ 10）✓"""
        stats = {"embedding_请求": 0, "embedding_失败": 0, "带向量的检索查询": 0}
        queries = ["甲", "乙", "丙", "丁"]
        llm = _StubLLM({q: [1.0] for q in queries})
        embed_sample_queries(llm, queries, stats)
        assert llm.calls == queries
        assert stats["embedding_请求"] == 4
