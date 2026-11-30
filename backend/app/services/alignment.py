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
                r.search_trace = trace.to_dict()
                result.aligned += 1
                continue

            result.unaligned.append(r.req_code)
            r.signals = _fallback_signals(r)
            r.search_trace = trace.to_dict()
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
