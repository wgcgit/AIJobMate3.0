"""五档锚定表 —— PRD §三态判定

判定和打是两件事：

- **判定**：命中了几项信号、时效如何、角色是什么 → 落到三态之一
- **打分**：在状态之内，锚点组合落到五档的哪一档

这两件事都由本模块算，**纯计算、不调模型**。

**为什么单独抽出来**

纯计算路径（模型不可用时的兜底）与模型路径必须用**同一份**锚定表代码。
否则两条路径会给出不同的分数，「降级」就变成「换了一套口径」——
用户会看到同一次评分里前后不一致的结论。

⚠️ **「同一份」说的是计数规则，不是命中集合。**
两条路径的**命中集合来源不同**：纯计算路径数的是匹配器找到的信号，
模型路径数的是模型报上来、并且在原文里验证通过的信号。
模型少报一项，那条就掉一档 —— 这是事实，不是口径漂移。
别再写成「两条路径同口径」：
**计数规则只有一份；命中的细项批次各有来源，同一条要求走不同分支会差一档。**

**命中信号数是并集，不是最大值**

一条证据命中 1 个信号、另一条命中另一个信号，
这是「命中了 2 项信号」—— 取最大值会算成 1，把满足判成部分满足。

**命中信号数的计数单位是词表的 `required_signals`（细项）**

PRD §三态判定写的是「命中 required_signals ≥ 2 条」。
信号全集里混着三类东西：**细项**（`required_signals`）、
**身份写法**（标签名 + 同义词）、以及派生信号。
同一个 MySQL 能力有「MySQL建表 / 索引优化 / SQL编写 / 事务调优 /
执行计划分析」五个细项，外加「MySQL数据库开发 / mysql / sql /
mysql数据库」四种身份写法 —— 一起数就是 9 项独立命中，
那是把**同一个能力**数成了九遍。

所以计数口径是：

    命中数 = |命中 ∩ 细项| + (1 if 身份项 else 0)

**身份写法合成一项** —— 它们是同一个能力（等价检索路径），
不是一个能力命中了几次。

**身份项有一条额外限制：命中了「既是细项又是身份写法」的信号时，身份项不给。**

词表里有 **614 / 1346 条**条目的某个 `required_signals`
同时也是它自己的同义词（例：「消息队列开发」的细项里有一条「消息队列」，
同义词里也有「消息队列」）。这种信号命中时，
它已经占了「细项」那一项 —— 再按身份写法加一次，
就是**同一个信号被数成两项独立命中**，
于是「命中 ≥2 才算满足」那条线被一个信号顶穿。

**判定「是不是同一个词」必须与匹配层同口径：归一化后相等。**

匹配层（`vocabulary.signal_matches`）比的是
`vocabulary.normalize_for_match`（小写 + 空白折叠），
不是原字符串。词表里 `Python`（细项）与 `python`（同义词）
是**两个不同的字符串、归一化后同一个词** ——
它们本来就是同一条证据的两种写法。

- 精确字面重叠：**328 条**（控制器独立复核的数）
- 仅归一化后重叠：**286 条**（复审新发现的数）
- 合计 **614 / 1346（45.6%）**

**判据只有一条：归一化后相等。**
**不许用子串关系** —— 控制器已量过，按子串判会涉及 756 条，
而且会把「细项是身份写法的更具体版本」误判成同一个能力
（`mysql建表` ⊂ `mysql`：MySQL 建表是**另一个更具体的能力**，
按子串抑制会把「简历写了 MySQL 建表 + 熟悉 MySQL」压成 1 项）。

**分组从对齐阶段来，判定层不许自己查库。** 分组随要求一起带下来
（`search_trace[COUNTING_GROUPS_KEY]`），落库白拿（`search_trace`
本来就是 JSON 列），判定层读它不用新开依赖。
读不到分组时（老数据、没对齐过的要求）退回旧口径（命中数 = |命中|），
**不许崩、不许静默算成 0** —— 但**必须留痕**：
「本次按哪一套口径数」写进检索轨迹（`mark_counting_basis`），
否则「词表有没有 seed，出来的分数不一样」这件事没人查得到。
"""

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.config import settings
from app.services.evidence import EvidenceBlock
from app.services.structuring import StructuredRequirement
# **归一化只能用这一个函数** —— 匹配层（`vocabulary.signal_matches`）
# 比的就是它，计数层必须与匹配层同口径，否则两层会漂。
from app.services.vocabulary import normalize_for_match

# 计数分组在 `search_trace` 里的键名 —— 对齐阶段写，判定层读。
COUNTING_GROUPS_KEY = "counting_groups"

# **计数口径的痕迹键** —— 「本次命中数按哪一套算」写进检索轨迹。
#
# 读不到分组时会退回旧口径（命中数 = |命中|）。老数据、没对齐过的要求
# 读不到是正常的，**不许崩**；但也**不许静默** ——
# 静默的后果是「同一份简历，词表有没有 seed，分数不一样」，
# 而且没人查得到为什么。
#
# 痕迹写在**要求的检索轨迹**里：判定层本来就把 `requirement.search_trace`
# 抄进判定结果的轨迹，落库也是白拿（JSON 列），报告里也看得见。
COUNTING_BASIS_KEY = "counting_basis"
COUNTING_BASIS_VOCAB = "vocab_groups"        # 词表细项（对齐成功）
COUNTING_BASIS_DERIVED = "derived_groups"    # 派生细项（对齐不上 / 词表为空）
COUNTING_BASIS_LEGACY = "legacy_flat_count"  # 读不到分组 → 旧口径（命中数 = |命中|）

# **分组自己的来源标记** —— 写在 `counting_groups` 里，跟着分组一起走。
#
# **为什么必须标来源**：两条对齐分支的**细项批次不是同一批** ——
# 对齐成功时细项是词表条目的 `required_signals`，
# 对齐不上时细项是**要求原文派生的短语**。
# 计数**规则**只有一份（同一个 `count_hit_signals`），
# 但**批次来源不同 ⇒ 同一条要求、同一段证据，走不同分支会差一档**。
#
# 以前「有没有分组」被当成了「是不是词表口径」——
# 空词表分支明明用的是派生短语，痕迹却写着 `vocab_groups`，
# 排障的人打开轨迹看到的是一个**假的**口径名。
# → 来源由**写分组的那一层**标（`alignment.py`），
#   读的时候**只认这个标记**，不许拿「有没有分组」去猜。
COUNTING_SOURCE_KEY = "source"
COUNTING_SOURCE_VOCAB = "vocab"
COUNTING_SOURCE_DERIVED = "derived"

# 角色优先级 —— PRD §三态判定：「命中证据按 role 取最高者（主导 > 参与 > 旁观）」
ROLE_RANK: Dict[str, int] = {"主导": 3, "参与": 2, "旁观": 1}

# 锚点属性的默认查阅顺序：角色 → 时间新旧 → 命中信号数
#
# PRD §三态判定前置：「命中证据按 role 取最高者（主导 > 参与 > 旁观），
# time_range 取最近者。」所以角色第一、时间第二。
# 信号数放最后，只是为了在角色与时间都相同时挑证据更全的那一条。
DEFAULT_ANCHOR_ORDER: Tuple[str, ...] = ("role", "recent", "signals")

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


#: ⚠️ **学历/学位/专业类要求的判据** ✓ ✓ ——
#: ⇒ 这些要求**永不过期** ⇒ ⇒ **不适用时效锚点** ✓ ✓
#: ⇒ ⚠️ **「专业」不单列** ⇒ ⇒ 「专业能力」这类会误伤 ⇒ ⇒ 只认固定搭配 ✓ ✓
EDU_LIKE_KEYWORDS = (
    "学历", "学位", "本科", "硕士", "博士", "大专", "专科",
    "研究生", "学士", "全日制", "毕业院校", "相关专业", "专业背景",
)


def is_edu_like_requirement(requirement: StructuredRequirement) -> bool:
    """这条要求是不是「学历/学位/专业类」✓ ✓。

    ⚠️ **为什么要单独判** ✓ ✓ ——
    锚定表里「近 3 年内使用过」是**技术/能力**的时效 ✗ ⇒ ⇒
    **学历 2018 年拿的，当然是 5 年前** ⇒ ⇒ 按技术那条判 ⇒ s=1 ⚠️⚠️
    ⇒ ⇒ **学历永不过期** ⇒ ⇒ 它不该被时效锚点管 ✓ ✓

    ⇒ ⇒ 开关在 `settings.EDU_NO_TIME_ANCHOR`（✅ **2026-12-12 主理人拍板 B1 = 开** ⇒ 默认 `True`）✓ ✓
    ⇒ ⇒ 实测见 `docs/V3.1-判定层缺陷清单.md` §3.3 ✓ ✓
    """
    text = f"{requirement.text or ''} {requirement.capability or ''}"
    return any(k in text for k in EDU_LIKE_KEYWORDS)


# ----------------------------------------------------------------
# 软素质类「近期」窗口（波 3 口径 B，2026-12-13 主理人拍板）
# ----------------------------------------------------------------

#: 「now」的锚年 —— **与 `evidence.detect_time_range` / `_enrich_time_range`
#: 的生产默认（now_year=2026）同款** ✓ ✓。
#: 时效旗是抽取时按这个锚年算的，重算 `is_stale` 必须用同一个锚年，
#: 否则旗与重算结果会漂（提取时 2026、判定时 2027 ⇒ 边界移动一年）⚠️
_STALE_NOW_YEAR = 2026

#: 软素质标签清单（决策包 §4 规则 (a) 的落地载体）。
#: **判定层不许查库**（分组从对齐阶段带下来）⇒ 识别只能吃
#: 随要求带下来的标签名 × 这份静态清单；词表变了 ⇒ 重跑
#: `exp/generate_soft_skill_tags.py` 再生成（`--check` 报漂移）。
SOFT_SKILL_TAGS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "soft_skill_tags.json",
)


def load_soft_skill_tag_names(path: str = SOFT_SKILL_TAGS_PATH) -> frozenset:
    """读软素质标签清单（唯一名集合）。

    ⚠️ **文件缺失 / 损坏 / 清单为空 = 启动即炸，不许静默当空清单** ✓✗ ——
    静默的后果是「软素质窗口整个消失但没人知道」：
    分数悄悄变回旧口径，排障的人对着开关值 5 想不通为什么没生效 ⚠️
    """
    if not os.path.exists(path):
        raise RuntimeError(
            f"软素质标签清单缺失：{path} —— "
            f"请运行 exp/generate_soft_skill_tags.py 再生成（波 3 口径 B 的识别清单）"
        )
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"软素质标签清单不可读（{path}）：{exc}") from exc
    names = doc.get("names") if isinstance(doc, dict) else None
    if not isinstance(names, list) or not names:
        raise RuntimeError(
            f"软素质标签清单损坏（names 缺失或为空）：{path} —— "
            f"请运行 exp/generate_soft_skill_tags.py 再生成"
        )
    cleaned = {str(n).strip() for n in names if str(n).strip()}
    if not cleaned:
        raise RuntimeError(f"软素质标签清单损坏（names 全空）：{path}")
    return frozenset(cleaned)


SOFT_SKILL_TAG_NAMES: frozenset = load_soft_skill_tag_names()


def best_alignment_tag_name(requirement: StructuredRequirement) -> Optional[str]:
    """随要求带下来的检索轨迹里取「挂上的那个标签」的标准名（判定层不查库）。

    与 `alignment.align_requirements` 的「挂上」同口径：
    top 候选存在且分数 > 0 才算挂上（`vocabulary._score_pool` 只会给出正分候选，
    这里再防一道手工构造的轨迹）。没挂上返回 None。
    """
    trace = requirement.search_trace or {}
    if not isinstance(trace, dict):
        return None
    cands = trace.get("candidates")
    if not isinstance(cands, list) or not cands:
        return None
    best = cands[0]
    if not isinstance(best, dict):
        return None
    score = best.get("score")
    if not isinstance(score, (int, float)) or isinstance(score, bool) or score <= 0:
        return None
    name = str(best.get("tag_name") or "").strip()
    return name or None


def is_soft_skill_requirement(requirement: StructuredRequirement) -> bool:
    """这条要求是不是「软素质类」（决策包 §4 识别规则 (a)：标签侧）✓ ✓。

    判据：对齐标签的标准名 ∈ 软素质标签清单（62 条 / 37 唯一名），
    **再用生产的 `is_edu_like_requirement` 防误伤** ——
    实证：「计算机相关专业」（学历门槛）会错挂到「职业素养」标签
    （50 组内 10 处）；那是学历类（B1 已管），不进软素质窗口 ✓ ✓
    """
    if is_edu_like_requirement(requirement):
        return False
    name = best_alignment_tag_name(requirement)
    return bool(name) and name in SOFT_SKILL_TAG_NAMES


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
    # **计数分组**（细项 / 身份写法）—— 有它才按 PRD 的字面口径数命中。
    counting_groups: Optional[Dict[str, List[str]]] = None

    @property
    def hit_signal_count(self) -> int:
        return count_hit_signals(self.hit_signals, self.counting_groups)


def extract_counting_groups(
    requirement: StructuredRequirement,
) -> Optional[Dict[str, List[str]]]:
    """从要求项的检索轨迹里取出计数分组。

    **分组是随要求一起带下来的**（对齐阶段写进 `search_trace`），
    判定层不查库 —— 查库就等于判定层自己认一遍词表，
    两条路径迟早会长出两套口径。

    **读不到就返回 None** —— 调用方退回旧口径（命中数 = |命中|）。
    老数据、没对齐过的要求都没有这个键；不能崩，更不能静默算成 0。
    """
    trace = requirement.search_trace or {}
    if not isinstance(trace, dict):
        return None
    groups = trace.get(COUNTING_GROUPS_KEY)
    if not isinstance(groups, dict):
        return None
    aspects = [str(s).strip() for s in (groups.get("aspects") or []) if str(s).strip()]
    identity = [str(s).strip() for s in (groups.get("identity") or []) if str(s).strip()]
    if not aspects and not identity:
        return None
    return {"aspects": aspects, "identity": identity}


def mark_counting_basis(
    requirement: StructuredRequirement,
) -> Dict[str, Any]:
    """把「本次命中数按哪一套口径算」写进要求的检索轨迹。

    **旧口径兜底不许再静默**（终审 I-1a）。

    读不到计数分组时退回旧口径（命中数 = |命中|）是对的 ——
    老数据、没对齐过的要求都没有这个键，不能崩，更不能算成 0。
    但退回旧口径这件事**必须看得见**，否则：

    - 同一份简历，部署的机器跑过 seed 与没跑过 seed，分数不一样，
      而报告里没有任何地方说明这件事；
    - 排查「为什么这条是 2 分那条是 4 分」时，没有线索。

    **痕迹写在要求的检索轨迹里** —— 判定层本来就把 `requirement.search_trace`
    抄进判定结果的轨迹（纯计算路径直接引用，模型路径 `dict(...)` 拷一份），
    落库是白拿（本来就是 JSON 列），报告里也看得见。
    写在这里而不是散在两条判定路径里，是因为**计数规则只有一份**：
    两条路径都调这一个函数，就不会漂。

    **口径名由分组自己带的来源标记决定，不许拿「有没有分组」去猜**
    （终审 I-1a 的一半修）：空词表分支用的也是派生短语，
    拿「有没有分组」猜会把 `derived_groups` 标成 `vocab_groups` ——
    排障的人打开轨迹看到的是一个**假的**口径名。

    | 分组里的来源标记 | 口径名 | 含义 |
    |---|---|---|
    | `vocab` | `vocab_groups` | 细项 = 词表条目的 `required_signals` |
    | `derived` | `derived_groups` | 细项 = 要求原文派生的短语 |
    | 没有分组 | `legacy_flat_count` | 旧口径（命中数 = 命中条数） |
    | 有分组但没有来源标记 | `vocab_groups` | 老数据的分组（向前兼容，按历史上写下的口径算） |

    ⚠️ **同一个要求走不同分支会差一档** —— 计数规则只有一份，
    但**命中的细项批次各有来源**（词表细项 vs 要求原文派生短语）。
    「口径只有一份」这句话**只对规则成立**，不对批次成立。

    返回写好的轨迹（调用方一般不用拿，但 model_judging 抄轨迹时要用）。
    """
    trace = requirement.search_trace
    if not isinstance(trace, dict):
        trace = {}
        requirement.search_trace = trace
    raw = trace.get(COUNTING_GROUPS_KEY)
    source = raw.get(COUNTING_SOURCE_KEY) if isinstance(raw, dict) else None
    if source == COUNTING_SOURCE_DERIVED:
        basis = COUNTING_BASIS_DERIVED
    elif source == COUNTING_SOURCE_VOCAB:
        basis = COUNTING_BASIS_VOCAB
    elif isinstance(raw, dict) and (raw.get("aspects") or raw.get("identity")):
        # 老数据的分组没有来源标记 —— 历史上它写下的就是词表口径。
        basis = COUNTING_BASIS_VOCAB
    else:
        basis = COUNTING_BASIS_LEGACY
    trace[COUNTING_BASIS_KEY] = basis
    return trace


def count_hit_signals(
    hit_signals: Sequence[str],
    groups: Optional[Dict[str, List[str]]] = None,
) -> int:
    """命中信号数 —— **PRD §三态判定的字面口径**。

        命中数 = |命中 ∩ 细项| + (1 if 身份项 else 0)

    **身份项 = 命中了身份写法，且命中集里没有「既是细项又是身份写法」的信号。**

    词表里有 614 条条目的某个 `required_signals` 同时也是它自己的同义词。
    这种信号命中时，它已经占了「细项」那一项；
    再按身份写法加一次，就是同一个信号被数成两项独立命中 ——
    「命中 ≥2 才算满足」那条线会被一个信号顶穿
    （评审给的例子：tag 35「消息队列开发」+ 简历「负责消息队列的搭建与运维」
    → 旧口径数成 2 项判「满足/4」，按 PRD 字面只命中 1 条细项 → 「部分满足/2」）。

    **「是不是同一个词」按归一化后相等判 —— 与匹配层同一个函数。**

    匹配层（`vocabulary.signal_matches`）比的是 `normalize_for_match`，
    不是原字符串。词表里 `Python`（细项）与 `python`（同义词）
    是两个不同的字符串、归一化后同一个词：
    按原字符串判，它们会被当成两个信号，数成两项独立命中
    （只归一化后重叠的那一类有 286 条）。

    **判据只有一条：归一化后相等。不许用子串关系** ——
    `mysql建表` ⊂ `mysql`，但 MySQL 建表是**另一个更具体的能力**，
    按子串抑制会把「简历写了 MySQL 建表 + 熟悉 MySQL」压成 1 项，
    反而破坏身份加成本来的意思。

    **同一个细项只算一次** —— 模型把同一个细项报两遍不算两项命中
    （`Python` 与 `python` 是同一个细项的两种写法）。

    **没有分组时退回旧口径**（命中数 = |命中|）：
    老数据、没对齐过的要求读不到分组，退回旧口径而不是算成 0。
    **但退回旧口径这件事会留痕** —— `compute_anchors` 会把
    「本次按哪套口径数」写进检索轨迹（`mark_counting_basis`），
    不许静默换口径。

    **这是唯一的一份实现。** 纯计算路径（`compute_anchors`）与
    模型路径（`pure_hit_count`）都调它 —— 两边各数一遍就会漂。
    """
    if not groups:
        return len(hit_signals)
    aspects = set(groups.get("aspects") or [])
    identity = set(groups.get("identity") or [])
    hits = set(hit_signals)

    # 归一化后的集合 —— **判据只有「归一化后相等」这一条**。
    aspect_norm = {normalize_for_match(a) for a in aspects}
    aspect_norm.discard("")
    identity_norm = {normalize_for_match(i) for i in identity}
    identity_norm.discard("")

    # 细项：各自算一项，同一个细项只算一次。
    hit_aspect_norm = {
        nh for nh in (normalize_for_match(h) for h in hits)
        if nh in aspect_norm
    }
    n = len(hit_aspect_norm)

    # 身份写法（标签名 + 同义词）说的是同一个能力 —— 合成一项。
    #
    # **命中集里出现「既是细项又是身份写法」的信号时，身份项不给** ——
    # 那一份证据同时充当了细项与能力，再单独计一项能力就是数两遍。
    # 「既是又是」按**归一化后相等**判（与匹配层同口径）。
    hit_identity_norm = {
        nh for nh in (normalize_for_match(h) for h in hits)
        if nh in identity_norm
    }
    if hit_identity_norm and not (hit_aspect_norm & hit_identity_norm):
        n += 1
    return n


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

    # ---- 学历/学位/专业类**不适用时效锚点** ✓ ✓ ——
    # ✅ **默认开**（2026-12-12 主理人拍板 B1 =「开（认修）」）✓ ✓
    # ⇒ ⇒ 开着的时候：把它当「没有时间信息」⇒ `recent_ok = True` ✓ ✓
    # ⇒ ⇒ ⇒ 「本科 2018 年毕业」不再被当成「5 年前没用过」⇒ ⇒ 命中 1 项 ⇒ s=2 ✓ ✓
    if settings.EDU_NO_TIME_ANCHOR and is_edu_like_requirement(requirement):
        is_recent = False
        any_3_to_5 = False
        is_stale = False
        has_time_info = False

    # ---- 软素质类「近期」窗口（波 3 口径 B）✓ ✓ ----
    # ✅ **默认 5**（2026-12-13 主理人拍板，决策包
    #    `exp/packs/波3_软素质口径候选_20261213.md` 候选 B）✓ ✓
    #
    # ✅ **口径缝已由 2026-12-13 Task A 治愈** ✓ ✓ ——
    # `all_before_5y` 旗**当时**的实边界是 **3 年**
    # （`evidence._enrich_time_range` 旧实现：`all_before_5y = end < now - 3`）
    # ⇒ ⇒ 整池证据在 3–5 年带的要求被上面 `is_stale` 的旗算**抢进 s=1**，
    #    PRD 表「3–5 年前 → s=2」那格对这种池子是死的；
    #    口径 B **只对软素质类**按真 5 年边界重算 `is_stale`，正是当时的补丁 ✓ ✓
    # ⇒ Task A 把旗改成真 5 年边界（`end < now - 5`）后，
    #   **本分支与一般路径算术等价**（同锚年 `_STALE_NOW_YEAR`、同边界 5 年、
    #   同款「没写时间 ≠ 很久以前」）—— 保留只作波 3 的显式留痕；
    #   `is_recent` / `any_3_to_5` 依旧不动 ⇒ n≥2 主导不会跳满足档 ✓ ✓
    # ⇒ 识别 = 标签侧规则（`is_soft_skill_requirement`，含学历类防误伤）✓ ✓
    # ⇒ 波 3 实测（50 组锚定集）：翻 2 条（全升 1→2），四数零变化 ✓ ✓
    # ⇒ ⚠️ **回滚语义（Task A 起）= 整提交 revert**，不再是「调回 3」——
    #   调回 3 只是让 `window != 3` 守卫把本分支短路 ⇒ 所有类走一般路径
    #   （真 5 年窗）＝「关掉口径 B」，**不等于**波 3 之前的旧行为
    #   （当时所有类按 3 年边界 stale）✗✗
    _soft_window = settings.SOFT_SKILL_STALE_WINDOW_YEARS
    if _soft_window != 3 and is_soft_skill_requirement(requirement):
        flags_5y: List[bool] = []
        for item in accepted:
            tr = item.evidence.time_range or {}
            if not tr:
                flags_5y.append(False)  # 「不知道」≠「很久以前」（与现状同款）
                continue
            end = tr.get("end_year")
            flags_5y.append(
                isinstance(end, int) and end < _STALE_NOW_YEAR - _soft_window
            )
        is_stale = bool(accepted) and all(flags_5y)

    # **计数口径留痕** —— 有分组还是退回旧口径，写进检索轨迹。
    # 两条判定路径都走 `compute_anchors`，所以痕迹只写一次，不会漂。
    # 口径名由分组自带的来源标记决定（`mark_counting_basis` 内部读它），
    # **不许**在这里拿「有没有分组」去猜 —— 空词表分支用的也是派生短语。
    mark_counting_basis(requirement)
    groups = extract_counting_groups(requirement)

    return AnchorFacts(
        hit_signals=signals,
        role=role,
        is_recent=is_recent,
        is_stale=is_stale,
        any_3_to_5=any_3_to_5,
        has_time_info=has_time_info,
        has_quant=has_quant,
        scale_ok=scale_meets(requirement, [item.evidence for item in accepted]),
        # **计数分组随要求带下来** —— 判定层不查库。
        counting_groups=groups,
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
    | 1 | 命中=0；或命中=1 且无近期；或全部来自 5 年前；或命中≥2 但无近期 |

    **命中 0 项落 s=1，不是 s=2**（Task 12 修复轮 §3.1）。
    12-A 之后会出现「命中 0 项」的新情形（候选集非空、模型一条都没采纳）：
    检索**找到了**证据，但一条都没算数 —— 那是「证据存在但基本不构成
    当前能力证明」，正是 s=1 的语义（贡献 0、计入 J 分母）。
    旧代码把它和「命中 1 项」混在同一支里，靠「没有时间信息就不按不近期扣分」
    那条兜底碰巧给了 2 分 —— 那是碰巧，不是口径。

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
        #   s=1 命中信号=0；或命中=1 且无近期接触；或全部证据来自 5 年前；或命中≥2 但无近期
        if facts.is_stale:
            score = 1
        elif n == 0:
            # **命中 0 项 → s=1**（§3.1）：证据找到了，但一条都没算数。
            # 与「命中 1 项」分开 —— 旧代码用 `n <= 1` 把两者混在一起，
            # 0 靠「没有时间信息就不按不近期扣分」那条兜底碰巧拿到 2 分。
            score = 1
        elif facts.any_3_to_5:
            score = 2
        elif facts.role == "旁观":
            score = 2 if recent_ok else 1
        elif n == 1:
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
