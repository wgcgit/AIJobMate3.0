"""年限通道接线测试 —— 开关语义（波 2 Task 3 行为规格第 1/3/7/8 条）

**开关关 ⇒ 与现状逐位一致**是本文件最重的一条：
`YEAR_VERIFY_ENABLED` 默认 False，全量行为必须一位不动 ——
这里拿「现行锚定表 + 现行文案组装」当参照物，逐字段比对。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import (  # noqa: E402
    build_missing,
    compose_reason,
    compute_tier_from_matched,
    judge_requirement,
    match_evidence,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(code="R01", text="具备 5 年以上 Java 后端开发经验", signals=None,
         capability="Java 后端", is_gate=False, gate_rule=None):
    return StructuredRequirement(
        req_code=code,
        text=text,
        level="must",
        paragraph="要求段",
        wording="必须",
        count=1,
        signals=signals if signals is not None else ["Java", "后端"],
        is_gate=is_gate,
        gate_rule=gate_rule,
        rubric={},
        capability=capability,
    )


def _ev(code="E01", quote="负责 Java 后端服务开发", source="工作经历",
        role="主导", start=2018, end=2024, quant=None, tr=None):
    if tr is None and start is not None:
        tr = {"start_year": start, "end_year": end, "recent_3y": True,
              "stale_3_to_5y": False, "all_before_5y": False}
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source=source,
        time_range=tr, role=role, scale=None, result_quant=quant,
        span={"start": 0, "end": 10}, confidence="high", verified=1,
    )


def _reference_outcome(requirement, evidences):
    """现行路径的参照结果 —— 通道必须不接线时与它逐位一致。"""
    matched = match_evidence(requirement, evidences)
    state, score, hit_count, role, _facts = compute_tier_from_matched(
        requirement, matched, settings.REQUIRED_SIGNALS_HIT)
    n_candidates = len(matched)
    reason = compose_reason(state, score, role, hit_count,
                            rejected_count=n_candidates)
    missing = build_missing(requirement, state, score, hit_count, role,
                            rejected_count=n_candidates)
    return {
        "state": state, "score": score, "reason": reason, "missing": missing,
        "cited_ev": [m.evidence.ev_code for m in matched[:5]],
        "hit_signal_count": hit_count,
    }


def _assert_same(out, ref):
    assert out.state == ref["state"]
    assert out.score == ref["score"]
    assert out.reason == ref["reason"]
    assert out.missing == ref["missing"]
    assert out.cited_ev == ref["cited_ev"]
    assert out.hit_signal_count == ref["hit_signal_count"]


# ---- 开关语义


def test_year_verify_disabled_by_default():
    """默认关（波 2 Task 3 只接线）。Task 4 实测 PASS 翻 True 时要同步改本条。"""
    assert settings.YEAR_VERIFY_ENABLED is False


def test_switch_off_is_bit_identical_with_reference(monkeypatch):
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
    ]
    out = judge_requirement(req, evs)
    _assert_same(out, _reference_outcome(req, evs))
    # 轨迹里**不许**出现年限通道的键 —— 一行都不写
    assert not (out.search_trace or {}).get("year_verify")


def test_switch_off_text_without_years_is_untouched(monkeypatch):
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    req = _req(text="熟悉 Java 后端开发", signals=["Java", "后端"])
    evs = [_ev("E01")]
    out = judge_requirement(req, evs)
    _assert_same(out, _reference_outcome(req, evs))
    assert not (out.search_trace or {}).get("year_verify")


# ---- 开（接管）


def test_switch_on_takes_over_with_year_basis(monkeypatch):
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
    ]
    out = judge_requirement(req, evs)
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["n"] == 5
    assert row["union_years"] == 7               # 2018..2024
    assert row["blocks_total"] == 2 and row["blocks_dated"] == 2
    # 真依据：年限 + ev_code，不再是「命中 N 项信号」那句
    assert out.state == "满足" and out.score == 5
    assert "日历年覆盖" in out.reason and "7 年" in out.reason
    assert "E01" in out.reason
    # 命中数与现行同源（通道只接管「年限说了算」的字段）
    assert out.hit_signal_count == _reference_outcome(req, evs)["hit_signal_count"]


def test_switch_on_guard_falls_back_but_leaves_trace(monkeypatch):
    """缺时间数据 ⇒ 通道不接管，判定与现状逐位一致，只多一行 took_over=False。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", start=None),                  # 工作块但无时间
        _ev("E02", quote="Java 后端订单系统", role="参与", start=None),
    ]
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    ref = _reference_outcome(req, evs)
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    out = judge_requirement(req, evs)
    _assert_same(out, ref)
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is False
    assert row["n"] == 5 and row["blocks_total"] == 2 and row["blocks_dated"] == 0


def test_switch_on_kills_unrelated_false_satisfy(monkeypatch):
    """总年限不足且没有相关工作经历 ⇒ 杀成「简历未证明」（现状是部分满足/2）。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    # capability 置空 ⇒ 信号全集只有「后端」一条 ⇒ 现状命中 1 项 → 部分满足
    req = _req(signals=["后端"], capability=None)
    evs = [
        # 严格命中在技能块上 —— 现状靠它给部分满足
        _ev("E01", quote="熟悉后端开发", source="专业技能", start=None),
        # 工作块只有 3 年且不命中信号（相似召回进候选集）
        _ev("E02", quote="Java 相关平台开发", role="参与",
            start=2018, end=2020),
    ]
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    ref = _reference_outcome(req, evs)
    assert ref["state"] == "部分满足" and ref["score"] == 2   # 现状基线先钉住
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    out = judge_requirement(req, evs)
    assert out.state == "简历未证明" and out.score is None
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["union_years"] == 3 and row["related_years"] == 0
    assert "不足要求的 5 年" in out.reason


def test_switch_on_no_trace_row_for_non_channel_shape(monkeypatch):
    """开着开关但文本抽不出 N ⇒ 不是通道形状，连轨迹行都不写。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req(text="熟悉 Java 后端开发", signals=["Java", "后端"])
    evs = [_ev("E01")]
    out = judge_requirement(req, evs)
    assert not (out.search_trace or {}).get("year_verify")
    _assert_same(out, _reference_outcome(req, evs))


def test_switch_on_keeps_gate_verdict(monkeypatch):
    """通道接管不碰门槛三态 —— 门槛照旧扫全部证据。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req(text="3 年以上后端经验", signals=["后端"], capability="后端",
               is_gate=True, gate_rule={"required_signals": ["后端"]})
    evs = [_ev("E01", quote="负责后端服务开发", start=2018, end=2024)]
    out = judge_requirement(req, evs)
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert out.state == "满足"                    # 年限通道的裁决
    assert out.gate_state == "通过"               # 门槛独立判定，不受影响
