"""泛用信号清理 —— R-A 的机械部分 ✓ ✓

## 为什么要有这条规则 ✓ ✓

`required_signals` 是「这条要求在简历里被证实的证据信号」✓ ✓
⇒ 判定层按「命中信号数 ≥2 判满足」⇒ **泛用信号直接顶穿那条线** ✓ ✗

具体例子：`数据` 被 **21 个标签**当细项 ✓ ✓
⇒ 简历里出现一次「数据」就把 21 个能力同时点亮 ⇒ 命中数虚高 ⇒ 无关能力被判「满足」✓ ✗
⇒ 这是**词表内容**的问题，**计数口径救不了它** ✓ ✓
（口径只管「同一能力只算一项」⇒ 管不了「一个词点亮不同能力」✓ ✗）。

确凿一例：**tag 104「正则表达式」**的细项里混进了 `性能优化` ✓ ✓
⇒ 它是 R03「优化核心链路性能」错挂到「正则表达式」的推手 ✓ ✓。

## 这条规则**只做机械的那一半** ✓ ✓

- **机械**：泛用信号（被 ≥6 个标签、且 ≥2 个不同名字共享）从 `required_signals` 里剔掉 ✓ ✓
- **语义**：每条能力**应该**有哪些信号 ⇒ **归人裁定**（U4）✓ ✓
  —— 本文件不猜，剔完把缺口列出来 ✓ ✓。

## 变异复现 ✓ ✓

① 把 `derive_all_signals` 改回「不剔」⇒ `TestOverGeneralSignalsAreDropped` 全红 ✓ ✗
② 把阈值调成 999 ⇒ 「数据」不被剔 ⇒ `TestOverGeneralSignalsAreDropped` 红 ✓ ✗
③ 把「同名跨域不算不同能力」那条判据去掉 ⇒ 抗压能力等标签被掏空 ⇒ `TestSameCapabilityCopiesKeepTheirSignals` 红 ✓ ✗
"""

import os
import sys
from typing import Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.data.build_vocabulary import (  # noqa: E402
    OVER_GENERAL_SIGNAL_MIN_NAMES,
    OVER_GENERAL_SIGNAL_MIN_TAGS,
    derive_all_signals,
)

SEED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "seed", "seed_standard_tags.sql",
)


def _row(rid: int, name: str, dom: str = "后端开发") -> Dict:
    return {"id": rid, "name": name, "desc": f"{name}的描述", "dom": dom,
            "cat": "专业技术能力", "prio": "core", "enable": 1,
            "family_id": dom, "canonical_id": rid}


class TestOverGeneralSignalsAreDropped:
    """**泛用信号被剔掉** ✓ ✓

    ⚠️ 用例把**信号控死**再跑**真规则** ✓ ✓ ⇒ 测的是规则，不是派生 ✓ ✓。
    """

    def test_a_signal_shared_by_many_capabilities_is_dropped(self):
        """⚠️ **变异复现** ✓ ✓"""
        rows = [_row(i + 1, f"能力{i}") for i in range(7)]
        signals = {r["id"]: [f"框架{r['id']}", "数据"] for r in rows}
        kept, over = derive_all_signals(rows, signals)
        assert "数据" in over, "被 7 个不同能力共享的「数据」没被剔掉"
        for rid in kept:
            assert "数据" not in kept[rid]
            assert f"框架{rid}" in kept[rid]

    def test_a_signal_shared_by_few_tags_is_kept(self):
        """**不到阈值就是专属信号** ✓ ✓"""
        rows = [_row(1, "能力A"), _row(2, "能力B")]
        signals = {1: ["Kafka", "消息队列"], 2: ["Redis", "缓存"]}
        kept, over = derive_all_signals(rows, signals)
        assert over == {}
        assert kept[1] == ["Kafka", "消息队列"]
        assert kept[2] == ["Redis", "缓存"]

    def test_the_thresholds_are_the_documented_ones(self):
        """**阈值写死在这儿** ✓ ✓ —— 改了就得改这里并重跑全表 ✓ ✓"""
        assert OVER_GENERAL_SIGNAL_MIN_TAGS == 6
        assert OVER_GENERAL_SIGNAL_MIN_NAMES == 3


class TestSameCapabilityCopiesKeepTheirSignals:
    """**同名跨域的标签是同一个能力** ✓ ✓

    「抗压能力」在 6 个族里各有一条 ⇒ 那是**同一个能力**的 6 份拷贝 ✓ ✓
    ⇒ 它们共享的信号是**这个能力的专属信号** ✓ ✓
    ⇒ 照样保留 ✓ ✓ —— 否则会把 6 个族的能力一起掏空 ✓ ✗。
    """

    def test_the_same_name_across_families_keeps_its_signal(self):
        """⚠️ **变异复现** ✓ ✓ —— 去掉这条判据，这里就红 ✓ ✗"""
        rows = [_row(i + 1, "抗压能力", dom=f"族{i}") for i in range(7)]
        signals = {r["id"]: ["高压环境", "紧急需求"] for r in rows}
        kept, over = derive_all_signals(rows, signals)
        assert over == {}, "同一个能力的跨域拷贝被当成「不同能力」⇒ 信号被误剔"
        assert "高压环境" in kept[1]

    def test_different_names_in_different_families_are_different_capabilities(self):
        """**名字不同 ⇒ 能力不同 ⇒ 泛用** ✓ ✓"""
        rows = [_row(i + 1, f"能力{i}", dom=f"族{i}") for i in range(7)]
        signals = {r["id"]: ["推动项目落地交付"] for r in rows}
        kept, over = derive_all_signals(rows, signals)
        assert "推动项目落地交付" in over
        for rid in kept:
            assert kept[rid] == []


class TestTheRealVocabulary:
    """**真词表跑一遍** ✓ ✓"""

    def test_no_tag_is_emptied(self):
        """⚠️ **变异复现** ✓ ✓ —— 阈值太狠的话这里会红 ✓ ✗

        一个标签没有信号 ⇒ 它永远命中不到 2 项 ⇒ 永远判不了「满足」✓ ✗
        ⇒ 规则宁可保守，也不能把能力打成死的 ✓ ✓。
        """
        from app.data.build_vocabulary import clean_rows, parse_seed_sql

        rows = clean_rows(parse_seed_sql(SEED))
        kept, _ = derive_all_signals(rows)

        empty = [r["name"] for r in rows if not kept[r["id"]]]
        assert not empty, f"这些标签被剔成空的了：{empty[:5]}"

        one = [r["name"] for r in rows if len(kept[r["id"]]) == 1]
        assert len(one) <= 5, f"只剩一个信号的标签太多了：{one[:5]}"

    def test_the_known_case_is_fixed(self):
        """**tag 104「正则表达式」不再挂着 `性能优化`** ✓ ✓"""
        from app.data.build_vocabulary import clean_rows, parse_seed_sql

        rows = clean_rows(parse_seed_sql(SEED))
        kept, over = derive_all_signals(rows)

        rid = next(r["id"] for r in rows if r["name"] == "正则表达式")
        assert "性能优化" not in kept[rid]
        assert "性能优化" in over

    def test_the_generic_words_are_the_known_set(self):
        """**剔掉的就是那批泛用词** ✓ ✓"""
        from app.data.build_vocabulary import clean_rows, parse_seed_sql

        rows = clean_rows(parse_seed_sql(SEED))
        _, over = derive_all_signals(rows)

        for word in ("数据", "合规", "性能优化", "转化率", "ROI"):
            assert word in over, f"「{word}」没被剔掉"
        # 同名跨域（或同一能力两种写法）的专属信号不许被剔 ✓ ✓
        for word in ("不推诿", "多项目并行", "结构化思考"):
            assert word not in over, f"「{word}」是同一个能力的专属信号，不该被剔"
        # ⚠️ **「情绪稳定」是边界情形** ✓ ✓ ——
        # 它的持有者是「抗压能力 / 设计抗压能力 / **情绪管理**」⇒ 3 个名字 ⇒ 被剔 ✓ ✓
        # ⇒ 这三个是**同一个能力的三种写法**（抗压 ≈ 情绪管理）✓ ✓
        # ⇒ 但**规则按名字判**，分不出 ⇒ 剔了（保守方向 ✓ ✓）
        # ⇒ 「抗压能力这一族该不该留「情绪稳定」」是**语义裁定** ⇒ 归 U4 ✓ ✓
        assert "情绪稳定" in over
