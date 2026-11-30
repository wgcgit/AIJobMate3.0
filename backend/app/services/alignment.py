"""能力对齐 —— 把要求项挂靠到受控词表的标准标签

PRD §三态判定的前提：「前置：等价检索已完成，检索轨迹落库」。
判定用的 `required_signals` 来自受控词表 —— 这是词表在 V3.1 里的真正用途：
不是给模型当参考，而是**定义「什么算证明了这条要求」**。

对每条要求做：
1. 按岗位族粗筛，族内检索候选标签（`vocabulary.VocabularyIndex`）
2. 取最佳候选，挂靠 `capability` / `capability_tag_id` / `family_id`
3. 把候选标签的 `required_signals` 写进要求项 —— 判定阶段据此算命中数
4. 检索轨迹落库（`search_trace`），报告里能看到「为什么挂到这个标签」

挂靠不上时不编造：信号的兜底来源是要求原文本身，
并在轨迹里标注「未挂靠标准标签」。
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.services.anchors import COUNTING_GROUPS_KEY
from app.services.structuring import StructuredRequirement
from app.services.vocabulary import TagEntry, VocabularyIndex

# 从要求原文派生兜底信号的切分符
_SIGNAL_SPLIT = re.compile(r"[、，,；;/\s]+")

# 兜底时剔除的虚词
_STOPWORDS = {
    "的", "和", "与", "或", "及", "等", "以及", "并且", "使用", "进行", "具备",
    "具有", "能够", "熟悉", "精通", "掌握", "了解", "优先", "必须", "要求",
    "能力", "经验", "以上", "相关", "工作", "开发", "设计", "能力项",
}


@dataclass
class AlignmentResult:
    """对齐结果"""
    aligned: int = 0
    unaligned: List[str] = field(default_factory=list)
    traces: Dict[str, dict] = field(default_factory=dict)


def align_requirements(
    requirements: List[StructuredRequirement],
    index: Optional[VocabularyIndex],
    top_k: int = 8,
) -> AlignmentResult:
    """把要求项挂靠到标准标签，并回填信号。

    index 为 None（词表未加载）时只做兜底信号派生，不挂靠。
    """
    result = AlignmentResult()

    for r in requirements:
        query = r.capability or r.text
        family = r.family_id

        if index is not None and len(index) > 0:
            candidates, trace = index.search(query, family=family, top_k=top_k)
            result.traces[r.req_code] = trace.to_dict()

            if candidates and candidates[0].score > 0:
                best = candidates[0]
                r.capability = best.tag_name
                r.capability_tag_id = best.tag_id
                r.family_id = best.family_id
                r.signals = _signals_of(index, best.tag_id)
                # 检索轨迹要挂到要求项上 —— PRD §三态判定：
                # 「判定前必须跑等价检索，检索轨迹落库」。
                # 挂在 AlignmentResult 上没人看得到，最终得进报告。
                r.search_trace = {
                    **trace.to_dict(),
                    # **计数分组随要求一起带下去**（PRD §三态判定的字面口径）。
                    # 落进 `search_trace` 是白拿的 —— 它本来就是 JSON 列，
                    # 不用加数据库列；判定层读它也不用新开依赖。
                    COUNTING_GROUPS_KEY: _counting_groups_of(index, best.tag_id, r),
                }
                result.aligned += 1
                continue

            result.unaligned.append(r.req_code)
            r.signals = _fallback_signals(r)
            r.search_trace = {
                **trace.to_dict(),
                COUNTING_GROUPS_KEY: _fallback_counting_groups(r),
            }
        else:
            result.unaligned.append(r.req_code)
            r.signals = _fallback_signals(r)

    return result


def _signals_of(index: VocabularyIndex, tag_id: int) -> List[str]:
    """取标准标签的证据信号。

    **同义词与标签标准名也是信号**

    词表的 `required_signals` 是「什么算证明了这条要求」，
    但它只覆盖标准写法。简历上写的是别的写法时（PRD 验收用例 2：
    简历写「容器平台运维」，JD 写 Kubernetes），
    命中的就是同义词 —— 同义词是**等价路径**，与标准信号等价，
    不参与判定就等于「等价检索跑了个寂寞」。

    标签标准名也算一条：它是这个能力的规范写法，
    简历里写「Kubernetes 容器编排」当然算证明了「熟悉 Kubernetes」。
    """
    entry = index.by_id.get(tag_id)
    if entry is None:
        return []
    signals: List[str] = []
    for s in list(entry.required_signals) + [entry.name] + list(entry.synonyms):
        if s and s not in signals:
            signals.append(s)
    return signals


def _counting_groups_of(
    index: VocabularyIndex,
    tag_id: int,
    r: StructuredRequirement,
) -> Optional[Dict[str, List[str]]]:
    """词表条目的计数分组 —— PRD §三态判定的字面口径。

    | 组 | 内容 | 怎么数 |
    |---|---|---|
    | 细项 `aspects` | 条目的 `required_signals` | 各自算一项 |
    | 身份写法 `identity` | 标签名 + 同义词 | **合成一项**（同一个能力） |

    **按 `tag_id` 取，不按名字取。** 同一个标签名可能出现在两个族里
    （「SQL性能优化」在「后端开发」与「数据分析」各有一份），
    名字相同但 `required_signals` 不同 —— 按名字找会取错那一份。

    **门槛的正向信号不算细项。** `gate_rule.required_signals` 是
    「这条硬性条件怎么算通过」的判据，不是证据细项 ——
    它照样参与匹配（信号全集一个字都不改），
    但不参与「命中了几项证据信号」的计数。
    门槛的状态由门槛三态判定说了算，不用命中数。
    """
    entry = index.by_id.get(tag_id)
    if entry is None:
        return None
    aspects: List[str] = []
    for s in entry.required_signals:
        if s and s not in aspects:
            aspects.append(s)
    identity: List[str] = []
    for s in [entry.name] + list(entry.synonyms) + ([r.capability] if r.capability else []):
        if s and s not in identity:
            identity.append(s)
    return {"aspects": aspects, "identity": identity}


def _fallback_counting_groups(r: StructuredRequirement) -> Dict[str, List[str]]:
    """挂靠不上时的计数分组 —— 派生信号各自算一项，没有身份组。

    未挂靠标签的要求（R16 之类）**没有身份写法**：
    派生信号不是「同一个能力的多种写法」，是若干个独立的切出来的短语。
    这里的「全部派生信号」= 这条要求判定时实际可用的信号全集
    （派生信号 + 门槛正向信号 + 能力名）——
    没有词表条目可依时，这条要求的**全部**可用信号都是细项。
    """
    aspects: List[str] = []
    for s in (list(r.signals or []) + _gate_signals(r)
              + ([r.capability] if r.capability else [])):
        if s and s not in aspects:
            aspects.append(s)
    return {"aspects": aspects, "identity": []}


def _gate_signals(r: StructuredRequirement) -> List[str]:
    """门槛的正向信号（只用于挂靠不上时的兜底分组）。

    挂靠到词表时它们**不算**细项 —— 门槛判据不是证据细项。
    """
    if not (r.is_gate and r.gate_rule):
        return []
    return [s for s in (r.gate_rule.get("required_signals") or []) if s]


def _fallback_signals(r: StructuredRequirement) -> List[str]:
    """挂靠不上时的兜底信号：从要求原文切出有意义的短语。

    没有兜底信号，判定就只剩「原文出现在证据里」这一条粗判据，
    命中数永远是 1 或 0，三态判定会退化成二态。
    """
    text = r.text or ""
    parts = []
    for raw in _SIGNAL_SPLIT.split(text):
        p = raw.strip().strip("。；;，,、")
        if not p or len(p) < 2:
            continue
        if p in _STOPWORDS:
            continue
        if p in parts:
            continue
        parts.append(p)
    return parts[:6]
