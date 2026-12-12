"""signal 挂靠门槛：命中条数 < SIGNAL_ALIGNMENT_MIN_HITS ⇒ 不产生 signal 候选 ✓

⚠️ 默认 1 ⇒ 与现状逐位一致（基线不变）；翻 2 是波 1 的口径活，实测通过才翻。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.services.vocabulary import VocabularyIndex


def _service():
    """一个只有「绩效管理」一个标签的最小词表 ✓（TagEntry 字段以 vocabulary.py:237-261 为准）"""
    from app.services.vocabulary import TagEntry
    entry = TagEntry(
        id=1058, name="绩效管理", family_id="hr",
        synonyms=[],
        required_signals=["绩效", "考核", "结果"],
    )
    return VocabularyIndex(entries=[entry])


def test_default_is_one_baseline_unchanged():
    assert settings.SIGNAL_ALIGNMENT_MIN_HITS == 1


def test_one_generic_hit_forms_signal_candidate_when_min_is_1():
    svc = _service()
    cands, _trace = svc.search("对产品版本结果负责")     # 只命中泛用信号「结果」
    assert any(c.match_type == "signal" for c in cands)


def test_one_generic_hit_does_not_form_candidate_when_min_is_2(monkeypatch):
    monkeypatch.setattr(settings, "SIGNAL_ALIGNMENT_MIN_HITS", 2)
    svc = _service()
    cands, _trace = svc.search("对产品版本结果负责")
    assert not any(c.match_type == "signal" for c in cands)


def test_two_hits_still_form_candidate_when_min_is_2(monkeypatch):
    monkeypatch.setattr(settings, "SIGNAL_ALIGNMENT_MIN_HITS", 2)
    svc = _service()
    # 命中「考核」「结果」2 条 ≥2；刻意避开「绩效」——
    # 核心词「绩效」命中会走 name 路径（分更高），把 signal 候选挤掉
    cands, _trace = svc.search("负责考核结果复核")
    assert any(c.match_type == "signal" for c in cands)
