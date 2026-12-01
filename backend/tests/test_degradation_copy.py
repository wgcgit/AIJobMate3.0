"""state ↔ score 不匹配时的降级 —— **文案也要一起降**（终审复审 N-1）

PRD §三态判定：「state 与 score 一一对应，落库校验器强制检查」。

不匹配时的取舍是终审 I-4 定的：**降级，不抛异常** ——
抛异常会让整份分析失败，用户什么都看不到。

但降级**只改状态不改文案**，落库行就成了这样：

| 字段 | 值 |
|---|---|
| state | 简历未证明 |
| score | null |
| reason | **有明确证据支持：主导，命中 4 项信号** |
| missing | 缺少可量化的成果或达标的规模证明 |

→ 报告页上：**状态标签「简历未证明」/ 正文「有明确证据支持」/
缺失「缺少可量化的成果或达标的规模证明」** ——
**三处自相矛盾**，与 I-3 修掉的那一类一模一样。

⚠️ 而且降级这件事**页面上一个字都没有**：
note 进了 `result.notes`（`ReportSnapshot` 没有这列）→ 不落库；
API 响应里没有 notes 字段 → 不进响应；
唯一落库的 `state_score_degraded` **不在前端白名单里** → 页面不显示。
（前端那半边在 `frontend/tests/components/searchTrace.spec.ts`。）
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.analysis import AnalysisResult, _enforce_state_score  # noqa: E402
from app.services.judging import (  # noqa: E402
    UNPROVEN_MISSING,
    UNPROVEN_REASON,
    JudgementOutcome,
    degrade_to_unproven,
)
from app.services.scoring import AggregateResult  # noqa: E402

# 满足档的文案 —— 降级**之前**的样子。
# 降级之后这句话**一个字都不许留在** reason / missing 里。
_SATISFIED_REASON = "有明确证据支持：主导，命中 4 项信号"
_SATISFIED_MISSING = "缺少可量化的成果或达标的规模证明"


def _judgement(state="满足", score=2, reason=_SATISFIED_REASON,
               missing=_SATISFIED_MISSING) -> JudgementOutcome:
    return JudgementOutcome(
        req_code="R01", state=state, score=score,
        reason=reason, missing=missing, hit_signal_count=4,
        search_trace={"hits_basis": "命中 4 项"},
    )


def _result(j: JudgementOutcome) -> AnalysisResult:
    return AnalysisResult(
        requirements=[], weights=[], weight_details=[], evidences=[],
        judgements=[j], aggregate=AggregateResult(score=50.0, coverage=1.0),
        jd_hash="jd", resume_hash="resume", requirement_set_hash="req",
    )


class TestTheDegradationRewritesTheCopy:
    """**降级 = 状态、分数、文案一起降。**"""

    def test_the_aggregation_stage_degrades_the_copy_too(self):
        """聚合前那道校验降级时，文案必须跟着换成「未证明」那一份。"""
        j = _judgement()
        _enforce_state_score([j], _result(j))

        assert j.state == "简历未证明"
        assert j.score is None
        assert j.reason == UNPROVEN_REASON
        assert j.missing == UNPROVEN_MISSING
        assert _SATISFIED_REASON not in j.reason
        assert _SATISFIED_MISSING not in j.missing

class TestTheUnprovenCopyHasOnlyOneImplementation:
    """降级文案**只有一份** —— 全仓不许抄第二遍。"""

    def test_the_degradation_helper_returns_the_shared_copy(self):
        state, score, reason, missing = degrade_to_unproven(
            "满足", 2, _SATISFIED_REASON, _SATISFIED_MISSING)
        assert state == "简历未证明"
        assert score is None
        assert reason == UNPROVEN_REASON
        assert missing == UNPROVEN_MISSING

    def test_the_two_degradation_stages_agree_on_the_copy(self):
        """两处降级（聚合前 / 落库前）用**同一个函数**。

        抄两份就会漂：PRD 改一次文案要改两处，必漏一处。
        """
        from app.services import analysis as analysis_mod
        from app.services import persistence as persistence_mod

        assert analysis_mod.degrade_to_unproven is degrade_to_unproven
        assert persistence_mod.degrade_to_unproven is degrade_to_unproven
