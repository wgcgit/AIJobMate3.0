## Task 1: 抽出锚定表，命中信号改并集口径

**Files:**
- Create: `backend/app/services/anchors.py`
- Create: `backend/tests/test_anchors.py`
- Modify: `backend/app/services/judging.py`（`DEFAULT_ANCHOR_ORDER` 迁走、`judge_requirement` 重写、`_scale_meets` 迁走、`_build_reason` 精简）
- Modify: `backend/tests/test_judging.py`（补并集口径断言）

**Interfaces:**
- Consumes: `app.services.evidence.EvidenceBlock`、`app.services.structuring.StructuredRequirement`
- Produces:
  ```python
  # anchors.py
  ROLE_RANK: Dict[str, int]                     # {"主导": 3, "参与": 2, "旁观": 1}
  DEFAULT_ANCHOR_ORDER: Tuple[str, ...]         # ("role", "recent", "signals")

  @dataclass
  class AcceptedEvidence:
      evidence: EvidenceBlock
      hit_signals: List[str] = field(default_factory=list)
      @property
      def signal_count(self) -> int: ...

  @dataclass
  class AnchorFacts:
      hit_signals: List[str] = field(default_factory=list)
      role: str = "参与"
      is_recent: bool = False
      is_stale: bool = False
      any_3_to_5: bool = False
      has_time_info: bool = False
      has_quant: bool = False
      scale_ok: bool = False
      @property
      def hit_signal_count(self) -> int: ...

  def select_best(accepted, anchor_order=None) -> Optional[AcceptedEvidence]: ...
  def compute_anchors(requirement, accepted, role) -> AnchorFacts: ...
  def apply_anchor_table(facts, required_signals_hit=2) -> Tuple[str, Optional[int]]: ...
  def scale_meets(requirement, evidences) -> bool: ...
  ```

**背景（实现者必读）：**

现在 `judge_requirement` 里内联着锚定表的计算。纯计算路径（模型不可用时的兜底）和即将到来的模型路径**必须用同一份锚定表代码** —— 否则「降级」就变成「换了一套口径」，用户会看到同一次评分里前后不一致的结论。

`hit_signal_count` 从「各证据命中数的最大值」改成「所有被采纳证据的命中信号并集大小」。理由：一条证据命中 1 个信号、另一条命中另一个信号，这是「命中了 2 项信号」；取最大值会算成 1，把满足判成部分满足。

**已核实的现状：** 现有 `test_judging.py` 的断言里，**只有一条用了多条证据**（`test_cited_ev_capped_at_five`，8 条同 quote 的证据，每条都命中 2 个信号），所以并集口径**不会改动任何现有断言**。但这也意味着这个口径变更**完全没有测试覆盖** —— 必须补。

- [ ] **Step 1: 写 `test_anchors.py` 的失败测试**

创建 `backend/tests/test_anchors.py`：

```python
"""五档锚定表 —— 纯计算的判定内核

**这里测的东西是 PRD §三态判定的规范本身。**

锚定表规定「判定落到哪一档」，不许在区间里自由取值。
模型的判断力体现在「哪些证据算数、命中了哪些信号」，
落到哪一档由本模块说了算 —— 所以这张表必须被逐档锁住。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.anchors import (  # noqa: E402
    AcceptedEvidence,
    AnchorFacts,
    apply_anchor_table,
    compute_anchors,
    select_best,
)
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(rubric=None, signals=None):
    return StructuredRequirement(
        req_code="R01",
        text="熟悉 Java 开发",
        level="core",
        paragraph="要求段",
        wording="优先",
        count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        rubric=rubric or {},
    )


def _ev(code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统",
        role="主导", recent=True, quant=None, scale=None, tr=None):
    if tr is None:
        tr = {"start_year": 2024, "end_year": 2025, "recent_3y": recent,
              "stale_3_to_5y": False, "all_before_5y": not recent}
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range=tr, role=role, action="", tech="",
        scale=scale, result_quant=quant, span={"start": 0, "end": 10},
        confidence="high", verified=1,
    )


class TestUnionSignalCount:
    """命中信号数是并集，不是最大值。"""

    def test_two_evidence_one_signal_each_counts_two(self):
        """一条证据命中 1 个信号、另一条命中 1 个 → 并集是 2，不是 1。

        取最大值会算成 1，把满足判成部分满足 —— 白扣一档。
        """
        a = AcceptedEvidence(_ev("E01", quote="使用 Java 开发"), ["Java"])
        b = AcceptedEvidence(_ev("E02", quote="用 Spring Boot 做服务"), ["Spring"])
        facts = compute_anchors(_req(), [a, b], "主导")
        assert facts.hit_signal_count == 2
        assert facts.hit_signals == ["Java", "Spring"]

    def test_same_signal_in_two_evidence_counts_once(self):
        a = AcceptedEvidence(_ev("E01", quote="使用 Java"), ["Java"])
        b = AcceptedEvidence(_ev("E02", quote="Java 开发"), ["Java"])
        facts = compute_anchors(_req(), [a, b], "主导")
        assert facts.hit_signal_count == 1

    def test_empty_accepted_is_zero(self):
        facts = compute_anchors(_req(), [], "参与")
        assert facts.hit_signal_count == 0


class TestApplyAnchorTable:
    """逐档验证。每一档都要能被唯一地构造出来。"""

    def test_s5_dominant_recent_with_quant(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True, has_quant=True)
        assert apply_anchor_table(facts) == ("满足", 5)

    def test_s5_dominant_recent_with_scale(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True, scale_ok=True)
        assert apply_anchor_table(facts) == ("满足", 5)

    def test_s4_dominant_recent_without_quant(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 4)

    def test_s3_participant_recent(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="参与",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 3)

    def test_s2_single_signal(self):
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s2_bystander_with_recent_contact(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s2_stale_usage(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=False, has_time_info=True, any_3_to_5=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s1_all_stale(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=False, has_time_info=True, is_stale=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_s1_no_recent_contact(self):
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=False, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_unknown_time_is_not_penalised(self):
        """没有时间信息时，时效锚点整体不适用 —— 不按「不近期」扣到 1。

        学历、证书、项目片段常常不带年份。
        把「不知道」当成「很久以前」会平白扣分：
        2015 年拿的学位证不因为「没写年份」就不算数。
        """
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=False, has_time_info=False)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_bystander_is_never_satisfied(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=True, has_time_info=True)
        state, _score = apply_anchor_table(facts)
        assert state == "部分满足"

    def test_state_score_one_to_one_mapping(self):
        """state 与 score 一一对应（PRD §三态判定）。"""
        for role in ("主导", "参与", "旁观"):
            for n in range(0, 4):
                for recent in (True, False):
                    facts = AnchorFacts(
                        hit_signals=[f"s{i}" for i in range(n)],
                        role=role, is_recent=recent, has_time_info=True,
                    )
                    state, score = apply_anchor_table(facts)
                    allowed = {"满足": {3, 4, 5}, "部分满足": {1, 2}}
                    assert score in allowed[state], (role, n, recent, state, score)


class TestSelectBest:
    """最优证据的挑选 —— 顺序敏感是有意的。"""

    def test_default_order_picks_highest_role(self):
        a = AcceptedEvidence(_ev("E01", role="旁观"), ["Java"])
        b = AcceptedEvidence(_ev("E02", role="主导"), ["Java"])
        assert select_best([a, b]).evidence.ev_code == "E02"

    def test_perturbed_order_can_pick_another(self):
        """扰动锚点顺序会挑到不同的证据 —— 稳定性采样靠这个测出顺序敏感。

        默认顺序 role 优先 → 选主导（哪怕信号少）；
        扰动成 signals 优先 → 选信号多的那条（角色退居其次）。
        """
        a = AcceptedEvidence(_ev("E01", role="主导"), ["Java"])
        b = AcceptedEvidence(_ev("E02", role="参与"), ["Java", "Spring", "MySQL"])
        assert select_best([a, b]).evidence.ev_code == "E01"
        best = select_best([a, b], anchor_order=("signals", "role", "recent"))
        assert best is not None
        assert best.evidence.ev_code == "E02"

    def test_empty_returns_none(self):
        assert select_best([]) is None
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_anchors.py -q
```
Expected: FAIL —— `ModuleNotFoundError: No module named 'app.services.anchors'`

- [ ] **Step 3: 写 `anchors.py`**

创建 `backend/app/services/anchors.py`：

```python
"""五档锚定表 —— PRD §三态判定

判定和打是两件事：

- **判定**：命中了几项信号、时效如何、角色是什么 → 落到三态之一
- **打分**：在状态之内，锚点组合落到五档的哪一档

这两件事都由本模块算，**纯计算、不调模型**。

**为什么单独抽出来**

纯计算路径（模型不可用时的兜底）与模型路径必须用**同一份**锚定表代码。
否则两条路径会给出不同的分数，「降级」就变成「换了一套口径」——
用户会看到同一次评分里前后不一致的结论。

**命中信号数是并集，不是最大值**

一条证据命中 1 个信号、另一条命中另一个信号，
这是「命中了 2 项信号」—— 取最大值会算成 1，把满足判成部分满足。
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.services.evidence import EvidenceBlock
from app.services.structuring import StructuredRequirement

# 角色优先级 —— PRD §三态判定：「命中证据按 role 取最高者（主导 > 参与 > 旁观）」
ROLE_RANK = {"主导": 3, "参与": 2, "旁观": 1}

# 锚点属性的默认查阅顺序：角色 → 时间新旧 → 命中信号数
#
# PRD §三态判定前置：「命中证据按 role 取最高者（主导 > 参与 > 旁观），
# time_range 取最近者。」所以角色第一、时间第二。
# 信号数放最后，只是为了在角色与时间都相同时挑证据更全的那一条。
DEFAULT_ANCHOR_ORDER = ("role", "recent", "signals")

_NUM = re.compile(r"[\d.]+")


@dataclass
class AcceptedEvidence:
    """通过校验、进入锚定表的证据。

    `hit_signals` 是**这条证据**命中的信号，不是全部 ——
    全部的并集由 `compute_anchors` 算。
    """

    evidence: EvidenceBlock
    hit_signals: List[str] = field(default_factory=list)

    @property
    def signal_count(self) -> int:
        return len(self.hit_signals)


@dataclass
class AnchorFacts:
    """锚点事实 —— 锚定表的全部输入"""

    hit_signals: List[str] = field(default_factory=list)
    role: str = "参与"
    is_recent: bool = False
    is_stale: bool = False
    any_3_to_5: bool = False
    has_time_info: bool = False
    has_quant: bool = False
    scale_ok: bool = False

    @property
    def hit_signal_count(self) -> int:
        return len(self.hit_signals)


def select_best(
    accepted: Sequence[AcceptedEvidence],
    anchor_order: Optional[Sequence[str]] = None,
) -> Optional[AcceptedEvidence]:
    """按锚点顺序挑最优证据。

    PRD §三态判定前置：「命中证据按 role 取最高者（主导 > 参与 > 旁观），
    time_range 取最近者。」默认顺序 role → recent → signals 就是这个意思。

    **顺序敏感是有意的。** 稳定性采样会扰动这个顺序 ——
    如果换个顺序结论就变了，说明判定对内部顺序敏感，
    用户看到的分数会随实现细节漂移。这种敏感必须被测出来。
    """
    if not accepted:
        return None

    order = tuple(anchor_order) if anchor_order else DEFAULT_ANCHOR_ORDER

    def sort_key(item: AcceptedEvidence):
        parts = []
        for attr in order:
            if attr == "role":
                parts.append(-ROLE_RANK.get(item.evidence.role or "参与", 2))
            elif attr == "signals":
                parts.append(-item.signal_count)
            elif attr == "recent":
                tr = item.evidence.time_range or {}
                parts.append(0 if tr.get("recent_3y") else 1)
            else:
                parts.append(0)
        return tuple(parts)

    return sorted(accepted, key=sort_key)[0]


def compute_anchors(
    requirement: StructuredRequirement,
    accepted: Sequence[AcceptedEvidence],
    role: str,
) -> AnchorFacts:
    """从被采纳的证据算出锚点事实。

    `role` 由调用方给出 —— 它取自**最优证据**，
    因为挑最优证据要看锚点顺序，而那是判定层的事。
    """
    signals: List[str] = []
    for item in accepted:
        for s in item.hit_signals:
            if s and s not in signals:
                signals.append(s)

    is_recent = False
    any_3_to_5 = False
    has_time_info = False
    has_quant = False

    for item in accepted:
        ev = item.evidence
        tr = ev.time_range or {}
        if tr:
            has_time_info = True
            if tr.get("recent_3y"):
                is_recent = True
            if tr.get("stale_3_to_5y"):
                any_3_to_5 = True
        if ev.result_quant:
            has_quant = True

    # 全部来自 5 年前：每一条被采纳的证据都带 all_before_5y。
    # 有一条没有时间信息就不算「全部来自 5 年前」——
    # 「不知道」不等于「很久以前」。
    stale_flags = [
        bool((item.evidence.time_range or {}).get("all_before_5y"))
        for item in accepted
    ]
    is_stale = bool(stale_flags) and all(stale_flags)

    return AnchorFacts(
        hit_signals=signals,
        role=role,
        is_recent=is_recent,
        is_stale=is_stale,
        any_3_to_5=any_3_to_5,
        has_time_info=has_time_info,
        has_quant=has_quant,
        scale_ok=scale_meets(requirement, [item.evidence for item in accepted]),
    )


def apply_anchor_table(
    facts: AnchorFacts,
    required_signals_hit: int = 2,
) -> Tuple[str, Optional[int]]:
    """按 PRD §三态判定的五档锚定表落状态与分数。

    返回 (state, score)。

    | s | 锚定条件 |
    |---|---|
    | 5 | 主导 + 命中≥2 + 近3年 + 有量化或规模达标 |
    | 4 | 主导 + 命中≥2 + 近3年 |
    | 3 | 参与 + 命中≥2 + 近3年 |
    | 2 | 命中=1；或命中≥2 但旁观且近3年；或命中≥2 但 3–5 年前 |
    | 1 | 命中≤1 且无近期；或全部来自 5 年前；或旁观且无主导/参与动作 |

    **没有时间信息时不按「不近期」扣分。**
    学历、证书、项目片段常常不带年份 ——
    把「不知道」当成「很久以前」会平白扣分：
    2015 年拿的学位证不因为「没写年份」就不算数。
    所以没有时间信息时，时效锚点整体不适用（既不加分也不扣分）。
    """
    n = facts.hit_signal_count
    recent_ok = facts.is_recent or not facts.has_time_info

    # ---- 状态判定
    #   满足     = 命中信号 ≥2 且最近 3 年内使用，且角色不是旁观
    #   部分满足 = 其余有证据的情况
    #   未证明   = 等价检索后无任何对应证据（判定层提前返回，不走这里）
    if n >= required_signals_hit and recent_ok and facts.role != "旁观":
        state = "满足"
    else:
        state = "部分满足"

    # ---- 分数：五档锚定表（分支顺序与 PRD 一致，不能换）
    if state == "满足":
        if facts.role == "主导":
            score = 5 if (facts.has_quant or facts.scale_ok) else 4
        else:
            score = 3
    else:
        # 部分满足：
        #   s=2 命中信号=1；或命中 ≥2 但旁观且近 3 年内有接触；或命中 ≥2 但 3–5 年前
        #   s=1 命中信号 ≤1 且无近期接触；或全部证据来自 5 年前；或旁观且无主导/参与动作
        if facts.is_stale:
            score = 1
        elif facts.any_3_to_5:
            score = 2
        elif facts.role == "旁观":
            score = 2 if recent_ok else 1
        elif n <= 1:
            score = 2 if recent_ok else 1
        else:
            score = 1

    return state, score


def scale_meets(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
) -> bool:
    """规模是否达到 rubric 要求。

    rubric 里没有 `min_scale` 就一律不达标。
    """
    rubric = requirement.rubric or {}
    min_scale = rubric.get("min_scale")
    if not min_scale:
        return False
    gate = str(min_scale)
    for ev in evidences:
        scale = ev.scale
        if not scale:
            continue
        value = str(scale.get("value", ""))
        if gate in value:
            return True
        nums = _NUM.findall(value)
        gate_nums = _NUM.findall(gate)
        if nums and gate_nums:
            try:
                if float(nums[0]) >= float(gate_nums[0]):
                    return True
            except ValueError:
                continue
    return False
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_anchors.py -q
```
Expected: PASS（18 条）

- [ ] **Step 5: 改 `judging.py` 用上锚定表**

在 `backend/app/services/judging.py` 的 import 段加上：

```python
from app.services.anchors import (
    DEFAULT_ANCHOR_ORDER,
    AcceptedEvidence,
    apply_anchor_table,
    compute_anchors,
    select_best,
)
```

删掉 `judging.py` 里原来那行 `DEFAULT_ANCHOR_ORDER = ("role", "recent", "signals")`
定义及其上方注释（已迁到 `anchors.py`）。
**保留这条 import** —— `stability.py` 现在从 `judging` 导入它，
导入路径不变就不用改 `stability.py`。

把 `judge_requirement` 整个函数替换成：

```python
def judge_requirement(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    required_signals_hit: int = 2,
    anchor_order: Optional[Sequence[str]] = None,
) -> JudgementOutcome:
    """对一条要求做判定（**纯计算路径**）。

    这是模型不可用时的兜底，也是稳定性采样里不重调模型时走的路。

    `anchor_order` 是**锚点属性的查阅顺序**。
    命中多条证据时按这个顺序挑最优证据；顺序不同可能挑到不同的证据，
    进而给出不同的档位。稳定性采样会传入**扰动过的**顺序 —— 那是有意的：
    如果换个顺序结论就变了，说明判定对内部顺序敏感，
    用户看到的分数会随实现细节漂移。这种敏感必须被测出来。
    """
    matched = match_evidence(requirement, evidences)

    if not matched:
        return _unproven_outcome(requirement, evidences)

    accepted = [
        AcceptedEvidence(evidence=m.evidence, hit_signals=list(m.hit_signals))
        for m in matched
    ]
    best = select_best(accepted, anchor_order)
    role = (best.evidence.role or "参与") if best else "参与"
    facts = compute_anchors(requirement, accepted, role)
    state, score = apply_anchor_table(facts, required_signals_hit)

    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state=state,
        score=score,
        # 引用按**证据顺序**取前 5 —— 与改动前一致。
        # 证据顺序是稳定性采样扰动的对象之一，
        # 引用顺序跟着变正是「顺序敏感」的表现。
        cited_ev=[m.evidence.ev_code for m in matched[:5]],
        reason=compose_reason(state, score, role, facts.hit_signal_count),
        missing=build_missing(requirement, state, score, facts.hit_signal_count, role),
        hit_signal_count=facts.hit_signal_count,
        search_trace=requirement.search_trace,
        conflict=bool(requirement.conflict),
    )

    if requirement.is_gate:
        outcome.gate_state, outcome.gate_reason = judge_gate(requirement, evidences, matched)
    return outcome


def _unproven_outcome(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
) -> JudgementOutcome:
    """简历未证明 —— 完成等价检索后仍无任何对应证据。

    检索轨迹照样落库：PRD §三态判定要求「判定前必须跑等价检索，
    检索轨迹落库」，而「未证明」恰恰是用户最需要看轨迹的状态 ——
    文案里那句「可展开查看检索范围」指的就是它。
    """
    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state="简历未证明",
        score=None,
        reason="简历中未找到相关描述，可展开查看检索范围",
        missing="简历中未找到相关描述",
        hit_signal_count=0,
        search_trace=requirement.search_trace,
        conflict=bool(requirement.conflict),
    )
    if requirement.is_gate:
        # 门槛独立判定 —— 即使没有正向命中，
        # 简历里的冲突表述本身就能判「不通过」。
        outcome.gate_state, outcome.gate_reason = judge_gate(requirement, evidences, [])
    return outcome
```

把 `_build_reason` 换成下面两个函数，**并把 `_build_missing` 改成公开的 `build_missing`**：

> **为什么改名**：模型路径（`model_judging.py`）也要用「缺失点」文案。
> 跨模块 import 一个下划线开头的私有名在本项目里不合适，
> 而且 linter 会报。改成 `build_missing`，
> `judging.py` 内部原来的调用点一并改掉。

```python
def _build_reason(
    state: str, score: Optional[int], role: str, hit_count: int,
) -> str:
    """锚定表的摘要 —— 一句话说明为什么落到这一档。

    文案必须符合 PRD §文案规范。
    """
    if state == "简历未证明":
        return "简历中未找到相关描述，可展开查看检索范围"
    if state == "满足":
        if score == 5:
            return f"有明确证据支持：{role}且有量化成果，命中 {hit_count} 项信号"
        return f"有明确证据支持：{role}，命中 {hit_count} 项信号"
    # 部分满足
    if hit_count <= 1:
        return f"有相关经历，但只命中 {hit_count} 项信号，证据不足"
    if role == "旁观":
        return "有相关经历，但以旁观角色接触，缺少主导或参与的动作证据"
    return "有相关经历，但使用时间在 3–5 年前，时效性不足"


def compose_reason(
    state: str,
    score: Optional[int],
    role: str,
    hit_count: int,
    model_reasoning: str = "",
    rejected_count: int = 0,
) -> str:
    """报告里显示的判定理由。

    - 纯计算路径：就是锚定表的摘要（模板）
    - 模型路径：模型写的推理 + 锚定表的摘要

    **未证明用 PRD 的固定文案。** PRD §文案规范规定了这个状态的措辞
    （「简历中未找到相关描述，可展开查看检索范围」），
    模型的话不替换它 —— 但要补一句「检索到几条但都不算数」，
    因为那是用户最想知道的信息。
    """
    if state == "简历未证明":
        base = "简历中未找到相关描述，可展开查看检索范围"
        if rejected_count:
            base += f"\n检索范围内找到 {rejected_count} 条相关经历，但都不足以证明本条要求"
        return base
    summary = _build_reason(state, score, role, hit_count)
    if model_reasoning:
        return f"{model_reasoning}\n{summary}"
    return summary
```

**注意**：原 `_build_reason` 的签名是
`(state, score, role, hit_count, best, has_quant, scale_ok)`，
其中 `best` / `has_quant` / `scale_ok` 三个参数**在函数体里根本没被用到**。
现在删掉它们，所以要同步改调用点 —— 只有 `judge_requirement` 一处（上面已改）。

删掉 `judging.py` 里的 `_scale_meets`（已迁到 `anchors.scale_meets`），
但**保留 `_scale_meets_any`** —— 它被 `judge_gate` 用着。

- [ ] **Step 6: 跑判定层测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py tests/test_anchors.py -q
```
Expected: PASS —— 现有 38 条 + 新增 18 条全绿。
**如果 `test_judging.py` 有红的，先看是不是 `_build_reason` 签名改了没同步 —— 不要改断言去迁就实现。**

- [ ] **Step 7: 补并集口径的回归断言**

在 `backend/tests/test_judging.py` 的 `class TestMatching` 后面加一个新类：

```python
class TestUnionSignalCount:
    """命中信号数是并集，不是最大值。

    口径变更的回归点：并集口径**没有改动任何既有断言** ——
    现有断言里只有一条用了多条证据，且每条都命中 2 个信号。
    也就是说这个变更当时完全没有测试覆盖，所以必须补。
    """

    def test_two_evidence_one_signal_each_is_satisfied(self):
        """两条证据各命中 1 个不同信号 → 命中 2 项 → 满足。

        取最大值会算成 1，把满足判成部分满足 —— 白扣一档。
        """
        req = _req(signals=["Java", "Spring"])
        a = _ev(code="E01", quote="使用 Java 开发订单系统")
        b = _ev(code="E02", quote="用 Spring Boot 搭建服务")
        out = judge_requirement(req, [a, b])
        assert out.hit_signal_count == 2
        assert out.state == "满足"
        assert out.score == 5

    def test_same_signal_twice_is_still_one(self):
        req = _req(signals=["Java"])
        a = _ev(code="E01", quote="使用 Java 开发订单系统")
        b = _ev(code="E02", quote="Java 相关经验")
        out = judge_requirement(req, [a, b])
        assert out.hit_signal_count == 1
```

- [ ] **Step 8: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 300 条（280 + 18 条锚定表 + 2 条并集口径回归）

- [ ] **Step 9: 提交**

```bash
git add backend/app/services/anchors.py backend/app/services/judging.py \
        backend/tests/test_anchors.py backend/tests/test_judging.py
git commit -m "refactor(判定): 抽出五档锚定表，命中信号数改并集口径

锚定表从 judging.py 抽到 anchors.py，理由是**两条路径必须共用同一份代码**：
纯计算路径（模型不可用时的兜底）与即将到来的模型路径，
如果各算各的，「降级」就变成「换了一套口径」——
用户会看到同一次评分里前后不一致的结论。

命中信号数从「各证据命中数的最大值」改成「所有被采纳证据的并集」。
一条证据命中 1 个信号、另一条命中另一个信号，这是「命中了 2 项信号」；
取最大值会算成 1，把满足判成部分满足，白扣一档。

这个口径变更**没有改动任何既有断言** —— 现有断言里只有一条用了多条证据，
且每条都命中 2 个信号。也就是说这个变更当时完全没有测试覆盖，
所以补了两条回归断言把口径钉死。

顺手修掉两处：
- 「简历未证明」的判定结果现在也带检索轨迹。文案里那句
  「可展开查看检索范围」指的就是它，之前轨迹是空的。
- _build_reason 的 best / has_quant / scale_ok 三个参数在函数体里
  根本没被用到，删掉。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

