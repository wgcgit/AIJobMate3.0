"""立项卡 α 变体旗（ALIGN_SCORE_VARIANT）的单测 —— 钉住三件事

1. **旗 = None 与现制逐位一致**（生产默认零变化的硬保证）；
2. **旗 = X 时名称侧两条路径（name + synonym）按变体公式生效**
   （F1 / 长度惩罚 / 词项重叠比三族），且 exact / signal 路径**一字不动**；
3. **未知旗名直接抛错**（不静默回退现制）。

出处：立项卡 α（`docs/V3.2-拍板执行-20261213.md` §二；R05 covered_ratio
整段包含怪癖，波 2.5 Task 6a tie-break 实证救不动）。实现与预设表在
`app/services/vocabulary.py`（ALIGN_SCORE_PRESETS / apply_align_variant）。
synonym 一起盖的原因（怪癖迁移，离线实测）见该表头注。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import Settings  # noqa: E402
from app.services.vocabulary import (  # noqa: E402
    ALIGN_SCORE_PRESETS,
    TagEntry,
    VocabularyIndex,
    apply_align_variant,
    covered_ratio,
    normalize_for_match,
    query_terms,
    resolve_align_variant,
)


def _entry(id, name, family, signals=None, synonyms=None):
    return TagEntry(
        id=id, name=name, family_id=family, desc="",
        required_signals=signals or [], synonyms=synonyms or [],
    )


@pytest.fixture
def index():
    """两个核心词都被查询整段包含的条目 —— 现制下必然 1.000 同分并列。"""
    return VocabularyIndex([
        # 核心词 = 跨端（「开发」尾缀剥掉）
        _entry(10, "跨端开发", "前端开发", signals=["负责小程序端业务开发"]),
        # 「技术」不是尾缀 ⇒ 核心词 = 跨端开发技术（6 字）
        _entry(20, "跨端开发技术", "前端开发", signals=["跨端框架选型"]),
        # 名称不沾边，靠信号命中的条目（signal 路径不许被变体碰到）
        _entry(30, "混合应用开发", "前端开发", signals=["小程序端页面开发"]),
    ])


def _search(index, query, monkeypatch, variant):
    monkeypatch.setattr(settings_obj(), "ALIGN_SCORE_VARIANT", variant)
    return index.search(query, family="前端开发", top_k=8)[0]


def settings_obj():
    from app.core.config import settings
    return settings


# ---------------------------------------------------------------- ① None ≡ 现制


class TestFlagNoneBitIdentical:
    def test_config_default_is_none(self):
        """配置默认 None ⇒ 生产零变化（环境没插旗时的硬保证）。"""
        assert Settings().ALIGN_SCORE_VARIANT is None

    def test_none_reproduces_current_formula_exactly(self, index, monkeypatch):
        """旗 None ⇒ name 分 = 0.55 + 0.45 × covered_ratio（现制公式手算对照）。

        「跨端开发技术」的尾缀「技术」在剥尾表里 ⇒ 核心词 = 跨端开发（4 字）。
        """
        cands = _search(index, "熟悉跨端开发技术", monkeypatch, None)
        by_id = {c.tag_id: c for c in cands}
        nq = normalize_for_match("熟悉跨端开发技术")
        terms = query_terms(nq)
        for tid, core in ((10, "跨端"), (20, "跨端开发")):
            expect = 0.55 + 0.45 * covered_ratio(nq, core, terms)
            assert by_id[tid].score == pytest.approx(expect)
            assert by_id[tid].match_type == "name"

    def test_none_keeps_the_quirk_tie(self, index, monkeypatch):
        """旗 None ⇒ 怪癖在场：两个核心词整段被吞 ⇒ 同分 1.000 并列。"""
        cands = _search(index, "熟悉跨端开发技术", monkeypatch, None)
        top = cands[0]
        tied = [c for c in cands if c.score == top.score]
        assert top.score == pytest.approx(1.0)
        assert {c.tag_id for c in tied} == {10, 20}   # tag_id 最小者胜出
        assert top.tag_id == 10

    def test_none_signal_and_synonym_paths_untouched(self, monkeypatch):
        """旗 None ⇒ 顶分 = 三条路径旧公式的 max（name 与 signal 手算对照）。"""
        idx = VocabularyIndex([
            _entry(40, "消息队列", "后端开发",
                   signals=["Kafka吞吐量调优"], synonyms=["mq"]),
        ])
        cands = _search(idx, "熟悉 Kafka 消息队列", monkeypatch, None)
        by_id = {c.tag_id: c for c in cands}
        nq = normalize_for_match("熟悉 Kafka 消息队列")
        terms = query_terms(nq)
        name = 0.55 + 0.45 * covered_ratio(nq, "消息队列", terms)
        signal = min(0.95, 0.45 + 0.30 * covered_ratio(nq, "kafka吞吐量调优", terms)
                     + 0.05 * 1)
        assert by_id[40].score == pytest.approx(max(name, signal))# ---------------------------------------------------------------- ② 变体公式


class TestVariantFormulas:
    """对 crafted 输入手算对照：查询「跨端开发经验」× 核心词「跨端」。

    查询词项 8 个，其中命中核心词的 3 个（跨端开发经验/跨端开发/跨端开）⇒
    p = 3/8；核心词词项 1 个且命中 ⇒ r = 1；字符覆盖率 base = 1.0（整段吞并怪癖）。
    """

    NQ = "跨端开发经验"
    CORE = "跨端"
    BASE = 1.0

    def _apply(self, variant):
        spec = resolve_align_variant(variant)
        nq = normalize_for_match(self.NQ)
        terms = query_terms(nq)
        return apply_align_variant(spec, nq, self.CORE, terms, self.BASE)

    def test_lenpen_family(self):
        assert self._apply("lenpen_k1") == pytest.approx(1.0 * (2 / 6) ** 1)
        assert self._apply("lenpen_k2") == pytest.approx(1.0 * (2 / 6) ** 2)
        assert self._apply("lenpen_k05") == pytest.approx(1.0 * (2 / 6) ** 0.5)

    def test_f1_family(self):
        f1 = 2 * (3 / 8) * 1.0 / ((3 / 8) + 1.0)
        assert self._apply("f1") == pytest.approx(f1)
        assert self._apply("f1_15") == pytest.approx(f1 ** 1.5)
        assert self._apply("f1_sq") == pytest.approx(f1 ** 2)

    def test_tovl_family(self):
        assert self._apply("tovl") == pytest.approx(3 / 8)
        assert self._apply("tovl_sq") == pytest.approx((3 / 8) ** 2)

    def test_f1_len_joint_family(self):
        f1 = 2 * (3 / 8) * 1.0 / ((3 / 8) + 1.0)
        assert self._apply("f1_len_k1") == pytest.approx(f1 * (2 / 6))
        assert self._apply("f1_len_k2") == pytest.approx(f1 * (2 / 6) ** 2)

    def test_degenerate_inputs_fall_back_to_base(self):
        """查询没有词项可数 ⇒ 原样返回 base_ratio（不给退化场发明分数）。"""
        spec = resolve_align_variant("f1")
        assert apply_align_variant(spec, "", "跨端", [], 0.7) == 0.7
        assert apply_align_variant(spec, "跨端", "跨端", [], 0.6) == 0.6

    def test_variant_caps_the_swallowed_full_score(self):
        """整段吞并（base=1.0）经任一变体都不得再给满分。"""
        nq = normalize_for_match(self.NQ)
        terms = query_terms(nq)
        for name in ALIGN_SCORE_PRESETS:
            v = apply_align_variant(
                resolve_align_variant(name), nq, self.CORE, terms, self.BASE)
            assert v < 1.0, name


class TestVariantsEndToEnd:
    def test_lenpen_breaks_the_quirk_tie_by_core_length(self, index, monkeypatch):
        """lenpen_k1 ⇒ 长核心词（跨端开发 4 字）压过短核心词（跨端 2 字）。

        现制下两个核心词都被查询整段吞并（覆盖率同 1.0）⇒ 同分并列；
        lenpen 后各自 ×len(core)/len(nq) ⇒ 分辨率回来。
        """
        cands = _search(index, "熟悉跨端开发技术", monkeypatch, "lenpen_k1")
        by_id = {c.tag_id: c for c in cands}
        nq = normalize_for_match("熟悉跨端开发技术")
        # 手算：两个核心词现制覆盖率都是 1.0，lenpen_k1 后各自 × len(core)/len(nq)
        assert by_id[10].score == pytest.approx(0.55 + 0.45 * 1.0 * (2 / len(nq)))
        assert by_id[20].score == pytest.approx(0.55 + 0.45 * 1.0 * (4 / len(nq)))
        assert by_id[20].score > by_id[10].score
        assert cands[0].tag_id == 20

    def test_exact_match_stays_100_under_variants(self, index, monkeypatch):
        """exact 路径不许被变体碰到：查询 == 标准名 ⇒ 仍 1.00。"""
        for variant in (None, "lenpen_k2", "f1", "tovl_sq"):
            cands = _search(index, "跨端开发", monkeypatch, variant)
            top = cands[0]
            assert top.tag_id == 10
            assert top.score == pytest.approx(1.0)
            assert top.match_type == "exact"

    def test_signal_scores_untouched_under_variants(self, monkeypatch):
        """signal 路径在旗 None 与旗开下**逐位相同**。

        「消息队列」的名称尾缀不在剥尾表里 ⇒ 核心词 = 消息队列（4 字）。
        lenpen_k2 下 name 分被压到 signal 分之下 ⇒ 顶分换 signal 接管
        （值 = 现制 signal 公式逐位），这正是「变体不碰 signal」的可见面。
        """
        idx = VocabularyIndex([
            _entry(40, "消息队列", "后端开发",
                   signals=["Kafka吞吐量调优"], synonyms=["mq"]),
        ])
        query = "熟悉 Kafka 消息队列"
        none_c = _search(idx, query, monkeypatch, None)
        var_c = _search(idx, query, monkeypatch, "lenpen_k2")
        nq = normalize_for_match(query)
        terms = query_terms(nq)
        sig = min(0.95, 0.45 + 0.30 * covered_ratio(nq, "kafka吞吐量调优", terms)
                  + 0.05 * 1)
        name_none = 0.55 + 0.45 * covered_ratio(nq, "消息队列", terms)
        name_var = 0.55 + 0.45 * (
            covered_ratio(nq, "消息队列", terms)
            * min(1.0, len("消息队列") / len(nq)) ** 2)
        assert none_c[0].tag_id == var_c[0].tag_id == 40
        assert none_c[0].score == pytest.approx(name_none)
        assert none_c[0].match_type == "name"
        assert var_c[0].score == pytest.approx(max(name_var, sig))
        assert var_c[0].score == pytest.approx(sig)
        assert var_c[0].match_type == "signal"

    def test_synonym_twin_quirk_also_treated(self, monkeypatch):
        """synonym 路径的同源怪癖也被变体盖到（R20 机制的小模型）。

        现制：短同义词 `react` 凭整段词项吞并拿 12/24 覆盖 ⇒ 0.725，
        压过信号候选 0.70；lenpen_k2 下吞并覆盖率塌掉 ⇒ 信号候选接管。
        （旗 None 下复现怪癖迁移 ⇒ 只治 name 路径治不了 R20 的原因。）
        """
        idx = VocabularyIndex([
            _entry(51, "React框架开发", "前端开发",
                   signals=["React组件", "Hooks"], synonyms=["react"]),
            _entry(52, "跨端开发", "前端开发",
                   signals=["React Native", "小程序端"], synonyms=[]),
        ])
        query = "具备 React Native 或小程序开发经验"
        none_c = _search(idx, query, monkeypatch, None)
        var_c = _search(idx, query, monkeypatch, "lenpen_k2")
        nq = normalize_for_match(query)
        terms = query_terms(nq)
        # 现制：51 的同义词 react 吞并覆盖率 12/24 ⇒ 0.725；52 信号 2 命中 0.70
        syn_none = 0.50 + 0.45 * covered_ratio(nq, "react", terms)
        sig52 = min(0.95, 0.45 + 0.30 * covered_ratio(nq, "react native", terms)
                    + 0.05 * 2)
        assert covered_ratio(nq, "react", terms) == pytest.approx(0.5)
        by_id_none = {c.tag_id: c for c in none_c}
        assert by_id_none[51].score == pytest.approx(syn_none)
        assert by_id_none[51].match_type == "synonym"
        assert none_c[0].tag_id == 51            # 同义词怪癖压制信号候选
        # lenpen_k2：synonym 覆盖率 ×(5/24)² ⇒ 塌掉；52 的信号分不动 ⇒ 接管
        by_id_var = {c.tag_id: c for c in var_c}
        syn_var = 0.50 + 0.45 * (
            covered_ratio(nq, "react", terms)
            * min(1.0, len("react") / len(nq)) ** 2)
        # 51 自己的信号（React组件/Hooks）对查询零命中 ⇒ 变体后只剩塌掉的同义词
        assert by_id_var[51].score == pytest.approx(syn_var)
        assert var_c[0].tag_id == 52
        assert var_c[0].score == pytest.approx(sig52)
        assert var_c[0].match_type == "signal"


# ---------------------------------------------------------------- ③ 旗名安全


class TestFlagNameSafety:
    def test_unknown_variant_raises(self):
        with pytest.raises(ValueError):
            resolve_align_variant("no_such_variant")

    def test_none_and_empty_resolve_to_current(self):
        assert resolve_align_variant(None) is None
        assert resolve_align_variant("") is None

    def test_registered_presets_resolve(self):
        for name in ALIGN_SCORE_PRESETS:
            spec = resolve_align_variant(name)
            assert spec is not None and spec.get("family")
