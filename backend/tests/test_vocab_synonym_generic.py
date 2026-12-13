"""同义词治理（波2 Task6c）—— 工具标签上不得挂裸软技能泛词。

背景（Task 8 归因表 R07hr + 波2 Task6c 实测）：
`OA办公自动化`（产品经理族的**工具**标签）的 desc 里有独立条目「沟通」，
派生管线把它同时写进 required_signals 和同义词表 ⇒
- 锚定毒：查询「员工沟通处理」凭同义词「沟通」拿 synonym 0.950，
  压住族内真候选 `员工关系管理`（signal 0.800，证据里真有「员工关系」）；
- 判定毒：被锚到 #680 的要求，判定细项里混进「沟通」这种软技能泛词。
T5 基线（1215 条）里被这条同义词锚到 #680 的有 **15 条**
（5 组的 R25「沟通协作能力」+ R07「处理员工沟通」+ R21「敏感沟通」）——
全是软技能诉求，被一个 OA 工具标签吞走。

治理口径（主理人 6c 派单）：只剔**工具标签**上的软技能泛词；
**不动软技能标签自己的同义词**（`沟通协调能力`/`跨部门沟通协作` 等照旧）。
落法与波 2 Task 5 同款：改种子 desc（desc→信号→同义词一条管线），
重建产物 `seed_synonyms_v31.sql` 同步重生成。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.data.build_vocabulary import (  # noqa: E402
    clean_rows,
    derive_aliases,
    derive_signals,
    parse_seed_sql,
)

SEED_TAGS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "seed", "seed_standard_tags.sql",
)
SEED_SYNONYMS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "seed", "seed_synonyms_v31.sql",
)

#: 实锤清单（不做全局停用词表）：工具标签 × 不得独立成信号/同义词的软技能泛词
_TOOL_TAG_SOFTSKILL_BAN = {
    "OA办公自动化": {"沟通"},
}


def _row_of(rows, name):
    hits = [r for r in rows if r["name"] == name]
    assert hits, f"种子里找不到标签 {name}"
    return hits


class TestToolTagSoftskillGeneric:
    def test_oa_tool_tag_desc_does_not_derive_bare_tongue(self):
        """OA 工具标签的 desc 不得派生出裸「沟通」信号/同义词。"""
        rows = clean_rows(parse_seed_sql(SEED_TAGS))
        for name, banned in _TOOL_TAG_SOFTSKILL_BAN.items():
            for r in _row_of(rows, name):
                sigs = derive_signals(r["desc"])
                aliases = derive_aliases(r)
                for bad in banned:
                    assert bad not in sigs, (
                        f"{name}#{r['id']} 的 required_signals 含软技能泛词「{bad}」"
                    )
                    assert bad not in aliases, (
                        f"{name}#{r['id']} 的同义词含软技能泛词「{bad}」"
                    )

    def test_generated_synonyms_seed_consistent(self):
        """重建产物同义词种子里不得再有 (680, '沟通')。

        seed_synonyms_v31.sql 是 build_vocabulary 的生成物（已入库），
        这条用例锁住「种子 desc 改了、生成物同步重生成」的一致性。
        """
        with open(SEED_SYNONYMS, encoding="utf-8") as f:
            content = f.read()
        needle = "INSERT IGNORE INTO `tag_synonyms` (`tag_id`, `synonym`) VALUES (680, '沟通');"
        assert needle not in content

    def test_softskill_tags_keep_their_own_tongue(self):
        """软技能标签自己的同义词不动（治理只针对工具标签）。"""
        rows = clean_rows(parse_seed_sql(SEED_TAGS))
        keep = {
            "沟通协调能力": {"沟通协调"},       # 它的别名就该带沟通
            "跨部门沟通协作": set(),
        }
        for name, must_keep in keep.items():
            for r in _row_of(rows, name):
                aliases = set(derive_aliases(r))
                for a in must_keep:
                    assert a in aliases, f"{name} 的同义词丢了「{a}」"
