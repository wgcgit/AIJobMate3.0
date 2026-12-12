"""名称泛词治理（波2 Task6b）—— 名称尾缀的纯泛词「使用」不进核心词。

背景（Task 8 归因表 R16）：`BI工具使用` 的核心词是整名 `bi工具使用`
——「使用」不在 `_NAME_SUFFIX` 尾缀表里，于是查询「设计工具使用」
凭「工具使用」这个泛词重叠就拿到 name 路径 0.850，压住族内真候选
`AI辅助设计`（signal 0.700，证据里真有 Figma）。

实测清单（2026-12-13，只读 DB 扫描）：名称核心词含「使用」的标签全表
只有 5 条 —— #103 工具类库使用 / #471 大数据平台使用 / #694+#879 BI工具使用
/ #900 运营工具使用；T5 基线 1215 条里锚到这批标签的只有 #694 × 5
（全是 5 个 UI/UX 组的 R16，检索用词都是「设计工具使用」）。
⇒ 只把「使用」加进尾缀表（与既有 开发/工具/平台 同一机制），
**不建全局停用词表**。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.vocabulary import (  # noqa: E402
    TagEntry,
    VocabularyIndex,
    name_core,
)


def _entry(id, name, family, signals=None, synonyms=None):
    return TagEntry(
        id=id,
        name=name,
        family_id=family,
        required_signals=signals or [],
        synonyms=synonyms or [],
    )


class TestUsageTailStrippedFromCore:
    def test_usage_is_stripped_as_name_suffix(self):
        """「使用」与 开发/工具/平台 同机制：整名尾部出现即剥掉。"""
        assert name_core("BI工具使用") == "bi工具"
        assert name_core("运营工具使用") == "运营工具"
        assert name_core("大数据平台使用") == "大数据平台"
        assert name_core("工具类库使用") == "工具类库"

    def test_usage_inside_name_is_not_touched(self):
        """「使用」不在尾部时不得误伤（只剥尾缀，不做停用词）。"""
        assert name_core("使用说明编写") == "使用说明编写"

    def test_non_usage_names_unchanged(self):
        """既有剥尾行为不变（回归护栏）。"""
        assert name_core("Java程序开发") == "java程序"
        assert name_core("员工关系管理") == "员工关系"
        assert name_core("领导力") == "领导力"


class TestUsageTailTagNoLongerPresses:
    def test_r16_shape_generic_tail_loses_to_real_signal(self):
        """R16 形状：「BI工具使用」不得再凭「使用」压住族内真候选。"""
        idx = VocabularyIndex([
            _entry(694, "BI工具使用", "产品经理",
                   signals=["Tableau", "Power BI", "FineBI数据看板"],
                   synonyms=["tableau", "power", "finebi"]),
            _entry(826, "AI辅助设计", "UI/UX设计",
                   signals=["Midjourney", "AI设计工具"]),
        ])
        cands, _ = idx.search("设计工具使用", family=None)
        assert cands[0].tag_id == 826
        assert all(c.tag_id != 694 for c in cands), (
            "核心词剥掉「使用」后，#694 对这个查询不应再有 name 路径候选"
        )

    def test_exact_name_still_matches(self):
        """剥尾只影响核心词，精确名匹配原样。"""
        idx = VocabularyIndex([
            _entry(694, "BI工具使用", "产品经理", signals=["Tableau"]),
        ])
        cands, _ = idx.search("BI工具使用", family=None)
        assert cands[0].tag_id == 694
        assert cands[0].match_type == "exact"
        assert cands[0].score == 1.00
