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
    build_candidates,
    build_missing,
    compose_reason,
    compute_tier_from_matched,
    judge_requirement,
    match_evidence,
    sanitize_model_reasoning,
)
from app.services.llm import CallMeter  # noqa: E402
from app.services.model_judging import (  # noqa: E402
    judge_requirement_with_model,
    parse_judge_response,
    validate_citations,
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


def test_year_verify_enabled_by_default():
    """默认开（波 2.5 T4.7 采纳：主理人拍板毒分退场判性 + 判据条款修订）。
    回滚 = 关本开关，代码留档。开关关的逐位一致测试不受影响（显式传 False）。"""
    assert settings.YEAR_VERIFY_ENABLED is True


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


def test_switch_on_resume_level_union_counts_blocks_outside_candidates(monkeypatch):
    """波 2 Task 4.5 ②：U 的输入是**简历级**工作块，不再限候选集。

    E02（2020–2023）不命中信号 ⇒ 进不了严格命中（旧接线它进不了 U 的并集
    ⇒ U=4<5 误杀成部分满足 —— Task 4 实测的假杀形态）；
    简历级聚合后 U = 2020..2026 = 7 ≥ 5，R=4 ≥ ceil(0.6×5)=3 ⇒ 满足不降档。
    """
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req(text="五年以上服务端开发经验", signals=["服务端"], capability=None)
    evs = [
        _ev("E01", quote="主导服务端订单系统开发", role="主导", start=2023, end=2026),
        _ev("E02", quote="负责交易与库存模块开发", role="参与", start=2020, end=2023),
    ]
    out = judge_requirement(req, evs)
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["union_years"] == 7               # 候选集外的那段也计入
    assert row["related_years"] == 4             # 只 E01 命中「服务端」
    assert row["blocks_total"] == 2 and row["blocks_dated"] == 2
    assert out.state == "满足" and out.score == 4   # 主导无量化；R 到线不降档
    assert "降一档" not in out.reason


def test_switch_on_unproven_when_no_related_work_even_if_years_enough(monkeypatch):
    """波 2 Task 4.5 ①：R==0 ⇒ 未证明（spec 保守版原意），总年限够也不给满足。

    E00 只是让严格命中非空（挂点前提：通道只在检索找到对应证据时尝试）；
    工作经历块不命中信号 ⇒ R=0 ⇒ 总年限够（7 年）也判未证明。
    """
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req(text="3 年以上前端开发经验", signals=["视觉设计"], capability=None)
    evs = [
        _ev("E00", quote="熟悉视觉设计规范", source="专业技能"),
        _ev("E01", quote="负责后端接口开发", role="主导",
            quant="QPS 5000", start=2018, end=2024),
    ]
    out = judge_requirement(req, evs)
    assert out.state == "简历未证明" and out.score is None
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["union_years"] == 7 and row["related_years"] == 0
    assert "达到要求的 3 年" in out.reason
    assert "没有一段工作经历命中本条要求信号" in out.reason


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


def test_switch_on_ratio_two_thirds_falls_back(monkeypatch):
    """3 块里 2 块无日期（missing_ratio=2/3 > 0.5）⇒ 不接管，走现状口径。

    波 2 Task 3 修复轮：审查者把守卫阈值 0.5 突变成 0.05 后全部用例仍绿
    ⇒ 守卫带里没有断言。这条钉住 >0.5 一侧的**接线行为**；
    带内（≤0.5 照常接管）由下一条钉 —— 那条才是突变的捕获器。
    """
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=None),
        _ev("E03", quote="Java 后端网关", role="参与", start=None),
    ]
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    ref = _reference_outcome(req, evs)
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    out = judge_requirement(req, evs)
    _assert_same(out, ref)                      # 现状口径原样
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is False
    assert row["blocks_total"] == 3 and row["blocks_dated"] == 1


def test_switch_on_ratio_one_third_still_takes_over(monkeypatch):
    """missing_ratio=1/3 ∈ (0.05, 0.5] ⇒ 照常接管（守卫带**带内**侧的钉子）。

    ⚠️ 这条是 0.5→0.05 突变的**捕获器**：阈值被放松成 0.05 时，
    1/3 > 0.05 会被错误退回，本条当场红。
    """
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
        _ev("E03", quote="Java 后端网关", role="参与", start=None),  # ratio=1/3
    ]
    out = judge_requirement(req, evs)
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["blocks_total"] == 3 and row["blocks_dated"] == 2
    assert out.state == "满足"                  # U=7 ≥ 5，R=7，年限说了算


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


# ================================================================ 波 2 Task 3 补单
# 模型路径的对称接入 —— 同一份 year_channel_attempt，同一个接管结论。


class _StubLLM:
    """按脚本返回固定输出（test_model_judging.py 同款）。"""

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0
        self.meter = CallMeter(budget=60, warn_at=45)

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        self.meter.record(None)
        return self.payload


def _model_payload(reasoning="简历里主导过 Java 后端服务"):
    return {
        "evidence": [
            {"ev_code": "E01", "counts": True,
             "hit_signals": ["Java"], "why": "主导过"},
        ],
        "reasoning": reasoning,
        "verdict": "满足", "score": 4,
    }


def _model_reference(req, evs, payload):
    """模型路径的**现状参照** —— 用未被本波改动的现行组装件逐位重走。"""
    cands = build_candidates(req, evs)
    model = parse_judge_response(payload)
    accepted, _rejected, _dropped = validate_citations(model, cands.all, req)
    state, score, hit_count, role, _f = compute_tier_from_matched(
        req, cands.strict, settings.REQUIRED_SIGNALS_HIT)
    safe, _blocked = sanitize_model_reasoning(model.reasoning)
    reason = compose_reason(
        state, score, role, hit_count, model_reasoning=safe,
        rejected_count=max(len(cands.all) - len(accepted), 0),
        accepted_count=len(accepted))
    missing = build_missing(
        req, state, score, hit_count, role,
        rejected_count=max(len(cands.all) - len(accepted), 0),
        accepted_count=len(accepted))
    return {
        "state": state, "score": score, "reason": reason, "missing": missing,
        "cited_ev": [m.evidence.ev_code for m in cands.strict[:5]],
        "hit_signal_count": hit_count,
    }


def _assert_same(out, ref):
    assert out.state == ref["state"]
    assert out.score == ref["score"]
    assert out.reason == ref["reason"]
    assert out.missing == ref["missing"]
    assert out.cited_ev == ref["cited_ev"]
    assert out.hit_signal_count == ref["hit_signal_count"]


def test_model_path_switch_off_bit_identical(monkeypatch):
    """开关关 ⇒ 模型路径与现状逐位一致，连轨迹行都不写。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
    ]
    payload = _model_payload()
    out = judge_requirement_with_model(
        req, build_candidates(req, evs), evs, _StubLLM(payload))
    _assert_same(out, _model_reference(req, evs, payload))
    assert not (out.search_trace or {}).get("year_verify")


def test_model_path_switch_off_no_years_untouched(monkeypatch):
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", False)
    req = _req(text="熟悉 Java 后端开发", signals=["Java", "后端"])
    evs = [_ev("E01")]
    payload = _model_payload()
    out = judge_requirement_with_model(
        req, build_candidates(req, evs), evs, _StubLLM(payload))
    _assert_same(out, _model_reference(req, evs, payload))
    assert not (out.search_trace or {}).get("year_verify")


def test_model_path_switch_on_takes_over(monkeypatch):
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
    ]
    payload = _model_payload()
    cands = build_candidates(req, evs)
    out = judge_requirement_with_model(req, cands, evs, _StubLLM(payload))
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["n"] == 5 and row["union_years"] == 7
    assert out.state == "满足" and out.score == 5
    # 真依据，且**不带**「模型推理：」前缀 —— 两条路径的接管文案逐字一致
    assert "日历年覆盖" in out.reason and "7 年" in out.reason
    assert "模型推理：" not in out.reason
    assert out.cited_ev == ["E01", "E02"]
    # 命中数仍与现行同源（观测口径不换）
    assert out.hit_signal_count == \
        _model_reference(req, evs, payload)["hit_signal_count"]
    # 模型观测照旧留痕
    assert out.search_trace.get("model_reasoning") == "简历里主导过 Java 后端服务"
    assert "年限验真通道接管" in out.search_trace.get("hits_basis", "")


def test_model_path_judging_note_credits_year_channel(monkeypatch):
    """接管 + 模型与裁决不一致 ⇒ judging_note 说「已采信年限验真通道裁决」。

    波 2 Task 3 修复轮 Minor②：接管时 canonical 已不是锚定表的档位，
    对账的话若还写「已采信锚定表」，与 hits_basis 的「年限验真通道接管」
    自相矛盾。模型说 4 分、年限裁决 5 分 ⇒ note 必然触发，正好钉措辞。
    """
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
    ]
    payload = _model_payload()                  # verdict=满足 score=4，裁决是满足/5
    cands = build_candidates(req, evs)
    out = judge_requirement_with_model(req, cands, evs, _StubLLM(payload))
    note = out.search_trace.get("judging_note", "")
    assert "已采信年限验真通道裁决" in note
    assert "已采信锚定表" not in note
    assert out.search_trace.get("hits_basis", "").startswith("年限验真通道接管")


def test_model_path_guard_falls_back(monkeypatch):
    """缺时间数据 ⇒ 模型路径也不接管，判定与现状逐位一致，只多 took_over=False。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req()
    evs = [
        _ev("E01", start=None),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=None),
    ]
    payload = _model_payload()
    cands = build_candidates(req, evs)
    out = judge_requirement_with_model(req, cands, evs, _StubLLM(payload))
    _assert_same(out, _model_reference(req, evs, payload))
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is False
    assert row["n"] == 5 and row["blocks_total"] == 2 and row["blocks_dated"] == 0


def test_model_path_kills_unrelated_false_satisfy(monkeypatch):
    """总年限不足且无相关工作经历 ⇒ 模型路径同样杀成「简历未证明」。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    req = _req(signals=["后端"], capability=None)
    evs = [
        _ev("E01", quote="熟悉后端开发", source="专业技能", start=None),
        _ev("E02", quote="Java 相关平台开发", role="参与",
            start=2018, end=2020),
    ]
    payload = _model_payload()
    cands = build_candidates(req, evs)
    out = judge_requirement_with_model(req, cands, evs, _StubLLM(payload))
    assert out.state == "简历未证明" and out.score is None
    assert "不足要求的 5 年" in out.reason
    row = (out.search_trace or {}).get("year_verify")
    assert row and row["took_over"] is True
    assert row["union_years"] == 3 and row["related_years"] == 0


def test_two_paths_same_conclusion_on_same_input(monkeypatch):
    """**不变量**：同一份候选证据 ⇒ 两条路径的接管结论逐位一致。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    evs = [
        _ev("E01", quant="支撑日均 500 万请求"),
        _ev("E02", quote="Java 后端订单系统", role="参与", start=2020, end=2024),
    ]
    payload = _model_payload()
    # 各自用全新的 requirement 对象（避免轨迹对象互相污染）
    pure = judge_requirement(_req(), evs)
    model = judge_requirement_with_model(
        _req(), build_candidates(_req(), evs), evs, _StubLLM(payload))
    # 结论五件套 + 命中数逐位一致
    assert (pure.state, pure.score) == (model.state, model.score)
    assert pure.reason == model.reason
    assert pure.missing == model.missing
    assert pure.cited_ev == model.cited_ev
    assert pure.hit_signal_count == model.hit_signal_count
    # 轨迹的年限行也一致（同一份纯函数算出来的）
    prow = (pure.search_trace or {}).get("year_verify")
    mrow = (model.search_trace or {}).get("year_verify")
    assert prow == mrow and prow["took_over"] is True
    assert prow["union_years"] == 7 and prow["n"] == 5


def test_two_paths_same_conclusion_guard_case(monkeypatch):
    """守卫退回的不变量：同输入 ⇒ 两条路径都不接管、判定结论一致。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    evs = [_ev("E01", start=None), _ev("E02", start=None, role="参与")]
    payload = _model_payload()
    pure = judge_requirement(_req(), evs)
    model = judge_requirement_with_model(
        _req(), build_candidates(_req(), evs), evs, _StubLLM(payload))
    assert (pure.state, pure.score) == (model.state, model.score)
    assert pure.missing == model.missing
    prow = (pure.search_trace or {}).get("year_verify")
    mrow = (model.search_trace or {}).get("year_verify")
    assert prow == mrow and prow["took_over"] is False


def test_two_paths_same_conclusion_resume_level_union(monkeypatch):
    """不变量（波 2 Task 4.5 ②）：候选集外的工作块计入 U 后，
    两条路径的接管结论与轨迹行仍逐位一致。"""
    monkeypatch.setattr(settings, "YEAR_VERIFY_ENABLED", True)
    evs = [
        _ev("E01", quote="主导服务端订单系统开发", role="主导", start=2023, end=2026),
        _ev("E02", quote="负责交易与库存模块开发", role="参与", start=2020, end=2023),
    ]
    payload = _model_payload()
    pure = judge_requirement(
        _req(text="五年以上服务端开发经验", signals=["服务端"], capability=None), evs)
    req_b = _req(text="五年以上服务端开发经验", signals=["服务端"], capability=None)
    model = judge_requirement_with_model(
        req_b, build_candidates(req_b, evs), evs, _StubLLM(payload))
    assert (pure.state, pure.score) == (model.state, model.score)
    assert pure.reason == model.reason
    prow = (pure.search_trace or {}).get("year_verify")
    mrow = (model.search_trace or {}).get("year_verify")
    assert prow == mrow and prow["took_over"] is True
    assert prow["union_years"] == 7 and prow["related_years"] == 4
