## Task 4: 模型层的数据结构、提示词与解析

**Files:**
- Create: `backend/app/services/model_judging.py`
- Create: `backend/tests/test_model_judging.py`

**Interfaces:**
- Consumes: Task 1 的 `anchors.*`、Task 2 的 `CandidateSet` / `MatchedEvidence`
- Produces:
  ```python
  # model_judging.py
  JUDGING_PROMPT_VERSION: str = "v2"
  JUDGE_SCHEMA_HINT: str
  JUDGING_SYSTEM: str
  VALID_VERDICTS: Tuple[str, ...]        # ("满足", "部分满足", "简历未证明")

  @dataclass
  class ModelEvidence:
      ev_code: str
      counts: bool
      hit_signals: List[str] = field(default_factory=list)
      why: str = ""

  @dataclass
  class ModelJudgement:
      evidence: List[ModelEvidence] = field(default_factory=list)
      reasoning: str = ""
      verdict: str = ""
      score: Optional[int] = None

  def build_judge_prompt(requirement, candidates) -> str: ...
  def parse_judge_response(raw: Any) -> ModelJudgement: ...
  ```

**背景（实现者必读）：**

PRD §三态判定：
> 判定按项独立执行，不合并成一次调用。先写证据与推理，再落状态与分数。

分工：**模型说了算「哪些证据算数、命中了哪些信号」**，
**锚定表说了算「状态与分数」**。本任务只做前一半，外加把输出解析干净。

**为什么「先写证据与推理」要写进提示词**：PRD 说的是**顺序**——
先证据、再推理、最后落结论。这个顺序不是修辞：
先落结论再找证据，模型会为了自圆其说而挑证据。

- [ ] **Step 1: 写失败测试**

创建 `backend/tests/test_model_judging.py`：

```python
"""逐项判定的模型层 —— 解析与结构校验

**这里测的是「模型说了什么之后，系统信什么」。**

模型是外部输入：它可能给坏 JSON、可能引用不存在的证据、
可能报一个原文里根本没有的信号。
每一道校验都要能单独触发，否则「模型偶尔胡说」会变成
「系统偶尔胡说」—— 而用户分不出这两者。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.model_judging import (  # noqa: E402
    ModelEvidence,
    ModelJudgement,
    build_judge_prompt,
    parse_judge_response,
)


class TestParseJudgeResponse:

    def test_valid_response(self):
        raw = {
            "evidence": [
                {"ev_code": "E03", "counts": True,
                 "hit_signals": ["Java"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 开发",
            "verdict": "满足",
            "score": 5,
        }
        m = parse_judge_response(raw)
        assert m.verdict == "满足"
        assert m.score == 5
        assert m.reasoning == "简历里主导过 Java 开发"
        assert len(m.evidence) == 1
        assert m.evidence[0].ev_code == "E03"
        assert m.evidence[0].counts is True

    def test_not_a_dict_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response(["不是对象"])

    def test_missing_evidence_array_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response({"reasoning": "x", "verdict": "满足", "score": 4})

    def test_illegal_verdict_raises(self):
        """状态非法 → 抛。

        状态只有三个取值，模型给了第四个，
        说明它的输出整体不可信 —— 抛出去走兜底，
        比猜一个默认值好：猜出来的默认值会被当成模型的判断。
        """
        with pytest.raises(ValueError):
            parse_judge_response({
                "evidence": [], "reasoning": "x",
                "verdict": "完全满足", "score": 5,
            })

    def test_non_integer_score_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response({
                "evidence": [], "reasoning": "x",
                "verdict": "满足", "score": "很高",
            })

    def test_out_of_range_score_is_kept_for_reconcile(self):
        """分数超出 1–5 不抛 —— 记进对账差异，由锚定表裁决。

        抛了就等于整条判定退回纯计算，模型写的那段推理也白费了。
        """
        m = parse_judge_response({
            "evidence": [], "reasoning": "x",
            "verdict": "满足", "score": 7,
        })
        assert m.score == 7

    def test_state_score_mismatch_is_kept_for_reconcile(self):
        """满足↔{3,4,5}、部分满足↔{1,2}。不匹配不抛，记进差异。"""
        m = parse_judge_response({
            "evidence": [], "reasoning": "x",
            "verdict": "满足", "score": 2,
        })
        assert m.verdict == "满足"
        assert m.score == 2

    def test_evidence_items_without_code_are_skipped(self):
        m = parse_judge_response({
            "evidence": [
                {"counts": True, "hit_signals": []},
                {"ev_code": "E01", "counts": False, "hit_signals": [], "why": ""},
            ],
            "reasoning": "x", "verdict": "简历未证明", "score": None,
        })
        assert len(m.evidence) == 1
        assert m.evidence[0].ev_code == "E01"

    def test_missing_hit_signals_becomes_empty_list(self):
        m = parse_judge_response({
            "evidence": [{"ev_code": "E01", "counts": True}],
            "reasoning": "x", "verdict": "满足", "score": 4,
        })
        assert m.evidence[0].hit_signals == []

    def test_unproven_allows_null_score(self):
        m = parse_judge_response({
            "evidence": [], "reasoning": "没找到",
            "verdict": "简历未证明", "score": None,
        })
        assert m.verdict == "简历未证明"
        assert m.score is None


class TestBuildJudgePrompt:
    """提示词里给模型的信号，必须与纯计算路径同一份。"""

    def test_prompt_lists_the_whole_signal_universe(self):
        """门槛信号与能力名也要列进去。

        校验那一步映射回的是 `effective_signals(requirement)`。
        提示词若只列 `requirement.signals`，模型就看不到门槛信号与能力名 ——
        模型路径能命中的信号比纯计算路径少，
        「模型判的」和「降级判的」命中数就会不同：那不是降级，是换了一套口径。
        """
        from app.services.judging import effective_signals
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R03",
            text="本科及以上学历，熟悉 Java 后端开发",
            level="P1",
            paragraph="要求段",
            wording="熟悉 Java 后端开发",
            is_gate=True,
            gate_rule={"required_signals": ["本科及以上"]},
            capability="后端开发",
            signals=["Java"],
        )
        prompt = build_judge_prompt(req, [])

        for signal in effective_signals(req):
            assert signal in prompt, f"提示词里少了信号 {signal}"

    def test_prompt_says_candidates_are_the_whole_scope(self):
        """模型只能在候选集里挑 —— 提示词必须把这句话说明白。"""
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
        )
        prompt = build_judge_prompt(req, [])
        assert "候选证据" in prompt
        assert "范围之外" in prompt
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: FAIL —— `ModuleNotFoundError: No module named 'app.services.model_judging'`

- [ ] **Step 3: 写 `model_judging.py`（本任务只写这些）**

创建 `backend/app/services/model_judging.py`：

```python
"""逐项判定的模型层 —— PRD §三态判定

PRD §三态判定：
> 判定按项独立执行，不合并成一次调用。先写证据与推理，再落状态与分数。

**分工**

- **模型说了算**：哪些证据算数、命中了哪些信号
- **锚定表说了算**：状态与分数（`anchors.py`）

模型能回答「这段经历算不算证明了这条要求」——
这是字符串匹配回答不了的（「技能栏列了 Java」算不算证据？
「参与接口联调」算不算证明了架构设计？）。
但分数的形状必须由规范决定，所以落档交给锚定表。

**模型是外部输入，必须当作外部输入来校验**

它可能给坏 JSON、引用不存在的证据、报一个原文里根本没有的信号。
每一道校验都要能单独触发，否则「模型偶尔胡说」会变成「系统偶尔胡说」——
而用户分不出这两者。
"""

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

from app.services.judging import MatchedEvidence, effective_signals
from app.services.structuring import StructuredRequirement

# 提示词版本 —— 改了提示词就要 bump，落库时能追溯
JUDGING_PROMPT_VERSION = "v2"

VALID_VERDICTS = ("满足", "部分满足", "简历未证明")


@dataclass
class ModelEvidence:
    """模型对一条候选证据的裁决"""

    ev_code: str
    counts: bool
    hit_signals: List[str] = field(default_factory=list)
    why: str = ""


@dataclass
class ModelJudgement:
    """模型对一条要求的判定"""

    evidence: List[ModelEvidence] = field(default_factory=list)
    reasoning: str = ""
    verdict: str = ""
    score: Optional[int] = None


def build_judge_prompt(
    requirement: StructuredRequirement,
    candidates: Sequence[MatchedEvidence],
) -> str:
    """拼一条要求的判定提示词。

    **模型看不到简历全文。** 候选集就是「等价检索」划定的范围；
    模型不能跑到范围外找证据，否则报告里写的检索轨迹就成了假话。
    """
    lines: List[str] = []
    lines.append("【要判定的要求】")
    lines.append(f"编号：{requirement.req_code}")
    lines.append(f"原文：{requirement.text}")
    lines.append(f"层级：{requirement.level}")
    if requirement.capability:
        lines.append(f"能力名：{requirement.capability}")
    if requirement.rubric:
        lines.append(f"判据：{requirement.rubric}")
    if requirement.substitutes:
        lines.append(f"可替代说法：{'、'.join(requirement.substitutes)}")
    if requirement.is_gate and requirement.gate_rule:
        lines.append(f"硬性门槛规则：{requirement.gate_rule}")

    # **信号全集必须与纯计算路径同一份。**
    # 校验那一步（Task 5）映射回的是 `effective_signals(requirement)`
    # —— 门槛要求多出 `gate_rule.required_signals`，普通要求多出 `capability`。
    # 这里若只列 `requirement.signals`，模型就看不到这些词，
    # 于是模型路径能命中的信号比纯计算路径少 ——
    # 「模型判的」和「降级判的」命中数会不同：那不是降级，是换了一套口径。
    signals = effective_signals(requirement)
    lines.append("")
    lines.append("【需要被证明的信号】")
    lines.append("、".join(signals) if signals else "（无）")

    lines.append("")
    lines.append("【候选证据】")
    lines.append("（由等价检索得到，逐字摘自简历。范围之外的经历你没有看到，也不要去找）")
    if not candidates:
        lines.append("（等价检索没有找到任何候选证据）")
    for m in candidates:
        ev = m.evidence
        head = f"- {ev.ev_code}｜角色 {ev.role or '参与'}"
        tr = ev.time_range or {}
        if tr:
            years = f"{tr.get('start_year', '?')}–{tr.get('end_year') or '至今'}"
            head += f"｜{years}"
        if ev.result_quant:
            head += "｜有量化成果"
        lines.append(head)
        lines.append(f"  原文：{ev.raw_quote}")

    lines.append("")
    lines.append("【要求】先写证据，再写推理，最后落结论。")
    lines.append("reasoning 里先说「哪条证据说明了什么」，再说「所以这条要求满足到什么程度」。")
    return "\n".join(lines)


JUDGE_SCHEMA_HINT = """{
  "evidence": [
    {"ev_code": "E03", "counts": true,
     "hit_signals": ["Java", "Spring Boot"],
     "why": "主导过用 Java + Spring Boot 搭下单链路，直接对应本条"}
  ],
  "reasoning": "先证据，再推理，最后结论",
  "verdict": "满足",
  "score": 5
}"""


JUDGING_SYSTEM = """你是资深的技术招聘分析师，负责对**一条**岗位要求做判定。

你的职责边界（必须严格遵守）：
1. 你只判定**这一条**要求。不要评价其他要求，不要给总分。
2. 你**不计算分数**。分数由下游的确定性锚定表算出。
   你可以给出自己的判断（verdict / score）作为对照，以锚定表为准。
3. 你**只能在给定的候选证据里挑**。候选集是等价检索划定的范围，
   范围之外的经历你没有看到，也不要去找。
4. `hit_signals` 只能填**给定信号列表**里的词，而且必须是**该证据原文里
   真的出现过**的词。原文里没有的信号不要填 —— 填了也会被丢掉。

`counts` 什么时候为 true：
- 这条经历**实际做过**这件事，而不只是「知道」「接触过」「列在技能栏里」。
- 经历的动作与要求**对得上**：要求设计架构，经历是「参与接口联调」就对不上。
- 拿不准就填 false。宁可少认，不可乱认 —— 判错了下游还有兜底，
  乱认会直接让用户看到不该看的档位。

`verdict` 只能是「满足」「部分满足」「简历未证明」三个之一。
`score` 是 1–5 的整数；「简历未证明」时填 null。

严格 JSON 输出，不要任何解释文字。"""


def parse_judge_response(raw: Any) -> ModelJudgement:
    """解析模型输出。

    **结构不可用就抛异常** —— 由调用方兜底成纯计算。
    抛出去比在这里猜一个默认值好：猜出来的默认值会被当成模型的判断，
    而它其实什么都没说。

    **但「分数不合理」不抛。** 分数超出 1–5、状态与分数不匹配 ——
    这些留到对账那一步记差异，由锚定表裁决。
    抛了就等于整条判定退回纯计算，模型写的那段推理也白费了。
    """
    if not isinstance(raw, dict):
        raise ValueError("模型判定输出不是 JSON 对象")

    items = raw.get("evidence")
    if not isinstance(items, list):
        raise ValueError("模型判定输出不含 evidence 数组")

    verdict = str(raw.get("verdict") or "").strip()
    if verdict not in VALID_VERDICTS:
        raise ValueError(f"模型给出的状态非法：{verdict!r}")

    raw_score = raw.get("score")
    score: Optional[int]
    if raw_score is None:
        score = None
    else:
        try:
            score = int(raw_score)
        except (TypeError, ValueError):
            raise ValueError(f"模型给出的分数不是整数：{raw_score!r}")

    out: List[ModelEvidence] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("ev_code") or "").strip()
        if not code:
            continue
        hits = item.get("hit_signals")
        if not isinstance(hits, list):
            hits = []
        out.append(ModelEvidence(
            ev_code=code,
            counts=bool(item.get("counts")),
            hit_signals=[str(h).strip() for h in hits if str(h).strip()],
            why=str(item.get("why") or "").strip(),
        ))

    return ModelJudgement(
        evidence=out,
        reasoning=str(raw.get("reasoning") or "").strip(),
        verdict=verdict,
        score=score,
    )
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: PASS（12 条）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 359 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/model_judging.py backend/tests/test_model_judging.py
git commit -m "feat(判定): 模型层的数据结构、提示词与解析

提示词里把 PRD 的顺序写死：先证据、再推理、最后落结论。
这个顺序不是修辞 —— 先落结论再找证据，模型会为了自圆其说而挑证据。

解析只对「结构不可用」抛异常（不是对象 / 没有 evidence 数组 /
状态非法 / 分数不是整数），这些走兜底退成纯计算。
分数超出 1–5、状态与分数不匹配不抛 —— 留到对账那一步记差异，
由锚定表裁决；抛了就等于整条判定退回纯计算，
模型写的那段推理也白费了。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

