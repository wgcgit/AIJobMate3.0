# 逐项判定独立调模型 —— 实施计划

> ⚠️ **⚠️ 本文件是「历史施工图」，不是规范文档 —— 不要照抄 ⚠️**（终审 M-4）
>
> **判定**：**非规范，不要照抄。** 理由：
>
> 1. 这是**逐任务的历史工件**（Task 1~12 的施工图）——
>    里面的参考实现片段**已经与生产代码不同步**：
>    - `:84-126`、`:321-573` 的 `anchors.py` 骨架**没有** `count_hit_signals`、
>      没有 `counting_groups`（全文 grep 这两个词 = 0 命中）；
>      生产实现在 `backend/app/services/anchors.py`。
>    - `:536` 的 `elif n <= 1:` 生产代码已拆成独立的 `elif n == 0:`（Task 12 的 12-C）。
>    - `:1023-1030` 的 `effective_signals` docstring 说
>      「能力名直接出现在证据里也算命中」—— 该兜底**已在 `6f783ed` 删除**（台账 #10）。
> 2. 下面的 Global Constraints 复述过「两条路径必须同口径」的旧形式 ——
>    **那句是旧宣称**（终审 M-1）：**口径只有一份**
>    （共用同一张锚定表、同一个计数函数），
>    但**命中集合各有来源**（模型报上来的 vs 按词表算出来的）。
> 3. **规范在哪里**：PRD（`docs/V3.1 PRD：JD 与简历匹配度评分.md`）
>    + 生产代码 + `docs/V3.1-交付状态.md`。
>    拿不准的时候以**生产代码**为准，再回头改这份计划。
>
> **要照抄的时候**：先比一遍生产代码，别信这里的片段。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让每条要求的判定都由一次独立的模型调用产出「证据归属 + 推理」，状态与分数仍由 PRD 的五档锚定表说了算。

**Architecture:** 新增 `anchors.py`（纯计算的锚定表）与 `model_judging.py`（模型层）两个模块。`judging.py` 的纯计算路径与模型路径**共用同一份锚定表代码**，保证降级时只是「换了个判定来源」而不是「换了一套口径」。候选集由「信号词面严格命中 ∪ 词面相似 Top-K」组成，两类分开记进检索轨迹。模型层与确定性层之间只做一件事：把模型的输出校验干净（引用、信号、对账），然后交给锚定表落档。

**Tech Stack:** Python 3.11 / FastAPI / SQLAlchemy 2.0 / pytest / `concurrent.futures.ThreadPoolExecutor` / OpenAI 兼容客户端（同步）

**设计文档:** `docs/superpowers/specs/2026-11-30-per-item-model-judging-design.md`
**测试用例表:** `docs/V3.1-测试用例.md`

---

## Global Constraints

以下约束对每个任务都成立，不再逐条重复：

- **PRD §三态判定是规范，不是参考。** 五档锚定表、state↔score 对应、门槛三态、判定按项独立执行且不合并 —— 这些不许改。
- **模型不决定分数。** 模型只回答「哪些证据算数、命中了哪些信号」；状态与分数一律由 `anchors.apply_anchor_table()` 算出。
- **模型与锚定表不一致时采信锚定表**，差异记进 `search_trace`，报告里不显示模型那个档位。
- **两条路径的「信号全集」必须同一份。** 纯计算路径与模型路径如果用不同的信号列表，同一次评分里「模型判的」和「降级判的」会给出不同的命中数 —— 那不是降级，那是换了一套口径。
- **信号校验必须用与纯计算路径同一个匹配函数**（`vocabulary.signal_matches`）。模型路径不比纯计算路径更严，也不比它更松。
- **纯计算路径的命中集必须 ⊆ 有效信号全集。** 纯计算路径不许产出规范信号之外的「伪信号」，也不许用另一套匹配器（词边界规则必须与 `signal_matches` 一致）。否则模型路径结构上产不出同样的命中数 —— 同一个要求在两条路径下可能是「部分满足」与「简历未证明」，也可能因多条证据叠加跨过 `required_signals_hit=2` 而分叉成「满足」与「部分满足」。（这条是 Task 5 评审 Important 1/2 的结论：能力名兜底与要求原文兜底已删。删掉它们**改了 V3.1 已上线的纯计算路径行为**：`judge_requirement` 里 `if not matched: return _unproven_outcome(...)` 那个短路意味着「唯一命中靠兜底」的要求会从「部分满足」掉到「简历未证明」。另有 `gate_state` 翻转（门槛 `required_signals` 为空时 通过→未提及）与候选集收缩（靠兜底进候选集的证据不再进候选集，模型也没机会否它）。）
- **不许合并逐项判定调用来降级**（PRD §性能与成本明写）。
- **不许静默降级。** 模型调用失败必须抛给调用方，由调用方显式兜底成纯计算，并记进 `notes`。
- **不许编造信号。** 模型报的每个信号都要能映射回要求的规范信号，且能在引用的原文里命中。
- **门槛三态不受模型影响。** 门槛判定要扫**全部**证据（负向信号、规模下限都在里面），不能只扫候选集。
- 注释与文档用中文，与既有代码风格一致。
- 每任务结束前必须跑全量测试：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -q` 必须全绿。
- 提交前跑敏感文件扫描：`git diff --cached --name-only | grep -iE "\.env$|\.key|\.pem|shots/|\.png$"` 必须无输出。

**基线状态（开始前）：** 后端 280 通过，前端 32 通过。

> **条数链说明**：本计划里的全量条数是**逐任务累加**的参考值，以实现者当场跑出来的实际数字为准 —— 本仓库另有会话在同时改动，全量条数会随对方的增删而漂移。
> 当前的累加起点：Task 5 修复两轮后实测 **439 条**（Task 6 → 447、Task 7 → 453、Task 8 → 457、Task 9 → 461、Task 10 → 466）。

---

## File Structure

| 文件 | 责任 |
|---|---|
| `backend/app/services/anchors.py` **新建** | 五档锚定表。纯计算，不调模型。`AnchorFacts` / `AcceptedEvidence` / `select_best` / `compute_anchors` / `apply_anchor_table` / `scale_meets` |
| `backend/app/services/model_judging.py` **新建** | 逐项判定的模型层。提示词、输出解析、四道校验、对账、`judge_requirement_with_model`、并行执行器 |
| `backend/app/services/judging.py` 改 | 候选集（`CandidateSet` / `build_candidates` / `effective_signals`）；`judge_requirement` 改为调用 `anchors.py`；`compose_reason` 抽出 |
| `backend/app/services/llm.py` 改 | `CallMeter` 加锁；新增 `try_call()` / `record_usage()` / `record_cached()`；新增 `high_cost` 属性（阈值 40） |
| `backend/app/services/stability.py` 改 | `run_stability` 支持复用基线轮次 + 采样轮回调模型 |
| `backend/app/services/analysis.py` 改 | 接线：并行逐项判定、降级阶梯、`high_cost` 阈值 |
| `backend/app/services/persistence.py` 改 | `is_rerun_cache_hit`：PRD「超 40 次的评分不写缓存」 |
| `backend/app/api/v1/analysis.py` 改 | 重跑窗口改用 `is_rerun_cache_hit` |
| `backend/app/core/config.py` 改 | 新增 `PER_ITEM_MODEL_JUDGING` 开关 |
| `backend/exp/stub_judging.py` **新建** | 「表现良好」的模型桩：按提示词内容造回复。单元测试与 e2e 桩服务共用 |
| `backend/exp/stub_fixtures.py` 改 | `chat_payload_for` 增加 judging 分支 |
| `backend/exp/stub_llm_server.py` 改 | `detect_schema` 认出 judging 阶段 |
| `backend/tests/test_anchors.py` **新建** | 锚定表的逐档断言 + 并集口径 |
| `backend/tests/test_model_judging.py` **新建** | 模型层：解析、四道校验、对账、兜底、并行 |
| `backend/tests/test_judging.py` 改 | 补并集口径与候选集的断言 |
| `backend/tests/test_llm_meter.py` 改 | 并发计数、`high_cost` 阈值 |
| `backend/tests/test_persistence.py` **新建** | 重跑窗口的缓存命中判定（`high_cost` 不算命中） |
| `backend/tests/test_stability.py` 改 | 基线轮复用 + 采样轮回调 |
| `backend/tests/test_pipeline.py` 改 | 假 LLM 认 judging 阶段；端到端接线 + 降级 |
| `backend/tests/test_prd_acceptance.py` 改 | 假 LLM 认 judging 阶段（否则 14 条验收会挂） |
| `backend/exp/live_run.py` 改 | 真跑输出：模型否决了什么、对账差异、调用数、耗时 |
| `docs/V3.1-测试用例.md` 改 | 把 J1–J21 标成已实现 |
| `docs/V3.1-交付状态.md` 改 | §7 D 结项 |

**依赖顺序：** Task 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10 → 11。Task 4–6 是 `model_judging.py` 内部的递进。

---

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
        # ⚠️ s=5 需要「有量化或规模达标」—— 两条证据都得带量化，
        # 否则锚定表给的是 4 分。
        a = _ev(code="E01", quote="使用 Java 开发订单系统", quant="日均 200 万单")
        b = _ev(code="E02", quote="用 Spring Boot 搭建服务", quant="延迟降 40%")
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

## Task 2: 候选集 —— 严格命中 ∪ 词面相似 Top-K；信号全集统一

**Files:**
- Modify: `backend/app/services/judging.py`
- Modify: `backend/tests/test_judging.py`

**Interfaces:**
- Consumes: Task 1 的 `AcceptedEvidence` 等
- Produces:
  ```python
  # judging.py
  SIMILAR_RECALL_K: int = 5

  def effective_signals(requirement: StructuredRequirement) -> List[str]: ...

  @dataclass
  class CandidateSet:
      strict: List[MatchedEvidence] = field(default_factory=list)
      similar: List[MatchedEvidence] = field(default_factory=list)
      @property
      def all(self) -> List[MatchedEvidence]: ...
      def codes(self) -> List[str]: ...

  def build_candidates(requirement, evidences, similar_k=SIMILAR_RECALL_K) -> CandidateSet: ...
  ```

**背景（实现者必读）：**

两件事。

**(a) 候选集 = 严格命中集 ∪ 词面相似 Top-K。**
`match_evidence` 用信号短语做**词面**匹配。

> **⚠️ 计划初稿这里的前提是错的，已由实现 Task 2 时实测纠正。**
> 初稿写「信号是复合短语（`Java开发`）时严格匹配一个都命中不上」——
> **不对**。`vocabulary.signal_matches` 的第三条路径是
> 「信号包含查询的某个词项」，所以查询词项 `java` 落在信号 `java开发` 里，
> 严格匹配**能**命中（实测：`signal_matches(证据原文, "java开发") == True`）。
>
> 相似召回真正要救的缺口比初稿窄：**信号词项与证据毫无重叠，
> 但要求原文与证据有重叠**。下面测试用的就是这种夹具。
> 相似召回依然值得做 —— 但别把它当成「补严格匹配的漏」，
> 它是「在信号完全对不上时，按要求原文找一找」。

两类都进模型，但**检索轨迹里分开记** —— 轨迹要诚实：用户要能看到
「哪些是搜到的、哪些是相似召回的、模型最终认了哪几条」。
相似召回**不是放宽标准** —— 它只把证据送到模型面前，模型仍然可以否掉它。

**(b) 信号全集必须只有一份。**
`match_evidence` 现在自己拼信号列表（`requirement.signals` +
门槛的 `required_signals`），模型路径也要用同一份 ——
否则同一次评分里「模型判的」和「降级判的」命中数会不一样。
抽成 `effective_signals(requirement)`，两边都调它。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_judging.py` 末尾加：

```python
class TestCandidateSet:
    """候选集 = 严格命中 ∪ 词面相似 Top-K。

    **为什么要有相似召回**
    判定层的信号匹配是词项级的（`signal_matches` 第三条路径：
    信号包含查询的某个词项）—— 所以「Java开发」这类复合信号
    严格匹配**能**捞到（词项 `java` 落在信号 `java开发` 里）。

    相似召回真正要救的缺口是：**信号词项与证据毫无重叠，
    但要求原文与证据有重叠**。下面用的是这种夹具。
    """

    def test_strict_hit_goes_to_strict(self):
        req = _req(signals=["Java"])
        ev = _ev(quote="使用 Java 开发订单系统")
        cands = build_candidates(req, [ev])
        assert [m.evidence.ev_code for m in cands.strict] == ["E01"]
        assert cands.similar == []

    def test_similar_recall_when_strict_misses(self):
        """严格命中为空时，相似召回把「差一点」的证据捞回来。

        信号「Docker」与证据毫无词项重叠 → 严格匹配不上；
        但要求原文说「Kubernetes 集群运维」，证据里写了 Kubernetes → 召回来。
        """
        req = _req(signals=["Docker"], text="熟悉 Kubernetes 集群运维")
        ev = _ev(quote="搭建了 Kubernetes 集群")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert len(cands.similar) == 1
        assert cands.similar[0].evidence.ev_code == "E01"

    def test_similar_recall_does_not_duplicate_strict(self):
        """已经在严格命中里的证据不重复出现在相似召回里。

        这里让两种来源同时存在：E01 命中信号「Docker」→ 严格；
        E02 只命中要求原文里的「Java」→ 只能靠相似召回捞进来。
        """
        req = _req(signals=["Docker"], text="熟悉 Java 开发")
        a = _ev(code="E01", quote="使用 Docker 部署服务")
        b = _ev(code="E02", quote="使用 Java 开发订单系统")
        cands = build_candidates(req, [a, b])
        assert [m.evidence.ev_code for m in cands.strict] == ["E01"]
        assert "E01" not in [m.evidence.ev_code for m in cands.similar]
        assert "E02" in [m.evidence.ev_code for m in cands.similar]

    def test_similar_recall_is_capped(self):
        """召回条数封顶 —— 不相关经历不能一股脑塞给模型。"""
        req = _req(signals=["Docker"], text="熟悉 Java 后端开发")
        evs = [_ev(code=f"E{i:02d}", quote=f"使用 Java 搭服务 {i}") for i in range(1, 9)]
        cands = build_candidates(req, evs)
        assert len(cands.similar) == SIMILAR_RECALL_K

    def test_unrelated_evidence_is_not_recalled(self):
        """毫不相干的证据不该被捞进来 —— 相似召回要有底线。"""
        req = _req(signals=["Kubernetes"])
        ev = _ev(quote="负责公司前台页面的 CSS 样式调整")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert cands.similar == []

    def test_all_keeps_strict_before_similar(self):
        req = _req(signals=["Java", "Kubernetes"])
        a = _ev(code="E01", quote="使用 Kubernetes 做编排")
        b = _ev(code="E02", quote="使用 Java 写服务")
        cands = build_candidates(req, [a, b])
        assert cands.codes()[0] == "E01"


class TestEffectiveSignals:
    """信号全集只有一份 —— 两条路径必须用同一份。"""

    def test_includes_requirement_signals(self):
        req = _req(signals=["Java", "Spring"])
        assert effective_signals(req) == ["Java", "Spring"]

    def test_includes_gate_required_signals(self):
        """门槛的正向信号也要算数 —— 否则门槛恒为「未提及」。"""
        req = _req(signals=["Java"], is_gate=True,
                   gate_rule={"required_signals": ["本科及以上学历"]})
        assert "本科及以上学历" in effective_signals(req)

    def test_no_duplicates(self):
        req = _req(signals=["Java", "Spring"], is_gate=True,
                   gate_rule={"required_signals": ["Java", "本科"]})
        sigs = effective_signals(req)
        assert len(sigs) == len(set(sigs))
```

并在该文件的 import 段加上：

```python
from app.services.judging import (  # noqa: E402
    SIMILAR_RECALL_K,
    build_candidates,
    effective_signals,
    judge_requirement,
    match_evidence,
)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py::TestCandidateSet -q
```
Expected: FAIL —— `ImportError: cannot import name 'build_candidates'`

- [ ] **Step 3: 实现 `effective_signals` 与候选集**

在 `backend/app/services/judging.py` 里，`match_evidence` 之前加上：

```python
def effective_signals(requirement: StructuredRequirement) -> List[str]:
    """这条要求判定时实际可用的信号全集。

    **两条路径必须用同一份。** 纯计算路径（`match_evidence`）与模型路径
    （把模型报来的信号映射回规范写法）如果用不同的信号列表，
    同一次评分里「模型判的」和「降级判的」会给出不同的命中数 ——
    那不是降级，那是换了一套口径。

    三部分：
    1. 词表回填的 `signals`（对齐阶段写的）
    2. 门槛的 `required_signals` —— 门槛项的正向信号也参与匹配，
       否则门槛要求的证据（如「本科学历」）永远匹配不上，门槛恒为「未提及」
    3. 能力名 —— 能力名直接出现在证据里也算命中
    """
    signals: List[str] = []
    for s in (requirement.signals or []):
        if s and s not in signals:
            signals.append(s)
    if requirement.is_gate and requirement.gate_rule:
        for s in requirement.gate_rule.get("required_signals") or []:
            if s and s not in signals:
                signals.append(s)
    cap = requirement.capability
    if cap and cap not in signals:
        signals.append(cap)
    return signals
```

把 `match_evidence` 里拼信号的那几行改成调用它：

```python
    signals = effective_signals(requirement)
```

（`capability` / `text` 那两行**后来删掉了** —— Task 5 评审 Important 1/2 的结论：
能力名兜底与要求原文兜底都是**纯计算路径独有的第二套口径**，
能力名那条还用裸子串绕开了 `signal_matches` 的词边界，
要求原文那条产出集外信号 `requirement.text[:20]`（模型路径永远产不出）。
两条都删掉之后，命中集恒为有效信号全集的子集。）

在 `match_evidence` 后面加：

```python
# 相似召回的条数上限。
#
# 5 条是权衡出来的：太少救不回「差一点」的证据，
# 太多会把不相关的经历塞给模型，模型要一条条否，提示词也变长。
SIMILAR_RECALL_K = 5


@dataclass
class CandidateSet:
    """候选证据集 —— 送进模型判定的范围

    **两个来源，分开记**

    - `strict`：信号词面命中的（`match_evidence` 的结果）
    - `similar`：词面相似度召回的

    分开记是因为检索轨迹要诚实：
    用户要能看到「哪些是搜到的、哪些是相似召回的、模型自己否了哪些」。
    """

    strict: List[MatchedEvidence] = field(default_factory=list)
    similar: List[MatchedEvidence] = field(default_factory=list)

    @property
    def all(self) -> List[MatchedEvidence]:
        return self.strict + self.similar

    def codes(self) -> List[str]:
        return [m.evidence.ev_code for m in self.all]


def build_candidates(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    similar_k: int = SIMILAR_RECALL_K,
) -> CandidateSet:
    """组候选集：严格命中 ∪ 词面相似 Top-K。

    **为什么要有相似召回**
    信号是词表派生的复合短语（「Java开发」），
    简历写的是「使用 Java 与 Spring Boot 搭建下单链路」——
    严格匹配一个都命中不了，那条要求直接判未证明，模型连看都没机会看。

    相似召回把「差一点」的证据送到模型面前，模型仍然可以否掉它 ——
    候选集不是「放宽标准」，只是「把门开大一点，让模型自己判」。
    """
    strict = match_evidence(requirement, evidences)
    strict_codes = {m.evidence.ev_code for m in strict}

    query = normalize_for_match(requirement.capability or requirement.text)
    terms = query_terms(query)

    scored: List[Tuple[float, MatchedEvidence]] = []
    for ev in evidences:
        if ev.ev_code in strict_codes:
            continue
        hay = normalize_for_match(" ".join(filter(None, [
            ev.raw_quote, ev.action or "", ev.tech or "",
        ])))
        ratio = covered_ratio(query, hay, terms)
        if ratio <= 0:
            continue
        tr = ev.time_range or {}
        scored.append((ratio, MatchedEvidence(
            evidence=ev,
            hit_signals=[],
            signal_count=0,
            is_recent=bool(tr.get("recent_3y")),
            is_stale=bool(tr.get("all_before_5y")),
        )))

    # 排序：覆盖率高的在前；同分按 ev_code 排，保证可复现
    scored.sort(key=lambda pair: (-pair[0], pair[1].evidence.ev_code))
    similar = [m for _ratio, m in scored[:similar_k]]
    return CandidateSet(strict=strict, similar=similar)
```

并在该文件的 `from app.services.vocabulary import (...)` 里补上 `covered_ratio`：

```python
from app.services.vocabulary import (
    contains_signal,
    covered_ratio,
    normalize_for_match,
    normalize_text,
    query_terms,
    signal_matches,
)
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_judging.py -q
```
Expected: PASS（49 条 = 原有 38 + 并集口径 2 + 候选集 6 + 信号全集 3）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 309 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/judging.py backend/tests/test_judging.py
git commit -m "feat(判定): 候选集加相似召回，信号全集统一成一份

**候选集 = 严格命中 ∪ 词面相似 Top-K**，两类分开记进检索轨迹。

严格命中有个硬伤：信号是词表派生的复合短语（「Java开发」），
而简历写的是「使用 Java 与 Spring Boot 搭建下单链路」——
严格匹配一个都命中不了，那条要求直接判未证明。
有了模型之后，这一层不该在门口就把门关上。

相似召回不是放宽标准：它只把证据送到模型面前，
模型仍然可以逐条否掉，否掉的理由记进轨迹。

**信号全集抽成 effective_signals()**，纯计算路径与模型路径共用。
两边用不同的信号列表，同一次评分里「模型判的」和「降级判的」
命中数会不一样 —— 那不是降级，那是换了一套口径。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## Task 3: 计量器加锁 + `high_cost` 阈值改成 40

**Files:**
- Modify: `backend/app/services/llm.py`（`CallMeter`、`chat_json`、`embed`、`LLMClient.__init__`）
- Modify: `backend/app/services/analysis.py`（成本统计）
- Modify: `backend/tests/test_llm_meter.py`

**Interfaces:**
- Consumes: 无
- Produces:
  ```python
  # llm.py
  @dataclass
  class CallMeter:
      calls: int = 0
      cached: int = 0
      prompt_tokens: int = 0
      completion_tokens: int = 0
      started_at: float = field(default_factory=time.monotonic)
      budget: int = 60
      warn_at: int = 45
      no_cache_at: int = 40

      @property
      def over_budget(self) -> bool: ...
      @property
      def near_budget(self) -> bool: ...
      @property
      def high_cost(self) -> bool: ...
      def try_call(self) -> bool: ...
      def record(self, usage: Any = None) -> None: ...
      def record_usage(self, usage: Any = None) -> None: ...
      def record_cached(self) -> None: ...
  ```

**背景（实现者必读）：**

两件事。

**(a) 计数不是原子的。** `self.calls += 1` 在并发下会丢计数，
超预算判断也会失准。逐项判定要并行 21 次调用，这个问题会立刻变成真的。

**(b) `high_cost` 的阈值接错了线。** PRD §性能与成本写的是
「单任务模型调用超过 **40** 次时，该次评分不写缓存，并在报告快照中标记 `high_cost=true`」。
而 `analysis.py` 里是 `result.high_cost = meter.over_budget`，
`over_budget` 是 `calls > 60` —— 于是这个标记在正常跑（40~60 次）时**永远不亮**。
`settings.LLM_CALL_NO_CACHE = 40` 这个常量已经定义了，**但全项目没有任何地方用它**。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_llm_meter.py` 末尾加：

```python
class TestConcurrency:
    """并发下计数不能丢。"""

    def test_parallel_records_do_not_lose_counts(self):
        """`self.calls += 1` 不是原子的 —— 并发下会丢。

        逐项判定要并行 21 次调用，这个问题会立刻变成真的。
        """
        from concurrent.futures import ThreadPoolExecutor

        m = CallMeter(budget=100, warn_at=80)

        def hit(_i):
            m.record(None)
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(hit, range(200)))

        assert m.calls == 200

    def test_try_call_respects_budget_atomically(self):
        """检查预算与计数必须在同一个锁里。

        「先检查再计数」在并发下会漏 —— N 个线程可能同时通过检查，
        于是超预算 N 次。
        """
        from concurrent.futures import ThreadPoolExecutor

        m = CallMeter(budget=10, warn_at=8)
        granted = []

        def try_one(_i):
            if m.try_call():
                granted.append(1)
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(try_one, range(50)))

        assert len(granted) == 10
        assert m.calls == 10


class TestHighCostThreshold:
    """PRD §性能与成本：超过 40 次就标 high_cost。"""

    def test_high_cost_is_false_below_40(self):
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(40):
            m.record(None)
        assert m.high_cost is False

    def test_high_cost_is_true_above_40(self):
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(41):
            m.record(None)
        assert m.high_cost is True

    def test_high_cost_is_not_the_same_as_over_budget(self):
        """41 次：high_cost 为真，但没超 60 的硬上限。"""
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(41):
            m.record(None)
        assert m.high_cost is True
        assert m.over_budget is False

    def test_default_no_cache_at_is_40(self):
        assert CallMeter().no_cache_at == 40
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q
```
Expected: FAIL —— `AttributeError: 'CallMeter' object has no attribute 'try_call'`

- [ ] **Step 3: 实现加锁与阈值**

把 `backend/app/services/llm.py` 的 `CallMeter` 整个类替换成：

```python
@dataclass
class CallMeter:
    """调用计量：区分「调用次数」与「成本」两件事

    **必须线程安全。** 逐项判定会并行发起几十次模型调用，
    `self.calls += 1` 不是原子的 —— 并发下会丢计数，
    超预算判断也会失准（漏判 = 真超预算）。
    """

    calls: int = 0
    cached: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    started_at: float = field(default_factory=time.monotonic)
    budget: int = 60
    warn_at: int = 45
    no_cache_at: int = 40
    _lock: threading.Lock = field(
        default_factory=threading.Lock, repr=False, compare=False
    )

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def over_budget(self) -> bool:
        with self._lock:
            return self.calls > self.budget

    @property
    def near_budget(self) -> bool:
        with self._lock:
            return self.calls >= self.warn_at

    @property
    def high_cost(self) -> bool:
        """PRD §性能与成本：「单任务模型调用超过 40 次时，
        该次评分不写缓存，并在报告快照中标记 high_cost=true」。

        之前 `analysis.py` 里是 `result.high_cost = meter.over_budget`，
        而 `over_budget` 是 `calls > 60` —— 于是这个标记
        在正常跑（40~60 次）时永远不亮。
        """
        with self._lock:
            return self.calls > self.no_cache_at

    def try_call(self) -> bool:
        """原子地检查预算并占一个名额。

        **检查与计数必须在同一个锁里。** 「先检查再计数」在并发下会漏 ——
        N 个线程可能同时通过检查，于是超预算 N 次。

        **语义：最多放行 `budget` 次调用。** `calls >= budget` 就拒绝，
        所以第 61 次（预算 60）在发出前就被挡下。

        **与 `over_budget` 的关系**：`over_budget` 是 `calls > budget`，
        保留旧语义不动 —— `tests/test_pipeline.py::test_over_budget_marks_degraded`
        直接把 `meter.calls` 设成 61 来断言它。走 `try_call()` 的正常路径下
        `calls` 不会超过 `budget`，所以 `over_budget` 平时恒为假；
        预算耗尽的表现变成了**这一次调用抛 `LLMBudgetExceeded`**，
        由调用方兜底（逐项判定那边就是单条退回纯计算）。

        返回 True 表示名额已占；False 表示已超预算。
        """
        with self._lock:
            if self.calls >= self.budget:
                return False
            self.calls += 1
            return True

    def record(self, usage: Optional[Any] = None) -> None:
        """记一次调用与 token 用量。

        **`usage` 不一定是字典** —— OpenAI SDK 返回的是 pydantic 模型
        （`CompletionUsage`），按字典 `.get()` 会直接抛
        `AttributeError: 'CompletionUsage' object has no attribute 'get'`。
        之前没暴露，是因为所有测试都用桩模型、`usage` 恒为 None，
        而 `.env` 里的 key 是占位串 —— 一次真实调用都没发生过。

        所以这里两种形状都接：字典按 key 取，模型按属性取。
        """
        with self._lock:
            self.calls += 1
            if usage:
                self.prompt_tokens += _usage_value(usage, "prompt_tokens")
                self.completion_tokens += _usage_value(usage, "completion_tokens")

    def record_usage(self, usage: Optional[Any] = None) -> None:
        """只记 token 用量，不记调用次数。

        配合 `try_call()`：名额在发起调用前就占了，
        调用结束后只补 token。
        """
        if not usage:
            return
        with self._lock:
            self.prompt_tokens += _usage_value(usage, "prompt_tokens")
            self.completion_tokens += _usage_value(usage, "completion_tokens")

    def record_cached(self) -> None:
        """记一次缓存命中。"""
        with self._lock:
            self.cached += 1

    def to_dict(self) -> dict:
        return {
            "calls": self.calls,
            "cached": self.cached,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "elapsed_seconds": round(self.elapsed, 2),
            "over_budget": self.over_budget,
            "near_budget": self.near_budget,
            "high_cost": self.high_cost,
            "budget": self.budget,
        }
```

在文件顶部加 import：

```python
import threading
```

把 `chat_json` 里的预算检查与记账改成：

```python
        # 名额在发起调用前就占掉 —— 检查与计数必须在同一个锁里，
        # 否则并发下会超预算。
        if not self.meter.try_call():
            raise LLMBudgetExceeded(
                f"已用 {self.meter.calls} 次调用，超出预算 {self.meter.budget}"
            )
```

并把调用后的

```python
        self.meter.record(getattr(response, "usage", None))
```

改成

```python
        self.meter.record_usage(getattr(response, "usage", None))
```

把 `embed()` 里的

```python
            self.meter.cached += 1
```

改成

```python
            self.meter.record_cached()
```

把 `LLMClient.__init__` 里的

```python
        self.meter = meter or CallMeter(
            budget=settings.LLM_CALL_BUDGET,
            warn_at=settings.LLM_CALL_WARN,
        )
```

改成

```python
        self.meter = meter or CallMeter(
            budget=settings.LLM_CALL_BUDGET,
            warn_at=settings.LLM_CALL_WARN,
            no_cache_at=settings.LLM_CALL_NO_CACHE,
        )
```

- [ ] **Step 4: 改 `analysis.py` 的 `high_cost` 取值**

在 `backend/app/services/analysis.py` 的成本统计段把

```python
        result.high_cost = meter.over_budget
```

改成

```python
        # PRD §性能与成本：超过 40 次就标 high_cost（并据此不写缓存）。
        # 之前取的是 over_budget（>60），于是这个标记在正常跑时永远不亮。
        result.high_cost = meter.high_cost
```

**下面那两行 `if meter.over_budget:` 保持不动。**
走 `try_call()` 的正常路径下 `calls` 不会超过 `budget`，
所以那个分支平时不触发；预算耗尽的表现变成了
**那一次调用抛 `LLMBudgetExceeded`** → 逐项判定那边单条退回纯计算 →
失败说明进 `notes` → 超过半数就标 `degraded`。
两条路径合起来仍然覆盖「超预算要降级」这个语义。

- [ ] **Step 5: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q
```
Expected: PASS（8 + 6 = 14 条）

- [ ] **Step 6: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 347 条

- [ ] **Step 7: 提交**

```bash
git add backend/app/services/llm.py backend/app/services/analysis.py \
        backend/tests/test_llm_meter.py
git commit -m "fix(计量): 计量器加锁，high_cost 阈值接到 PRD 说的 40

**计数不是原子的。** self.calls += 1 在并发下会丢计数，
超预算判断也会失准。逐项判定要并行 21 次调用，
这个问题会立刻从「理论隐患」变成「真超预算」。

改成 try_call()：检查预算与占名额在同一个锁里。
「先检查再计数」在并发下会漏 —— N 个线程可能同时通过检查，
于是超预算 N 次。

**high_cost 的阈值接错了线。** PRD §性能与成本写的是
「超过 40 次时标记 high_cost=true」，而代码里是
result.high_cost = meter.over_budget，over_budget 是 calls > 60 ——
于是这个标记在正常跑（40~60 次）时永远不亮。
settings.LLM_CALL_NO_CACHE = 40 这个常量早就定义了，
但全项目没有任何地方用它。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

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
Expected: PASS —— 389 条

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

## Task 5: 四道校验与对账

> ⚠️ **本节的参考实现快照已过期。** 首轮实现（`05bd04e`）经评审发现 5 Important +
> 5 Minor，修复轮（`6f783ed`）与第二轮（见 `.superpowers/sdd/task-5-fix-report.md`）
> 已经把下面这些改了：
> - `map_signals` 的第三个参数由 `quote` 改名为 `haystack`（验证对象是
>   `evidence_haystack`，不是 `raw_quote`）；
> - 丢掉信号的原因**拆成两个**（「模型报了一个不在信号全集里的词」/
>   「信号在全集里，但这条证据对不上」），不再是那句「没有对应项，或原文里没出现过」；
> - `map_signals` 是保留的**公开两元组**入口（`(kept, lost)`），
>   生产路径走内部的 `_map_and_verify`（带 reason 明细）；
> - `validate_citations` 的返回形状仍是 `(accepted, rejected, dropped)` 三元组；
> - **纯计算路径的两条兜底已删**（能力名裸子串、要求原文整串）——
>   命中集恒为有效信号全集的子集。见 Global Constraints 与 §7.1 的口径条款。
>
> **以代码为准**，不要照抄本节的片段。

**Files:**
- Modify: `backend/app/services/model_judging.py`
- Modify: `backend/app/services/judging.py`（抽出 `evidence_haystack`，两条路径共用）
- Modify: `backend/tests/test_model_judging.py`
- Modify: `backend/tests/test_judging.py`（`match_evidence` 改调共用函数）

**Interfaces:**
- Consumes: Task 4 的 `ModelJudgement` / `ModelEvidence`，Task 1 的 `AcceptedEvidence`，Task 2 的 `effective_signals`
- Produces:
  ```python
  # model_judging.py
  def map_signals(reported, requirement_signals, haystack) -> Tuple[List[str], List[str]]: ...
  def validate_citations(model, candidates, requirement
                         ) -> Tuple[List[AcceptedEvidence], List[Dict], List[Dict]]: ...
  def reconcile(model, canonical_state, canonical_score) -> Dict: ...
  ```

**背景（实现者必读）：**

四道校验，**任何一关不过，那部分证据就不算数**：

| 关 | 校验什么 | 不过怎么办 |
|---|---|---|
| 1 引用 | `ev_code` 必须在候选集里 | 整条证据丢弃 |
| 2 信号 | 报的信号要能映射回要求的规范信号，且能在引用的原文里命中 | 丢掉那个信号（不整条丢证据） |
| 3 锚点 | role / 时效 / 量化 —— 取证据块自带字段 | — |
| 4 锚定表 | 拿被认可的证据集算 state + score | — |

**第 1 关为什么只查 `ev_code`**：候选集里的每条证据在抽取阶段
（`evidence.extract_evidence`）已经**逐字回查过简历**，
找不到原文的直接剔除了。所以到判定层时，逐字性已经保证了。

**第 2 关为什么要映射回规范信号**：模型可能用自己的话说（报 "Java"，
而要求信号是 "Java开发"）。直接丢弃会把命中数算成 0，把满足判成未证明 ——
比纯计算路径还严。所以要**映射**：模型报的字眼能对上哪个规范信号，
就用那个规范信号。

**第 2 关的验证必须用与纯计算路径同一个匹配函数**（`vocabulary.signal_matches`）——
否则模型路径会比纯计算路径更严或更松，两条路径的命中数不可比。
纯计算路径的 `hit_signals` 用的是 `signal_matches(nq, ns, terms)`，
模型路径这里也用同一个。

**一个模型信号只对应一个规范信号。** 否则模型报一次 "Java"
可能同时映射到 "Java开发" 和 "Java语言"，命中数会虚高。

**第 2 关验证的对象，必须与纯计算路径匹配的对象是同一份。**
这条最容易漏 —— 见 Step 0。

- [ ] **Step 0: 先把「匹配对象」统一成一份（口径的地基）**

纯计算路径的信号命中，算在**「原文 + 动作 + 技术」**拼起来的串上
（`judging.py` 的 `match_evidence` 就是这么拼的）。

模型路径若只拿 `raw_quote` 去验证，就有一个**系统性偏差**：
抽取阶段模型会把简历里出现过的技术整理进 `tech` 字段
（原文「用 Java 与 Spring Cloud 开发订单系统」，
`tech` 可能是「Java, Spring Cloud, MySQL」）。
于是「MySQL」在纯计算路径算命中、在模型路径算没命中 ——
**模型路径的命中数系统性地少于纯计算路径，分数系统性偏低。**
那不是模型的判断，是换了一套口径。

**做法：把拼串抽成一个函数，两条路径都调它。**

`backend/app/services/judging.py` 加：

```python
def evidence_haystack(evidence) -> str:
    """这条证据用于信号匹配的全部文本。

    **两条路径必须调同一个函数** —— 纯计算路径（`match_evidence`）
    与模型路径（`validate_citations`）匹配的对象一旦不同，
    命中数就会系统性偏差：那不是判断差异，是口径差异。

    拼三样：原文、动作、技术。抽取阶段模型会把原文里出现过的技术
    整理进 `tech`（原文「用 Java 与 Spring Cloud 开发订单系统」，
    `tech` 可能是「Java, Spring Cloud, MySQL」），
    纯计算路径认这些，模型路径也得认。
    """
    return " ".join(filter(None, [
        evidence.raw_quote, evidence.action or "", evidence.tech or "",
    ]))
```

`match_evidence` 改成调它，`validate_citations` 也调它。

**同时，提示词里必须把动作与技术给模型看** ——
不能要求模型去命中它没见过的文本。
（那不是「不许编造信号」的反面：不是不许编，是不许考它没看过的东西。）

所以 `build_judge_prompt` 的候选行要补上动作与技术：

```python
        if ev.action:
            head += f"｜动作 {ev.action}"
        if ev.tech:
            head += f"｜技术 {ev.tech}"
```

`map_signals` 的第三个参数由 `quote` 改名为 `haystack`，
取值改成 `evidence_haystack(...)`。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_model_judging.py` 末尾加：

```python
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import MatchedEvidence  # noqa: E402
from app.services.model_judging import (  # noqa: E402
    map_signals,
    reconcile,
    validate_citations,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(signals=None):
    return StructuredRequirement(
        req_code="R01", text="熟悉 Java 开发", level="core",
        paragraph="要求段", wording="优先", count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        rubric={},
    )


def _cand(code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统", role="主导",
          quant=None):
    ev = EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True,
                    "stale_3_to_5y": False, "all_before_5y": False},
        role=role, action="", tech="", scale=None, result_quant=quant,
        span={"start": 0, "end": 10}, confidence="high", verified=1,
    )
    return MatchedEvidence(
        evidence=ev, hit_signals=[], signal_count=0,
        is_recent=True, is_stale=False,
    )


def _model(items, verdict="满足", score=5, reasoning="x"):
    return ModelJudgement(
        evidence=[ModelEvidence(ev_code=c, counts=ok, hit_signals=list(h), why=w)
                  for c, ok, h, w in items],
        reasoning=reasoning, verdict=verdict, score=score,
    )


class TestMapSignals:
    """信号映射 —— 模型可以用自己的话说，但系统只认规范信号。"""

    def test_exact_signal_maps(self):
        kept, dropped = map_signals(["Java"], ["Java", "Spring"], "使用 Java 开发")
        assert kept == ["Java"]
        assert dropped == []

    def test_own_wording_maps_to_canonical(self):
        """模型报 "Java"，要求信号是 "Java开发" → 映射到 "Java开发"。

        直接丢弃会把命中数算成 0，把满足判成未证明 —— 比纯计算还严。
        """
        kept, _dropped = map_signals(["Java"], ["Java开发"], "使用 Java 开发")
        assert kept == ["Java开发"]

    def test_unknown_signal_is_dropped(self):
        """模型报了个要求里没有的信号 → 丢掉（模型编的）。"""
        kept, dropped = map_signals(["Rust"], ["Java", "Spring"], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Rust"]

    def test_signal_not_in_quote_is_dropped(self):
        """信号映射得上，但原文里没有 → 丢掉（模型眼花了）。"""
        kept, dropped = map_signals(["Spring Cloud"], ["Spring Cloud"], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Spring Cloud"]

    def test_empty_requirement_signals_drops_everything(self):
        kept, dropped = map_signals(["Java"], [], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Java"]

    def test_one_reported_signal_maps_to_one_canonical(self):
        """报一次不能映射到两个规范信号 —— 命中数会虚高。"""
        kept, _dropped = map_signals(
            ["Java"], ["Java开发", "Java语言"], "使用 Java 开发")
        assert len(kept) == 1


class TestValidateCitations:
    """第 1、2 关。"""

    def test_unknown_code_is_dropped(self):
        m = _model([("E99", True, ["Java"], "编的")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []
        assert rejected[0]["ev_code"] == "E99"

    def test_known_code_is_accepted(self):
        m = _model([("E01", True, ["Java", "Spring"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java", "Spring"]
        assert rejected == []

    def test_counts_false_is_rejected(self):
        m = _model([("E01", False, [], "技能栏列过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []
        assert rejected[0]["ev_code"] == "E01"
        assert "技能栏列过" in rejected[0]["why"]

    def test_hallucinated_signal_is_dropped_but_evidence_kept(self):
        """信号编造 → 丢掉那个信号，**证据本身保留**。

        证据可能是真的，只是模型眼花了。
        """
        m = _model([("E01", True, ["Java", "Rust"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java"]
        assert dropped[0]["signal"] == "Rust"

    def test_signal_not_in_requirement_list_is_dropped(self):
        m = _model([("E01", True, ["Redis"], "做过")])
        accepted, _rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted[0].hit_signals == []
        assert dropped[0]["signal"] == "Redis"

    def test_evidence_omitted_by_model_is_not_accepted(self):
        """模型没提到的证据，不算数 —— 不能默认接受。"""
        m = _model([])
        accepted, _rejected, _dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []


class TestReconcile:
    """对账 —— 不一致时采信锚定表。"""

    def test_agreement(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 5), "满足", 5)
        assert d["agreed"] is True
        assert d["note"] == ""

    def test_disagreement_records_difference(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 4), "满足", 5)
        assert d["agreed"] is False
        assert d["canonical_score"] == 5
        assert "锚定表" in d["note"]

    def test_state_score_mismatch_flagged_invalid(self):
        """满足却给了 2 分 → 记为无效，不抛。"""
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 2), "满足", 5)
        assert d["model_score_valid"] is False
        assert d["agreed"] is False

    def test_score_out_of_range_flagged_invalid(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 7), "满足", 5)
        assert d["model_score_valid"] is False
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: FAIL —— `ImportError: cannot import name 'map_signals'`

- [ ] **Step 3: 实现校验与对账**

在 `backend/app/services/model_judging.py` 的 import 段补上：

```python
from app.services.anchors import AcceptedEvidence
from app.services.judging import effective_signals
from app.services.scoring import STATE_SCORE_RANGE
from app.services.vocabulary import normalize_for_match, query_terms, signal_matches
```

（`from app.services.scoring import STATE_SCORE_RANGE` —— `scoring.py` 不依赖任何
`app` 模块，导入不会成环。）

在文件末尾加：

```python
# ---------------------------------------------------------------- 校验


def map_signals(
    reported: Sequence[str],
    requirement_signals: Sequence[str],
    haystack: str,
) -> Tuple[List[str], List[str]]:
    """把模型报的信号映射回要求的规范信号，并验证原文命中。

    返回 (保留下来的规范信号, 被丢掉的模型原话)。

    **映射**：模型可以用自己的话说（报 "Java"，而要求信号是 "Java开发"），
    系统只认要求信号列表里的**规范写法** ——
    这样两条路径（纯计算 / 模型）的命中数才可比。

    **验证**：用与纯计算路径**同一个**匹配函数
    （`vocabulary.signal_matches`）。模型路径不比纯计算路径更严，
    也不比它更松 —— 否则「降级」会给出不同的命中数。

    **一个模型信号只对应一个规范信号。** 否则报一次 "Java"
    可能同时映射到 "Java开发" 和 "Java语言"，命中数会虚高。

    **`haystack` 必须是 `judging.evidence_haystack(evidence)`** ——
    即「原文 + 动作 + 技术」拼起来的整条，与纯计算路径匹配的对象同一份。
    只拿 `raw_quote` 验证会漏掉 `tech` 里的信号（抽取阶段模型把技术
    整理进了 `tech`），模型路径的命中数就会系统性偏少。

    映射不上 → 丢掉（模型编的）。
    映射上了但证据文本里命中不了 → 丢掉（模型眼花了）。
    """
    nq = normalize_for_match(haystack)
    terms = query_terms(nq)

    kept: List[str] = []
    dropped: List[str] = []

    for raw in reported:
        r = normalize_for_match(raw)
        if not r:
            continue
        mapped: Optional[str] = None
        for sig in requirement_signals:
            ns = normalize_for_match(sig)
            if not ns:
                continue
            # 映射：模型的说法与规范信号相关即可
            if not (signal_matches(ns, r) or signal_matches(r, ns)):
                continue
            # 验证：规范信号在引用的原文里命中不了 → 不是这条证据的证据
            if not signal_matches(nq, ns, terms):
                continue
            mapped = sig
            break
        if mapped is None:
            dropped.append(raw)
        elif mapped not in kept:
            kept.append(mapped)

    return kept, dropped


def validate_citations(
    model: ModelJudgement,
    candidates: Sequence[MatchedEvidence],
    requirement: StructuredRequirement,
) -> Tuple[List[AcceptedEvidence], List[Dict], List[Dict]]:
    """第 1、2 关：引用校验 + 信号校验。

    返回 (被采纳的证据, 被否决的证据, 被丢掉的信号)。

    **第 1 关只查 `ev_code`**：候选集里的每条证据在抽取阶段
    （`evidence.extract_evidence`）已经**逐字回查过简历**，
    找不到原文的直接剔除了。所以到判定层时逐字性已经保证。

    **第 2 关丢掉信号但不丢证据** —— 证据本身可能是真的，
    只是模型眼花了。把整条证据丢掉会白扣一档。
    """
    by_code = {m.evidence.ev_code: m for m in candidates}
    requirement_signals = effective_signals(requirement)

    accepted: List[AcceptedEvidence] = []
    rejected: List[Dict] = []
    dropped: List[Dict] = []

    for item in model.evidence:
        if item.ev_code not in by_code:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why or "模型引用了候选集之外的证据",
                "reason": "候选集里没有这条证据",
            })
            continue
        if not item.counts:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why,
                "reason": "模型不认为这条能证明本条要求",
            })
            continue

        quote = evidence_haystack(by_code[item.ev_code].evidence)
        kept, lost = map_signals(item.hit_signals, requirement_signals, quote)
        for raw in lost:
            dropped.append({
                "ev_code": item.ev_code,
                "signal": raw,
                "reason": "该信号在要求的信号列表里没有对应项，或原文里没出现过",
            })

        accepted.append(AcceptedEvidence(
            evidence=by_code[item.ev_code].evidence,
            hit_signals=kept,
        ))

    return accepted, rejected, dropped


# ---------------------------------------------------------------- 对账


def reconcile(
    model: ModelJudgement,
    canonical_state: str,
    canonical_score: Optional[int],
) -> Dict:
    """对账：模型说的与锚定表算的对不上时，采信锚定表。

    返回差异记录，落进检索轨迹。
    """
    allowed = STATE_SCORE_RANGE.get(model.verdict, set())
    score_valid = model.score in allowed

    agreed = (
        model.verdict == canonical_state
        and model.score == canonical_score
        and score_valid
    )

    note = ""
    if not agreed:
        note = (
            f"模型判断「{model.verdict}／{model.score} 分」与锚定表算出的"
            f"「{canonical_state}／{canonical_score} 分」不一致，已采信锚定表"
        )

    return {
        "model_verdict": model.verdict,
        "model_score": model.score,
        "model_score_valid": score_valid,
        "canonical_state": canonical_state,
        "canonical_score": canonical_score,
        "agreed": agreed,
        "note": note,
    }
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: PASS（37 + 16 + 3 = 56 条）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 439 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/model_judging.py backend/tests/test_model_judging.py
git commit -m "feat(判定): 四道校验与对账

**第 1 关（引用）只查 ev_code。** 候选集里的每条证据在抽取阶段
已经逐字回查过简历，找不到原文的直接剔除了 ——
到判定层时逐字性已经保证，不用再查一遍。

**第 2 关（信号）丢掉信号但不丢证据。** 证据本身可能是真的，
只是模型眼花了；整条丢掉会白扣一档。

**信号要映射回规范写法。** 模型可能用自己的话说（报 "Java"，
而要求信号是 "Java开发"），直接丢弃会把命中数算成 0，
把满足判成未证明 —— 比纯计算路径还严。

**验证用与纯计算路径同一个匹配函数**（signal_matches）——
模型路径不比纯计算路径更严，也不比它更松。
**一个模型信号只对应一个规范信号** —— 否则报一次 Java
可能映射到两个规范信号，命中数会虚高。

对账不一致时采信锚定表，差异记进轨迹。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## Task 6: `judge_requirement_with_model` 与单条失败兜底

**Files:**
- Modify: `backend/app/services/model_judging.py`
- Modify: `backend/tests/test_model_judging.py`

**Interfaces:**
- Consumes: Task 4/5 的全部
- Produces:
  ```python
  # model_judging.py
  def judge_requirement_with_model(
      requirement: StructuredRequirement,
      candidates: CandidateSet,
      evidences: Sequence[EvidenceBlock],
      llm: LLMClient,
      required_signals_hit: int = 2,
      anchor_order: Optional[Sequence[str]] = None,
  ) -> JudgementOutcome: ...
  ```

**背景（实现者必读）：**

**失败就抛异常**，由调用方兜底成纯计算。这里不做静默降级 ——
静默降级会让「模型判错了」和「模型没调成」在报告里长得一模一样。

**门槛判定要扫全部证据。** `judge_gate` 查负向信号、查规模下限，
用的是**全部**简历证据，不是候选集 ——
「自考本科（非全日制）」那段话本身就是「不通过」的证据，
而它很可能压根没进候选集。只扫候选集会让门槛判错。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_model_judging.py` 末尾加：

```python
from app.services.judging import CandidateSet  # noqa: E402
from app.services.llm import CallMeter  # noqa: E402
from app.services.model_judging import judge_requirement_with_model  # noqa: E402


class _StubLLM:
    """按脚本返回固定输出，或者直接抛异常。"""

    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0
        self.meter = CallMeter(budget=60, warn_at=45)

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        self.meter.record(None)
        if self.error:
            raise self.error
        return self.payload


class TestJudgeRequirementWithModel:
    """模型路径的判定结果 —— 分数仍由锚定表说了算。

    **注意**：锚定表给 5 分需要「主导 + 命中≥2 + 近3年 + **有量化或规模达标**」。
    所以这里候选证据带 `result_quant` —— 没有量化的话锚定表只给 4 分。
    """

    def _cands(self):
        return CandidateSet(strict=[_cand(quant="P99 从 800ms 降到 120ms")],
                            similar=[])

    def _evs(self):
        return [_cand(quant="P99 从 800ms 降到 120ms").evidence]

    def test_anchor_table_decides_score(self):
        """模型说 4 分，锚定表算 5 分 → 采信 5。

        锚定表是 PRD 的规范，模型的分数只是对照。
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
            "verdict": "满足", "score": 4,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        assert out.state == "满足"
        assert out.score == 5

    def test_reason_contains_model_reasoning(self):
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
            "verdict": "满足", "score": 5,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        assert "主导过" in out.reason
        assert "证据" in out.reason

    def test_all_rejected_is_unproven(self):
        """模型全否 → 简历未证明（合法结果，不是失败）。"""
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": False,
                 "hit_signals": [], "why": "技能栏列过，没看到实际做过"},
            ],
            "reasoning": "没有能证明本条的经历",
            "verdict": "简历未证明", "score": None,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        assert out.state == "简历未证明"
        assert out.score is None
        assert "1 条相关经历" in out.reason

    def test_llm_error_propagates(self):
        """模型调用失败 → 抛出去，由调用方兜底。

        这里静默降级的话，「模型判错了」和「模型没调成」
        在报告里长得一模一样。
        """
        llm = _StubLLM(error=RuntimeError("超时"))
        with pytest.raises(RuntimeError):
            judge_requirement_with_model(_req(), self._cands(), self._evs(), llm)

    def test_bad_json_propagates(self):
        llm = _StubLLM(payload={"garbage": True})
        with pytest.raises(ValueError):
            judge_requirement_with_model(_req(), self._cands(), self._evs(), llm)

    def test_cited_ev_is_accepted_only(self):
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True, "hit_signals": ["Java"], "why": ""},
                {"ev_code": "E02", "counts": False, "hit_signals": [], "why": ""},
            ],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        cands = CandidateSet(strict=[_cand("E01"), _cand("E02")], similar=[])
        evs = [c.evidence for c in cands.strict]
        out = judge_requirement_with_model(_req(), cands, evs, _StubLLM(payload))
        assert out.cited_ev == ["E01"]

    def test_search_trace_records_model_decision(self):
        """模型否决了什么、差异是什么，都要能在轨迹里看到。

        **模型要报满两项信号**（`Java` + `Spring`）——
        锚定表给 5 分要「命中 ≥2」，只报一项就落到 2 分了，
        那时这个用例就测不到「模型说 3 分、锚定表说 5 分」这档差异。
        （初稿的夹具只报 `["Java"]` 却断言 `canonical_score == 5` —— 自相矛盾，
        实现时已补成两项。）
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": ""},
                {"ev_code": "E02", "counts": False, "hit_signals": [],
                 "why": "技能栏列过"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 3,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        trace = out.search_trace or {}
        assert trace["model_verdict"] == "满足"
        assert trace["canonical_score"] == 5
        assert trace["agreed"] is False

    def test_gate_judged_from_all_evidences(self):
        """门槛要扫**全部**证据，不是候选集。

        「自考本科（非全日制）」那段话本身就是「不通过」的证据，
        而它压根没进候选集 —— 只扫候选集会让门槛判成「未提及」，
        用户就会以为这条硬性条件没问题。
        """
        req = _req()
        req.is_gate = True
        req.gate_rule = {
            "required_signals": ["本科及以上学历"],
            "negative_signals": ["自考本科"],
            "min_scale": None,
            "bypassable": True,
        }
        conflict = EvidenceBlock(
            ev_code="E09",
            raw_quote="自考本科（非全日制），计算机科学与技术专业",
            source="教育经历",
            time_range={"start_year": 2016, "end_year": 2020,
                        "recent_3y": False, "stale_3_to_5y": True,
                        "all_before_5y": False},
            role="主导", action="自考本科", tech="",
            scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        )
        payload = {
            "evidence": [], "reasoning": "没有正面证据",
            "verdict": "简历未证明", "score": None,
        }
        out = judge_requirement_with_model(
            req, CandidateSet(), [conflict], _StubLLM(payload))
        assert out.gate_state == "不通过"
        assert "自考本科" in (out.gate_reason or "")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: FAIL —— `ImportError: cannot import name 'judge_requirement_with_model'`

- [ ] **Step 3: 实现模型路径的判定**

在 `backend/app/services/model_judging.py` 的 import 段补上：

```python
from app.services.anchors import (
    AcceptedEvidence,
    apply_anchor_table,
    compute_anchors,
    select_best,
)
from app.services.evidence import EvidenceBlock
from app.services.judging import (
    CandidateSet,
    JudgementOutcome,
    build_candidates,
    build_missing,
    compose_reason,
    judge_gate,
    match_evidence,
)
from app.services.llm import LLMClient
```

（`build_missing` 是 Task 1 里从 `_build_missing` 改名过来的公开函数。）

在文件末尾加：

```python
# ---------------------------------------------------------------- 判定


def judge_requirement_with_model(
    requirement: StructuredRequirement,
    candidates: CandidateSet,
    evidences: Sequence[EvidenceBlock],
    llm: LLMClient,
    required_signals_hit: int = 2,
    anchor_order: Optional[Sequence[str]] = None,
) -> JudgementOutcome:
    """对一条要求做判定（**模型路径**）。

    **失败就抛异常** —— 由调用方兜底成纯计算。
    这里不做静默降级：静默降级会让「模型判错了」和「模型没调成」
    在报告里长得一模一样，而用户分不出这两者。

    流程：
        模型裁决 → 四道校验 → 锚定表落档 → 对账

    `evidences` 是**全部**证据，不只是候选集 ——
    门槛三态要扫全部证据（负向信号、规模下限）。
    """
    raw = llm.chat_json(
        system=JUDGING_SYSTEM,
        user=build_judge_prompt(requirement, candidates.all),
        schema_hint=JUDGE_SCHEMA_HINT,
    )
    model = parse_judge_response(raw)

    accepted, rejected, dropped = validate_citations(model, candidates.all, requirement)

    if accepted:
        best = select_best(accepted, anchor_order)
        role = (best.evidence.role or "参与") if best else "参与"
        facts = compute_anchors(requirement, accepted, role)
        state, score = apply_anchor_table(facts, required_signals_hit)
    else:
        role = ""
        facts = None
        state, score = "简历未证明", None

    diff = reconcile(model, state, score)

    accepted_codes = {a.evidence.ev_code for a in accepted}
    cited = [
        m.evidence.ev_code
        for m in candidates.all
        if m.evidence.ev_code in accepted_codes
    ][:5]

    hit_count = facts.hit_signal_count if facts else 0

    trace = dict(requirement.search_trace or {})
    trace.update({
        "strict_hit": [m.evidence.ev_code for m in candidates.strict],
        "similar_recall": [m.evidence.ev_code for m in candidates.similar],
        "accepted": [a.evidence.ev_code for a in accepted],
        "rejected": rejected,
        "dropped_signals": dropped,
        "model_reasoning": model.reasoning,
        "model_verdict": diff["model_verdict"],
        "model_score": diff["model_score"],
        "model_score_valid": diff["model_score_valid"],
        "canonical_state": diff["canonical_state"],
        "canonical_score": diff["canonical_score"],
        "agreed": diff["agreed"],
        "judging_prompt_version": JUDGING_PROMPT_VERSION,
    })
    if diff["note"]:
        trace["judging_note"] = diff["note"]

    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state=state,
        score=score,
        cited_ev=cited,
        reason=compose_reason(
            state, score, role, hit_count,
            model_reasoning=model.reasoning,
            rejected_count=len(rejected),
        ),
        missing=build_missing(requirement, state, score, hit_count, role),
        hit_signal_count=hit_count,
        search_trace=trace,
        conflict=bool(requirement.conflict),
    )

    if requirement.is_gate:
        # 门槛三态不受模型影响 —— PRD 的门槛表是确定性匹配，
        # 而且要扫**全部**证据：负向信号、规模下限都在里面。
        matched = match_evidence(requirement, evidences)
        outcome.gate_state, outcome.gate_reason = judge_gate(
            requirement, evidences, matched)

    return outcome
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: PASS（26 + 8 = 34 条）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 447 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/model_judging.py backend/tests/test_model_judging.py
git commit -m "feat(判定): 模型路径的判定，锚定表仍然说了算

模型裁决 → 四道校验 → 锚定表落档 → 对账。

模型说 4 分、锚定表算 5 分时采信 5 —— 锚定表是 PRD 的规范，
模型的分数只是对照，差异记进轨迹。

失败就抛，不在这里静默降级：静默降级会让「模型判错了」
和「模型没调成」在报告里长得一模一样，而用户分不出这两者。

门槛三态不受模型影响 —— PRD 的门槛表是确定性匹配，
而且要扫**全部**证据而不是候选集：负向信号（「非全日制本科」）
和规模下限都在全部证据里，候选集未必收得进来。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## Task 7: 并行执行逐项判定

**Files:**
- Modify: `backend/app/services/model_judging.py`
- Modify: `backend/tests/test_model_judging.py`

**Interfaces:**
- Consumes: Task 6 的 `judge_requirement_with_model`
- Produces:
  ```python
  # model_judging.py
  def judge_many_with_model(
      requirements, evidences, llm,
      required_signals_hit=2, max_workers=8,
      on_progress: Optional[Callable[[int, int], None]] = None,
  ) -> Tuple[List[JudgementOutcome], List[str]]: ...
  ```

**背景（实现者必读）：**

PRD §性能与成本：「逐项判定并行执行，延迟取决于最慢的单次调用而非调用总数。」

**单条失败不拖垮整次评分** —— 失败的条目退回纯计算，失败说明单独返回，
由调用方决定要不要标 degraded。

**进度回调必须留在主线程。** `analysis.py` 的 `report()` 最终会调用户的
进度回调，API 层那层要写数据库 —— 从 worker 线程调它会跨线程用会话。
所以 worker 只干活，进度由主线程在 `as_completed` 里报。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_model_judging.py` 末尾加：

```python
import threading  # noqa: E402
import time  # noqa: E402

from app.services.model_judging import judge_many_with_model  # noqa: E402


class _CountingLLM:
    """记录并发峰值与调用次数。"""

    def __init__(self, fail_codes=()):
        self.calls = 0
        self.peak = 0
        self._active = 0
        self._lock = threading.Lock()
        self.fail_codes = fail_codes
        self.meter = CallMeter(budget=200, warn_at=150)

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        with self._lock:
            self.calls += 1
            self._active += 1
            self.peak = max(self.peak, self._active)
        try:
            time.sleep(0.02)
            if "R02" in user and "R02" in self.fail_codes:
                raise RuntimeError("这一条挂了")
            return {
                "evidence": [
                    {"ev_code": "E01", "counts": True,
                     "hit_signals": ["Java", "Spring"], "why": "做过"},
                ],
                "reasoning": "做过", "verdict": "满足", "score": 5,
            }
        finally:
            with self._lock:
                self._active -= 1


class TestJudgeManyWithModel:

    def _reqs(self, n=6):
        return [
            StructuredRequirement(
                req_code=f"R{i:02d}", text="熟悉 Java 开发", level="core",
                paragraph="要求段", wording="优先", count=1,
                signals=["Java", "Spring"], rubric={},
            )
            for i in range(1, n + 1)
        ]

    def _evs(self):
        return [_cand("E01").evidence]

    def test_all_items_judged(self):
        outs, failures = judge_many_with_model(
            self._reqs(), self._evs(), _CountingLLM())
        assert len(outs) == 6
        assert failures == []

    def test_one_failure_falls_back_to_pure(self):
        """一条失败 → 那条退回纯计算，其余照常。"""
        outs, failures = judge_many_with_model(
            self._reqs(), self._evs(), _CountingLLM(fail_codes={"R02"}))
        assert len(outs) == 6
        assert len(failures) == 1
        assert "R02" in failures[0]

    def test_calls_run_in_parallel(self):
        """延迟取决于最慢的单次调用，不是调用总数。"""
        llm = _CountingLLM()
        judge_many_with_model(self._reqs(8), self._evs(), llm, max_workers=8)
        assert llm.peak > 1

    def test_progress_is_reported(self):
        seen = []
        judge_many_with_model(
            self._reqs(4), self._evs(), _CountingLLM(),
            on_progress=lambda d, t: seen.append((d, t)))
        assert seen
        assert seen[-1] == (4, 4)

    def test_progress_runs_on_the_main_thread(self):
        """进度回调必须留在主线程 —— API 层那层要写数据库。"""
        main = threading.current_thread()
        seen_threads = []
        judge_many_with_model(
            self._reqs(4), self._evs(), _CountingLLM(),
            on_progress=lambda d, t: seen_threads.append(threading.current_thread()))
        assert seen_threads
        assert all(t is main for t in seen_threads)

    def test_order_is_preserved(self):
        outs, _ = judge_many_with_model(self._reqs(4), self._evs(), _CountingLLM())
        assert [o.req_code for o in outs] == ["R01", "R02", "R03", "R04"]
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: FAIL —— `ImportError: cannot import name 'judge_many_with_model'`

- [ ] **Step 3: 实现并行执行器**

在 `backend/app/services/model_judging.py` 的 import 段补上：

```python
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable
```

并把 `from app.services.judging import (...)` 扩成：

```python
from app.services.judging import (  # noqa: E402
    CandidateSet,
    JudgementOutcome,
    build_missing,
    build_candidates,
    compose_reason,
    judge_gate,
    judge_requirement,
    match_evidence,
)
```

在文件末尾加：

```python
# ---------------------------------------------------------------- 并行


def judge_many_with_model(
    requirements: Sequence[StructuredRequirement],
    evidences: Sequence[EvidenceBlock],
    llm: LLMClient,
    required_signals_hit: int = 2,
    max_workers: int = 8,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> Tuple[List[JudgementOutcome], List[str]]:
    """并行跑逐项判定。

    PRD §性能与成本：「逐项判定并行执行，延迟取决于最慢的单次调用
    而非调用总数。」

    返回 (判定结果列表, 失败说明列表)。
    **单条失败不拖垮整次评分** —— 失败的条目退回纯计算。

    失败说明由调用方决定要不要标 degraded（超过半数才标）。

    **进度回调留在主线程。** `analysis.py` 的 `report()` 最终要写数据库，
    从 worker 线程调它会跨线程用会话。
    """
    total = len(requirements)
    if total == 0:
        return [], []

    outcomes: List[Optional[JudgementOutcome]] = [None] * total
    failures: List[str] = []
    failures_lock = threading.Lock()

    def work(index: int, requirement: StructuredRequirement) -> None:
        try:
            candidates = build_candidates(requirement, evidences)
            outcomes[index] = judge_requirement_with_model(
                requirement, candidates, evidences, llm, required_signals_hit)
        except Exception as exc:  # noqa: BLE001
            with failures_lock:
                failures.append(f"{requirement.req_code}：{exc}")
            # 退回纯计算 —— 这一条不能因为模型出问题就变成空白。
            # 如果连纯计算都炸了，那是真 bug，让它抛出去（整个评分失败，
            # 比给用户一份缺条目的报告强）。
            outcomes[index] = judge_requirement(
                requirement, evidences, required_signals_hit)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(work, i, r): i for i, r in enumerate(requirements)
        }
        done = 0
        for fut in as_completed(futures):
            # work() 内部把「模型失败」兜底成了纯计算；
            # 但**纯计算自己也炸**时（真 bug），这里会照原样抛出去 ——
            # 整次评分失败，好过给用户一份缺条目的报告。
            fut.result()
            done += 1
            if on_progress:
                on_progress(done, total)

    return [o for o in outcomes if o is not None], failures
```

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
```
Expected: PASS（34 + 6 = 40 条）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 453 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/model_judging.py backend/tests/test_model_judging.py
git commit -m "feat(判定): 逐项判定并行执行

PRD §性能与成本：「逐项判定并行执行，延迟取决于最慢的单次调用
而非调用总数。」

单条失败不拖垮整次评分 —— 失败的条目退回纯计算，
失败说明单独返回，由调用方决定要不要标 degraded
（超过半数才标，标了报告里要写明「部分结论基于降级判定」）。

进度回调留在主线程（as_completed 里报）——
analysis.py 的 report() 最终要写数据库，
从 worker 线程调它会跨线程用会话。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## Task 8: 稳定性采样接上模型

**Files:**
- Modify: `backend/app/services/stability.py`（`sample_once`、`run_stability`）
- Modify: `backend/tests/test_stability.py`

**Interfaces:**
- Consumes: Task 6 的 `judge_requirement_with_model`
- Produces:
  ```python
  # stability.py
  RoundJudgeFn = Callable[
      [StructuredRequirement, Sequence[EvidenceBlock], Tuple[str, ...]],
      JudgementOutcome,
  ]

  def run_stability(
      requirements, evidences, aggregate_fn,
      sampled_codes=None, band_thresholds=None, band_enabled=False,
      required_signals_hit=2, base_samples=3, extended_samples=5,
      range_threshold=8.0, band_edge_margin=3.0,
      base_scores: Optional[Dict[str, int]] = None,
      round_judge_fn: Optional[RoundJudgeFn] = None,
  ) -> Tuple[StabilityReport, Dict[str, int]]: ...
  ```

**背景（实现者必读）：**

PRD §稳定性：
> must 项与权重前三项强制三次采样取中位数，采样时同时扰动锚点顺序与证据顺序。

PRD §性能与成本：
> 稳定性采样 | 2 × K | K = must 项与权重前三项的并集大小；**三次采样即额外 2 次**

**关键**：第 1 轮**复用基线**那次逐项判定（不额外调模型），
第 2、3 轮才按扰动后的证据顺序**重新调模型**。
所以额外调用正好是 2×K。

> ⚠️ **控制器改这一节的实现方式（2026-12-01）**：本节原来的参考代码让
> `run_stability` 内联一个 `do_round` 循环，**把 `sample_once` 的判定逻辑抄了第二遍**，
> 于是 `sample_once` 变成没人调用的死函数（本节末尾自己写着「如果 linter 抱怨就删掉它」）。
> **不要抄第二遍，也不要删。**
> Task 5 的评审刚立过家规：「同一件事只许一份实现，抄两份就会漂」。
> **改成**：`sample_once` 扩成唯一实现，加**可选**参数
> （`judge_fn` / `base_scores` / `sampled_codes`，都有默认值，旧调用不受影响），
> 每条要求的判定顺序是：① 基线里有 → 直接用（不调模型）；② 被采样且有 `judge_fn`
> → 调它；③ 否则 → 走纯计算。`run_stability` 的 `do_round` **调用 `sample_once`**，不自己写循环。
> **两条硬验收**：① 给了 `base_scores` 时基线轮 `judge_fn` 被调用 **0 次**；
> ② 未被采样的项**没有**被 `judge_fn` 调过。

**为什么重新调模型**：PRD §稳定性说「扰动的不是重新问一遍模型」，
指的是**扰动手段**（扰顺序而不是重问同一句），不是禁止重新调用。
而模型在场时，扰动证据顺序真的会改变模型的裁决 ——
采样测的正是「模型 + 确定性层」的**联合**抖动，中位数把它吸收掉。
这正是 PRD 要中位数的原因。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_stability.py` 末尾加：

```python
class TestModelRounds:
    """采样轮接上模型。

    **注意 `_req` 的默认信号是 `["Java"]`** —— 只有 1 个信号，
    纯计算路径给的是「部分满足 / 2 分」。
    所以这里用**可控的 judge_fn** 返回固定分数，
    而不是靠纯计算的结果去推断中位数。
    """

    def _reqs(self):
        return [_req("R01", "must"), _req("R02", "core")]

    def _judge_fn(self, calls, score=2):
        """可控的采样轮判定回调 —— 记录被调了哪些项，返回固定分数。"""
        def judge_fn(r, evs, order):
            calls.append(r.req_code)
            return JudgementOutcome(
                req_code=r.req_code, state="部分满足", score=score)
        return judge_fn

    def test_base_round_reuses_given_scores(self):
        """给了基线分数 → 第 1 轮直接用它，不重算、不调模型。"""
        calls = []
        report, adopted = run_stability(
            self._reqs(), [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01", "R02"], base_samples=3,
            base_scores={"R01": 4, "R02": 3},
            round_judge_fn=self._judge_fn(calls),
        )
        assert report.samples == 3
        # 基线轮不调；后面两轮每轮调两条 → 4 次
        assert len(calls) == 4

    def test_without_base_scores_first_round_is_perturbed(self):
        """没给基线 → 三轮都是扰动轮（纯计算路径的原有行为）。"""
        calls = []
        report, _adopted = run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            round_judge_fn=self._judge_fn(calls),
        )
        assert report.samples == 3
        assert len(calls) == 3

    def test_only_sampled_codes_call_the_judge_fn(self):
        """只有被采样的项才走 round_judge_fn —— 成本在那儿。"""
        calls = []
        run_stability(
            self._reqs(), [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 4, "R02": 3},
            round_judge_fn=self._judge_fn(calls),
        )
        # 两轮扰动，每轮只对 R01 调
        assert set(calls) == {"R01"}
        assert len(calls) == 2

    def test_adopted_score_is_median(self):
        """实际采用的是中位数 —— 离群的基线被吸收掉。

        基线 5 分、两次扰动轮各 2 分 → 中位数 2 分。
        """
        report, adopted = run_stability(
            [_req("R01", "must")], [_ev()], aggregate_fn=_aggregate,
            sampled_codes=["R01"], base_samples=3,
            base_scores={"R01": 5},
            round_judge_fn=self._judge_fn([], score=2),
        )
        assert "R01" in adopted
        assert adopted["R01"] == 2
```

并在该文件的 import 段补上：

```python
from app.services.judging import JudgementOutcome, judge_requirement  # noqa: E402
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_stability.py -q
```
Expected: FAIL —— `TypeError: run_stability() got an unexpected keyword argument 'base_scores'`

- [ ] **Step 3: 改 `stability.py`**

在 `backend/app/services/stability.py` 的 import 段补上：

```python
from typing import Callable

from app.services.evidence import EvidenceBlock
```

并加类型定义：

```python
# 采样轮的判定回调：(要求, 证据, 锚点顺序) → 判定结果
RoundJudgeFn = Callable[
    [StructuredRequirement, Sequence[EvidenceBlock], Tuple[str, ...]],
    JudgementOutcome,
]
```

把 `sample_once` 换成：

```python
def sample_once(
    requirements: Sequence[StructuredRequirement],
    evidences,
    seed: int,
    required_signals_hit: int = 2,
    judge_fn=None,
) -> _Sample:
    """跑一次扰动后的判定，返回 req_code → s。

    `judge_fn` 给了就用它判（模型路径），没给就走纯计算。
    """
    evs, anchor_order = _perturb(evidences, seed)

    out: Dict[str, int] = {}
    for r in requirements:
        if judge_fn is not None:
            outcome: JudgementOutcome = judge_fn(r, evs, anchor_order)
        else:
            outcome = judge_requirement(
                r, evs,
                required_signals_hit=required_signals_hit,
                anchor_order=anchor_order,
            )
        out[r.req_code] = outcome.score if outcome.score is not None else 0
    return _Sample(scores=out)
```

把 `run_stability` 的签名改成：

```python
def run_stability(
    requirements: Sequence[StructuredRequirement],
    evidences,
    aggregate_fn,
    sampled_codes: Optional[Sequence[str]] = None,
    band_thresholds: Optional[Dict[str, float]] = None,
    band_enabled: bool = False,
    required_signals_hit: int = 2,
    base_samples: int = SAMPLES_BASE,
    extended_samples: int = SAMPLES_EXTENDED,
    range_threshold: float = RANGE_THRESHOLD,
    band_edge_margin: float = BAND_EDGE_MARGIN,
    base_scores: Optional[Dict[str, int]] = None,
    round_judge_fn: Optional[RoundJudgeFn] = None,
) -> Tuple[StabilityReport, Dict[str, int]]:
```

在 docstring 末尾补一段：

```
    `base_scores` 是基线判定结果（req_code → s）。
    给了它，第 1 轮就直接用它 —— 不重算、不调模型。
    PRD §成本预算：「稳定性采样 2 × K，三次采样即额外 2 次」，
    基线轮不算在那 2 次里。

    `round_judge_fn` 是采样轮的判定回调，签名
    `(requirement, evidences, anchor_order) -> JudgementOutcome`。
    只对**被采样的项**调用 —— 成本在那儿。
```

把 `do_round` 与轮次循环改成：

```python
    def do_round(seed: int, use_base: bool = False):
        evs, anchor_order = _perturb(evidences, seed)
        scores: Dict[str, int] = {}
        for r in requirements:
            if use_base and base_scores and r.req_code in base_scores:
                scores[r.req_code] = base_scores[r.req_code]
                continue
            if round_judge_fn is not None and r.req_code in sampled:
                outcome = round_judge_fn(r, evs, anchor_order)
            else:
                outcome = judge_requirement(
                    r, evs,
                    required_signals_hit=required_signals_hit,
                    anchor_order=anchor_order,
                )
            scores[r.req_code] = outcome.score if outcome.score is not None else 0
        for code, s in scores.items():
            scores_by_code.setdefault(code, []).append(s)
        samples.append(scores)

    # ---- 第 1 轮：基线采样
    # 有基线分数就用基线（不重算、不调模型），
    # 于是额外调用正好是 2×K —— PRD §成本预算说的「三次采样即额外 2 次」。
    n = base_samples
    do_round(seed=1000, use_base=base_scores is not None)
    for k in range(1, n):
        do_round(seed=1000 + k)
```

（`sample_once` 保留 —— 它现在是纯计算路径下的便捷封装。
`do_round` 里为了区分基线轮与扰动轮，把逻辑内联了。
如果 linter 抱怨 `sample_once` 没人用，删掉它。）

- [ ] **Step 4: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_stability.py -q
```
Expected: PASS（原有条数 + 4）

- [ ] **Step 5: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 457 条

- [ ] **Step 6: 提交**

```bash
git add backend/app/services/stability.py backend/tests/test_stability.py
git commit -m "feat(稳定性): 采样轮接上模型，基线轮复用

第 1 轮复用基线那次逐项判定（不额外调模型），
第 2、3 轮才按扰动后的证据顺序重新调模型 ——
额外调用正好是 2×K，对上 PRD §成本预算的「三次采样即额外 2 次」。

只有被采样的项走 round_judge_fn，其余项走纯计算 —— 成本在那儿。

PRD §稳定性说「扰动的不是重新问一遍模型」，指的是扰动手段
（扰顺序而不是重问同一句），不是禁止重新调用。
模型在场时扰动证据顺序真的会改变模型的裁决，
采样测的正是「模型 + 确定性层」的联合抖动，中位数把它吸收掉。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## Task 9: 接进 `run_analysis`，降级阶梯；假 LLM 认 judging 阶段

**Files:**
- Modify: `backend/app/core/config.py`（新增开关）
- Modify: `backend/app/services/analysis.py`（判定段、采样段）
- Create: `backend/exp/stub_judging.py`
- Modify: `backend/exp/stub_fixtures.py`、`backend/exp/stub_llm_server.py`
- Modify: `backend/tests/test_pipeline.py`、`backend/tests/test_prd_acceptance.py`

**Interfaces:**
- Consumes: Task 7 的 `judge_many_with_model`、Task 8 的 `run_stability` 新参数
- Produces:
  ```python
  # config.py
  PER_ITEM_MODEL_JUDGING: bool = True

  # exp/stub_judging.py
  def smart_judging_response(user: str) -> dict: ...
  ```

**背景（实现者必读）：**

PRD 的降级阶梯（不许改）：
1. 关闭边界加采
2. 稳定性采样从 must+前三项缩到 must 项
3. 仍超限 → `degraded=true`，报告标注「部分结论基于降级判定」

**不许合并逐项判定调用来降级。**

**这一任务里最容易漏掉的是「假 LLM 要认 judging 阶段」。**
现在的两个假 LLM（`test_pipeline.FakeLLM`、`test_prd_acceptance.ScriptedLLM`）
只认结构化与证据抽取两个阶段。逐项判定的 schema_hint 里**也含 `evidence`**，
所以不加分支的话，它会返回证据抽取的固定输出 ——
那个输出没有 `counts` 字段 → 全被当成「模型不认这条」→ **全部判成未证明**。
PRD 的 14 条验收会直接挂掉。

所以要先做「表现良好」的模型桩。

- [ ] **Step 1: 写 `exp/stub_judging.py`**

创建 `backend/exp/stub_judging.py`：

```python
"""逐项判定阶段的「表现良好」模型桩

**为什么要写这个桩**

真实模型会看候选证据再决定命中哪些信号。桩如果只会返回一段固定内容，
逐项判定这一段就测不出「信号映射」「引用校验」「锚定表说了算」这些逻辑 ——
测试会变成「桩返回什么，系统就说什么」。

所以这个桩按提示词内容构造回复：

1. 从提示词里读出这条要求的**信号清单**
2. 从提示词里读出**候选证据**，挑角色最好的那条（主导 > 参与 > 旁观）
3. 把信号清单原样报回去 —— 校验层会剔掉原文里没出现的那些

第 3 条是有意的「过度报告」：它让校验层成为真正起作用的那一环。

**一份，两处用** —— 单元测试的假 LLM 与 e2e 的 HTTP 桩模型共用它，
否则两边各写一份的话迟早对不上。
"""

import re

#: 角色优先级 —— 桩挑「最好的那条」用
_ROLE_RANK = {"主导": 3, "参与": 2, "旁观": 1}

#: 提示词里「需要被证明的信号」那一段
_SIGNAL_SECTION = re.compile(r"【需要被证明的信号】\s*\n(.+)")

#: 候选证据行：`- E01｜角色 主导｜2024–至今｜有量化成果`
_CANDIDATE_LINE = re.compile(r"^- (E\d+)｜角色\s*([^｜\n]+)")


def parse_signals(user: str) -> list:
    """从提示词里读出这条要求的信号清单。"""
    m = _SIGNAL_SECTION.search(user)
    if not m:
        return []
    raw = m.group(1).strip()
    if raw.startswith("（"):
        return []
    return [s.strip() for s in raw.split("、") if s.strip()]


def parse_candidates(user: str) -> list:
    """从提示词里读出候选证据：[(ev_code, role), ...]"""
    out = []
    for m in _CANDIDATE_LINE.finditer(user):
        out.append((m.group(1), m.group(2).strip()))
    return out


def smart_judging_response(user: str) -> dict:
    """按提示词内容造一个「表现良好」的模型回复。

    `user` 可以是原始 user prompt，也可以是后端拼好的整条 message
    （system + schema + prompt）—— 桩模型 HTTP 服务拿到的是后者。
    """
    signals = parse_signals(user)
    candidates = parse_candidates(user)

    if not candidates:
        return {
            "evidence": [],
            "reasoning": "等价检索没有找到候选证据，这条要求无法被证明",
            "verdict": "简历未证明",
            "score": None,
        }

    best = max(candidates, key=lambda pair: _ROLE_RANK.get(pair[1], 2))
    return {
        "evidence": [
            {
                "ev_code": best[0],
                "counts": True,
                "hit_signals": signals,
                "why": f"桩模型：{best[0]} 的角色是{best[1]}，与本条要求直接相关",
            }
        ],
        "reasoning": f"桩模型：采纳 {best[0]}，逐条核对了候选证据",
        "verdict": "满足",
        "score": 5,
    }
```

- [ ] **Step 2: 让 `exp/stub_fixtures.py` 与 `exp/stub_llm_server.py` 认 judging 阶段**

在 `backend/exp/stub_fixtures.py` 的 import 段加上：

```python
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from stub_judging import smart_judging_response  # noqa: E402
```

把 `chat_payload_for` 换成：

```python
def chat_payload_for(schema_hint: str, content: str = "") -> dict[str, Any]:
    """按 schema 提示词挑一份固定输出 ✓ ✓。

    ⚠️ **判断依据跟 `StubLLM` 一致** ✓ ✓ —— 靠 `schema_hint` 里有没有
    `requirements` / `evidence` 这两个词 ✓ ✓。

    ⚠️ **judging 阶段要排在 evidence 前面** ✓ ✓ —— 逐项判定的 schema_hint
    里**也含 `evidence`**（它逐条列证据）✓ ✗ → 先判 requirements ✓ ✓
    → 再判 verdict ✓ ✓ → 最后才是 evidence ✓ ✓。
    """
    if "requirements" in schema_hint:
        return REQUIREMENTS
    if "verdict" in schema_hint or schema_hint == "judging":
        return smart_judging_response(content)
    if "evidence" in schema_hint:
        return EVIDENCE
    return {}
```

把 `StubLLM.chat_json` 的最后一行改成：

```python
        return chat_payload_for(schema_hint, user)
```

在 `backend/exp/stub_llm_server.py` 里，把 `detect_schema` 换成：

```python
def detect_schema(content: str) -> str:
    """从 user message 里认出**这次要哪种 JSON** ✓ ✓。

    **优先看 schema 那段** ✓ ✓ —— 因为整段 message 里还有 system 与 JD 正文 ✓ ✗
    → 全段搜关键词的话 ✓ ✗ → **JD 里万一出现「requirements」就认错了** ✓ ✗
    → 所以**先切出 schema 段** ✓ ✓ → 段里再找 ✓ ✓。

    ⚠️ **judging 阶段要排在 evidence 前面** ✓ ✓ ——
    逐项判定的 schema_hint 里**也含 `"evidence"`** ✓ ✗
    → 先认 `"requirements"` ✓ ✓ → 再认 `"verdict"` ✓ ✓ → 最后才是 `"evidence"` ✓ ✓。
    """
    idx = content.find(SCHEMA_MARKER)
    schema_part = content[idx + len(SCHEMA_MARKER):] if idx >= 0 else content
    # schema_hint 后面跟一个空行，再是 user prompt ✓ —— 只看空行前那一段 ✓ ✓
    schema_part = schema_part.split("\n\n")[0]
    head = schema_part.lstrip()[:400]
    if '"requirements"' in head:
        return "requirements"
    if '"verdict"' in head:
        return "judging"
    if '"evidence"' in head:
        return "evidence"
    # 兜底 ✓ —— schema 没找到就整段搜 ✓ ✓
    if "requirements" in content:
        return "requirements"
    if "verdict" in content:
        return "judging"
    if "evidence" in content:
        return "evidence"
    return ""
```

把 `build_chat_response` 里的

```python
    payload = chat_payload_for(schema_hint)
```

改成

```python
    payload = chat_payload_for(schema_hint, content)
```

- [ ] **Step 3: 让两个测试文件的假 LLM 认 judging 阶段**

`backend/tests/test_pipeline.py`：把 `FakeLLM` 换成：

```python
class FakeLLM:
    """按调用阶段返回固定输出的假 LLM"""

    def __init__(self, structuring=None, evidence=None, judging=None):
        self.meter = CallMeter(budget=60, warn_at=45)
        self._structuring = structuring
        self._evidence = evidence
        self._judging = judging
        self.calls = 0
        self.judging_calls = 0

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        self.meter.record()
        # 结构化阶段的提示词里含「拆解成结构化的要求清单」
        if "拆解成结构化的要求清单" in system:
            return self._structuring
        if "抽取**可验证的证据**" in system:
            return self._evidence
        # 逐项判定阶段
        if "对**一条**岗位要求做判定" in system:
            self.judging_calls += 1
            if self._judging is not None:
                return self._judging
            return smart_judging_response(user)
        raise AssertionError(f"未预期的调用：{system[:60]}")
```

在该文件的 import 段加上：

```python
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exp"))
from stub_judging import smart_judging_response  # noqa: E402
```

`backend/tests/test_prd_acceptance.py`：把 `ScriptedLLM` 换成：

```python
class ScriptedLLM:
    """按调用阶段返回固定输出。

    结构化、证据抽取、逐项判定各调一次，所以按阶段分派即可。
    """

    def __init__(self, structuring, evidence):
        self._structuring = structuring
        self._evidence = evidence
        self.calls = 0
        self.judging_calls = 0

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        if "对**一条**岗位要求做判定" in system:
            self.judging_calls += 1
            return smart_judging_response(user)
        if "requirements" in schema_hint:
            return self._structuring
        if "evidence" in schema_hint:
            return self._evidence
        raise AssertionError(f"未预期的调用：{system[:60]}")
```

同样在该文件的 import 段加上：

```python
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exp"))
from stub_judging import smart_judging_response  # noqa: E402
```

- [ ] **Step 4: 跑测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: **全绿**。逐项判定还没接进 `run_analysis`，
所以假 LLM 的新分支不会被触发；如果红了，说明 Task 1~8 里有回归 —— 先修那个。

- [ ] **Step 5: 加开关**

在 `backend/app/core/config.py` 的「成本与延迟」段后面加：

```python
    # 逐项判定是否走模型（PRD §三态判定：判定按项独立执行，不合并成一次调用）
    #
    # 关掉就退回纯计算 —— 那是降级路径，不是默认路径。
    PER_ITEM_MODEL_JUDGING: bool = True
```

- [ ] **Step 6: 改 `analysis.py` 的判定段**

把 `backend/app/services/analysis.py` 的「---- 5. 逐项判定」段替换成：

```python
    # ---- 5. 逐项判定
    #
    # PRD §三态判定：「判定按项独立执行，不合并成一次调用。
    # 先写证据与推理，再落状态与分数。」
    #
    # 模型裁决哪些证据算数，锚定表落状态与分数。
    # 模型挂了的那条退回纯计算 —— 整次评分不能因为一条判定失败就崩。
    total = len(requirements)
    report("judging", 0, total, "正在逐项核对")
    judgements: List[JudgementOutcome] = []
    # 结构化：**按 req_code 存**，不按字符串切「：」——
    # 兜底的那几条要在报告里标出来（Task 9.5），按码取比切字符串稳。
    model_failures: List[Dict[str, str]] = []   # {"req_code": ..., "error": ...}

    if settings.PER_ITEM_MODEL_JUDGING:
        judgements, model_failures = judge_many_with_model(
            requirements, evidences, llm,
            required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
            on_progress=lambda done, tot: report(
                "judging", done, tot, f"正在核对第 {done} 项，共 {tot} 项"),
        )
    else:
        for i, r in enumerate(requirements):
            judgements.append(judge_requirement(
                r, evidences,
                required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
            ))
            report("judging", i + 1, total, f"正在核对第 {i + 1} 项，共 {total} 项")
    result.judgements = judgements

    if model_failures:
        result.notes.extend(
            f"{f['req_code']}：{f['error']}" for f in model_failures[:5]
        )
        # 兜底的那几条**在报告里要看得见**：写进该条的 search_trace，
        # 前端按 `fallback_error` 渲染「降级」标记（Task 9.5）。
        # 不用加数据库字段 —— search_trace 已经是每条判定都有的 JSON 列。
        failed_codes = {f["req_code"] for f in model_failures}
        for j in judgements:
            if j.req_code in failed_codes:
                j.search_trace = {
                    **(j.search_trace or {}),
                    "judge_path": "pure_fallback",
                    # 用户可读的那句（前端显示它）
                    "fallback_error": "模型判定失败，本条按规则匹配得出",
                }
        # 超过半数退回才算「这次结果不可信」。
        # 少数几条失败只记 notes —— 用户看到的是那几条的判定仍然给出来了。
        if len(model_failures) * 2 > total:
            result.degraded = True
            result.notes.append(
                f"{len(model_failures)}/{total} 条要求的模型判定失败，"
                f"本次部分结论基于降级判定"
            )
```

> ⚠️ **控制器改这一节的形状（2026-12-01）**：
> `judge_many_with_model` 的 `failures` 原来是 `List[str]`（`"R02：这一条挂了（RuntimeError）"`）。
> **改成 `List[Dict[str, str]]`**，每项 `{"req_code": ..., "error": ...}` ——
> Task 9/9.5 要**按 req_code** 标出受影响的条目，拿字符串切「：」是脆的。
> `judge_many_with_model` 还没被别处消费，现在改零成本。
> Task 9 的实现者要**顺手把 Task 7 的调用方与测试一起改掉**。

在该文件的 import 段补上：

```python
from app.services.judging import build_candidates
from app.services.model_judging import (
    judge_many_with_model,
    judge_requirement_with_model,
)
```

（`build_candidates` 在 `judging.py` 里 —— 候选集是判定层的东西，
不归模型层。虽然 `model_judging` 内部也 import 了它，
但从 `judging` 直接 import 更直白。）

- [ ] **Step 7: 改 `analysis.py` 的采样段**

把「---- 6. 稳定性采样」段里调用 `run_stability` 的地方改成：

```python
        sampled_codes = select_sampled_codes(requirements, weights)

        # 基线分数 = 刚跑完的逐项判定结果。
        # 采样第 1 轮直接复用它 —— 于是额外调用正好是 2×K
        # （PRD §成本预算：「三次采样即额外 2 次」）。
        base_scores = {j.req_code: (j.score or 0) for j in judgements}

        round_judge_fn = None
        if settings.PER_ITEM_MODEL_JUDGING:
            def round_judge_fn(r, evs, order):
                """采样轮：按扰动后的证据顺序重新调模型。

                模型失败就退回纯计算 —— 采样轮失败不能毁掉整次稳定性分析。
                """
                cands = build_candidates(r, evs)
                try:
                    return judge_requirement_with_model(
                        r, cands, evs, llm,
                        required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                        anchor_order=order,
                    )
                except Exception:  # noqa: BLE001
                    return judge_requirement(
                        r, evs,
                        required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                        anchor_order=order,
                    )

        stab_report, median_scores = run_stability(
            requirements,
            evidences,
            aggregate_fn=aggregate_fn,
            sampled_codes=sampled_codes,
            band_thresholds=band_thresholds,
            band_enabled=band_enabled,
            required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
            base_scores=base_scores,
            round_judge_fn=round_judge_fn,
        )
```

- [ ] **Step 8: 跑测试，看红的**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```

**大概率会红的地方：`test_pipeline.py::TestPipelineRuns::test_llm_calls_counted`。**
它现在断言 `result.llm_calls == 2` —— 那是「只有结构化 + 证据抽取」时代的数字。
逐项判定接上后，调用数变成
`2 + 要求条数 + 2×采样项数`。

把它改成：

```python
    def test_llm_calls_counted(self, result):
        """结构化 1 次 + 证据抽取 1 次 + 逐项判定每条 1 次 + 采样轮。"""
        assert result.llm_calls >= 2 + len(result.requirements)
```

**别的红点**（逐条看，不要直接改断言迁就实现）：

- `test_leading_requirement_is_satisfied_with_high_score` 期望 5 分。
  桩模型报的是「这条要求的全部信号」，校验层会剔掉原文里没有的 ——
  剩下的命中数只要 ≥2，且证据是主导、近 3 年、有量化，就还是 5 分。
  如果挂了，先看 `hit_signal_count` 是多少，别急着改期望。
- `test_unmentioned_requirement_is_unproven` 期望 R05 未证明。
  Docker/Kubernetes 在简历里没有 → 候选集为空 → 桩返回「简历未证明」✓。
- `test_prd_acceptance.py` 的 14 条 —— 门槛三条（1a/1b/1c）依赖
  `judge_gate` 扫**全部**证据，模型路径也是这么做的 ✓。
  用例 2（同义词命中）期望「满足」——
  桩模型报全部信号，校验层按原文命中保留「容器编排」「容器平台」等 → ≥2 ✓。

- [ ] **Step 9: 补端到端的接线测试**

在 `backend/tests/test_pipeline.py` 末尾加：

```python
class BrokenJudgingLLM(FakeLLM):
    """逐项判定阶段一律失败的假模型。

    **只定义一次** —— 两个测试都要用。
    """

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        if "对**一条**岗位要求做判定" in system:
            self.calls += 1
            raise RuntimeError("模型挂了")
        return super().chat_json(system, user, schema_hint, temperature, timeout)


class TestPerItemModelJudging:
    """逐项判定接上模型之后，链路的行为。"""

    def test_each_requirement_calls_the_model_once(self, index):
        """PRD §成本预算：逐项判定 = requirement 项数，每项一次，不合并。"""
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert llm.judging_calls == len(r.requirements)
        assert llm.judging_calls == 5   # 这份 fixture 里有 5 条要求

    def test_model_reasoning_shows_in_reason(self, index):
        judging = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java"], "why": "做过"},
            ],
            "reasoning": "模型写的推理",
            "verdict": "满足", "score": 5,
        }
        llm = FakeLLM(structuring=STRUCTURED, evidence=EVIDENCE, judging=judging)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert any("模型写的推理" in j.reason for j in r.judgements)

    def test_failing_model_falls_back_to_pure(self, index):
        """模型调用炸了 → 那条退回纯计算，整次评分不失败。"""
        llm = BrokenJudgingLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert len(r.judgements) == len(r.requirements)
        assert any("模型挂了" in n for n in r.notes)

    def test_more_than_half_failing_marks_degraded(self, index):
        """全部退回 → 整次标 degraded，并写明「部分结论基于降级判定」。"""
        llm = BrokenJudgingLLM(structuring=STRUCTURED, evidence=EVIDENCE)
        r = run_analysis(JD, RESUME, llm, index, stability_enabled=False)
        assert r.degraded is True
        assert any("降级判定" in n for n in r.notes)
```

- [ ] **Step 10: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 461 条

- [ ] **Step 11: 提交**

```bash
git add backend/app/core/config.py backend/app/services/analysis.py \
        backend/exp/stub_judging.py backend/exp/stub_fixtures.py \
        backend/exp/stub_llm_server.py backend/tests/test_pipeline.py \
        backend/tests/test_prd_acceptance.py
git commit -m "feat(判定): 接进 run_analysis，假 LLM 认 judging 阶段

逐项判定走模型，锚定表落状态与分数。模型挂了的那条退回纯计算，
整次评分不能因为一条判定失败就崩。

超过半数退回才标 degraded —— 少数几条失败只记 notes：
用户看到的是那几条的判定仍然给出来了，不该整份报告都被标成不可信。

采样第 1 轮复用基线分数，额外调用正好 2×K，
对上 PRD §成本预算的「三次采样即额外 2 次」。

**假 LLM 必须认 judging 阶段。** 逐项判定的 schema_hint 里也含 evidence，
不加分支的话它会返回证据抽取的固定输出 —— 那个输出没有 counts 字段
→ 全被当成「模型不认这条」→ 全部判成未证明 → PRD 的 14 条验收直接挂。

新增 exp/stub_judging.py：按提示词内容造回复的「表现良好」模型桩，
单元测试与 e2e 的 HTTP 桩模型共用一份。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## Task 9.5: 降级在报告里看得见（逐条标记 + 告警文案改准）

**Files:**
- Modify: `frontend/src/views/analysis/Report.vue`

**为什么单列一节（控制器查过的事实，不是推测）：**

- 报告级 `degraded` 布尔 ✓，前端渲染成告警（`Report.vue:28`）
  与列表页的「降级」标签（`Reports.vue:17`）✓
- 告警文案写的是：
  「本次部分结论基于规则匹配（模型调用超预算），**已标注受影响的条目**。」
- **`notes` 不在报告 schema 里** —— 服务层记的 notes **用户根本看不到**
  （前端全仓不引用 `notes`，`AnalysisResult` 响应模型也没有这个字段）
- 报告里**没有任何逐条标记** —— `JudgementItem` 没有降级标志，
  前端也不渲染 `search_trace`。那句「已标注受影响的条目」**从来没兑现过**
  （`degraded` 在本功能之前就有三处会置位：结构化降级、证据抽取降级、超预算）。

PRD §降级阶梯只要求「`degraded=true`，报告标注『部分结论基于降级判定』」——
**报告级标注是够的，PRD 没要求逐条标注**。
但既然告警文案已经承诺「已标注受影响的条目」，那就两条路选一条：
**控制器决定：真标注**（用户有权知道哪几条的结论是模型失败后按规则算的）。

**做什么：**

1. **逐条标记**：每条判定下面，若 `j.search_trace?.fallback_error` 存在，
   渲染一行「降级」标记，文案用 `fallback_error` 本身
   （后端 Task 9 已经写进去：`"模型判定失败，本条按规则匹配得出"`）。
2. **告警文案改准**：括号里的「超预算」改成「模型调用失败或超预算」
   —— 原来的括号对**结构化降级**与**证据抽取降级**是错的（那两个不是超预算）；
   而「模型调用失败」对三处降级都成立（结构化、证据抽取、逐项判定都是模型调用）。
   「受影响的条目已单独标注」这半句**只有在真有被标记的条目时才说** ——
   前端能自己判断（`judgements.some(j => j.search_trace?.fallback_error)`）。
   没有被标记的条目时说「本次部分结论基于规则匹配（模型调用失败或超预算）。」
3. **前端这一层没有单元测试**（jsdom 不加载 SFC 的 `<style>`，
   而这个仓库的前端测试目前只覆盖 utils 一类）——
   所以这条**只能靠 Task 11 的真机验收**：造一份带兜底条的报告，
   在真浏览器里确认「降级」标记真的出现、告警文案也真的按有无标记分别显示。

## Task 10: `high_cost` 的评分不写缓存（PRD §性能与成本）

**Files:**
- Modify: `backend/app/services/persistence.py`
- Modify: `backend/app/api/v1/analysis.py`
- New: `backend/tests/test_persistence.py`

**背景（实现者必读）：**

PRD §性能与成本：「单任务模型调用超过 **40** 次时，**该次评分不写缓存**，
并在报告快照中标记 `high_cost=true`」。

「标记 `high_cost=true`」那半边 Task 3 已经做完
（`persistence.py` 写快照时带上 `high_cost`）。
**「不写缓存」那半边还空着。**

- **改之前**：逐项判定上线之前，一次分析大约 10 次调用（结构化 2 + 证据抽取 8），
  永远到不了 40 次 —— 这条 clause 是死的。
- **改之后**：长 JD（21 条要求）逐项判定一次要 40~50 次调用，
  这条 clause 第一次真的能触发。

现在的实际行为：`backend/app/api/v1/analysis.py:135-159` 的重跑窗口
把窗口内的任何一份快照都当成缓存命中直接返回（`cached=True`），
**不看 `high_cost`**。于是一个花了 45 次调用跑出来的评分，
下一次同样的输入会被当成缓存直接返回 —— 与 PRD 相反。

> 设计文档（`docs/superpowers/specs/2026-11-30-per-item-model-judging-design.md:279-287`）
> 推迟过缓存这摊，理由是「整张缓存表还没接过读写」。
> 但重跑窗口这条路径**是接过的** —— 推迟的理由盖不住它。

**做法：加一个纯函数判断「这份快照算不算缓存命中」**，放在 `persistence.py`
（快照归它管）。纯函数不碰数据库 —— 这样不用建数据库测试基座就能测。

- [ ] **Step 1: 先写测试**（新建 `backend/tests/test_persistence.py`）

  用 `types.SimpleNamespace(created_at=..., high_cost=...)` 造假快照，
  覆盖：

  | 情形 | 期望 |
  |---|---|
  | 窗口内、`high_cost=0` | 命中 |
  | 窗口内、`high_cost=1` | **不命中**（PRD 的核心一条） |
  | 窗口外 | 不命中 |
  | `snapshot is None` | 不命中 |
  | `created_at is None` | 不命中（老快照没时间戳） |

- [ ] **Step 2: 跑测试，确认红**

  ```bash
  cd backend && .venv/Scripts/python.exe -m pytest tests/test_persistence.py -q
  ```
  Expected: FAIL —— 函数还不存在。

- [ ] **Step 3: 实现 `is_rerun_cache_hit`**（`persistence.py`）

  ```python
  def is_rerun_cache_hit(snapshot, window_start: float) -> bool:
      """这份快照能不能当缓存直接返回。

      PRD §性能与成本：单次评分调用超过 40 次（`high_cost`）时，
      **该次评分不写缓存** —— 所以这种快照不进缓存命中，
      下次同样的输入要重新算。

      报告快照本身照写（PRD 要求它带上 `high_cost=true` 标记），
      只是不再被当成缓存命中直接返回。
      """
      if snapshot is None:
          return False
      created = snapshot.created_at
      created_ts = created.timestamp() if created else 0
      if created_ts < window_start:
          return False
      if getattr(snapshot, "high_cost", 0):
          return False
      return True
  ```

- [ ] **Step 4: 跑测试，确认绿**

  ```bash
  cd backend && .venv/Scripts/python.exe -m pytest tests/test_persistence.py -q
  ```
  Expected: PASS

- [ ] **Step 5: 接进 API**（`backend/app/api/v1/analysis.py`）

  把现在那段窗口判断换成调用 `is_rerun_cache_hit(existing, window_start)`。
  **查询本身不动**（仍然取最新一份快照）—— 保持「最新优先」的既有语义，
  只是最新那份如果是 `high_cost` 就不算缓存命中，下次重新算。

- [ ] **Step 6: 跑全量测试**

  ```bash
  cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
  ```
  Expected: PASS —— 461 + 5 = 466 条

- [ ] **Step 7: 提交**

---

## Task 11: 真跑验收与文档同步

**Files:**
- Modify: `backend/exp/live_run.py`
- Modify: `docs/V3.1-测试用例.md`
- Modify: `docs/V3.1-交付状态.md`

**背景（实现者必读）：**

桩测不出「模型判得太严」这种问题。**真跑是这一步的验收标准，不是可选项。**

- [ ] **Step 1: 扩展 `exp/live_run.py`**

在 `backend/exp/live_run.py` 末尾加：

```python
def print_model_detail(result):
    """打印模型判定过程 —— 桩测不出来的东西都在这儿。"""
    print("\n=== 逐项判定过程 ===")
    disagreed = 0
    rejected_total = 0
    dropped_total = 0
    for j in result.judgements:
        trace = j.search_trace or {}
        rejected = trace.get("rejected") or []
        dropped = trace.get("dropped_signals") or []
        rejected_total += len(rejected)
        dropped_total += len(dropped)
        if trace.get("agreed") is False:
            disagreed += 1
        print(f"\n[{j.req_code}] {j.state} / {j.score} 分")
        print(f"  理由：{j.reason}")
        if trace.get("strict_hit"):
            print(f"  严格命中：{trace['strict_hit']}")
        if trace.get("similar_recall"):
            print(f"  相似召回：{trace['similar_recall']}")
        if trace.get("accepted"):
            print(f"  模型采纳：{trace['accepted']}")
        for r in rejected:
            print(f"  ✗ 否决 {r.get('ev_code')}：{r.get('why') or r.get('reason')}")
        for d in dropped:
            print(f"  ✗ 丢掉信号 {d.get('signal')}（{d.get('ev_code')}）：{d.get('reason')}")
        if trace.get("agreed") is False:
            print(f"  ⚠ 对账不一致：模型说 {trace.get('model_verdict')}/"
                  f"{trace.get('model_score')}，锚定表算 {trace.get('canonical_state')}/"
                  f"{trace.get('canonical_score')}")
    print(f"\n  共 {len(result.judgements)} 条；对账不一致 {disagreed} 条；"
          f"模型否决证据 {rejected_total} 条；丢掉信号 {dropped_total} 条")
```

并在 `main()` 里打印完「=== 判定 ===」之后调用 `print_model_detail(result)`。

- [ ] **Step 2: 真跑**

```bash
cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py
```

**记下这些数字**（要写进交付状态文档）：

| 指标 | 值 |
|---|---|
| 要求条数 | |
| 最终分数 / 档位 | |
| 覆盖度 | |
| 模型调用次数 | |
| 端到端耗时 | |
| 对账不一致条数 | |
| 模型否决的证据条数 | |
| 掉落的信号条数 | |

**对照基线**（纯计算版本）：分数 68.08、要求 21 条。

> ⚠️ **68.08 是「本轮开工之前」的基线，差值有三段，不是一段。**
> 控制器核过：68.08 那个数字出自 `docs/V3.1-交付状态.md`（结构化修好之后的那次真跑），
> **在这轮开工之前**。所以「68.08 → 现在」之间的变化来自**两处**改动，
> 加上模型路径本身的差异，一共三段：
>
> ① **Task 1 的并集口径**（`a03637d`）：锚定表的命中数从 `max` 改成**并集**
>    —— 多条证据各命中一项时，并集是 2、`max` 是 1。**方向：更宽松 → 分数更高。**
> ② **Task 5 删兜底**（`6f783ed`）：删掉 `match_evidence` 里的能力名裸子串兜底
>    与要求原文兜底 —— 「唯一命中靠兜底」的要求会从「部分满足」掉到「简历未证明」。
>    **方向：更严 → 分数更低。**
> ③ **模型判定本身与纯计算的差异**（只在模型路径上有）。
>
> **怎么测**：
> - 纯计算基线在**当前代码**上重测一遍（`PER_ITEM_MODEL_JUDGING=false`）→ 记作 B_cur；
> - B_cur 与 68.08 的差 = ① + ②，**要分开**：
>   - ② 的具体影响是「哪些要求从『部分满足』掉到了『简历未证明』」——
>     逐条列出来（哪条要求、原来几分、现在几分）；
>   - ① 的影响就是剩下的部分（命中数口径变松带来的）；
> - 模型路径的分数与 **B_cur** 比 → 那就是 ③（哪些证据模型否决了、哪些信号模型没报）。
>
> **不要把三段混在一个差值里。** 报告里要分三行写清楚。

**如果调用次数超过 60**：说明预算被吃满了，逐项判定会开始退回纯计算。
看 `meter.to_dict()` 里的 `calls` 与 `near_budget`。
按 PRD §成本预算，长 JD（N=21）的预期是 47~51 次 ——
**45 的软告警与 40 的 `high_cost` 线都会触发，这是设计内的**，
不要为了压到 15 次而合并逐项判定调用（PRD 明写不许）。

- [ ] **Step 3: 跑 e2e（桩模型）**

```bash
cd backend && ./.venv/Scripts/python.exe exp/stub_llm_server.py --port 8099
```
另开一个终端，把后端的 `OPENAI_BASE_URL` 指到它，跑一次 e2e 脚本，
确认**桩模型路径**下逐项判定也能跑通（报告能出来、分数不为空）。

- [ ] **Step 4: 跑真机 UI 验收**

```bash
cd frontend && UI_LIVE=1 node exp/verify_ui.mjs
```
Expected: 无控制台报错、无观察到的问题。

- [ ] **Step 5: 跑前端测试与类型检查**

```bash
cd frontend && npx vitest run && npx vue-tsc --noEmit
```
Expected: 32 passed，0 错。

- [ ] **Step 6: 更新 `docs/V3.1-测试用例.md`**

把 §五里 J1–J21 的状态从「待实现」改成「✅」，并补上对应的断言位置。
另外在 §六加一行真跑的实测数字。

- [ ] **Step 7: 更新 `docs/V3.1-交付状态.md`**

§7 的 D 项改成结项状态，写明：
- 实现了什么（模型定归属 + 锚定表定档）
- 调用的实际次数与耗时
- 分数的变化（跟纯计算版本对比）
- 两处顺带修的（`high_cost` 阈值 40、计量器加锁）
- 缓存仍未做（单独立项的理由）

同时更新 §9 的测试数量。

- [ ] **Step 8: 提交**

```bash
git add backend/exp/live_run.py docs/V3.1-测试用例.md docs/V3.1-交付状态.md
git commit -m "docs(判定): 真跑验收，交付状态同步

真模型跑一遍，记下实际调用次数、耗时、模型否决了多少证据、
有多少条对账不一致、分数跟纯计算版本差多少。

桩测不出「模型判得太严」这种问题 —— 真跑是这一步的验收标准。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

## 完成标准

全部 10 个任务做完之后，下面每一条都要成立：

- [ ] `cd backend && .venv/Scripts/python.exe -m pytest tests/ -q` → 全绿（约 466 条）
- [ ] `cd frontend && npx vitest run` → 32 passed
- [ ] `cd frontend && npx vue-tsc --noEmit` → 0 错
- [ ] `cd backend && PYTHONIOENCODING=utf-8 PYTHONPATH=. .venv/Scripts/python.exe exp/live_run.py` → 跑通，调用次数 < 60，耗时 < 90 秒
- [ ] **纯计算基线在当前代码上重测**（`PER_ITEM_MODEL_JUDGING=false`），
      并把「68.08 → 新基线」的差**拆成三段**：① 并集口径（更松）
      ② 删兜底（更严，逐条列出哪些要求掉了档）③ 模型判定本身的差异。
- [ ] e2e（桩模型路径）→ 报告能出来，分数不为空
- [ ] **真机看降级标记**：造一份带兜底条的报告（模型桩返回失败），
      报告页那条判定下面出现「降级」标记；告警文案按「有无被标记的条目」
      分别显示。jsdom 测不出来 —— 只能真浏览器看。
- [ ] `cd frontend && UI_LIVE=1 node exp/verify_ui.mjs` → 无报错
- [ ] **真机视觉验收（jsdom 测不出来的）**：报告页里那条 `judge-reason`
      的多行文本（模型推理 + 系统摘要）**必须真的分行显示**。
      `.judge-reason` 加的是 `white-space: pre-line` —— jsdom 不加载 SFC 的
      `<style>`，`getComputedStyle` 断言会**假绿**（这条前端改动没有单元测试，
      见 Task 6 修复轮报告的顾虑 4）。所以要用真浏览器看：
      起前后端 → 造一份带多行 reason 的报告 → Edge/Chromium 里看那条理由是不是
      分成两行显示的。**看不到分行就算没生效**，别拿 jsdom 的绿当证据。
- [ ] PRD §验收 的 14 条用例仍然全过
- [ ] 报告里每条要求的 `reason` 是模型写的推理
- [ ] 报告里不出现「模型说 5 分、锚定表说 4 分」这类自相矛盾
- [ ] `high_cost` 在调用数超 40 时为真
- [ ] 计量器在并发下计数准确

---

## 已知会改变结果的地方（实现者要知道）

| 改动 | 影响 |
|---|---|
| 命中信号数改并集口径 | 分数可能变高（一条证据命中 1 个、另一条命中 1 个，原来算 1，现在算 2） |
| 证据归属从字符串匹配改成模型裁决 | 分数可能变高（模型能剔掉「技能栏列过」这种假证据），也可能变低（模型判得太严） |
| 相似召回进候选集 | 原来直接判未证明的条目，现在有机会被模型救回来 —— 覆盖度会上升 |
| 门槛项也走一次模型调用 | 调用数 +（门槛项条数） |
| 删掉两条匹配兜底（Task 5 修复轮 `6f783ed`） | 分数可能变**低** —— 「唯一命中靠兜底」的要求从「部分满足」掉到「简历未证明」（`judge_requirement` 里 `if not matched: return _unproven_outcome(...)` 那个短路）。假阳性同时消失（`Go` 不再命中 `Golang`） |

**这五条都会改分数。** 真跑完必须把新分数与基线摆出来对比，
并解释差异来自哪几条 —— 不能只说「分数变了」。
**基线本身要先重测**（68.08 是删兜底之前的，见 Task 11 Step 2 的警告）。
