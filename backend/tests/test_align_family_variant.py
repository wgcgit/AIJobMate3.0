"""立项卡 β 变体旗（ALIGN_FAMILY_VARIANT）的单测 —— 钉住四件事

1. **旗 = None 与现制逐位一致**（生产默认零变化的硬保证）；
2. **旗开着但需求侧无族（family_id 为 None）⇒ 逐位空转**
   —— 这是 β 的**核心结论**：族是**产物**不是**输入**，
   现制下 `StructuredRequirement.family_id` 恒 None ⇒ 无族可先验；
3. **旗开着且需求侧有族 ⇒ 三档语义各不相同**
   （`same_family_only` 只留同族且**关掉全表回退** /
    `same_family_first` 同族排前异族保留 / `family_prior_15` 同族分数乘子）；
4. **未知旗名直接抛错**（不静默回退现制）。

出处：立项卡 β（`docs/V3.2-拍板执行-20261213.md` §二；2026-12-14 离线穷举，
`exp/align_beta_experiment.py` + `exp/packs/β族先验_变体穷举_20261214.md`）。
实现与预设表在 `app/services/vocabulary.py`
（`ALIGN_FAMILY_PRESETS` / `resolve_family_variant` / `search()`）。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import Settings  # noqa: E402
from app.services.vocabulary import (  # noqa: E402
    ALIGN_FAMILY_PRESETS,
    TagEntry,
    VocabularyIndex,
    resolve_family_variant,
)


def _entry(id, name, family, signals=None, synonyms=None):
    return TagEntry(
        id=id, name=name, family_id=family, desc="",
        required_signals=signals or [], synonyms=synonyms or [],
    )


@pytest.fixture
def index():
    """同族两个 + 异族一个 —— 够验三档语义。"""
    return VocabularyIndex([
        _entry(10, "跨端开发", "前端开发", signals=["跨端框架选型"]),
        _entry(20, "小程序开发", "前端开发", signals=["小程序端页面开发"]),
        _entry(30, "教育行业经验", "传统行业", signals=["教育行业从业经历"]),
    ])


def _settings():
    from app.core.config import settings
    return settings


def _search(index, query, monkeypatch, variant, family=None, top_k=8):
    monkeypatch.setattr(_settings(), "ALIGN_FAMILY_VARIANT", variant)
    return index.search(query, family=family, top_k=top_k)


# ---------------------------------------------------------------- ① None ≡ 现制


class TestFlagNoneBitIdentical:
    def test_config_default_is_none(self):
        """配置默认 None ⇒ 生产零变化（环境没插旗时的硬保证）。"""
        assert Settings().ALIGN_FAMILY_VARIANT is None

    def test_none_uses_whole_table_and_current_sort_key(self, index, monkeypatch):
        """旗 None ⇒ 全表检索 + 现制排序键 (-score, tag_id)。"""
        cands = _search(index, "有跨端小程序与教育行业经验", monkeypatch, None)[0]
        assert {c.tag_id for c in cands} == {10, 20, 30}

    def test_none_keeps_family_pool_and_full_table_fallback(self, index, monkeypatch):
        """旗 None ⇒ 给族时先族内检索，族内无命中**回退全表**（现制行为）。"""
        cands, trace = index.search("教育行业经验", family="前端开发", top_k=8)
        # 「教育行业经验」是 30 号（传统行业）⇒ 族内无命中 ⇒ 回退全表
        assert cands[0].tag_id == 30
        assert trace.fallback_used is True


# ---------------------------------------------------------------- ② 无族 ⇒ 空转


class TestNoRequirementFamilyMeansNoop:
    """**β 的核心结论**：需求侧无族 ⇒ 任何族先验变体都是逐位空转。"""

    @pytest.mark.parametrize("variant", sorted(ALIGN_FAMILY_PRESETS))
    def test_variant_with_no_family_is_bit_identical_to_current(
            self, index, monkeypatch, variant):
        """旗开着 + family=None ⇒ 检索结果与现制**逐位相同**（含顺序与分数）。"""
        base, base_trace = index.search("有跨端小程序与教育行业经验", family=None, top_k=8)
        got, got_trace = _search(index, "有跨端小程序与教育行业经验", monkeypatch, variant, family=None)
        assert [c.tag_id for c in got] == [c.tag_id for c in base]
        assert [round(c.score, 10) for c in got] == [round(c.score, 10) for c in base]
        # 变体没生效这件事必须**在轨迹里留痕**（不许静默）
        assert any("族先验变体未生效" in n for n in got_trace.notes)
        assert not any("族先验变体未生效" in n for n in base_trace.notes)

    def test_variant_with_no_family_does_not_change_which_tag_wins(
            self, index, monkeypatch):
        """空转的可见面：胜出标签与分数一模一样。"""
        base = index.search("有跨端小程序与教育行业经验", family=None, top_k=8)[0][0]
        for variant in sorted(ALIGN_FAMILY_PRESETS):
            got = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                         variant, family=None)[0][0]
            assert got.tag_id == base.tag_id
            assert got.score == pytest.approx(base.score)


# ---------------------------------------------------------------- ③ 三档语义


class TestVariantSemantics:
    def test_same_family_only_keeps_only_same_family(self, index, monkeypatch):
        """`same_family_only` ⇒ 候选只剩同族（异族直接出局）。"""
        cands = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                        "same_family_only", family="前端开发")[0]
        assert {c.tag_id for c in cands} == {10, 20}

    def test_same_family_only_disables_full_table_fallback(self, index, monkeypatch):
        """`same_family_only` ⇒ 族内无命中**不回退全表**（回退是毒标签入口）。"""
        cands, trace = _search(index, "教育行业经验", monkeypatch,
                               "same_family_only", family="前端开发")
        assert cands == []
        assert trace.fallback_used is False
        assert any("不回退全表" in n for n in trace.notes)

    def test_same_family_first_keeps_cross_family_but_puts_it_last(
            self, index, monkeypatch):
        """`same_family_first` ⇒ 同族排前、异族保留但靠后。"""
        cands = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                        "same_family_first", family="前端开发")[0]
        ids = [c.tag_id for c in cands]
        assert 30 in ids                       # 异族保留
        assert ids.index(10) < ids.index(30)   # 同族在前
        assert ids[-1] == 30

    def test_same_family_first_does_not_change_scores(self, index, monkeypatch):
        """`same_family_first` 只改**顺序**，不改分数（分数是排序依据，改了就自证）。"""
        base = {c.tag_id: c.score for c in
                index.search("有跨端小程序与教育行业经验", family=None, top_k=8)[0]}
        cands = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                        "same_family_first", family="前端开发")[0]
        for c in cands:
            assert c.score == pytest.approx(base[c.tag_id])

    def test_family_prior_boosts_same_family_score_only(self, index, monkeypatch):
        """`family_prior_15` ⇒ 同族分数 ×1.5、异族不动。"""
        base = {c.tag_id: c.score for c in
                index.search("有跨端小程序与教育行业经验", family=None, top_k=8)[0]}
        cands = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                        "family_prior_15", family="前端开发")[0]
        for c in cands:
            if c.family_id == "前端开发":
                assert c.score == pytest.approx(base[c.tag_id] * 1.5)
            else:
                assert c.score == pytest.approx(base[c.tag_id])

    def test_family_prior_20_boost_is_stronger(self, index, monkeypatch):
        base = {c.tag_id: c.score for c in
                index.search("有跨端小程序与教育行业经验", family=None, top_k=8)[0]}
        c15 = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                      "family_prior_15", family="前端开发")[0]
        c20 = _search(index, "有跨端小程序与教育行业经验", monkeypatch,
                      "family_prior_20", family="前端开发")[0]
        assert (c20[0].score - c15[0].score) == pytest.approx(base[c20[0].tag_id] * 0.5)

    def test_same_family_only_and_first_differ_on_fallback(self, index, monkeypatch):
        """`only` 关回退、`first` 不关（`first` 走全表 ⇒ 从来不需要回退）。"""
        only, only_trace = _search(index, "教育行业经验", monkeypatch,
                                   "same_family_only", family="前端开发")
        first, first_trace = _search(index, "教育行业经验", monkeypatch,
                                     "same_family_first", family="前端开发")
        assert only == []
        assert first and first[0].tag_id == 30
        assert only_trace.fallback_used is False
        assert first_trace.fallback_used is False


# ---------------------------------------------------------------- ④ 旗名安全


class TestFlagNameSafety:
    def test_unknown_variant_raises(self):
        with pytest.raises(ValueError):
            resolve_family_variant("no_such_family_variant")

    def test_none_and_empty_resolve_to_current(self):
        assert resolve_family_variant(None) is None
        assert resolve_family_variant("") is None

    def test_registered_presets_resolve(self):
        for name in ALIGN_FAMILY_PRESETS:
            spec = resolve_family_variant(name)
            assert spec is not None and spec.get("kind")
