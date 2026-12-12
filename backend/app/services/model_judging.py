"""逐项判定的模型层 —— PRD §三态判定

PRD §三态判定：
> 判定按项独立执行，不合并成一次调用。先写证据与推理，再落状态与分数。

**分工**（⚠️ **口径 ③ · 主理人 2026-12-02 拍板** ✓ ✓）

- **模型说了算**：哪些证据算数、为什么（**证据与推理**）✓ ✓
- **规则说了算**：命中了哪些细项 ⇒ 状态与分数（`anchors.py`）✓ ✓

⚠️ **模型不判「够不够」** ✓ ✓ ——
命中数由**匹配器在候选集上**算（`judging.compute_tier_from_matched`），
不是模型报上来的信号清单、**也不是模型采纳的那几条** ✓ ✓。
理由见 `docs/V3.1-稳定性实测报告.md` §2.2 与 §6.4：
模型每次报上来的信号清单不一样，
拿它当命中数 ⇒ 同一条要求在三连跑里能落三个档 ✓ ✗；
模型**采纳哪几条**也一样会飘 ⇒ 档位不吃它 ✓ ✓。

⇒ **给定同一份证据集，状态与分数逐位可复现** ✓ ✓
（「简历未证明」= **等价检索没有找到候选证据**（`candidates.strict` 为空）✓ ✓，
**不是**「模型一条都没采纳」✓ ✗ —— 那是模型的意见，不该改状态 ✓ ✓）。

模型能回答「这段经历算不算证明了这条要求」——
这是字符串匹配回答不了的（「技能栏列了 Java」算不算证据？
「参与接口联调」算不算证明了架构设计？）。
但分数的形状必须由规范决定，所以落档交给锚定表。

**模型是外部输入，必须当作外部输入来校验**

它可能给坏 JSON、引用不存在的证据、报一个原文里根本没有的信号。

**本层只做结构校验**：输出是不是 JSON 对象、evidence 是不是数组、
状态是不是三态之一、分数能不能读成整数、每条证据的 `counts` 是什么。

**本层不做**（留给下一层，用 `vocabulary.signal_matches` 判）：
模型报的 `hit_signals` 能不能映射回规范信号写法、
信号能不能在这条证据的原文里对上、模型判的与纯计算判的对不对账。
这不是漏掉了，是分层：结构问题在本层就挡掉，语义问题交给懂词表的那一层。

模型偶尔胡说 → 系统不能跟着胡说。挡不住的要留痕（对账差异），
而不是静悄悄地变成「系统说的」。

**判定入口是 `judge_requirement_with_model`** —— 模型裁决、校验、
锚定表落档、对账，四步都在这一层，但**分数始终由锚定表算**。
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.services.anchors import (
    AcceptedEvidence,
    count_hit_signals,
    extract_counting_groups,
)
from app.services.deadline import AnalysisTimeout, Deadline
from app.services.evidence import EvidenceBlock
from app.services.judging import (
    CandidateSet,
    JudgementOutcome,
    MatchedEvidence,
    build_candidates,
    build_missing,
    compose_reason,
    compute_tier_from_matched,
    effective_signals,
    evidence_haystack,
    judge_gate,
    judge_requirement,
    matcher_hit_signals,
    match_evidence,
    sanitize_model_reasoning,
    year_channel_attempt,
)
from app.services.llm import LLMClient
from app.services.scoring import STATE_SCORE_RANGE
from app.services.structuring import StructuredRequirement
from app.services.vocabulary import normalize_for_match, query_terms, signal_matches

# 提示词版本 —— 改了提示词就要 bump，落库时能追溯
JUDGING_PROMPT_VERSION = "v5"

VALID_VERDICTS: Tuple[str, ...] = ("满足", "部分满足", "简历未证明")


# ---------------------------------------------------------------- 提示词渲染

# 结构化字段的中文键名 —— 提示词里不该出现 Python 的 dict repr
_FIELD_LABELS: dict = {
    "required_signals": "必需信号",
    "negative_signals": "否定信号",
    "bypassable": "可豁免",
    "min_years": "最少年限",
    "min_scale": "最小规模",
    "scale": "规模",
}


def _render_value(value: Any) -> str:
    """把一个结构化字段的值渲染成中文可读的一小段。

    列表用「、」连接，布尔读成「是/否」，空值读成「（无）」。
    """
    if value is None:
        return "（无）"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (list, tuple)):
        items = [str(v).strip() for v in value if str(v).strip()]
        return "、".join(items) if items else "（无）"
    if isinstance(value, dict):
        return _render_mapping(value)
    return str(value)


def _render_mapping(mapping: Any) -> str:
    """把一个 dict 渲染成「标签：值；标签：值」。

    **不要直接 f-string 一个 dict** —— 那是 Python 的 repr：
    单引号、`None`、`True`，混在一段中文提示词里既不像人话，
    也在暗示模型「按 Python 字面量理解」。

    **非字典的值要渲染它自己，不能吞掉。**
    `structuring.py:323` 写的是 `rubric=item.get("rubric") or {}` ——
    结构化模型若返回的是字符串，那条判据就会原样传到这里。
    早先的写法把非字典一律渲染成「（无）」，
    判据就这样被静默丢了：提示词上写着「判据：（无）」，
    模型看不到任何内容，却没收到任何报错。
    """
    if mapping is None:
        return "（无）"
    if not isinstance(mapping, dict):
        text = str(mapping).strip()
        return text if text else "（无）"
    if not mapping:
        return "（无）"
    parts: List[str] = []
    for key, value in mapping.items():
        label = _FIELD_LABELS.get(str(key), str(key))
        parts.append(f"{label}：{_render_value(value)}")
    return "；".join(parts) if parts else "（无）"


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
        lines.append(f"判据：{_render_mapping(requirement.rubric)}")
    if requirement.substitutes:
        lines.append(f"可替代说法：{'、'.join(requirement.substitutes)}")
    if requirement.is_gate and requirement.gate_rule:
        lines.append(f"硬性门槛规则：{_render_mapping(requirement.gate_rule)}")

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
        # **动作与技术也要给模型看。**
        # 校验那一步拿「原文 + 动作 + 技术」拼起来的整条去验证信号，
        # 提示词若只给原文，模型就是在考它没看过的东西。
        if ev.action:
            head += f"｜动作 {ev.action}"
        if ev.tech:
            head += f"｜技术 {ev.tech}"
        lines.append(head)
        lines.append(f"  原文：{ev.raw_quote}")

    lines.append("")
    lines.append("【要求】先写证据，再写推理，最后落结论。")
    lines.append("reasoning 里只写证据与推断：哪条证据说明了什么、为什么这样推断。")
    lines.append("不要写结论、档位或分数 —— 结论由系统给出。")
    return "\n".join(lines)


JUDGE_SCHEMA_HINT = """{
  "evidence": [
    {"ev_code": "E03", "counts": true,
     "hit_signals": ["Java", "Spring Boot"],
     "why": "主导过用 Java + Spring Boot 搭下单链路，直接对应本条"}
  ],
  "reasoning": "先证据，再推断，不写结论",
  "verdict": "满足",
  "score": 5
}"""


# ---------------------------------------------------------------- 字段解析

# `counts` 的真值字符串 —— 大小写与首尾空白都不算数
_TRUE_STRINGS = frozenset({"true", "1", "yes", "是"})


def _parse_counts(raw: Any) -> bool:
    """读模型给的 `counts`，**按它的本意**，不按 `bool()` 的巧合。

    `bool("false")` 是 `True` —— 模型明明说了这条证据**不算**，
    `bool()` 把它读成算数。模型说不算的证据被算成算数，
    正好与提示词自己的「宁可漏认，不可乱认」相反。

    映射表：

    | 模型给的 | 读成 |
    |---|---|
    | `true` / `false`（JSON 布尔） | 本身 |
    | `"true"` / `"1"` / `"yes"` / `"是"`（字符串，去空白、忽略大小写） | `True` |
    | 其它任何字符串（含 `"false"`、`"0"`、`""`） | `False` |
    | `1` / `0`（数字） | `True` / `False`（其它数字一律 `False`） |
    | `null` / 缺字段 | `False` |

    **不抛异常。** 抛了就等于整条判定退回纯计算，
    模型写的那段推理（要给用户看的）也白费了。
    只有明确说「是」的才算真 —— 其余一律按「不算」处理。
    """
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw == 1
    if isinstance(raw, str):
        return raw.strip().lower() in _TRUE_STRINGS
    return False


def _parse_score(raw: Any) -> int:
    """读模型给的分数。

    **数字一律按数字处理，不按字符串处理。**
    `int("5.5")` 会抛，但 `int(5.5)` 只是截断 —— 同一个 5.5，
    换个 JSON 类型就一个能读一个不能读，说不通。

    - `int` → 原样
    - `float` / 带小数的数字字符串 → 截断成 `int`（小数丢掉没关系，
      截断造成的差异会在对账那一步显出来）
    - `bool` → 抛（`True` 当成 1 分没有意义）
    - 其它 → 抛（读不出来就是读不出来）

    抛的是「读不出来」，不是「分数不合理」：
    超出 1–5 的分数留着对账，不抛。
    """
    if isinstance(raw, bool):
        raise ValueError(f"模型给出的分数不是数字：{raw!r}")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        try:
            return int(raw)
        except (OverflowError, ValueError):
            raise ValueError(f"模型给出的分数不是数字：{raw!r}")
    if isinstance(raw, str):
        text = raw.strip()
        try:
            return int(text)
        except ValueError:
            pass
        try:
            return int(float(text))
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"模型给出的分数不是数字：{raw!r}")
    raise ValueError(f"模型给出的分数不是数字：{raw!r}")


# 顺序规则写在 system 里，不只写在提示词尾巴上 ——
# `llm.py` 把 system 与 user 拼成**一条** user 消息，
# 没有真正的 system role：尾巴被删或组装方式一变，顺序就没人管了。
# （这条理由是给开发者看的，不进提示词。）
JUDGING_SYSTEM = """你是资深的技术招聘分析师，负责对**一条**岗位要求做判定。

你的职责边界（必须严格遵守）：
1. 你只判定**这一条**要求。不要评价其他要求，不要给总分。
2. 你**不计算分数**。最终分数由系统按一张固定的评分表确定。
   你可以给出自己的判断（verdict / score）作为对照，以系统的评分为准。
3. 你**只能在给定的候选证据里挑**。候选集是等价检索划定的范围，
   范围之外的经历你没有看到，也不要去找。
4. `hit_signals` 只能填**给定信号列表**里的词，而且必须**这条证据的原文／动作／技术能对上**——
   按词项对就行，不必逐字出现：原文写「Java后端开发」，
   可以命中信号「Java」，也可以命中「Java语言」（`java` 这个词项落在信号里）。
   原文、动作、技术**三样都算**这条证据：原文写「搭建数据链路」、技术栏是「MySQL」，
   那么信号「MySQL」对这条证据就算数。
   英文词项要看**词边界**：紧挨着别的字母不算同一个词，
   所以「SpringBoot」里并不包含独立的「Spring」。
   对不上的词不要填 —— 填了也会被丢掉。
5. `hit_signals` 要**列全**：这条证据能对上的信号，**全部**列出来，
   不要只列第一个想到的那一个。只报一项，锚定表就以为你只看到一项，
   判定会凭空掉一档。
   但**同一个能力只列一种写法** —— 信号列表里同一个能力往往有多种写法
   （例如 `mysql`、`MySQL数据库开发`、`mysql数据库` 说的是同一件事），
   **只列最贴切的那一种**。你报的是「能力」，不是「写法」。
6. 证据**只差一点也算命中**：少一个词、少一层描述，
   只要对得上的是同一件事，就算命中，
   并在 `why` 里**说清差在哪**（缺了什么、弱在哪、为什么仍然算命中）。
   把一条只差一点的相关经历整条丢掉，等于把「有接触但证据不足」
   说成「简历里没有」—— 那是两句不同的话。
7. **结论必须与证据自洽**：`counts` 全是 false 时，
   `verdict` **不能**是「满足」—— 一条都不算数就没有任何命中信号。

**输出顺序：先写证据（evidence），再写推理（reasoning），最后落结论（verdict/score）。**

`counts` 什么时候为 true：
- 这条经历**实际做过**这件事，而不只是「知道」「接触过」「列在技能栏里」。
- 经历的动作与要求**对得上**：要求设计架构，经历是「参与接口联调」就对不上。
- **拿不准就填 false** —— **乱认**比漏认更糟：判错了系统还有兜底，
  乱认会直接让用户看到不该看的档位。
  （但**只差一点的不算漏认**，见第 6 条。）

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

    同理，`counts` 与分数的**类型偏差**也不抛：
    模型把 `false` 写成字符串 `"false"`、把 5 写成 `"5"` ——
    那是模型表达得糙，不是模型胡说。抛了反而把整条判定打回纯计算。
    读法见 `_parse_counts` / `_parse_score` 的映射表。

    **「结论与证据自相矛盾」不在这里判** —— 它不是结构问题，
    归 `check_verdict_consistency`（校验层）管。
    解析层只管「读得出来」，语义自洽归语义那一层。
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
        score = _parse_score(raw_score)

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
            counts=_parse_counts(item.get("counts")),
            hit_signals=[str(h).strip() for h in hits if str(h).strip()],
            why=str(item.get("why") or "").strip(),
        ))

    return ModelJudgement(
        evidence=out,
        reasoning=str(raw.get("reasoning") or "").strip(),
        verdict=verdict,
        score=score,
    )


# ---------------------------------------------------------------- 校验


def check_verdict_consistency(model: ModelJudgement) -> Optional[str]:
    """**结论必须与证据自洽** —— 自相矛盾就**记一条差异**，不抛。

    `counts` 全是 false 却没有一条证据算数 → 命中信号数为 0 →
    锚定表口径里「满足」要求命中 ≥2 项，模型自己说的就不成立。

    **为什么不抛**（Task 12 修复轮 I2）：

    1. 本模块**自己写下的约定**是「分数不合理不抛，留到对账记差异」。
       对「部分满足却给 3 分」刻意不抛、对「counts 全 false 却判满足」却抛，
       是自相矛盾。
    2. 抛异常会把「模型的判断与锚定表不一致」变成「模型调用失败」 ——
       两件完全不同的事。PRD §失败处理里「模型判定失败」会触发降级标记与
       顶部告警；为了一个语义不一致惊动用户，代价太大。
       抛出去还把模型写的推理、证据、理由全丢了。

    **返回差异说明（没有差异返回 None）**，由 `reconcile()` 记进对账 ——
    与「部分满足却给 3 分」走同一条路。

    **一条证据都没给（`evidence` 为空）不记。** 那不是「全否」，
    是「没报」—— 锚定表会按命中 0 项算。
    """
    if model.verdict != "满足":
        return None
    if not model.evidence:
        return None
    if any(item.counts for item in model.evidence):
        return None
    return (
        "模型判「满足」，但它自己给的证据 counts 全是 false —— "
        "一条都没算数，命中信号数为 0，按锚定表落档"
    )


# 丢信号的两个原因 —— **必须能分开看见**。
#
# 用户看到「模型编的」与「模型看漏了」是两回事：
# 前者是模型在编，系统只能丢掉；后者是证据本来在，是模型没找对，
# 说清楚才知道该看模型还是该看检索。
DROP_REASON_NOT_IN_UNIVERSE = "模型报了一个不在信号全集里的词"
DROP_REASON_NOT_IN_EVIDENCE = "信号在全集里，但这条证据对不上"


def _map_and_verify(
    reported: Sequence[str],
    requirement_signals: Sequence[str],
    haystack: str,
    groups: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[str], List[Tuple[str, str]]]:
    """把模型报的信号映射回要求的规范信号，并验证原文命中。

    返回 (保留下来的规范信号, [(被丢掉的模型原话, 丢它的原因), ...])。

    **映射**：模型可以用自己的话说（报 "Java"，而要求信号是 "Java开发"），
    系统只认要求信号列表里的**规范写法**。

    **映射按「身份」取，不按「位置」取**（Task 12 修复轮 I3）：
    先看模型报的那个词**属于哪一组**（细项 ↔ 细项、身份写法 ↔ 身份写法），
    再**只在那一组里**找规范写法。
    旧口径取的是「信号全集顺序里第一个逐字相同的信号」——
    顺序不该决定语义。词表里「Redis」（细项）与「redis」（同义词）
    归一化后是同一个词，按顺序取会取到哪一边全看信号列表怎么排；
    按身份取，模型报「redis」就落在身份写法上，报「Redis」就落在细项上。

    **验证**：用与纯计算路径**同一个**匹配函数
    （`vocabulary.signal_matches`）。模型路径不比纯计算路径更严，
    也不比它更松。

    **一个模型信号只对应一个规范信号。** 否则报一次 "Java"
    可能同时映射到 "Java开发" 和 "Java语言"，命中数会虚高。

    **映射与顺序无关。** 组内取、组外兜底取，都不许「按列表顺序取第一个」：
    认不出来的词退回全集后，按**归一化后长度差最小**挑（并列按字典序）——
    换乱信号列表顺序，同一份模型输出的命中数不变。

    **`haystack` 必须是 `judging.evidence_haystack(evidence)`** ——
    即「原文 + 动作 + 技术」拼起来的整条，与纯计算路径匹配的对象同一份。
    只拿 `raw_quote` 验证会漏掉 `tech` 里的信号（抽取阶段模型把技术
    整理进了 `tech`），模型路径的命中数就会系统性偏少。

    **丢信号要记原因，不丢模型的整段推理**（Task 4 定的口径）：
    原因分两种 —— 词根本不在信号全集里（模型编的），
    与词在全集里但这条证据对不上（模型眼花了）。
    """
    nq = normalize_for_match(haystack)
    terms = query_terms(nq)

    kept: List[str] = []
    dropped: List[Tuple[str, str]] = []

    for raw in reported:
        r = normalize_for_match(raw)
        if not r:
            continue
        mapped: Optional[str] = None
        # 这个词在信号全集里找得到对应项吗？
        # 找得到却对不上证据 → 「模型眼花了」；找不到 → 「模型编的」。
        in_universe = False

        # **按身份定组** —— 模型报的这个词是细项还是身份写法。
        # 认不出来（模型用了自己的说法）时退回整份信号全集。
        candidates, group = _candidates_of_group(
            raw, r, requirement_signals, groups)

        # **同一组里的精确写法优先。**
        # 「mysql」就是信号全集里的一个词（某个标签的同义词）——
        # 报告「mysql」指的是**那个身份写法**，不是某个细项。
        # 不优先精确匹配的话，「mysql」会被映射到排在它前面的「MySQL建表」
        # （子串相关），于是「同一个能力的多种写法」被算成了不同的细项。
        exact = _exact_canonical(r, candidates)
        if exact is not None and signal_matches(nq, exact[1], terms):
            mapped = exact[0]
            in_universe = True

        if mapped is None:
            # **认不出来的词退回全集** 这条兜底路径也必须**与顺序无关**。
            # 旧口径是「按全集顺序取第一个相关写法」——
            # 换个信号列表顺序，同一份模型输出就给出不同的命中数。
            # 现在：把**所有**「相关且原文命中」的候选收齐，
            # 再按**确定性**的键挑一个（最贴近 → 归一化字典序）。
            related: List[Tuple[str, str]] = []
            for sig in candidates:
                ns = normalize_for_match(sig)
                if not ns:
                    continue
                # 映射：模型的说法与规范信号相关即可
                if not (signal_matches(ns, r) or signal_matches(r, ns)):
                    continue
                in_universe = True
                related.append((sig, ns))
            # 验证：规范信号在引用的文本里命中不了 → 不是这条证据的证据
            validated = [(sig, ns) for sig, ns in related
                         if signal_matches(nq, ns, terms)]
            if validated:
                mapped = _pick_canonical(validated, r)
        if mapped is None:
            reason = (
                DROP_REASON_NOT_IN_EVIDENCE
                if in_universe else DROP_REASON_NOT_IN_UNIVERSE
            )
            dropped.append((raw, reason))
        elif mapped not in kept:
            kept.append(mapped)

    return kept, dropped


def _candidates_of_group(
    reported_raw: str,
    normalized_reported: str,
    requirement_signals: Sequence[str],
    groups: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[str], str]:
    """模型报的这个词属于哪一组 —— 返回 (候选规范写法, 组别)。

    组别 ∈ `aspect`（细项）/ `identity`（身份写法）/ `all`（认不出来）。

    **判据是「它是不是这一组里的写法」，不是「它在信号全集里排第几」。**

    - 逐字（原始写法）先判：词表里「Redis」（细项）与「redis」（同义词）
      归一化后是同一个词，按顺序取会取到哪一边全看信号列表怎么排。
    - 逐字对不上再按归一化写法判（模型报的大小写与词表不同）。
    - **既是细项又是身份写法的信号归细项组** —— 与 I1 的计数口径一致
      （那种信号按细项算一次）。
    - 认不出来（模型用了自己的说法，如报 "Java" 而信号是 "Java开发"）
      → 退回整份信号全集。**退回之后怎么挑也是顺序无关的**
      （见 `_pick_canonical`）—— 旧口径「按全集顺序取第一个相关写法」
      会让信号列表的顺序决定语义。
    """
    if not groups:
        return list(requirement_signals), "all"

    aspects = [s for s in (groups.get("aspects") or []) if s]
    identity = [s for s in (groups.get("identity") or []) if s]

    if reported_raw in aspects:
        return aspects, "aspect"
    if reported_raw in identity:
        return identity, "identity"

    aspect_norm = {normalize_for_match(a) for a in aspects}
    identity_norm = {normalize_for_match(i) for i in identity}
    if normalized_reported in aspect_norm:
        return aspects, "aspect"
    if normalized_reported in identity_norm:
        return identity, "identity"

    return list(requirement_signals), "all"


def _pick_canonical(
    candidates: Sequence[Tuple[str, str]],
    normalized_reported: str,
) -> str:
    """从候选写法里挑一个 —— **与候选的顺序无关**（Task 12 修复轮 2.1）。

    判据（全部确定性，不含任何「第一个」）：

    1. **归一化后长度差最小** —— 与模型原话最贴近的那个写法；
    2. 并列时按**归一化字符串字典序**；
    3. 再并列（同一个归一化形式的两种写法）按**原字符串字典序**。

    满足两条硬要求：① 同一个输入永远映射到同一个规范信号；
    ② 换乱信号列表顺序，结果不变。

    **不许改成「直接丢弃」** —— 认不出来的词也要落到一个规范写法上，
    丢了信号命中数就会系统性偏少。
    """
    def key(item: Tuple[str, str]) -> Tuple[int, str, str]:
        sig, ns = item
        return (abs(len(ns) - len(normalized_reported)), ns, sig)

    return min(candidates, key=key)[0]


def _exact_canonical(
    normalized_reported: str,
    candidates: Sequence[str],
) -> Optional[Tuple[str, str]]:
    """找**归一化后逐字相同**的规范信号 —— 返回 (规范写法, 归一化写法)。

    没有就返回 None（走关系匹配那条路）。

    `candidates` 已经是**按身份筛过**的那一组（见 `_candidates_of_group`）——
    这里不再按位置决定语义。

    **组内并列时按字典序取，不按位置取** —— 同一个模型原话
    永远映射到同一个规范信号（换乱候选顺序结果不变）。
    """
    matches: List[Tuple[str, str]] = []
    for sig in candidates:
        ns = normalize_for_match(sig)
        if ns and ns == normalized_reported:
            matches.append((sig, ns))
    if not matches:
        return None
    return min(matches, key=lambda item: (item[1], item[0]))


def map_signals(
    reported: Sequence[str],
    requirement_signals: Sequence[str],
    haystack: str,
    groups: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[str], List[str]]:
    """把模型报的信号映射回要求的规范信号，并验证原文命中。

    返回 (保留下来的规范信号, 被丢掉的模型原话)。

    **映射**：模型可以用自己的话说（报 "Java"，而要求信号是 "Java开发"），
    系统只认要求信号列表里的**规范写法**。

    **`groups` 是计数分组（细项 / 身份写法）** —— 给了它，映射就按
    「身份」取：模型报的词属于哪一组，就只在那组里找规范写法
    （Task 12 修复轮 I3）。不给（`None`）则退回旧口径：按信号全集顺序找。

    **验证**：用与纯计算路径**同一个**匹配函数
    （`vocabulary.signal_matches`）。模型路径不比纯计算路径更严，
    也不比它更松。

    **一个模型信号只对应一个规范信号。** 否则报一次 "Java"
    可能同时映射到 "Java开发" 和 "Java语言"，命中数会虚高。

    **`haystack` 必须是 `judging.evidence_haystack(evidence)`** ——
    即「原文 + 动作 + 技术」拼起来的整条，与纯计算路径匹配的对象同一份。

    丢信号**只丢信号，不丢模型的整段推理**（Task 4 定的口径）。
    需要知道丢的原因（模型编的 / 模型眼花了）时，
    调 `_map_and_verify` —— 本函数是它的薄包装，返回值形状不变。

    **生产路径走 `_map_and_verify`（要 reason 时用它）；
    本函数是保留的公开两元组入口。**
    生产代码不调它 —— 它留着是为了守住「公开两元组签名不许改」这条约束，
    免得后来者以为它才是主线、照着它的两元组返回值去写，
    结果把「模型编的 / 模型眼花了」这个区分丢在门外。
    """
    kept, dropped = _map_and_verify(
        reported, requirement_signals, haystack, groups)
    return kept, [raw for raw, _reason in dropped]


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

    **同一条证据只产出一条** —— 模型把同一个 `ev_code` 报两次时，
    多出来的那条记进「被否决」，不重复进锚定表（命中数会虚高）。
    那条**带 `hit_signals` 字段**（它报的信号既没进 `accepted` 也没进 `dropped`，
    不留痕就会在检索轨迹里消失）。

    **返回形状仍是三元组** `(accepted, rejected, dropped)`，未变；
    变的是 `rejected` 里那条 dict 的 **key 集合**（多了 `hit_signals`）。
    """
    by_code = {m.evidence.ev_code: m for m in candidates}
    requirement_signals = effective_signals(requirement)
    # **计数分组随要求带下来** —— 映射按「身份」取要用它
    # （模型报的词属于细项就只往细项组里找，属于身份写法就只往身份组里找）。
    groups = extract_counting_groups(requirement)

    accepted: List[AcceptedEvidence] = []
    rejected: List[Dict] = []
    dropped: List[Dict] = []
    accepted_codes: set = set()

    for item in model.evidence:
        if item.ev_code not in by_code:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why or "模型引用了候选集之外的证据",
                "reason": "候选集里没有这条证据",
            })
            continue
        if item.ev_code in accepted_codes:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why,
                "reason": "模型重复引用了这条证据",
                # **重复那条报的信号也要留痕。**
                # 不记的话它既没进 `accepted` 也没进 `dropped`，
                # 在检索轨迹里彻底消失 —— 对账时若模型反复报同一条证据
                # 带上不同信号，就看不出「模型到底认了什么」。
                "hit_signals": list(item.hit_signals),
            })
            continue
        if not item.counts:
            rejected.append({
                "ev_code": item.ev_code,
                "why": item.why,
                "reason": "模型不认为这条能证明本条要求",
            })
            continue

        # **验证对象与纯计算路径同一份** —— 原文 + 动作 + 技术。
        # 只拿原文验证会漏掉 tech 里的信号，命中数就系统性偏少了。
        haystack = evidence_haystack(by_code[item.ev_code].evidence)
        kept, lost = _map_and_verify(
            item.hit_signals, requirement_signals, haystack, groups)
        for raw, reason in lost:
            dropped.append({
                "ev_code": item.ev_code,
                "signal": raw,
                "reason": reason,
            })

        accepted.append(AcceptedEvidence(
            evidence=by_code[item.ev_code].evidence,
            hit_signals=kept,
        ))
        accepted_codes.add(item.ev_code)

    return accepted, rejected, dropped


# ---------------------------------------------------------------- 对账


def reconcile(
    model: ModelJudgement,
    canonical_state: str,
    canonical_score: Optional[int],
    discrepancy: str = "",
    authority: str = "锚定表",
) -> Dict:
    """对账：模型说的与锚定表算的对不上时，采信锚定表。

    返回差异记录，落进检索轨迹。

    `discrepancy` 是**语义层面的自相矛盾**（如「counts 全 false 却判满足」）——
    它与「模型说的分数与锚定表算的不一致」是两回事：
    前者是模型自己前后打架，后者是模型与规则不一致。
    两者都记进同一份对账记录，但分开写，看的人能分清。

    `authority` 是「不一致时采信了谁」的名字（波 2 Task 3 补单/修复轮）：
    默认「锚定表」；年限通道接管时传「年限验真通道裁决」——
    那一刻 canonical 不再是锚定表的档位，轨迹里说「已采信锚定表」
    就是假话（与 hits_basis 的「年限验真通道接管」自相矛盾）。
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
            f"模型判断「{model.verdict}／{model.score} 分」与{authority}给出的"
            f"「{canonical_state}／{canonical_score} 分」不一致，已采信{authority}"
        )
    if discrepancy:
        note = f"{note}；{discrepancy}" if note else discrepancy

    return {
        "model_verdict": model.verdict,
        "model_score": model.score,
        "model_score_valid": score_valid,
        "canonical_state": canonical_state,
        "canonical_score": canonical_score,
        "agreed": agreed,
        "note": note,
        # **自相矛盾单独一条** —— 它不是「模型与规则不一致」，
        # 是模型自己前后打架，排查时要能一眼看见。
        "discrepancy": discrepancy,
    }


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
        模型裁决（`parse_judge_response`：JSON 对象 / evidence 数组 /
                  状态合法 / 分数可读）
        → 引用与信号校验（`validate_citations`）
        → 锚定表落档（`anchors.apply_anchor_table`）
        → 对账（`reconcile`）

    **分数由锚定表说了算。** 模型给的 `score` 只是对照 ——
    模型说 4 分、锚定表算 5 分时，采信 5，差异记进检索轨迹。

    `evidences` 是**全部**证据，不只是候选集 ——
    门槛三态要扫全部证据（负向信号、规模下限）。

    **`required_signals_hit` 与 `anchor_order` 与纯计算路径同一套** ——
    **计数规则只有一份**：锚定表是**同一张**，
    命中数用**同一个计数函数**（`anchors.count_hit_signals`），
    `required_signals_hit` 与 `anchor_order` 也是同一套。

    ⚠️ **命中数与档位一律按「候选集」算** ✓ ✓ ——
    **模型只写证据与推理，不决定分数** ✓ ✓
    （口径 ③ · 主理人 2026-12-02 拍板：
    `docs/V3.1-上线门槛推进方案.md` §6 决策 ③）：
    命中信号与档位由**匹配器在候选集上**算
    （`judging.compute_tier_from_matched`），
    与纯计算路径**同一份实现** ✓ ✓。
    → 同一份证据集 ⇒ 状态与分数**逐位可复现** ✓ ✓
    → 判定层的方差**归零** ✓ ✓
    （实测见 `docs/V3.1-稳定性实测报告.md` §6.5 ✓ ✓）。

    ⚠️ **模型不再保留否决权** ✓ ✓ ——
    「候选集非空、模型一条都没采纳 ⇒ 简历未证明」**不是** PRD 的口径 ✓ ✗：
    PRD §三态判定写的是「简历未证明 = 完成等价检索后**仍无任何对应证据**」
    ⇒ 检索找到了候选证据就**不是**「未证明」✓ ✓
    ⇒ 真正的「简历未证明」= **严格命中为空** ✓ ✓。
    ⇒ **判定层最后一个吃模型判断的地方也去掉了** ✓ ✓
    ⇒ 状态与分数**只由候选集决定** ✓ ✓。

    ⚠️ **命中集合与纯计算路径现在逐位相同** ✓ ✓ ——
    候选集里能贡献命中的只有**严格命中**那批
    （相似召回的候选 `hit_signals` 恒为空 ✓ ✓）
    ⇒ 命中数 = 纯计算路径的命中数 ✓ ✓
    ⇒ 轨迹里 `pure_hit_count` 与 `hit_signal_count` 现在**必然相等** ✓ ✓
    （相等就是「口径统一了」的证据 ✓ ✓；不等就是有人改坏了 ✓ ✗）。

    ⚠️ **还有一层：两条对齐分支的细项批次也不是同一批** ——
    挂靠到词表时细项是词表条目的 `required_signals`，
    挂靠不上时细项是要求原文派生的短语（**偏松**），
    同一段证据因此可能差一档。
    「计数规则只有一份」**只对规则成立**，不对批次成立。
    走的是哪一分支，轨迹里的 `counting_basis` 写着
    （`vocab_groups` / `derived_groups` / `legacy_flat_count`）。

    **三种落档情形**（状态与分数都由锚定表算）：

    | 情形 | 状态 | 依据 |
    |---|---|---|
    | 候选集非空、模型采纳了证据 | **锚定表按候选集算** | 命中数与档位**不吃模型的采纳结果** ✓ ✓ |
    | 候选集非空、模型一条都没采纳 | **锚定表按候选集算**（与上一行**逐位相同**）✓ ✓ | 模型的意见**只留痕**（轨迹 + 理由）✓ ✓，不改状态 ✓ ✓ |
    | 候选集为空 | 简历未证明 / None | **等价检索没有找到候选证据** ✓ ✓（PRD 的字面口径 ✓ ✓） |
    """
    raw = llm.chat_json(
        system=JUDGING_SYSTEM,
        user=build_judge_prompt(requirement, candidates.all),
        schema_hint=JUDGE_SCHEMA_HINT,
    )
    model = parse_judge_response(raw)
    # **自相矛盾的结论记成一条差异，不抛** —— 抛了就等于把
    # 「模型判断与锚定表不一致」说成「模型调用失败」，
    # 模型的推理、证据、理由全丢掉，用户只看到「模型判定失败」。
    discrepancy = check_verdict_consistency(model)

    accepted, rejected, dropped = validate_citations(
        model, candidates.all, requirement)

    # ---- 年限验真通道（波 2 Task 3 补单；Task 4.5 改简历级输入口径）----
    #
    # 与纯计算路径**同一份**接线（`judging.year_channel_attempt`）：
    # 同一开关（`YEAR_VERIFY_ENABLED`）、同一守卫、同一轨迹键
    # （`search_trace["year_verify"]`）、同一份 `verdict_from_years`
    # ⇒ **同一份简历级证据 ⇒ 两条路径给出同一个接管结论**（不变量，测试钉住）。
    # Task 4.5 起传**简历级证据全集**（不再传候选集）：U 吃全部工作经历块、
    # 「相关」由 matcher 直测 —— 与纯计算路径同参同函数。
    # 挂点前提也与纯计算路径一致：严格命中为空 ⇒ 不尝试（两边都落「简历未证明」）。
    # 模型调用照常发生：证据校验与推理照旧留痕（轨迹）；
    # 接管时 state/score/reason/missing/引用 由年限裁决说了算
    # —— 口径 ③ 的同一逻辑再走一步：模型本就不决定分数，
    # 现在连「锚定表按信号蹭出来的档位」也让位给年限裁决，两条路径同权。
    year_verdict = (
        year_channel_attempt(requirement, evidences)
        if candidates.strict else None
    )

    # ⚠️ **口径 ③（主理人 2026-12-02 拍板）** ✓ ✓ ——
    # **命中数与档位一律按「候选集」算** ✓ ✓：
    # 模型只写证据与推理，**不决定分数** ✓ ✓。
    # ⇒ 给定同一份证据集，状态与分数**逐位可复现** ✓ ✓
    # （`docs/V3.1-稳定性实测报告.md` §6.5 · `docs/V3.1-上线门槛推进方案.md` §6 决策 ③）。
    #
    # ⚠️ **候选集 = 严格命中的那批**（`candidates.strict`）✓ ✓ ——
    # 相似召回的候选 `hit_signals` 恒为空 ⇒ 不贡献命中数 ✓ ✓
    # ⇒ 命中数与**纯计算路径逐位相同** ✓ ✓
    # （纯计算路径数的就是 `match_evidence` 的结果 ✓ ✓）。
    #
    # ⚠️ **模型连「否决权」也不留** ✓ ✓ ——
    # 「模型全否 ⇒ 简历未证明」**不是** PRD 的口径 ✓ ✗：
    # PRD §三态判定写的是「简历未证明 = 完成等价检索后**仍无任何对应证据**」
    # ⇒ 检索找到了候选证据就不是「未证明」✓ ✓
    # （Task 12 复审 12-A 已经定过这条，本波只是让它继续成立 ✓ ✓）。
    # ⇒ 真正的「简历未证明」= **严格命中为空** ✓ ✓
    # ⇒ **模型路径与纯计算路径的状态与分数现在逐位相同** ✓ ✓。
    if candidates.strict:
        # 现行档位照算 —— 接管时它的 hit_count / role 只作观测（轨迹同源），
        # state/score 由年限裁决说了算（与纯计算路径同权）。
        state, score, hit_count, role, _facts = compute_tier_from_matched(
            requirement, candidates.strict, required_signals_hit, anchor_order)
        if year_verdict is not None:
            yb = year_verdict["year_verify_basis"]
            state, score = year_verdict["state"], year_verdict["score"]
            hits_basis = (
                f"年限验真通道接管：工作经历合计（日历年覆盖）"
                f"{yb['union_years']} 年（相关 {yb['related_years']} 年，"
                f"要求 {yb['n']} 年）；严格命中 {len(candidates.strict)} 条、"
                f"命中 {hit_count} 项信号仅作观测"
            )
        elif accepted:
            hits_basis = (
                f"档位按候选集算（严格命中 {len(candidates.strict)} 条），"
                f"命中 {hit_count} 项信号；模型采纳 {len(accepted)} 条证据"
            )
        else:
            hits_basis = (
                f"档位按候选集算（严格命中 {len(candidates.strict)} 条），"
                f"命中 {hit_count} 项信号；"
                "模型一条都没采纳（模型的意见只留痕，不改分数）"
            )
    else:
        # **严格命中为空** —— 真正的「简历未证明」（PRD 的字面口径）✓ ✓
        state, score, hit_count, role = "简历未证明", None, 0, ""
        hits_basis = "等价检索没有找到候选证据，命中数按 0 项计"

    diff = reconcile(
        model, state, score, discrepancy,
        # 接管时 canonical 已不是锚定表的档位 —— 对账的话必须说真话
        # （波 2 Task 3 修复轮 Minor②：与 hits_basis 同一句话风）。
        authority=("年限验真通道裁决" if year_verdict is not None else "锚定表"),
    )

    # ⚠️ **引用跟分数走** ✓ ✓ ——
    # 口径 ③ 之后分数吃的是**候选集**，引用也得是**候选集**
    # —— 否则报告里「命中了 E14」与分数的依据对不上 ✓ ✗。
    # 纯计算路径取的是同一批（`match_evidence` 的前 5 条）✓ ✓。
    if year_verdict is not None:
        # 接管 ⇒ 引用跟年限证据走（dated 工作块，候选序，≤5）
        # —— 与纯计算路径同一份结论，两边不许多造一种引用口径。
        cited = list(year_verdict.get("cited_ev") or [])
    else:
        cited = [m.evidence.ev_code for m in candidates.strict[:5]]

    # **模型自由文本要过禁词守卫才能进报告。**
    # 模型路径把外部模型的文字直接放进用户可见的 `reason`，
    # 而 PRD §文案规范禁止「你不具备」「缺失该能力」这类表述 ——
    # 禁词清单住在 `judging.BANNED_PHRASES`（生产代码，不在测试里）。
    safe_reasoning, blocked_terms = sanitize_model_reasoning(model.reasoning)

    # **纯计算路径的命中数也要记进轨迹。**
    # 模型路径的命中数吃的是「模型报上来且验证通过的信号」，
    # 模型少报一项就掉一档；轨迹里没有纯计算的命中数，
    # 「掉了一档」这件事在轨迹里解释不了。
    # 口径用**并集** —— 与 `compute_anchors` 的 `hit_signal_count` 一致。
    # **计数单位与 `compute_anchors` 完全一致** —— 同一个计数函数
    # （`anchors.count_hit_signals`），两边各数一遍就会漂。
    pure_matched = match_evidence(requirement, evidences)
    pure_hit_signals = sorted({s for m in pure_matched for s in m.hit_signals})
    pure_hit_count = count_hit_signals(
        pure_hit_signals, extract_counting_groups(requirement))

    # **被采纳证据命中了哪几项信号、模型怎么说的** ——
    # 命中数直接决定档位，用户却看不到是哪几项信号撑起来的。
    # `accepted` 那个键的形状不动（Task 8/9 可能按它读），
    # 细节另开一个键。
    why_by_code: Dict[str, str] = {}
    for item in model.evidence:
        if item.ev_code not in why_by_code:
            why_by_code[item.ev_code] = item.why
    accepted_detail = [
        {
            "ev_code": a.evidence.ev_code,
            # **模型报上来且校验通过的信号** —— 模型的说法，原样留着。
            "hit_signals": list(a.hit_signals),
            # **匹配器在这条证据里算出的命中** —— 规则的说法，原样留着。
            "counted_signals": matcher_hit_signals(requirement, a.evidence),
            "why": why_by_code.get(a.evidence.ev_code, ""),
        }
        for a in accepted
    ]

    # ⚠️ **计入命中数的信号 = 候选集（严格命中那批）的** ✓ ✓ ——
    # 口径 ③ 之后档位吃的是它 ✓ ✓；模型报的那份另放一个键 ✓ ✓。
    counted_signals: List[str] = []
    for m in candidates.strict:
        for s in m.hit_signals:
            if s and s not in counted_signals:
                counted_signals.append(s)
    model_reported_signals: List[str] = []
    for a in accepted:
        for s in a.hit_signals:
            if s and s not in model_reported_signals:
                model_reported_signals.append(s)
    model_hit_count = count_hit_signals(
        model_reported_signals, extract_counting_groups(requirement))

    trace = dict(requirement.search_trace or {})
    trace.update({
        # **判定路径要能一眼看出来。** 报告里要给兜底的条目打「降级」标记，
        # 前提是「这条是模型判的还是规则判的」查得到。
        # 兜底条目由编排层改成 `"pure_fallback"`（见 `analysis.py`）。
        "judge_path": "model",
        "strict_hit": [m.evidence.ev_code for m in candidates.strict],
        "similar_recall": [m.evidence.ev_code for m in candidates.similar],
        "accepted": [a.evidence.ev_code for a in accepted],
        "accepted_detail": accepted_detail,
        "rejected": rejected,
        "dropped_signals": dropped,
        "model_reasoning": safe_reasoning,
        "model_reasoning_withheld": bool(blocked_terms),
        "model_reasoning_blocked_terms": list(blocked_terms),
        "hit_signal_count": hit_count,
        # **命中数是怎么来的** —— 轨迹里要能一眼看懂。
        # 「命中 0 项」有两种完全不同的成因（检索为空 / 模型全否），
        # 不说清楚的话，看轨迹的人会以为是同一个意思。
        "hits_basis": hits_basis,
        "model_verdict": diff["model_verdict"],
        "model_score": diff["model_score"],
        "model_score_valid": diff["model_score_valid"],
        "canonical_state": diff["canonical_state"],
        "canonical_score": diff["canonical_score"],
        "agreed": diff["agreed"],
        # **自相矛盾的差异单独一条** —— 它不是「模型与规则不一致」，
        # 是模型自己前后打架（counts 全 false 却判满足）。
        "verdict_discrepancy": diff["discrepancy"],
        "judging_prompt_version": JUDGING_PROMPT_VERSION,
        "pure_hit_count": pure_hit_count,
        # ⚠️ **命中数的两个来源并排放** ✓ ✓ ——
        # `model_hit_signal_count` = 模型报上来且校验通过的信号数（旧口径）
        # `counted_hit_signals` = **实际计入命中数的信号**（匹配器算的）
        # 差值就是「模型少报了几项」—— 修法 ① 之后档位吃的是后者 ✓ ✓。
        "model_hit_signal_count": model_hit_count,
        "counted_hit_signals": counted_signals,
    })
    if blocked_terms:
        # **被拦下的原文要留痕。** 不留痕就查不到了 ——
        # 报告里只剩系统摘要，用户与排查的人都不知道模型说了什么。
        trace["model_reasoning_raw"] = model.reasoning
    if diff["note"]:
        trace["judging_note"] = diff["note"]

    if year_verdict is not None:
        # 接管 ⇒ reason/missing 用年限真依据 —— **与纯计算路径逐字相同**
        # （结论一致这条不变量覆盖文案）。模型的推理不拼进来：
        # 拼进来两条路径的接管文案就分叉了；模型的话照旧留在轨迹
        # （`model_reasoning` 键），观测不丢。
        final_reason = year_verdict["reason"]
        final_missing = year_verdict["missing_points"]
    else:
        final_reason = compose_reason(
            state, score, role, hit_count,
            model_reasoning=safe_reasoning,
            # **两个数分开给**：被采纳的候选数与被否决的候选数。
            # 「检索范围内找到 N 条」里的 N 是候选集**总数** ——
            # 模型引用了候选集之外的证据不算「检索范围内找到了」；
            # 但措辞里「都不足以证明」只在该说的时候说
            # （有被采纳的证据时不说 —— Task 12 修复轮 M1）。
            rejected_count=max(len(candidates.all) - len(accepted), 0),
            accepted_count=len(accepted),
        )
        final_missing = build_missing(
            requirement, state, score, hit_count, role,
            rejected_count=max(len(candidates.all) - len(accepted), 0),
            accepted_count=len(accepted),
        )

    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state=state,
        score=score,
        cited_ev=cited,
        reason=final_reason,
        missing=final_missing,
        hit_signal_count=hit_count,
        search_trace=trace,
        conflict=bool(requirement.conflict),
    )

    if requirement.is_gate:
        # 门槛三态不受模型影响 —— PRD 的门槛表是确定性匹配，
        # 而且要扫**全部**证据：负向信号、规模下限都在里面。
        # 「自考本科（非全日制）」那段话本身就是「不通过」的证据，
        # 而它很可能压根没进候选集 —— 只扫候选集会让门槛判错。
        matched = match_evidence(requirement, evidences)
        outcome.gate_state, outcome.gate_reason = judge_gate(
            requirement, evidences, matched)

    return outcome


# ---------------------------------------------------------------- 并行


def _describe_failure(exc: BaseException) -> str:
    """把异常变成一句**人能读**的说明。

    **不要整个 traceback** —— 报告里给用户看的是
    「哪一条是降级判的、为什么降级」，不是一屏堆栈。
    异常类型要留着（`LLMBudgetExceeded` 与 `LLMTimeout` 含义完全不同），
    但它排在后面，不抢正文。

    **长度要截断** —— SDK 的异常消息可能把整个响应体带上，
    直接写进报告就成了日志倾倒。
    """
    detail = " ".join(str(exc).split())
    kind = type(exc).__name__
    if len(detail) > 200:
        detail = detail[:200] + "…"
    if not detail:
        return kind
    return f"{detail}（{kind}）"


def judge_many_with_model(
    requirements: Sequence[StructuredRequirement],
    evidences: Sequence[EvidenceBlock],
    llm: LLMClient,
    required_signals_hit: int = 2,
    max_workers: int = 8,
    on_progress: Optional[Callable[[int, int], None]] = None,
    deadline: Optional["Deadline"] = None,
) -> Tuple[List[JudgementOutcome], List[Dict[str, str]]]:
    """并行跑逐项判定。

    PRD §性能与成本：「逐项判定并行执行，延迟取决于最慢的单次调用
    而非调用总数。」

    **每条要求一次独立调用，不合并。** 并发只是让它们同时跑 ——
    把多条要求塞进一次调用是降级，不许（全局约束）。

    返回 (判定结果列表, 失败说明列表)。
    **单条失败不拖垮整次评分** —— 失败的条目退回纯计算。

    **失败说明是结构化的**：`{"req_code": "R02", "error": "这一条挂了（LLMTimeout）"}`。
    调用方要**按 req_code 取**受影响的条目（好给它打降级标记），
    切字符串里的「：」是脆的 —— 异常原因里也可能有「：」。

    失败说明由调用方决定要不要标 degraded（超过半数才标）。
    每条说明带**要求编号**与**异常原因**（Task 9 会写进报告的 notes）。

    **进度回调留在主线程。** `analysis.py` 的 `report()` 最终要写数据库，
    从 worker 线程调它会跨线程用会话。所以 worker 只干活，
    进度由主线程在 `as_completed` 里报。

    **共用一个 `llm` 是安全的** —— 三处都核过：

    - `llm.meter` 是 `CallMeter`，「检查预算 + 计数」在同一个临界区
      （`try_call` 一把锁到底），并发下不会超预算、不会丢计数。
    - `llm.client` 是 `OpenAI(...)` 实例，SDK 客户端支持并发请求；
      `chat_json` 每次只读 `self.client` / `self.model`，不改共享状态。
    - `llm._embedding_cache` 是普通 dict —— **判定路径不走 embedding**
      （`judge_requirement_with_model` 只调 `chat_json`），
      压根碰不到它。

    **时限（`deadline`）** ✓ ✓ ——
    每个 worker **调模型之前**先看一眼时限 ✓ ✓：
    已经超了就**不再发起调用** ✓ ✓（超时的跑批不该再烧模型调用 ✓ ✓）。
    超时**不兜底成纯计算** ✓ ✓ —— 端到端超时的语义是
    「这次评分作废、让用户重试」（PRD §性能 ✓ ✓），
    不是「凑合给一份纯计算的结果」✓ ✗
    （凑合的那份分数没有模型证据，用户看不出它弱在哪 ✓ ✗）。
    ⇒ `AnalysisTimeout` 直接冒出去 ✓ ✓（见 `work()` 里的单独一支 ✓ ✓）。
    """
    total = len(requirements)
    if total == 0:
        return [], []

    # 每个线程只写自己那一个下标 —— 列表元素赋值不会与别的线程打架。
    outcomes: List[Optional[JudgementOutcome]] = [None] * total
    failures: List[Tuple[int, Dict[str, str]]] = []
    failures_lock = Lock()

    def work(index: int, requirement: StructuredRequirement) -> None:
        try:
            # **调模型之前先看时限** ✓ ✓ ——
            # 已经超了就**不再发起调用** ✓ ✓（超时的跑批不该再烧调用 ✓ ✓）。
            if deadline is not None:
                deadline.check("judging")
            candidates = build_candidates(requirement, evidences)
            outcomes[index] = judge_requirement_with_model(
                requirement, candidates, evidences, llm, required_signals_hit)
        except AnalysisTimeout:
            # ⚠️ **超时不能兜底成纯计算** ✓ ✓ ——
            # 端到端超时的语义是「这次评分作废、让用户重试」（PRD §性能 ✓ ✓），
            # 不是「凑合给一份纯计算的结果」✓ ✗。
            # ⇒ 这里**不接**、让它冒到主线程 ✓ ✓
            # （主线程 `fut.result()` 会把它抛出去 ✓ ✓）。
            raise
        except Exception as exc:  # noqa: BLE001
            with failures_lock:
                failures.append((
                    index,
                    {
                        "req_code": requirement.req_code,
                        "error": _describe_failure(exc),
                    },
                ))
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
                # **主线程报进度** —— 回调最终要写数据库，
                # 从 worker 线程调它会跨线程用会话。
                on_progress(done, total)

    # 失败说明按要求顺序排 —— 并发完成顺序是随机的，
    # 报告里要能稳定地读出「哪几条降级了」。
    failures.sort(key=lambda pair: pair[0])
    return (
        [o for o in outcomes if o is not None],
        [entry for _index, entry in failures],
    )
